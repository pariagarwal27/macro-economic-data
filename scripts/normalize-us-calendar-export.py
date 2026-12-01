#!/usr/bin/env python3
"""Convert an authorized US calendar CSV/TSV export to this project's capture JSON.

This reads a local file only. It does not access or scrape a website.

The project importer interprets calendar times as Europe/London, so export the
source data in that timezone before converting it.

Usage:
  py scripts/normalize-us-calendar-export.py us-calendar.csv data/investing/us-history.json
  npx tsx scripts/backfill-investing-history.ts data/investing/us-history.json

Expected columns (common aliases are accepted): date, time, currency/country,
event, actual, forecast/consensus, previous. Dates should be ISO (YYYY-MM-DD)
or an unambiguous month-name date such as "January 2, 2010".
"All Day" holiday rows are omitted because they have no release timestamp.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Iterable


ALIASES = {
    "date": {"date", "release date", "releasedate"},
    "time": {"time", "release time", "releasetime"},
    "country": {"country", "currency", "cur", "currency code"},
    "event": {"event", "indicator", "event name", "name"},
    "actual": {"actual", "actual value"},
    "forecast": {"forecast", "consensus", "estimate", "estimated"},
    "previous": {"previous", "prior", "previous value"},
    "source_event_id": {"source event id", "source_event_id", "event id", "event_id", "id"},
}


def normalize_header(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower().replace("_", " ").replace(".", ""))


def parse_date(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("empty date")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        pass
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"unsupported date {value!r}; use YYYY-MM-DD or a month-name date")


def parse_time(value: str) -> str | None:
    value = value.strip()
    if not value or value.lower() in {"all day", "holiday", "tba", "tentative"}:
        return None
    for fmt in ("%H:%M", "%H:%M:%S", "%I:%M %p"):
        try:
            return datetime.strptime(value, fmt).strftime("%H:%M")
        except ValueError:
            continue
    raise ValueError(f"unsupported time {value!r}; use HH:MM")


def cell(row: dict[str, str], columns: dict[str, str], field: str) -> str:
    key = columns.get(field)
    return (row.get(key, "") if key else "").strip()


def find_columns(headers: Iterable[str]) -> dict[str, str]:
    normalized = {normalize_header(header): header for header in headers}
    columns: dict[str, str] = {}
    for field, aliases in ALIASES.items():
        for alias in aliases:
            key = normalize_header(alias)
            if key in normalized:
                columns[field] = normalized[key]
                break
    missing = [field for field in ("date", "time", "country", "event") if field not in columns]
    if missing:
        raise ValueError("missing required CSV columns: " + ", ".join(missing))
    return columns


def read_rows(source: Path) -> tuple[list[dict[str, object]], int, int]:
    with source.open("r", encoding="utf-8-sig", newline="") as handle:
        sample = handle.read(4096)
        handle.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
        except csv.Error:
            dialect = csv.excel
        reader = csv.DictReader(handle, dialect=dialect)
        if not reader.fieldnames:
            raise ValueError("the input file has no header row")
        columns = find_columns(reader.fieldnames)
        output: list[dict[str, object]] = []
        skipped_non_us = 0
        skipped_all_day = 0
        seen: set[tuple[str, str, str, str, str]] = set()

        for line_number, raw in enumerate(reader, start=2):
            currency = cell(raw, columns, "country").upper()
            if currency not in {"US", "USA", "UNITED STATES", "USD"}:
                skipped_non_us += 1
                continue
            event = cell(raw, columns, "event")
            if not event:
                continue
            try:
                day = parse_date(cell(raw, columns, "date"))
                time_value = parse_time(cell(raw, columns, "time"))
            except ValueError as error:
                raise ValueError(f"line {line_number}: {error}") from error
            if time_value is None:
                skipped_all_day += 1
                continue

            entry: dict[str, object] = {
                "date": day,
                "time": time_value,
                "country": "US",
                "event": event,
                "actual": cell(raw, columns, "actual") or None,
                "forecast": cell(raw, columns, "forecast") or None,
                "previous": cell(raw, columns, "previous") or None,
            }
            source_id = cell(raw, columns, "source_event_id")
            if source_id:
                entry["source_event_id"] = source_id
            key = (day, time_value, "US", event, source_id)
            if key in seen:
                continue
            seen.add(key)
            output.append(entry)

    if not output:
        raise ValueError("no timed US rows were found")
    return output, skipped_non_us, skipped_all_day


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="authorized CSV/TSV export with a date column")
    parser.add_argument("output", type=Path, help="capture JSON path for the existing importer")
    args = parser.parse_args()

    rows, skipped_non_us, skipped_all_day = read_rows(args.input)
    dates = [str(row["date"]) for row in rows]
    capture = {
        "source": "user-provided-authorized-calendar-export",
        "timezone": "Europe/London",
        "range": {"from": min(dates), "to": max(dates)},
        "note": "Normalized from a local, authorized CSV/TSV export; calendar times must be Europe/London.",
        "rows": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(capture, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output.resolve()),
        "range": capture["range"],
        "us_rows": len(rows),
        "skipped_non_us_rows": skipped_non_us,
        "skipped_all_day_rows": skipped_all_day,
    }, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
