"""Read official BEA Section 2 workbooks for PCE series missing from ALFRED."""

import argparse
import csv
import io
import json
import re
import runpy
import sqlite3
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import urlopen

BASE = Path(__file__).with_name("backfill-us-release-vintages.py")
bea_root = "https://apps.bea.gov"
catalog_url = bea_root + "/histdata/core/data/Fea_DisplayChildrenC/?"
ACCOUNT_PREFIX = {
    1: "DPCE", 2: "DGDS", 3: "DDUR", 4: "DMOT", 5: "DFDH", 6: "DREQ",
    7: "DODG", 9: "DFXA", 10: "DCLO", 11: "DGOE", 12: "DONG", 13: "DSER",
    14: "DHCE", 15: "DHUT", 16: "DHLC", 17: "DTRS", 18: "DRCA", 19: "DFSA",
    20: "DIFS", 21: "DOTS", 25: "DPCC", 29: "DHSG",
}


def download(url):
    for attempt in range(2):
        try:
            with urlopen(url, timeout=22) as response:
                return response.read()
        except HTTPError as error:
            if error.code < 500 or attempt:
                raise
        except (URLError, TimeoutError, OSError):
            if attempt:
                raise


def catalog(**params):
    return json.loads(download(catalog_url + urlencode({"HistMainId": 7, **params})))


def public_file(path):
    return bea_root + quote(path[path.index("/HistData/"):].replace("\\", "/"))


def archive_paths(start, end):
    archives = defaultdict(list)
    for folder in catalog(getFiles="false", getDirs="true")["FileArray"]:
        match = re.search(r"_([A-Za-z]+-\d{1,2}-\d{4})$", folder)
        if not match:
            continue
        try:
            day = datetime.strptime(match[1], "%B-%d-%Y").date().isoformat()
        except ValueError:
            continue
        if start <= day <= end:
            archives[day].append(folder)
    return sorted(archives.items())


def workbook_rows(data):
    if data.startswith(b"PK"):
        from openpyxl import load_workbook

        with io.BytesIO(data) as stream:
            workbook = load_workbook(stream, read_only=True, data_only=True, keep_links=False)
            try:
                for sheet in workbook.worksheets:
                    match = re.fullmatch(r"T?(2080[45])(?:-M| Month)?", sheet.title.strip(), re.I)
                    if match:
                        yield "T" + match[1], list(sheet.values)
            finally:
                workbook.close()
    else:
        import xlrd

        workbook = xlrd.open_workbook(file_contents=data, on_demand=True)
        for name in workbook.sheet_names():
            match = re.fullmatch(r"T?(2080[45])(?:-M| Month)?", name.strip(), re.I)
            if match:
                sheet = workbook.sheet_by_name(name)
                yield "T" + match[1], [sheet.row_values(row) for row in range(sheet.nrows)]


def month(value):
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"(\d{4})[M-](0[1-9]|1[0-2])", value.strip(), re.I)
    return f"{match[1]}-{match[2]}-01" if match else None


def extract(data, requested, cutoff, as_of):
    result = defaultdict(lambda: defaultdict(dict))
    for table, rows in workbook_rows(data):
        header = " ".join(str(row[0]) for row in rows[:8] if row)
        printed = re.search(r"Data published ([A-Za-z]+ \d{1,2}, \d{4})", header, re.I)
        if not printed:
            continue
        vintage = datetime.strptime(printed[1], "%B %d, %Y").date().isoformat()
        if vintage > as_of:
            continue
        scale = 1000 if table == "T20805" and "billions of dollars" in header.lower() else 1
        periods = {}
        for index, cells in enumerate(rows):
            if not periods:
                periods = {column: period for column, cell in enumerate(cells)
                           if (period := month(cell)) and cutoff <= period <= vintage}
                if not periods and cells and cells[0] == "Line" and index + 1 < len(rows):
                    for column, (year, month_number) in enumerate(zip(cells, rows[index + 1])):
                        if (type(year) in (float, int) and 1950 <= year <= 2100
                                and type(month_number) in (float, int) and 1 <= month_number <= 12):
                            period = f"{int(year):04}-{int(month_number):02}-01"
                            if cutoff <= period <= vintage:
                                periods[column] = period
                continue
            codes = [re.sub(r"(?<=[A-Z])[13]$", "", str(cell).strip().upper()) for cell in cells[:5]]
            key = next((requested[(table, code)] for code in codes if (table, code) in requested), None)
            if key:
                for column, period in periods.items():
                    if column < len(cells) and type(cells[column]) in (float, int):
                        result[vintage][key][period] = Decimal(str(cells[column])) * scale
    return result


def read_vintage(item, requested, cutoff, as_of):
    day, folders = item
    failures = []
    for folder in folders:
        # The main Section 2 workbook contains the NIPA tables used by the dashboard.
        file_names = ["Section2all_xls.xlsx"] if day >= "2018-01-01" else []
        if not file_names:
            try:
                paths = catalog(thePath=folder, getFiles="true", getDirs="false")["FileArray"] or []
                file_names = [p.rsplit("\\", 1)[-1] for p in paths
                              if p.rsplit("\\", 1)[0] == folder
                              and re.fullmatch(r"Section2all_xls\.xlsx?", p.rsplit("\\", 1)[-1], re.I)]
            except (HTTPError, URLError, TimeoutError, OSError, KeyError, ValueError) as error:
                failures.append(type(error).__name__)
        for name in file_names:
            url = public_file(folder + "\\" + name)
            try:
                values = extract(download(url), requested, cutoff, as_of)
                if values:
                    return day, url, values, ""
                failures.append("no matching monthly tables")
            except (HTTPError, URLError, TimeoutError, OSError, KeyError, ValueError, ImportError,
                    zipfile.BadZipFile) as error:
                failures.append(type(error).__name__)
    return day, None, {}, ", ".join(sorted(set(failures))) or "no Section 2 file"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--since", default="2001-01-01")
    parser.add_argument("--as-of", default=date.today().isoformat())
    parser.add_argument("--workers", default=6, type=int)
    args = parser.parse_args()
    base = runpy.run_path(str(BASE))
    report = base["REPORT"]
    with base["TARGETS"].open(encoding="utf-8-sig", newline="") as file:
        targets = {row["id"] for row in csv.DictReader(file) if row["region"] == "US"}
    db = sqlite3.connect(base["DB"], timeout=30)
    handled = {row[0] for row in db.execute("SELECT DISTINCT metric_id FROM metric_release_vintages WHERE source='ALFRED'")}
    metrics = {row[0]: row for row in db.execute(
        "SELECT id, source, series_id, transform, unit, frequency FROM metrics WHERE region='US'"
    ) if row[0] in targets and row[0] not in handled
        and row[2].startswith(("T20804:", "T20805:"))}
    requested = {}
    for key, metric in metrics.items():
        table, line = metric[2].split(":")
        prefix = ACCOUNT_PREFIX.get(int(line))
        if prefix:
            requested[table, prefix + ("RG" if table == "T20804" else "RC")] = key
    if not requested:
        return
    snapshots = {}
    failures = []
    cutoff = base["CUTOFF"]
    archives = archive_paths(args.since, args.as_of)
    print(f"Checking {len(archives)} BEA archive dates for {len(requested)} PCE series.", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as threads:
        for day, url, vintage_tables, error in threads.map(
            lambda item: read_vintage(item, requested, cutoff, args.as_of), archives
        ):
            if error:
                failures.append((day, error))
                continue
            for vintage, tables in vintage_tables.items():
                snapshots[vintage] = (url, tables)
            if len(snapshots) % 20 == 0:
                print(f"Read {len(snapshots)} dated BEA workbooks through {day}.", flush=True)
    history = defaultdict(list)
    latest = defaultdict(dict)
    sources = {}
    for vintage, (url, tables) in sorted(snapshots.items()):
        sources[vintage] = url
        for key, values in tables.items():
            for period, value in values.items():
                if latest[key].get(period) != value:
                    latest[key][period] = value
                    history[key].append((period, vintage, value))
    with report.open(encoding="utf-8-sig", newline="") as file:
        results = {row["metric_id"]: row for row in csv.DictReader(file)}
    for key, events in history.items():
        with db:
            db.execute("BEGIN IMMEDIATE")
            counts = base["save"](db, metrics[key], events, "BEA", sources)
        if key not in results:
            raise ValueError(f"ALFRED coverage report is missing {key}")
        results[key].update(dict(zip(
            ("source", "series", "periods", "vintages", "first_releases", "first_revisions", "status"),
            ("BEA", metrics[key][2], *counts, "imported"),
        )))
    with report.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=next(iter(results.values())).keys())
        writer.writeheader()
        writer.writerows(results.values())
    print(f"Imported {sum(map(len, history.values()))} vintages for {len(history)} PCE metrics "
          f"from {len(sources)} BEA workbooks. {len(failures)} archive dates unavailable.", flush=True)
    if failures:
        for day, error in failures[:12]:
            print(f"{day} {error}")


if __name__ == "__main__":
    main()
