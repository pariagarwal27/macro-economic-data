"""Import dated UK and euro-area revisions into the integrated dashboard database."""

import argparse
import csv
import gzip
import io
import json
import re
import runpy
import sqlite3
import subprocess
import threading
import time
import zipfile
from html.parser import HTMLParser
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

WORKSPACE = Path(__file__).resolve().parents[1]
BASE = runpy.run_path(str(WORKSPACE / "scripts/backfill-us-release-vintages.py"))
REPORT = BASE["TARGETS"].with_name("uk-ea-vintage-backfill.csv")
CUTOFF = "2001-01-01"
UK_SOURCE = "ONS (UK Real-Time Data archive)"
UK_TRIANGLE_SOURCE = "ONS revision triangle"
X01_SOURCE = "ONS X01 versioned dataset archive"
RTI_DERIVED_SOURCE = "ONS PAYE RTI derived from revision triangle"
EA_SOURCE = "Eurostat PEEI"
HISTORICAL_EA_SOURCE = "Eurostat PEEI (EA composition at publication)"
PRESS_SOURCE = "Eurostat release"
ECB_SOURCE = "ECB historical observations"
LCI_SOURCE = "Eurostat LCI archive (EA composition at publication, month precision)"
UK_SERIES_SOURCE = "ONS dated dataset snapshots"
UK_ONS_DATASETS = {
    "lms": ("https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/employmentandemployeetypes/datasets/labourmarketstatistics/current", "lms.csv"),
    "drsi": ("https://www.ons.gov.uk/businessindustryandtrade/retailindustry/datasets/retailsales/current", "drsi.csv"),
    "mgdp": ("https://www.ons.gov.uk/economy/grossdomesticproductgdp/datasets/gdpmonthlyestimateuktimeseriesdataset/current", "mgdp.csv"),
    "qna": ("https://www.ons.gov.uk/economy/grossdomesticproductgdp/datasets/quarterlynationalaccounts/current", "qna.csv"),
}
UK_ONS_BUNDLE_METRICS = {
    "lms": {"uk-awe-regular-mom", "uk-inactivity-discouraged", "uk-inactivity-long-term-sick",
            "uk-inactivity-family", "uk-inactivity-other", "uk-inactivity-retired", "uk-inactivity-student",
            "uk-inactivity-temporary-sick", "uk-employee-jobs", "uk-inactivity-change", "uk-inactive-persons",
            "uk-employment-rate", "uk-long-term-unemployed"},
    "drsi": {"uk-retail-sales-ex-fuel-3m3m", "uk-retail-sales-ex-fuel-yoy", "uk-retail-automotive-fuel",
             "uk-retail-sales-ex-fuel", "uk-retail-food-stores", "uk-retail-sales-total-3m3m",
             "uk-retail-non-food-stores", "uk-retail-nonstore"},
    "mgdp": {"uk-gdp-3m-yoy"},
    "qna": {"uk-net-trade-qoq", "uk-net-trade-yoy"},
}
UK_ONS_FIRST_RELEASE_AGE_DAYS = {
    "uk-awe-regular-mom": (65, 90),
    "uk-employment-rate": (90, 130), "uk-inactive-persons": (90, 130),
    "uk-inactivity-change": (90, 130), "uk-long-term-unemployed": (90, 130),
    "uk-employee-jobs": (150, 190), "uk-gdp-3m-yoy": (60, 85),
    "uk-net-trade-qoq": (160, 200), "uk-net-trade-yoy": (160, 200),
}
UK_ONS_FIRST_RELEASE_AGE_DAYS.update({key: (90, 130) for key in (
    "uk-inactivity-discouraged", "uk-inactivity-long-term-sick", "uk-inactivity-family",
    "uk-inactivity-other", "uk-inactivity-retired", "uk-inactivity-student",
    "uk-inactivity-temporary-sick",
)})
UK_ONS_FIRST_RELEASE_AGE_DAYS.update({key: (13, 65) for key in UK_ONS_BUNDLE_METRICS["drsi"]})
ECB_KEYS = {
    "ea-gfcf": "RTD/Q.S0.S.G_GFCF_TO_C.E",
    "ea-government-consumption": "RTD/Q.S0.S.G_FCGG_TO_C.E",
    "ea-household-consumption": "RTD/Q.S0.S.G_FCHI_TO_C.E",
    "ea-exports": "RTD/Q.S0.S.G_XGS_TO_C.E",
    "ea-imports": "RTD/Q.S0.S.G_MGS_TO_C.E",
    "ea-esi": "RTD/M.S0.S.Y_ESIND.F",
    "ea-business-confidence": "RTD/M.S0.S.Y_ISICI.F",
    "ea-youth-unemployment": "RTD/M.S0.S.L_FMU25.F",
    "ea-youth-unemployed-persons": "RTD/M.S0.S.L_FMU25.M",
    "ea-compensation-employee-yoy": "MNA/Q.Y.I10.W2.S1.S1._Z.COM_PS._Z._T._Z.IX.V.N",
}
PRESS_LOCK = threading.Lock()
PRESS_NEXT = 0
ONS_SNAPSHOT_LOCK = threading.Lock()
ONS_SNAPSHOT_NEXT = 0.0
PRESS_SEEDS = {
    "producer prices": "4-05112026-ap",
    "retail trade": "4-06112026-ap",
    "labour costs": "3-16092026-bp",
    "unemployment": "3-30102026-bp",
}
UK_ALIASES = {
    "uk-gdp-yoy": ("ABMI", "pct_change_yoy"),
    "uk-business-investment-yoy": ("NPEL", "pct_change_yoy"),
    "uk-gfcf-qoq": ("NPQT_QOQ", "published_rate"),
    "uk-gfcf-yoy": ("NPQT", "pct_change_yoy"),
    "uk-retail-sales-mom": ("RSI_MOM", "published_rate"),
    "uk-retail-sales-total-ex-fuel": ("RSI_MOM", "published_rate"),
    "uk-retail-sales-total-yoy": ("J5EK", "pct_change_yoy"),
}
EA_JOBS = {
    "ei_na_q_vtg": {"s_adj": "SCA"},
    "ei_lm_m_vtg": {"sex": "T", "s_adj": "SA"},
    "ei_lm_m_vtgfix": {"sex": "T", "s_adj": "SA"},
    "ei_is_m_vtg": {"s_adj": "SCA", "nace_r2": "B-D"},
    "ei_is_m_vtgfix": {"s_adj": "SCA", "nace_r2": "B-D"},
}


def period_date(period):
    quarter = re.fullmatch(r"(\d{4})-?Q([1-4])", period)
    if quarter:
        return f"{quarter[1]}-{int(quarter[2]) * 3 - 2:02}-01"
    return period + "-01" if re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period) else None


class OnSLinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)


def ons_request(url):
    global ONS_SNAPSHOT_NEXT
    last_error = None
    for attempt in range(6):
        with ONS_SNAPSHOT_LOCK:
            delay = max(0.0, ONS_SNAPSHOT_NEXT - time.monotonic())
            if delay:
                time.sleep(delay)
            ONS_SNAPSHOT_NEXT = time.monotonic() + 1.1
        try:
            request = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; macro-revision-audit/1.0)",
                                            "Accept-Encoding": "gzip"})
            with urlopen(request, timeout=35) as response:
                body = response.read()
                return gzip.decompress(body) if response.headers.get("Content-Encoding") == "gzip" else body
        except HTTPError as error:
            last_error = error
            if error.code not in (429, 500, 502, 503, 504):
                raise
            retry_after = error.headers.get("Retry-After")
            try:
                backoff = float(retry_after) if retry_after else 3.0 * (2 ** attempt)
            except ValueError:
                backoff = 3.0 * (2 ** attempt)
            with ONS_SNAPSHOT_LOCK:
                ONS_SNAPSHOT_NEXT = max(ONS_SNAPSHOT_NEXT, time.monotonic() + backoff)
            time.sleep(backoff)
        except (URLError, TimeoutError) as error:
            last_error = error
            time.sleep(1.5 * (attempt + 1))
    raise last_error


def ons_period_date(value, frequency):
    value = str(value or "").strip()
    quarter = re.fullmatch(r"(\d{4})\s+Q([1-4])", value, re.I)
    if quarter:
        return period_date(f"{quarter[1]}Q{quarter[2]}") if frequency == "quarterly" else None
    if frequency == "quarterly":
        compact = re.sub(r"\s+", "", value)
        return period_date(compact)
    for pattern in ("%Y %b", "%Y %B", "%b-%y", "%B %Y"):
        try:
            return datetime.strptime(value, pattern).strftime("%Y-%m-01")
        except ValueError:
            continue
    return period_date(value)


def ons_release_day(value):
    for pattern in ("%d-%m-%Y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(str(value).strip(), pattern).date().isoformat()
        except ValueError:
            continue
    return None


def ons_dataset_versions(name):
    page, filename = UK_ONS_DATASETS[name]
    parser = OnSLinkParser()
    parser.feed(ons_request(page).decode("utf-8", "replace"))
    versions = {}
    for href in parser.links:
        link = urljoin(page, href)
        uri = parse_qs(urlsplit(link).query).get("uri", [""])[0]
        if not uri.lower().endswith("/" + filename):
            continue
        match = re.search(r"/previous/v(\d+)/", uri)
        version = int(match[1]) if match else 10**9
        versions[version] = link
    return page, sorted(versions.items())


def ons_bundle_snapshot(body, name, metrics, as_of):
    rows = list(csv.reader(io.StringIO(body.decode("utf-8-sig", "replace"))))
    if len(rows) < 8:
        raise ValueError(f"ONS {name} file has no data rows")
    codes = rows[1]
    release_dates = rows[4]
    code_columns = defaultdict(list)
    for key in UK_ONS_BUNDLE_METRICS[name]:
        if key not in metrics:
            continue
        code_columns[metrics[key][2]].append(key)
    indexes = defaultdict(list)
    for index, code in enumerate(codes):
        for key in code_columns.get(code.strip(), ()):
            released = ons_release_day(release_dates[index] if index < len(release_dates) else "")
            if released and released <= as_of:
                indexes[key].append((index, released))
    snapshots = {}
    for key, locations in indexes.items():
        if not locations:
            continue
        # Each cataloged metric has one source code. If ONS repeats a code, use its first column.
        column, released = locations[0]
        values = {}
        frequency = metrics[key][-1]
        for row in rows[7:]:
            if column >= len(row):
                continue
            period = ons_period_date(row[0], frequency)
            if not period or period < CUTOFF or period >= released:
                continue
            raw = row[column].strip().replace(",", "")
            if raw in ("", ".", "..", "-", "[x]"):
                values[period] = None
                continue
            try:
                values[period] = Decimal(raw)
            except InvalidOperation:
                continue
        snapshots[key] = (released, values)
    return snapshots


def ons_transform_value(metric, period, levels):
    transform, frequency = metric[3], metric[-1]
    raw = levels.get(period)
    if raw is None:
        return None
    lag = {"diff": 1, "diff_3m": 3, "pct_change_mom": 1, "pct_change_yoy": 12,
           "pct_change": 3 if frequency == "quarterly" else 1}.get(transform)
    if transform in ("level", "published_rate"):
        return raw
    if lag is None:
        raise ValueError(f"Unsupported transform {transform} for {metric[0]}")
    base = levels.get(BASE["previous_period"](period, lag))
    if base is None or (not base and transform not in ("diff", "diff_3m")):
        return None
    if transform in ("diff", "diff_3m"):
        return raw - base
    return (raw / base - 1) * 100


def save_uk_time_series_snapshots(db, metrics, as_of):
    """Backfill UK gaps from the ONS versioned dataset CSVs, one file per edition."""
    if not REPORT.exists():
        audit(db, {}, {})
    with REPORT.open(encoding="utf-8-sig", newline="") as report_file:
        report_rows = {row["metric_id"]: row for row in csv.DictReader(report_file)}
    missing = [key for key in metrics if int(report_rows.get(key, {}).get("archive_records") or 0) == 0]
    requested = {key for key in missing if any(key in ids for ids in UK_ONS_BUNDLE_METRICS.values())}
    if not requested:
        return {}
    histories = defaultdict(list)
    source_urls = {}
    for name, (page, _) in UK_ONS_DATASETS.items():
        group_keys = requested.intersection(UK_ONS_BUNDLE_METRICS[name])
        if not group_keys:
            continue
        page, versions = ons_dataset_versions(name)
        if not versions:
            print(f"{name}: ONS did not list CSV editions", flush=True)
            continue
        print(f"{name}: retrieving {len(versions)} dated ONS dataset editions", flush=True)
        current_levels = {key: {} for key in group_keys}
        last_values = {key: {} for key in group_keys}
        pending_day, pending_values = {}, {}

        def flush_metric(key):
            day = pending_day.get(key)
            if not day:
                return
            levels = current_levels[key]
            changes = pending_values[key]
            levels.update(changes)
            transform, frequency = metrics[key][3], metrics[key][-1]
            lag = {"diff": 1, "diff_3m": 3, "pct_change_mom": 1, "pct_change_yoy": 12,
                   "pct_change": 3 if frequency == "quarterly" else 1}.get(transform)
            affected = set(changes)
            if lag:
                affected.update(BASE["previous_period"](period, -lag) for period in changes)
            for period in sorted(affected):
                if period < CUTOFF or period > day:
                    continue
                value = ons_transform_value(metrics[key], period, levels)
                if value is None or last_values[key].get(period) == value:
                    continue
                histories[key].append((period, day, value))
                last_values[key][period] = value
                source_urls[key, period, day] = page

        with ThreadPoolExecutor(max_workers=3) as executor:
            next_index = 0
            pending = {}
            next_to_process = 0
            while next_to_process < len(versions):
                while next_index < len(versions) and len(pending) < 3:
                    version, link = versions[next_index]
                    pending[next_index] = executor.submit(ons_request, link)
                    next_index += 1
                body = pending.pop(next_to_process).result()
                snapshot = ons_bundle_snapshot(body, name, metrics, as_of)
                for key in group_keys:
                    if key not in snapshot:
                        continue
                    day, values = snapshot[key]
                    if key in pending_day and day != pending_day[key]:
                        flush_metric(key)
                        pending_values[key] = dict(values)
                        pending_day[key] = day
                    else:
                        pending_values[key] = dict(values)
                        pending_day[key] = day
                next_to_process += 1
                if next_to_process % 20 == 0 or next_to_process == len(versions):
                    print(f"{name}: processed {next_to_process}/{len(versions)} editions", flush=True)
        for key in group_keys:
            flush_metric(key)

    matches = {}
    for key, events in histories.items():
        if not events:
            continue
        urls = {(period, day): source_urls[key, period, day] for period, day, _ in events}
        with db:
            counts = BASE["save"](db, metrics[key], events, UK_SERIES_SOURCE, urls)
        matches[key] = "ONS dated dataset snapshots"
        print(f"{key}: {counts[1]} vintage changes from ONS dataset snapshots", flush=True)
    return matches


def save_uk_x01_archive(db, metrics, path, as_of):
    """Import X01 versioned workbook snapshots prepared from the ONS archive."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    key = payload.get("metric_id")
    if key != "uk-unemployment-single-month" or key not in metrics:
        raise ValueError(f"Unexpected or unavailable X01 metric: {key}")
    events = []
    for event in payload.get("events", []):
        period, vintage = event.get("period"), event.get("vintage_at")
        if not period or period < CUTOFF or not vintage or vintage > as_of:
            continue
        events.append((period, vintage, Decimal(str(event["value"]))))
    first_dates = {
        period: vintage for period, vintage in payload.get("first_dates", {}).items()
        if period >= CUTOFF and vintage <= as_of
    }
    with db:
        result = BASE["save"](db, metrics[key], events, X01_SOURCE,
                              payload.get("source_url"), first_dates=first_dates)
    print(f"{key}: {result[1]} X01 vintage values; {result[2]} first releases; "
          f"{result[3]} periods with revisions", flush=True)
    return {key: "ONS X01 versioned dataset archive"}


def save_uk_employment_change_from_rti(db, metrics, as_of):
    """Derive monthly change vintages from the official RTI employee-level triangle."""
    key = "uk-employment-change"
    if key not in metrics:
        return {}
    rows = db.execute("""
        SELECT reference_period,vintage_at,source,original_value
        FROM metric_release_vintages
        WHERE metric_id='uk-payrolled-employees-level'
          AND source IN (?, ?)
        ORDER BY vintage_at,reference_period
    """, (UK_TRIANGLE_SOURCE, UK_TRIANGLE_SOURCE + " (month precision)")).fetchall()
    # Prefer an exact-day triangle cell over the monthly edition for the same period.
    levels_by_vintage = defaultdict(dict)
    for period, vintage, source, original in rows:
        month = vintage[:7]
        if month > as_of[:7] or period < CUTOFF or period[:7] >= month:
            continue
        rank = 2 if source == UK_TRIANGLE_SOURCE else 1
        prior = levels_by_vintage[month].get(period)
        if prior is None or rank >= prior[0]:
            levels_by_vintage[month][period] = (rank, Decimal(original))
    levels, prior_changes = {}, {}
    events = []
    source_url = next((row[0] for row in db.execute("""
        SELECT source_url FROM metric_release_vintages
        WHERE metric_id='uk-payrolled-employees-level' AND source LIKE 'ONS revision triangle%'
          AND source_url IS NOT NULL LIMIT 1
    """)), None)
    for month, changes in sorted(levels_by_vintage.items()):
        for period, (_, value) in changes.items():
            levels[period] = value
        for period in sorted(levels):
            prior_period = BASE["previous_period"](period, 1)
            if period < CUTOFF or prior_period not in levels:
                continue
            value = levels[period] - levels[prior_period]
            if prior_changes.get(period) != value:
                events.append((period, month, value))
                prior_changes[period] = value
    with db:
        db.executemany("""
            INSERT INTO metric_release_vintages(metric_id,reference_period,vintage_at,source,
                source_url,value,original_value,is_first_release)
            VALUES (?,?,?,?,?,?,?,0) ON CONFLICT(metric_id,reference_period,vintage_at,source)
            DO UPDATE SET value=excluded.value,original_value=excluded.original_value
        """, [(key, period, vintage, RTI_DERIVED_SOURCE, source_url,
               BASE["display"](value), str(value)) for period, vintage, value in events])
    print(f"{key}: {len(events)} derived RTI vintage changes through {max(levels_by_vintage, default='none')}",
          flush=True)
    return {key: "ONS RTI triangle-derived monthly change"} if events else {}


def uk_data(path, metrics, as_of):
    import duckdb

    db = duckdb.connect()
    db.from_parquet(str(path)).create_view("archive")
    known = set(db.sql("SELECT DISTINCT series_id,frequency FROM archive WHERE source='ONS'").fetchall())
    for metric in metrics.values():
        key, _, series, transform, unit, frequency = metric
        series, transform = UK_ALIASES.get(key, (series, transform))
        freq = {"monthly": "M", "quarterly": "Q"}.get(frequency)
        if (series, freq) not in known:
            continue
        rows = db.execute("""
            SELECT reference_period,CAST(vintage_date AS DATE),CAST(value AS VARCHAR),release_type,
                   vintage_date_precision,source_url
            FROM archive WHERE series_id=? AND frequency=? AND source='ONS'
              AND CAST(vintage_date AS DATE)<=CAST(? AS DATE) AND value IS NOT NULL
            ORDER BY vintage_date,reference_period
        """, (series, freq, as_of)).fetchall()
        values = []
        sources = {}
        explicit = {}
        for period, vintage, value, kind, precision, url in rows:
            period = period_date(period)
            day = vintage.isoformat()
            if not period or period < "2000-01-01" or period >= day or precision == "upper_bound":
                continue
            values.append({"date": period, "realtime_start": day, "value": value})
            sources[period, day] = url
            sources.setdefault(day, url)
            if kind == "first" and BASE["first_possible"](period, day, frequency):
                explicit.setdefault(period, day)
        events = list(BASE["vintage_values"](values, transform, "1", frequency))
        if events:
            yield key, series, events, sources, explicit


UK_TRIANGLES = {
    "earn09": (
        "employmentandlabourmarket/peopleinwork/earningsandworkinghours/datasets/earn09averageweeklyearningsrevisiontriangle",
        {"1. Total Pay Revisions": ("uk-awe-total-yoy",), "2. Regular Pay Revisions": ("uk-awe-regular-yoy",),
         "3. Real Total Pay Revisions": ("uk-awe-real-total-yoy",),
         "4. Real Regular Pay Revisions": ("uk-awe-real-regular-yoy",)},
        4,
    ),
    "retail": (
        "businessindustryandtrade/retailindustry/datasets/retailsalesrevisionstriangles1monthgrowth",
        {"triangle": ("uk-retail-sales-mom", "uk-retail-sales-total-ex-fuel")},
        3,
    ),
    "rti": (
        "employmentandlabourmarket/peopleinwork/earningsandworkinghours/datasets/earningsandemploymentfrompayasyouearnrealtimeinformationrevisiontriangle",
        {"Payrolled employees": ("uk-payrolled-employees-level", "uk-payrolled-employees-annual-change"),
         "Median pay": ("uk-paye-median-pay-mom",)},
        3,
    ),
}


def workbook_month(value):
    if isinstance(value, datetime):
        return value.strftime("%Y-%m")
    if isinstance(value, str):
        for pattern in ("%b-%y", "%B %Y"):
            try:
                return datetime.strptime(value, pattern).strftime("%Y-%m")
            except ValueError:
                continue
    return None


def save_uk_triangles(db, metrics, paths, as_of):
    from openpyxl import load_workbook

    matches = {}
    for name, path in paths:
        page, sheets, header = UK_TRIANGLES[name]
        url = "https://www.ons.gov.uk/" + page
        metric_ids = [key for keys in sheets.values() for key in keys]
        placeholders = ",".join("?" for _ in metric_ids)
        candidates = defaultdict(set)
        for (day,) in db.execute(f"""
            SELECT substr(first_release_at,1,10) FROM metric_period_values
            WHERE metric_id IN ({placeholders}) AND first_release_at IS NOT NULL
            UNION
            SELECT vintage_at FROM metric_release_vintages
            WHERE metric_id IN ({placeholders}) AND source=? AND is_first_release=1
        """, (*metric_ids, *metric_ids, UK_SOURCE)):
            if len(day) == 10 and "10" <= day[8:] <= "28":
                candidates[day[:7]].add(day)
        known_days = {month: next(iter(days)) for month, days in candidates.items() if len(days) == 1}
        known_days.update({"2026-08": "2026-08-18"} if name == "earn09" else
                          {"2026-11": "2026-11-17"} if name == "rti" else {"2026-11": "2026-11-20"})
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            for sheet, keys in sheets.items():
                rows = iter(workbook[sheet].values)
                for _ in range(header):
                    next(rows)
                periods = [workbook_month(cell) for cell in next(rows)[1:]]
                raw_events = defaultdict(dict)
                for month_cell, *cells in rows:
                    month = workbook_month(month_cell)
                    if not month or month > as_of[:7]:
                        continue
                    for period, cell in zip(periods, cells):
                        if period and CUTOFF[:7] <= period < month and isinstance(cell, (int, float)):
                            raw_events[month][period + "-01"] = Decimal(str(cell))
                for key in keys:
                    if key not in metrics:
                        continue
                    history, previous = defaultdict(list), {}
                    for month, row in sorted(raw_events.items()):
                        for period, number in sorted(row.items()):
                            if key in ("uk-payrolled-employees-annual-change", "uk-paye-median-pay-mom"):
                                lag = 12 if key == "uk-payrolled-employees-annual-change" else 1
                                denominator = row.get(BASE["previous_period"](period, lag))
                                if not denominator:
                                    continue
                                number = (number / denominator - 1) * 100
                            elif key == "uk-payrolled-employees-level":
                                number /= 1000
                            if previous.get(period) != number:
                                history[period].append((month, number))
                                previous[period] = number
                    with db:
                        exact, first, ledger = [], {}, []
                        for period, events in history.items():
                            for month, number in events:
                                day = known_days.get(month)
                                if day:
                                    exact.append((period, day, number))
                                else:
                                    ledger.append((key, period, month, UK_TRIANGLE_SOURCE + " (month precision)",
                                                   url, BASE["display"](number), str(number)))
                            month, _ = events[0]
                            lag = int(month[:4]) * 12 + int(month[5:7]) - int(period[:4]) * 12 - int(period[5:7])
                            if lag == (2 if name == "earn09" else 1) and month in known_days:
                                first[period] = known_days[month]
                        if exact:
                            BASE["save"](db, metrics[key], exact, UK_TRIANGLE_SOURCE, url, first_dates=first)
                        db.executemany("""
                            INSERT INTO metric_release_vintages(metric_id,reference_period,vintage_at,source,
                                source_url,value,original_value)
                            VALUES (?,?,?,?,?,?,?) ON CONFLICT DO NOTHING
                        """, ledger)
                    matches[key] = name.upper()
                    print(f"{key}: {len(exact)} day-dated and {len(ledger)} month-dated ONS triangle values", flush=True)
        finally:
            workbook.close()
    return matches


def save_lci_workbook(db, metrics, path, as_of):
    from openpyxl import load_workbook

    series = {
        ("D11", "B-S", "SWDA"): ("ea-wage-growth-qoq", 3),
        ("D11", "B-S", "WDA"): ("ea-wage-growth", 12),
        ("D1_D4_MD5", "B-S", "WDA"): ("ea-labour-cost-total-yoy", 12),
        ("D12_D4_MD5", "B-S", "WDA"): ("ea-labour-cost-nonwage-yoy", 12),
        ("D1_D4_MD5", "B-N", "WDA"): ("ea-labour-cost-business-yoy", 12),
        ("D1_D4_MD5", "O-S", "WDA"): ("ea-labour-cost-nonbusiness-yoy", 12),
    }
    url = "https://ec.europa.eu/eurostat/documents/341520/341591/Revisions_Data.zip"
    with zipfile.ZipFile(path) as bundle:
        workbook = load_workbook(io.BytesIO(bundle.read("Revisions_Data.xlsx")), read_only=True, data_only=True)
    batches, previous = defaultdict(list), {}
    try:
        for sheet in sorted(workbook.sheetnames):
            if not re.fullmatch(r"\d{4}Q[1-4]", sheet):
                continue
            month = f"{sheet[:4]}-{int(sheet[-1]) * 3:02}"
            if month > as_of[:7]:
                continue
            snapshots = defaultdict(dict)
            for _, period, geo, component, activity, adj, base_year, value, released_in in workbook[sheet].iter_rows(
                min_row=2, max_col=9, values_only=True
            ):
                definition = (component, activity, adj)
                if geo != "EA" or definition not in series or not isinstance(value, (int, float)):
                    continue
                if released_in != sheet or not isinstance(period, str) or not re.fullmatch(r"\d{4}Q0[1-4]", period):
                    continue
                reference = period_date(period.replace("Q0", "Q"))
                if reference < month + "-01":
                    snapshots[definition][reference] = (Decimal(str(value)), base_year)
            for definition, levels in snapshots.items():
                key, lag = series[definition]
                if key not in metrics:
                    continue
                for period, (value, base_year) in sorted(levels.items()):
                    denominator, other_base = levels.get(BASE["previous_period"](period, lag), (None, None))
                    if period < CUTOFF or not denominator or base_year != other_base:
                        continue
                    rate = (value / denominator - 1) * 100
                    if previous.get((key, period)) != rate:
                        batches[key].append((key, period, month, LCI_SOURCE, url, BASE["display"](rate), str(rate)))
                        previous[key, period] = rate
    finally:
        workbook.close()
    with db:
        for key, batch in batches.items():
            db.executemany("""
                INSERT INTO metric_release_vintages(metric_id,reference_period,vintage_at,source,
                    source_url,value,original_value)
                VALUES (?,?,?,?,?,?,?) ON CONFLICT DO NOTHING
            """, batch)
            print(f"{key}: {len(batch)} Eurostat archive rates calculated from the vintage indices", flush=True)
    return {key: "Eurostat labour cost vintage workbook" for key in batches}


def save_ons_ppi(db, metrics, paths, as_of):
    code_indexes = {}
    histories = defaultdict(list)
    sources = defaultdict(dict)
    first_dates = {}
    for csv_path, release_day in paths:
        with csv_path.open(encoding="utf-8-sig", newline="") as handle:
            rows = csv.reader(handle)
            next(rows)
            codes = next(rows)
            next(rows)
            next(rows)
            release_row = next(rows)
            effective_day = release_day or datetime.strptime(release_row[1], "%d-%m-%Y").date().isoformat()
            for key, metric in metrics.items():
                if not key.startswith("uk-ppi-") or len(metric) < 6:
                    continue
                _, _, code, transform, _, frequency = metric
                if code not in codes:
                    continue
                index = codes.index(code)
                code_indexes[key] = (index, transform, frequency)
            for row in rows:
                if not row or not re.fullmatch(r"\d{4} [A-Za-z]{3}", row[0]):
                    continue
                try:
                    period = datetime.strptime(row[0], "%Y %b").strftime("%Y-%m-01")
                except ValueError:
                    continue
                if period < CUTOFF:
                    continue
                for key, (index, _, _) in code_indexes.items():
                    if index < len(row) and row[index].strip():
                        histories[key].append({"date": period, "realtime_start": effective_day, "value": row[index]})
                        sources[key][effective_day] = (
                            "https://www.ons.gov.uk/economy/inflationandpriceindices/"
                            "datasets/producerpriceindexstatisticalbulletindataset/current"
                        )
    matched = {}
    for key, observations in histories.items():
        _, transform, frequency = code_indexes[key]
        events = list(BASE["vintage_values"](observations, transform, "1", frequency))
        if not events:
            continue
        explicit = {}
        rows = db.execute("""
            SELECT reference_period,substr(first_release_at,1,10)
            FROM metric_period_values WHERE metric_id=? AND first_release_at IS NOT NULL
        """, (key,))
        for period, day in rows:
            if any(event_period == period and event_day == day for event_period, event_day, _ in events):
                explicit[period] = day
        with db:
            BASE["save"](db, metrics[key], events, "ONS producer price archive", sources[key],
                         first_dates=explicit)
        matched[key] = metrics[key][2]
        print(f"{key}: {len(events)} dated archived PPI values", flush=True)
    return matched


def dataset(code, filters):
    url = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/" + code

    def fetch(start, end):
        suffix_start, suffix_end = ("Q1", "Q4") if code == "ei_na_q_vtg" else ("01", "12")
        query = urlencode({"lang": "en", "geo": "EA", **filters,
                           "sinceTimePeriod": f"{start}-{suffix_start}",
                           "untilTimePeriod": f"{end}-{suffix_end}"})
        try:
            with urlopen(url + "?" + query, timeout=40) as response:
                return [json.load(response, parse_float=Decimal)]
        except HTTPError as error:
            if error.code != 413 or start == end:
                raise
            middle = (start + end) // 2
            return fetch(start, middle) + fetch(middle + 1, end)

    last = 2020 if code.endswith("vtgfix") else date.today().year
    by_vintage = defaultdict(dict)
    for data in fetch(2000, last):
        for key, points in dataset_values(data).items():
            by_vintage[key].update(points)
    source = f"https://ec.europa.eu/eurostat/databrowser/view/{code}/default/table"
    return by_vintage, source


def dataset_values(data):
    axes = data["id"]
    labels = [sorted(data["dimension"][axis]["category"]["index"],
                     key=data["dimension"][axis]["category"]["index"].get) for axis in axes]
    by_vintage = defaultdict(dict)
    for offset, value in data["value"].items():
        index = int(offset)
        coordinates = {}
        for axis, size, names in reversed(list(zip(axes, data["size"], labels))):
            index, pos = divmod(index, size)
            coordinates[axis] = names[pos]
        day = coordinates["revdate"]
        period = period_date(coordinates["time"])
        if period and period < day:
            by_vintage[day, coordinates["unit"], coordinates.get("age")][period] = Decimal(value)
    return by_vintage


def ea_data(as_of):
    with ThreadPoolExecutor(max_workers=5) as workers:
        jobs = {code: workers.submit(dataset, code, filters) for code, filters in EA_JOBS.items()}
        for code, job in jobs.items():
            try:
                snapshots, source = job.result()
            except (ValueError, KeyError, URLError, TimeoutError) as error:
                print(f"{code}: {error}", flush=True)
                continue
            for (day, unit, age), points in sorted(snapshots.items()):
                if day > as_of:
                    continue
                for period, value in points.items():
                    if period < CUTOFF:
                        continue
                    if code == "ei_na_q_vtg":
                        for lag, key in ((3, "ea-gdp-qoq"), (12, "ea-gdp-yoy")):
                            base = points.get(BASE["previous_period"](period, lag))
                            if base:
                                yield key, code, period, day, (value / base - 1) * 100, source, period >= "2026-01-01"
                    elif code.startswith("ei_lm_m"):
                        key = {
                            ("THS_PER", "TOTAL"): "ea-unemployed-persons",
                            ("PC_ACT", "TOTAL"): "ea-unemployment",
                            ("THS_PER", "Y_LT25"): "ea-youth-unemployed-persons",
                            ("PC_ACT", "Y_LT25"): "ea-youth-unemployment",
                        }.get((unit, age))
                        if key:
                            yield key, code, period, day, value, source, period >= "2026-01-01"
                    elif unit.startswith("I"):
                        base = points.get(BASE["previous_period"](period, 12))
                        if base:
                            comparable = "2023-01-01" <= period < "2026-01-01" and day < "2026-01-01"
                            yield "ea-industrial-production", code, period, day, (value / base - 1) * 100, source, comparable


def save_ea(db, metrics, as_of):
    batches = defaultdict(dict)
    source_urls = defaultdict(dict)
    codes = defaultdict(set)
    for key, code, period, day, value, url, comparable in ea_data(as_of):
        if key not in metrics:
            continue
        # Rounded archive indices on different base years can imply slightly
        # different rates. Use the most recent base for any duplicate vintage.
        batches[key, comparable][period, day] = value
        source_urls[key][period, day] = url
        codes[key].add(code)
    for (key, comparable), batch in batches.items():
        events = []
        last = {}
        for (period, day), value in sorted(batch.items()):
            if value != last.get(period):
                events.append((period, day, value))
                last[period] = value
        with db:
            db.execute("BEGIN IMMEDIATE")
            if comparable:
                BASE["save"](db, metrics[key], events, EA_SOURCE, source_urls[key])
            else:
                db.executemany("""
                    INSERT INTO metric_release_vintages(metric_id, reference_period, vintage_at,
                       source,source_url,value,original_value)
                    VALUES (?,?,?,?,?,?,?) ON CONFLICT DO NOTHING
                """, [(key, period, day, HISTORICAL_EA_SOURCE, source_urls[key][period, day],
                        BASE["display"](value), str(value)) for period, day, value in events])
        print(f"{key}: {len(events)} dated Eurostat values", flush=True)
    return {key: ", ".join(sorted(code)) for key, code in codes.items()}


def printed_period(label):
    quarter = re.fullmatch(r"Q([1-4])\s+(\d{4})", label)
    if quarter:
        return period_date(f"{quarter[2]}Q{quarter[1]}")
    for pattern in ("%b-%y", "%b-%Y", "%b %Y", "%b. %Y"):
        try:
            return datetime.strptime(label, pattern).date().isoformat()
        except ValueError:
            pass
    return None


def print_rows(key, periods, cells):
    for period, cell in zip(periods, cells):
        try:
            value = Decimal(re.sub(r"\s+", "", cell).replace("−", "-"))
        except InvalidOperation:
            continue
        if period and value.is_finite():
            yield key, period, value


def parse_release(table, family):
    rows = [[cell.get_text(" ", strip=True) for cell in row.find_all(["td", "th"])]
            for row in table.find_all("tr")]
    rows = [row for row in rows if row]
    if len(rows) < 3:
        return
    title = rows[0][0].lower()
    area = next((index for index, row in enumerate(rows) if re.fullmatch(
        r"euro area(?:\s*[- ]?\d+)?", row[0].lower(),
    )), None)
    if area is None:
        return
    cells = rows[area][1:]
    if family == "labour costs" and "nominal hourly labour costs" in title:
        periods = [printed_period(label) for label in rows[1][1:]]
        if "whole economy" in title:
            for index, key in enumerate(("ea-labour-cost-total-yoy", "ea-wage-growth", "ea-labour-cost-nonwage-yoy")):
                yield from print_rows(key, periods, cells[index::3])
        elif "mainly non-business" in title:
            yield from print_rows("ea-labour-cost-nonbusiness-yoy", periods, cells[::3])
        elif "business economy" in title:
            yield from print_rows("ea-labour-cost-business-yoy", periods, cells[::3])
        return
    if family == "unemployment" and "youth" in title:
        periods = [period for label in rows[2] if (period := printed_period(label))]
        if not any(periods):
            periods = [printed_period(label) for label in rows[1][1:]]
        if len(cells) >= 6 and len(cells) % 2 == 0:
            half = len(cells) // 2
            if len(periods) == len(cells) or len(periods) == half:
                yield from print_rows("ea-youth-unemployment", periods[:half], cells[:half])
                yield from print_rows("ea-youth-unemployed-persons", periods[-half:], cells[half:])
        return
    if "change compared with" not in title:
        return
    periods = [printed_period(label) for label in rows[1][1:]]
    yoy = "previous year" in title
    if family == "producer prices" and "domestic market" in title:
        labels = {
            "total industry": "",
            "intermediate goods": "intermediate-goods-",
            "energy": "energy-",
            "capital goods": "capital-goods-",
            "durable consumer goods": "durable-consumer-goods-",
            "non-durable consumer goods": "non-durable-consumer-goods-",
        }
        suffix = "yoy" if yoy else "mom"
        yield from print_rows("ea-ppi-" + suffix, periods, cells)
        for row in rows[area + 1:]:
            name = row[0].lower()
            if name == "eu":
                break
            if name in labels:
                yield from print_rows("ea-ppi-" + labels[name] + suffix, periods, row[1:])
    elif family == "retail trade" and "retail trade" in title:
        yield from print_rows("ea-retail-sales" if yoy else "ea-retail-sales-mom", periods, cells)
        if yoy:
            return
        for row in rows[area + 1:]:
            name = row[0].lower()
            if name == "eu":
                break
            if name == "total retail trade":
                yield from print_rows("ea-retail-sales-mom", periods, row[1:])
                yield from print_rows("ea-retail-sales-total-ex-motor-vehicles", periods, row[1:])
            elif name.startswith("food, drinks"):
                yield from print_rows("ea-retail-food-drinks-tobacco", periods, row[1:])
            elif name.startswith("non-food products"):
                yield from print_rows("ea-retail-non-food-ex-fuel", periods, row[1:])
            elif name.startswith("automotive fuel"):
                yield from print_rows("ea-retail-automotive-fuel", periods, row[1:])


def press_chain(family, seed, as_of):
    from bs4 import BeautifulSoup

    current = "https://ec.europa.eu/eurostat/web/products-euro-indicators/w/" + seed
    seen = set()
    events = []
    while current and current not in seen:
        seen.add(current)
        stamp = re.search(r"/\d-(\d{8})-[a-z]+$", current)
        if not stamp:
            break
        day = datetime.strptime(stamp[1], "%d%m%Y").date().isoformat()
        if not CUTOFF <= day <= as_of:
            break
        try:
            html = BeautifulSoup(press_download(current), "html.parser")
        except (URLError, TimeoutError) as error:
            print(f"{family} archive stopped at {day}: {error}", flush=True)
            break
        page = {}
        for table in html.find_all("table"):
            for key, period, value in parse_release(table, family):
                if CUTOFF <= period < day:
                    page[key, period] = value
        events.extend((key, period, day, value, current) for (key, period), value in page.items())
        previous = []
        for link in html.find_all("a", href=True):
            if "news release" not in link.get_text(" ", strip=True).lower():
                continue
            path = urljoin(current, link["href"]).split("?")[0]
            match = re.search(r"/\d-(\d{8})-[a-z]+$", path)
            if match and "ec.europa.eu/eurostat/" in path:
                link_day = datetime.strptime(match[1], "%d%m%Y").date().isoformat()
                if link_day < day:
                    previous.append((link_day, path))
        current = max(previous)[1] if previous else None
    print(f"{family}: checked {len(seen)} Eurostat releases", flush=True)
    return events


def press_download(url):
    global PRESS_NEXT
    for retry in range(3):
        with PRESS_LOCK:
            time.sleep(max(0, PRESS_NEXT - time.monotonic()))
            PRESS_NEXT = time.monotonic() + 0.75
        try:
            with urlopen(url, timeout=13) as response:
                return response.read()
        except HTTPError as error:
            if error.code != 429 or retry == 2:
                raise
            time.sleep(2 ** (retry + 1))


def ecb_history(key, series, as_of, since):
    url = ("https://data-api.ecb.europa.eu/service/data/" + series +
           "?includeHistory=true&format=csvdata&startPeriod=" + since)
    result = subprocess.run(["curl.exe", "-fLsS", "--max-time", "40", url], capture_output=True)
    if result.returncode:
        print(f"{key}: ECB archive request failed ({result.returncode})", flush=True)
        return url, []
    values = []
    transform = "pct_change_yoy" if key == "ea-compensation-employee-yoy" else "level"
    frequency = "quarterly" if series.startswith(("RTD/Q.", "MNA/Q.")) else "monthly"
    for row in csv.DictReader(result.stdout.decode("utf-8-sig").splitlines()):
        period = period_date(row["TIME_PERIOD"])
        vintage = row.get("VALID_FROM", "")[:10]
        if not period or not vintage or not period < vintage <= as_of or not row["OBS_VALUE"]:
            continue
        values.append({"date": period, "realtime_start": vintage, "value": row["OBS_VALUE"]})
    return url, list(BASE["vintage_values"](values, transform, "1", frequency))


def save_ecb(db, metrics, as_of, since):
    with ThreadPoolExecutor(max_workers=4) as workers:
        jobs = {key: workers.submit(ecb_history, key, series, as_of, since)
                for key, series in ECB_KEYS.items() if key in metrics}
        matches = {}
        for key, job in jobs.items():
            url, events = job.result()
            if not events:
                continue
            with db:
                # RTD validity dates are dates in the ECB bulletin database.
                # Levels may use an older price base or euro-area composition.
                db.executemany("""
                    INSERT INTO metric_release_vintages(metric_id,reference_period,vintage_at,source,
                        source_url,value,original_value)
                    VALUES (?,?,?,?,?,?,?) ON CONFLICT DO NOTHING
                """, [(key, period, day, ECB_SOURCE, url, BASE["display"](value), str(value))
                      for period, day, value in events])
            matches[key] = ECB_KEYS[key]
            print(f"{key}: {len(events)} dated ECB values", flush=True)
    return matches


def save_press(db, metrics, as_of):
    with ThreadPoolExecutor(max_workers=4) as workers:
        jobs = [workers.submit(press_chain, family, seed, as_of) for family, seed in PRESS_SEEDS.items()]
        records = [row for job in jobs for row in job.result()]
    by_metric = defaultdict(dict)
    for key, period, day, value, url in records:
        if key in metrics:
            by_metric[key][period, day] = value, url
    for key, batch in by_metric.items():
        current, historical, urls, first = [], [], {}, {}
        last = {}
        newest_by_release = {}
        for period, day in batch:
            newest_by_release[day] = max(period, newest_by_release.get(day, period))
        for (period, day), (value, url) in sorted(batch.items()):
            ppi = key.startswith("ea-ppi-")
            same_area = day >= "2026-01-01" and (not ppi or period >= "2026-01-01")
            if ppi and day < "2026-01-01":
                same_area = ("2023-01-01" <= period <= day or
                             "2015-01-01" <= period <= day < "2023-01-01")
            if last.get((period, same_area)) == value:
                continue
            last[period, same_area] = value
            urls[period, day] = url
            (current if same_area else historical).append((period, day, value))
            if same_area and period == newest_by_release[day]:
                first.setdefault(period, day)
        with db:
            if current:
                BASE["save"](db, metrics[key], current, PRESS_SOURCE, urls, first_dates=first)
            db.executemany("""
                INSERT INTO metric_release_vintages(metric_id,reference_period,vintage_at,source,source_url,value,original_value)
                VALUES (?,?,?,?,?,?,?) ON CONFLICT DO NOTHING
            """, [(key, period, day, PRESS_SOURCE + " (EA composition at publication)",
                    urls[period, day], BASE["display"](value), str(value))
                  for period, day, value in historical])
        print(f"{key}: {len(current) + len(historical)} dated release values", flush=True)
    return {key: "Eurostat archived releases" for key in by_metric}


def audit(db, targets, matches):
    if REPORT.exists():
        with REPORT.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                matches.setdefault(row["metric_id"], row["series"])
    with REPORT.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(("region", "metric_id", "metric_name", "series", "archive_records",
                         "periods_with_archive", "periods_with_multiple_vintages", "periods_with_revision_1",
                         "oldest_vintage", "newest_vintage", "status"))
        for key, target in targets.items():
            counts = db.execute("""
                WITH per_period AS (
                  SELECT reference_period,count(*) AS records,count(DISTINCT vintage_at) AS vintages,
                         min(vintage_at) AS oldest,max(vintage_at) AS newest
                  FROM metric_release_vintages WHERE metric_id=? AND
                    (source IN ('ALFRED', ?, ?) OR source LIKE 'Eurostat %' OR
                     source LIKE 'ONS revision triangle%' OR source LIKE 'ONS producer price archive%' OR
                     source IN (?, ?, ?))
                  GROUP BY reference_period
                )
                SELECT coalesce(sum(records),0),count(*),coalesce(sum(vintages>1),0),min(oldest),max(newest)
                FROM per_period
            """, (key, UK_SOURCE, ECB_SOURCE, UK_SERIES_SOURCE, X01_SOURCE, RTI_DERIVED_SOURCE)).fetchone()
            records, periods, multiple, oldest, newest = counts
            revision_1 = db.execute(
                "SELECT count(revision_1_at) FROM metric_period_values WHERE metric_id=?", (key,),
            ).fetchone()[0]
            writer.writerow((target["region"], key, target["name"], matches.get(key, target["series_id"]),
                             records, periods, multiple, revision_1, oldest, newest,
                             "imported" if records else "dated archive unavailable or definition unmatched"))


def mark_ons_bundle_first_releases(db, targets):
    """Flag first ONS bundle snapshots only when their publication lag is plausible."""
    marked = changed = 0
    for key, (minimum_age, maximum_age) in UK_ONS_FIRST_RELEASE_AGE_DAYS.items():
        if key not in targets:
            continue
        first_rows = db.execute("""
            SELECT v.reference_period,v.vintage_at,v.value
            FROM metric_release_vintages AS v
            JOIN (
              SELECT reference_period,min(vintage_at) AS vintage_at
              FROM metric_release_vintages
              WHERE metric_id=? AND source=?
              GROUP BY reference_period
            ) AS f USING(reference_period,vintage_at)
            WHERE v.metric_id=? AND v.source=?
            ORDER BY v.reference_period
        """, (key, UK_SERIES_SOURCE, key, UK_SERIES_SOURCE)).fetchall()
        for period, vintage, value in first_rows:
            if len(vintage) != 10 or period < CUTOFF:
                continue
            age = (date.fromisoformat(vintage) - date.fromisoformat(period)).days
            if not minimum_age <= age <= maximum_age:
                continue
            existing_first = db.execute("""
                SELECT min(vintage_at) FROM metric_release_vintages
                WHERE metric_id=? AND reference_period=? AND is_first_release=1
            """, (key, period)).fetchone()[0]
            if existing_first and existing_first[:10] < vintage:
                continue
            summary = db.execute("""
                SELECT first_release_value,first_release_at FROM metric_period_values
                WHERE metric_id=? AND reference_period=?
            """, (key, period)).fetchone()
            if not summary:
                continue
            if summary[1] and summary[1][:10] < vintage:
                continue
            display = BASE["display"](Decimal(str(value)))
            db.execute("""
                UPDATE metric_release_vintages SET is_first_release=1
                WHERE metric_id=? AND reference_period=? AND vintage_at=? AND source=?
            """, (key, period, vintage, UK_SERIES_SOURCE))
            db.execute("""
                UPDATE metric_period_values SET first_release_value=?,first_release_at=?
                WHERE metric_id=? AND reference_period=?
            """, (display, vintage, key, period))
            marked += 1
            changed += int(summary[0] != display or summary[1] != vintage)
    if marked:
        db.commit()
    print(f"ONS bundle first releases flagged: {marked}; summary values/dates updated: {changed}", flush=True)
    return marked


def mark_summary_first_release_vintages(db, targets):
    """Tag an existing same-period vintage when its date/value match the saved first release."""
    marked = 0
    for key in targets:
        rows = db.execute("""
            SELECT reference_period,first_release_value,first_release_at
            FROM metric_period_values
            WHERE metric_id=? AND first_release_value IS NOT NULL AND first_release_at IS NOT NULL
        """, (key,)).fetchall()
        for period, value, released_at in rows:
            match = db.execute("""
                SELECT vintage_at,source,is_first_release
                FROM metric_release_vintages
                WHERE metric_id=? AND reference_period=?
                  AND (substr(vintage_at,1,10)=substr(?,1,10) OR (length(vintage_at)=7 AND vintage_at=substr(?,1,7)))
                  AND round(value,1)=round(?,1)
                ORDER BY (substr(vintage_at,1,10)=substr(?,1,10)) DESC,
                         is_first_release DESC,source='first-release' DESC,source
                LIMIT 1
            """, (key, period, released_at, released_at, value, released_at)).fetchone()
            if not match or match[2]:
                continue
            db.execute("""
                UPDATE metric_release_vintages SET is_first_release=1
                WHERE metric_id=? AND reference_period=? AND vintage_at=? AND source=?
            """, (key, period, match[0], match[1]))
            marked += 1
    if marked:
        db.commit()
    print(f"Existing summary first releases matched to archive vintages: {marked}", flush=True)
    return marked


def reconcile_revision_1_columns(db, targets):
    """Set revision 1 to the first archived value that differs at the dashboard's 1dp."""
    mark_ons_bundle_first_releases(db, targets)
    mark_summary_first_release_vintages(db, targets)
    changed = 0
    for key in targets:
        periods = db.execute("""
            SELECT reference_period,first_release_value,first_release_at,revision_1_value,revision_1_at
            FROM metric_period_values WHERE metric_id=? AND first_release_value IS NOT NULL
              AND first_release_at IS NOT NULL
        """, (key,)).fetchall()
        for period, first, first_at, revision_1, revision_1_at in periods:
            first_row = db.execute("""
                SELECT vintage_at,value FROM metric_release_vintages
                WHERE metric_id=? AND reference_period=? AND is_first_release=1
                ORDER BY vintage_at,source LIMIT 1
            """, (key, period)).fetchone()
            if not first_row:
                continue
            first_vintage, first_value = first_row
            if BASE["display"](Decimal(str(first))) != BASE["display"](Decimal(str(first_value))):
                continue
            if ((len(first_vintage) == 7 and first_vintage != first_at[:7]) or
                    (len(first_vintage) != 7 and first_vintage[:10] != first_at[:10])):
                continue
            events = db.execute("""
                SELECT vintage_at,value FROM metric_release_vintages
                WHERE metric_id=? AND reference_period=? AND is_first_release=0
            """, (key, period)).fetchall()
            after = []
            for vintage, value in events:
                if not vintage or BASE["display"](Decimal(str(value))) == BASE["display"](Decimal(str(first))):
                    continue
                # Month-only vintages are conservatively placed at month end.
                sort_day = vintage + "-31" if re.fullmatch(r"\d{4}-\d{2}", vintage) else vintage[:10]
                if sort_day[:10] <= first_at[:10]:
                    continue
                after.append((sort_day, vintage, value))
            expected = min(after, default=None)
            target_value = BASE["display"](Decimal(str(expected[2]))) if expected else BASE["display"](Decimal(str(first)))
            target_at = expected[1] if expected else None
            if (revision_1 != target_value or revision_1_at != target_at):
                db.execute("""
                    UPDATE metric_period_values SET revision_1_value=?,revision_1_at=?
                    WHERE metric_id=? AND reference_period=?
                """, (target_value, target_at, key, period))
                changed += 1
    if changed:
        db.commit()
    print(f"Revision 1 summary reconciled at 1dp: {changed} periods", flush=True)
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uk-archive", type=Path)
    parser.add_argument("--uk-triangles", type=Path, help="Directory containing downloaded ONS workbooks")
    parser.add_argument("--uk-timeseries-snapshots", action="store_true",
                        help="Backfill uncovered UK ONS metrics from dated official series CSVs")
    parser.add_argument("--uk-x01-archive", type=Path,
                        help="Import ONS X01 versioned dataset snapshots from an extracted JSON archive")
    parser.add_argument("--derive-uk-employment-change", action="store_true",
                        help="Derive monthly employment-change revisions from the official PAYE RTI triangle")
    parser.add_argument("--ea-lci-archive", type=Path, help="Downloaded Eurostat labour cost ZIP")
    parser.add_argument("--uk-ppi-directory", type=Path, help="Directory of dated ONS PPI CSV snapshots")
    parser.add_argument("--only-press", action="store_true")
    parser.add_argument("--only-ecb", action="store_true")
    parser.add_argument("--ecb-since", default="2000")
    parser.add_argument("--audit-only", action="store_true")
    parser.add_argument("--as-of", default=date.today().isoformat())
    args = parser.parse_args()
    as_of = date.fromisoformat(args.as_of).isoformat()
    BASE["vintage_values"].__globals__["AS_OF"] = as_of
    with BASE["TARGETS"].open(encoding="utf-8-sig", newline="") as file:
        targets = {row["id"]: row for row in csv.DictReader(file) if row["region"] in ("UK", "EA")}
    db = sqlite3.connect(BASE["DB"], timeout=30)
    db.execute("PRAGMA foreign_keys=ON")
    by_region = defaultdict(dict)
    for region, *metric in db.execute(
        "SELECT region,id,source,series_id,transform,unit,frequency FROM metrics WHERE region IN ('UK','EA')"
    ):
        if metric[0] in targets:
            by_region[region][metric[0]] = metric
    matches = {}
    if args.audit_only:
        audit(db, targets, matches)
        return
    if args.uk_timeseries_snapshots:
        matches.update(save_uk_time_series_snapshots(db, by_region["UK"], as_of))
        reconcile_revision_1_columns(db, targets)
        audit(db, targets, matches)
        return
    if args.uk_x01_archive or args.derive_uk_employment_change:
        if args.uk_x01_archive:
            matches.update(save_uk_x01_archive(db, by_region["UK"], args.uk_x01_archive, as_of))
        if args.derive_uk_employment_change:
            matches.update(save_uk_employment_change_from_rti(db, by_region["UK"], as_of))
        reconcile_revision_1_columns(db, targets)
        audit(db, targets, matches)
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert not db.execute("PRAGMA foreign_key_check(metric_release_vintages)").fetchall()
        return
    if args.uk_triangles:
        paths = [(name, args.uk_triangles / f"macro-uk-{name}-vintage.xlsx") for name in UK_TRIANGLES]
        matches.update(save_uk_triangles(db, by_region["UK"], paths, as_of))
        reconcile_revision_1_columns(db, targets)
        audit(db, targets, matches)
        return
    if args.ea_lci_archive:
        matches.update(save_lci_workbook(db, by_region["EA"], args.ea_lci_archive, as_of))
        reconcile_revision_1_columns(db, targets)
        audit(db, targets, matches)
        return
    if args.uk_ppi_directory:
        paths = []
        for csv_path in sorted(args.uk_ppi_directory.glob("*.csv")):
            release_day = csv_path.stem if re.fullmatch(r"\d{4}-\d{2}-\d{2}", csv_path.stem) else None
            paths.append((csv_path, release_day))
        matches.update(save_ons_ppi(db, by_region["UK"], paths, as_of))
        reconcile_revision_1_columns(db, targets)
        audit(db, targets, matches)
        return
    if args.only_press:
        matches.update(save_press(db, by_region["EA"], as_of))
        reconcile_revision_1_columns(db, targets)
        audit(db, targets, matches)
        return
    if args.only_ecb:
        matches.update(save_ecb(db, by_region["EA"], as_of, args.ecb_since))
        reconcile_revision_1_columns(db, targets)
        audit(db, targets, matches)
        return
    if args.uk_archive:
        for key, series, events, urls, first in uk_data(args.uk_archive, by_region["UK"], as_of):
            with db:
                db.execute("BEGIN IMMEDIATE")
                BASE["save"](db, by_region["UK"][key], events, UK_SOURCE, urls, first_dates=first)
            matches[key] = series
            print(f"{key}: {len(events)} dated ONS values", flush=True)
    try:
        provider = BASE["Alfred"](BASE["api_key"]())
        events = list(BASE["vintage_values"](provider.history("GBRLOLITOAASTSAM"), "level", "1", "monthly"))
        if events:
            with db:
                BASE["save"](db, by_region["UK"]["uk-cli"], events, "ALFRED",
                             "https://alfred.stlouisfed.org/series?seid=GBRLOLITOAASTSAM")
            matches["uk-cli"] = "GBRLOLITOAASTSAM"
    except (ValueError, SystemExit) as error:
        print(f"UK leading indicator: {error}", flush=True)
    matches.update(save_ea(db, by_region["EA"], as_of))
    reconcile_revision_1_columns(db, targets)
    audit(db, targets, matches)
    assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert not db.execute("PRAGMA foreign_key_check(metric_release_vintages)").fetchall()


if __name__ == "__main__":
    main()
