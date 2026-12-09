"""Fetch the public S&P Global PMI release history mirror for the euro area.

The page exposes both preliminary (flash) and final releases. Keep each release
with its source timestamp so the importer can preserve the publication vintage.
Live release polling still prefers S&P Global's own press releases.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup


BASE = "https://www.mql5.com/en/economic-calendar/european-union/markit-{}-pmi"
OUT = Path("data/ea-sp-pmi-history")
SERIES = {
    "manufacturing": "ea-sp-global-manufacturing-pmi",
    "services": "ea-sp-global-services-pmi",
    "composite": "ea-sp-global-composite-pmi",
}
MONTHS = {name.lower(): index for index, name in enumerate(
    ("January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"), start=1
)}
MONTH_LOOKUP = {key[:3]: value for key, value in MONTHS.items()}


def parse_period(label: str) -> tuple[str, str]:
    match = re.fullmatch(
        r"(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(20\d{2})(?:\s+(prelim\.))?",
        " ".join(label.split()),
        re.I,
    )
    if not match:
        raise ValueError(f"Unrecognized PMI period label: {label!r}")
    month = MONTH_LOOKUP[match.group(1)[:3].lower()]
    return f"{int(match.group(2)):04d}-{month:02d}-01", "flash" if match.group(3) else "final"


def fetch_html(url: str) -> str:
    request = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; MacroHub Euro Area PMI history backfill)",
            "X-Requested-With": "XMLHttpRequest",
        },
    )
    with urlopen(request, timeout=35) as response:
        if response.status != 200:
            raise RuntimeError(f"History archive returned HTTP {response.status}: {url}")
        return response.read().decode("utf-8")


def fetch_series(sector: str, metric_id: str) -> list[dict]:
    base = BASE.format(sector)
    page = 1
    page_count = 1
    records: dict[tuple[str, str], dict] = {}
    while page <= page_count:
        url = base if page == 1 else f"{base}/history?page={page}"
        html = fetch_html(url)
        (OUT / f"{sector}-{page}.html").write_text(html, encoding="utf-8")
        soup = BeautifulSoup(html, "html.parser")
        page_count = max(
            [page_count] + [int(value) for value in re.findall(r"loadEventHistory\((\d+)\)", html)]
        )
        items = soup.select(".event-table-history__item")
        if not items:
            raise RuntimeError(f"No historical rows found on archive page: {url}")
        for item in items:
            period_text = item.select_one(".event-table-history__period")
            actual_text = item.select_one(".event-table-history__actual")
            date_cell = item.select_one(".event-table-history__date")
            if not period_text or not actual_text or not date_cell:
                raise RuntimeError(f"PMI archive row changed format: {url}")
            period_date, stage = parse_period(period_text.get_text(" ", strip=True))
            value_string = actual_text.get_text(strip=True).replace(",", "")
            try:
                value = float(value_string)
                released_ms = int(date_cell.get("data-date", ""))
            except (ValueError, TypeError):
                continue
            if not 0 <= value <= 100 or released_ms <= 0:
                continue
            released_at = datetime.fromtimestamp(
                released_ms / 1000, timezone.utc
            ).isoformat().replace("+00:00", "Z")
            if datetime.fromtimestamp(released_ms / 1000, timezone.utc).date() > date.today():
                continue
            key = (period_date, stage)
            row = {
                "metricId": metric_id,
                "periodDate": period_date,
                "value": value,
                "releasedAt": released_at,
                "releaseStage": stage,
                "sourceUrl": url,
                "archiveUrl": base,
            }
            old = records.get(key)
            if old and old["value"] != value:
                raise RuntimeError(
                    f"Conflicting archived PMI readings: {metric_id} {period_date} {stage}"
                )
            if not old or released_at > old["releasedAt"]:
                records[key] = row
        print(f"{metric_id}: page {page}/{page_count}, {len(records)} releases")
        page += 1
    return sorted(records.values(), key=lambda row: (row["periodDate"], row["releasedAt"]))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for sector, metric_id in SERIES.items():
        series = fetch_series(sector, metric_id)
        periods = {row["periodDate"] for row in series}
        if len(periods) < 100:
            raise RuntimeError(f"Unexpectedly short history for {metric_id}: {len(periods)} periods")
        rows.extend(series)
    rows.sort(key=lambda row: (row["metricId"], row["periodDate"], row["releasedAt"]))
    target = OUT / "releases.json"
    target.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {len(rows)} releases across {len(SERIES)} Euro Area PMI series to {target}")


if __name__ == "__main__":
    main()
