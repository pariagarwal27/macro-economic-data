"""Import archived observations using their actual vintage dates and original precision."""

import argparse
import csv
import json
import os
import re
import sqlite3
import subprocess
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data/macro-with-release-history.db"
TARGETS = ROOT / "data/reports/official-revision-audit/metrics-with-repeat-revisions.csv"
REPORT = TARGETS.with_name("us-vintage-backfill.csv")
AS_OF = date.today().isoformat()
CUTOFF = "2001-01-01"
LOOKBACK = "2000-01-01"
REPORT_COLUMNS = ["metric_id", "metric_name", "source", "series", "periods", "vintages",
                  "first_releases", "first_revisions", "status"]

# Alias identifiers used by FRED for the same published series.
ALIASES = {
    "CES0000000001": "PAYEMS", "CES0500000001": "USPRIV",
    "CES9000000001": "USGOVT", "CUSR0000SA0": "CPIAUCSL",
    "CUSR0000SA0L1E": "CPILFESL", "CUSR0000SA0E": "CPIENGSL",
    "CUSR0000SAF1": "CPIUFDSL", "CUSR0000SAA": "CPIAPPSL",
    "CUSR0000SAR": "CPIRECSL", "CUSR0000SAF": "CPIFABSL", "CUSR0000SAE": "CPIEDUSL",
    "LNS11000000": "CLF16OV",
    "LNS11300000": "CIVPART", "LNS12300000": "EMRATIO",
    "LNS13000000": "UNEMPLOY", "LNS14000000": "UNRATE",
    "LNS13327709": "U6RATE", "initial-average": "IC4WSA",
    "continuing-average": "CC4WSA", "EIUIR": "IR",
    "WPUFD4": "PPIFID", "WPSFD4": "PPIFIS",
    "WPUFD41": "PPIFDG", "WPSFD41": "PPIDGS",
    "WPUFD411": "PPIFDF", "WPSFD411": "PPIDFS",
    "WPUFD412": "PPIFDE", "WPSFD412": "PPIDES",
    "WPUFD42": "PPIFDS", "WPSFD42": "PPIDSS",
    "WPUFD421": "PPITTW", "WPSFD421": "PPITWS",
    "WPUFD422": "PPITAW", "WPSFD422": "PPIAWS",
    "WPUFD423": "PPIDTS", "WPSFD423": "PPITSS",
    # BLS uses the same construction index levels in its seasonally adjusted and
    # unadjusted tables, including BLS Table 7 for the October 2026 release.
    "WPUFD43": "PPIFDC", "WPSFD43": "PPIFDC",
}
BY_METRIC = {
    "us-adp-change": ("ADPMNUSNERSA", "diff", "0.001"),
    "us-adp-level": ("ADPMNUSNERSA", "level", "0.001"),
    "us-gdp-real": ("A191RL1Q225SBEA", "level", "1"),
    "us-personal-spending": ("PCE", "pct_change_mom", "1"),
    "us-retail-sales-total": ("MRTSSM44X72USS", "pct_change_mom", "1"),
    "us-retail-total-ex-auto-gas": ("MRTSSM44W72USS", "pct_change_mom", "1"),
}
# BEA table 1.1.6, real chain-dollar values.
REAL_GDP = {
    2: "PCECC96", 3: "DGDSRX1Q020SBEA", 4: "PCDGCC96", 5: "PCNDGC96",
    6: "PCESVC96", 7: "GPDIC1", 8: "FPIC1", 9: "PNFIC1",
    10: "B009RX1Q020SBEA", 11: "Y033RX1Q020SBEA", 12: "Y001RX1Q020SBEA",
    13: "PRFIC1", 14: "CBIC1", 15: "NETEXC", 16: "EXPGSC1",
    17: "A253RX1Q020SBEA", 18: "A646RX1Q020SBEA", 19: "IMPGSC1",
    20: "A255RX1Q020SBEA", 21: "B656RX1Q020SBEA", 22: "GCEC1",
    23: "FGCEC1", 24: "A824RX1Q020SBEA", 25: "A825RX1Q020SBEA", 26: "SLCEC1",
}
PCE_PRICES = {
    1: "PCEPI", 2: "DGDSRG3M086SBEA", 3: "DDURRG3M086SBEA",
    25: "PCEPILFE", 26: "IA001176M",
}
PCE_AMOUNTS = {1: "PCE", 25: "DPCCRC1M027SBEA"}
EXPLICIT_CPI_RATES = {"us-cpi-mom", "us-core-cpi-mom"}
RETAIL_CONTROL = ("MRTSSM44X72USS", "MRTSSM441USS", "MRTSSM447USS", "MRTSSM444USS", "MRTSSM722USS")
# BLS Table A confirms these published rates and release dates directly.
BLS_CPI_RELEASES = [
    ("2026-07-01", "2026-08-12", "0.1", "0.2"),
    ("2026-08-01", "2026-09-11", "0.4", "0.3"),
    ("2026-09-01", "2026-10-14", "0.6", "0.3"),
    ("2026-10-01", "2026-11-10", "0.4", "0.3"),
]


def mapping(metric):
    key, source, series, transform, _unit, _frequency = metric
    if key in BY_METRIC:
        return BY_METRIC[key]
    if key == "us-retail-sales-control-group":
        return RETAIL_CONTROL, transform, "1"
    if source == "bea":
        table, line = series.split(":")
        line = int(line)
        if table == "T10106":
            # Lines with overlapping or unverified series definitions go to the archive audit.
            candidate = REAL_GDP.get(line)
            # The BEA pipeline stores chained-dollar GDP components in millions.
            scale = "1000"
        elif table == "T20804":
            candidate, scale = PCE_PRICES.get(line), "1"
        elif table == "T20805":
            candidate, scale = PCE_AMOUNTS.get(line), "1000"
        else:
            return None
        return (candidate, transform, scale) if candidate else None
    if source == "census":
        return (f"MRTSSM{series}USS", transform, "1") if series.isdigit() else None
    if source == "bls" and series.startswith("JTS"):
        series = "JTS" + series[-3:]
    if source in {"fred", "bls", "dol"}:
        return ALIASES.get(series, series), transform, "1"
    return None


def api_key():
    key = os.environ.get("FRED_API_KEY")
    for name in (".env.local", ".env"):
        if key:
            break
        path = ROOT / name
        if path.exists():
            match = re.search(r"^FRED_API_KEY\s*=\s*(.+)$", path.read_text(), re.M)
            if match:
                key = match[1].strip().strip("\"'")
    if not key:
        raise SystemExit("FRED_API_KEY is required for ALFRED vintage retrieval")
    return key


class Alfred:
    def __init__(self, key):
        self.key = key
        self.lock = threading.Lock()
        self.next_request = 0

    def call(self, method, **params):
        request = "https://api.stlouisfed.org/fred/series" + method + "?" + urlencode(
            dict(api_key=self.key, file_type="json", **params)
        )
        for attempt in range(4):
            with self.lock:
                time.sleep(max(0, self.next_request - time.monotonic()))
                self.next_request = time.monotonic() + 0.53
            try:
                with urlopen(request, timeout=30) as result:
                    return json.load(result)
            except HTTPError as error:
                if error.code not in (429, 500, 502, 503, 504):
                    raise ValueError(f"ALFRED HTTP {error.code}") from None
                time.sleep(2 ** attempt)
            except (URLError, TimeoutError):
                time.sleep(2 ** attempt)
        raise ValueError("ALFRED did not respond after retries")

    def history(self, series):
        observations = []
        while True:
            data = self.call("/observations", series_id=series, realtime_start="1776-07-04",
                             realtime_end=AS_OF, observation_start=LOOKBACK, observation_end=AS_OF,
                             offset=len(observations), limit=100000)
            page = data["observations"]
            observations.extend(page)
            if not page or len(observations) >= data["count"]:
                return observations


def previous_period(period, months):
    year, month = int(period[:4]), int(period[5:7])
    year, month = divmod(year * 12 + month - 1 - months, 12)
    return f"{year:04}-{month + 1:02}-01"


def vintage_values(observations, transform, multiplier, frequency, published_precision=False):
    by_day = defaultdict(dict)
    levels = {}
    last = {}
    lag = {"diff": 1, "diff_3m": 3, "pct_change_mom": 1, "pct_change_yoy": 12,
           "pct_change": 3 if frequency == "quarterly" else 1}.get(transform)
    if transform not in ("level", "published_rate") and lag is None:
        raise ValueError(f"Unsupported transform {transform}")
    for item in observations:
        value = item["value"]
        period = item["date"]
        if frequency == "quarterly" and period[5:] not in {"01-01", "04-01", "07-01", "10-01"}:
            raise ValueError("source frequency does not match quarterly metric")
        if frequency == "monthly" and period[8:] != "01":
            raise ValueError("source frequency does not match monthly metric")
        if frequency == "weekly" and date.fromisoformat(period).weekday() != 5:
            raise ValueError("source series uses a different weekly period end")
        by_day[item["realtime_start"]][item["date"]] = Decimal(value) if value != "." else None
    for day, changes in sorted(by_day.items()):
        levels.update(changes)
        affected = set(changes)
        if lag:
            affected.update(previous_period(period, -lag) for period in changes)
        for period in sorted(affected):
            if period < CUTOFF or period > AS_OF or period > day:
                continue
            value = levels.get(period)
            if value is None:
                continue
            if lag:
                base = levels.get(previous_period(period, lag))
                difference = transform in {"diff", "diff_3m"}
                if base is None or (not base and not difference):
                    continue
                value = value - base if difference else (value / base - 1) * 100
            value *= Decimal(multiplier)
            comparison = display(value) if published_precision else value
            if period not in last or last[period] != comparison:
                last[period] = comparison
                yield period, day, value


def retail_control_history(component_histories):
    by_day = defaultdict(list)
    components = [dict() for _ in RETAIL_CONTROL]
    for component, history in enumerate(component_histories):
        for row in history:
            by_day[row["realtime_start"]].append((component, row["date"], row["value"]))
    for day, updates in sorted(by_day.items()):
        affected = set()
        for component, period, value in updates:
            components[component][period] = Decimal(value) if value != "." else None
            affected.add(period)
        for period in affected:
            values = [component.get(period) for component in components]
            value = "." if None in values else str(values[0] - sum(values[1:]))
            yield {"date": period, "realtime_start": day, "value": value}


def migrate(db):
    columns, statements = json.loads(subprocess.check_output(
        ["node", "-e", "const schema = require('./src/db/release-vintages.ts'); "
         "console.log(JSON.stringify([schema.releaseVintageColumns, schema.releaseVintageStatements]))"],
        cwd=ROOT,
    ))
    with db:
        db.execute("BEGIN IMMEDIATE")
        present = {row[1] for row in db.execute("PRAGMA table_xinfo(metric_period_values)")}
        for column, kind in columns.items():
            if column not in present:
                db.execute(f"ALTER TABLE metric_period_values ADD COLUMN {column} {kind}")
        for statement in statements:
            db.execute(statement)
        db.execute("UPDATE metric_period_values SET revision_1_value = first_release_value "
                   "WHERE revision_1_value IS NULL AND first_release_value IS NOT NULL")


def display(value):
    return float(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def first_possible(period, day, frequency):
    age = (date.fromisoformat(day) - date.fromisoformat(period)).days
    limits = {"weekly": (3, 16), "monthly": (13, 67), "quarterly": (95, 157)}
    earliest, latest = limits[frequency]
    return earliest <= age <= latest


def save(db, metric, events, source, url, *, first_dates=None):
    key, _, _, _, _, frequency = metric
    groups = defaultdict(list)
    for period, day, value in events:
        groups[period].append((day, value))
    periods = db.execute(
        "SELECT reference_period, first_release_value, first_release_at, final_revision_value, "
        "revised_released_at, revision_1_at, revised_vintage_date "
        "FROM metric_period_values WHERE metric_id=?", (key,)
    )
    existing = {row[0]: row[1:] for row in periods}
    count_first = count_rev = 0
    for period, history in groups.items():
        first, first_at, final, final_at, first_rev_at, final_vintage = existing.get(period, (None,) * 6)
        initial_day, initial_value = history[0]
        # An on-time archive vintage at the beginning of the archive can still be a snapshot.
        # An earlier already verified publication takes precedence over the archive start.
        on_time = (first_dates.get(period) == initial_day if first_dates is not None
                   else first_possible(period, initial_day, frequency))
        archive_first = on_time and (not first_at or initial_day <= first_at[:10])
        if key in EXPLICIT_CPI_RATES and source == "ALFRED" and first is not None and first_at:
            archive_first = False
        if archive_first:
            first, first_at = display(initial_value), initial_day
        elif first is None:
            first_at = None
        revision_1 = None
        if first is not None and first_at:
            baseline = initial_value if archive_first else Decimal(str(first))
            revision_1 = next(((day, value) for day, value in history if day > first_at[:10] and
                               (value != baseline if archive_first and key not in EXPLICIT_CPI_RATES
                                else display(value) != first)), None)
        latest_day, latest_value = history[-1]
        with_date = final_at and re.match(r"^\d{4}-\d{2}-\d{2}", final_at)
        use_latest = final is None or (with_date and latest_day > final_at[:10]) or (
            latest_day == final_at == final_vintage
        )
        if key in EXPLICIT_CPI_RATES and source == "ALFRED" and final is not None:
            use_latest = False
        db.executemany("""
            INSERT INTO metric_release_vintages(metric_id, reference_period, vintage_at, source, source_url,
                                               value, original_value, is_first_release)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(metric_id, reference_period, vintage_at, source) DO UPDATE SET
              value=excluded.value, original_value=excluded.original_value, is_first_release=excluded.is_first_release
        """, [(key, period, day, source, url.get((period, day), url.get(day)) if isinstance(url, dict) else url,
               display(value), str(value), int(archive_first and day == initial_day))
              for day, value in history])
        if revision_1 and first_rev_at and first_rev_at[:10] < revision_1[0]:
            revision_1 = None
        count_first += int(archive_first)
        count_rev += int(revision_1 is not None)
        db.execute("""
            INSERT INTO metric_period_values(metric_id, reference_period, first_release_value, first_release_at,
              revision_1_value, revision_1_at, final_revision_value, revised_released_at, revised_vintage_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(metric_id, reference_period) DO UPDATE SET
              first_release_value=excluded.first_release_value, first_release_at=excluded.first_release_at,
              revision_1_value=CASE WHEN excluded.revision_1_at IS NOT NULL OR revision_1_at IS NULL
                THEN excluded.revision_1_value ELSE revision_1_value END,
              revision_1_at=COALESCE(excluded.revision_1_at, revision_1_at),
              final_revision_value=CASE WHEN ? THEN excluded.final_revision_value ELSE final_revision_value END,
              revised_released_at=CASE WHEN ? THEN excluded.revised_released_at ELSE revised_released_at END,
              revised_vintage_date=CASE WHEN ? THEN excluded.revised_vintage_date ELSE revised_vintage_date END
        """, (key, period, first, first_at, display(revision_1[1]) if revision_1 else first,
              revision_1[0] if revision_1 else None, display(latest_value) if use_latest else final,
              latest_day if use_latest else final_at, latest_day if use_latest else None,
              use_latest, use_latest, use_latest))
    return len(groups), sum(map(len, groups.values())), count_first, count_rev


def main():
    global AS_OF
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", default=date.today().isoformat())
    parser.add_argument("--migrate-only", action="store_true")
    parser.add_argument("--gaps-only", action="store_true")
    parser.add_argument("--retry-metric", action="append", default=[])
    args = parser.parse_args()
    AS_OF = date.fromisoformat(args.as_of).isoformat()
    db = sqlite3.connect(DB, timeout=30)
    db.execute("PRAGMA foreign_keys=ON")
    migrate(db)
    if args.migrate_only:
        return
    with TARGETS.open(encoding="utf-8-sig", newline="") as file:
        targets = {row["id"]: row["name"] for row in csv.DictReader(file) if row["region"] == "US"}
    metrics = {row[0]: row for row in db.execute(
        "SELECT id, source, series_id, transform, unit, frequency FROM metrics WHERE region='US'"
    ) if row[0] in targets}
    existing = {}
    if args.gaps_only and REPORT.exists():
        with REPORT.open(encoding="utf-8-sig", newline="") as file:
            existing = {row["metric_id"]: row for row in csv.DictReader(file)
                        if row["status"] == "imported" and row["metric_id"] not in args.retry_metric}
    provider = Alfred(api_key())
    working_report = REPORT.with_suffix(".tmp")
    with ThreadPoolExecutor(max_workers=6) as executor, working_report.open("w", newline="", encoding="utf-8-sig") as file:
        jobs = {key: (mapping(metric), metric) for key, metric in metrics.items() if key not in existing}
        series = sorted({item for config, _ in jobs.values() if config
                         for item in (config[0] if isinstance(config[0], tuple) else (config[0],))})
        futures = {series_id: executor.submit(provider.history, series_id) for series_id in series}
        writer = csv.writer(file)
        writer.writerow(REPORT_COLUMNS)
        writer.writerows([row[column] for column in REPORT_COLUMNS] for row in existing.values())
        for key, (config, metric) in jobs.items():
            counts = (0, 0, 0, 0)
            source, series_id = "", ""
            if config:
                series_map, transform, scale = config
                series_id = ",".join(series_map) if isinstance(series_map, tuple) else series_map
                source = "ALFRED"
                try:
                    if isinstance(series_map, tuple):
                        observations = retail_control_history(futures[part].result() for part in series_map)
                        source_url = "https://alfred.stlouisfed.org/series?seid=" + series_map[0]
                    else:
                        observations = futures[series_id].result()
                        source_url = f"https://alfred.stlouisfed.org/series?seid={series_id}"
                    with db:
                        db.execute("BEGIN IMMEDIATE")
                        counts = save(db, metric, vintage_values(observations, transform, scale, metric[-1],
                                                                 published_precision=key in EXPLICIT_CPI_RATES),
                                      source, source_url)
                        if key in EXPLICIT_CPI_RATES:
                            for period, day, headline, core in BLS_CPI_RELEASES:
                                if day > AS_OF:
                                    continue
                                spelled_date = date.fromisoformat(day).strftime("%m%d%Y")
                                value = headline if key == "us-cpi-mom" else core
                                save(db, metric, [(period, day, Decimal(value))], "BLS",
                                     f"https://www.bls.gov/news.release/archives/cpi_{spelled_date}.htm")
                                db.execute("DELETE FROM metric_release_vintages WHERE metric_id=? AND "
                                           "reference_period=? AND vintage_at=? AND source='ALFRED'",
                                           (key, period, day))
                            source = "ALFRED + BLS"
                    status = "imported" if counts[1] else "no dated observations in range"
                except ValueError as error:
                    status = str(error)
            else:
                status = "official archive or exact series mapping required"
            writer.writerow([key, targets[key], source, series_id, *counts, status])
            file.flush()
            if counts[1]:
                print(f"{key}: {counts[1]} ALFRED records", flush=True)
        for key in targets.keys() - metrics.keys():
            writer.writerow([key, targets[key], "", "", 0, 0, 0, 0, "metric absent from integrated database"])
    working_report.replace(REPORT)


if __name__ == "__main__":
    main()
