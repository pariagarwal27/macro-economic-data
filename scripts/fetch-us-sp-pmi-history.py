"""Download public MetaQuotes final-release tables; preserve source snapshots for audit.
Current publisher PDFs supersede this secondary archive in the importer.
"""
import json, re
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from bs4 import BeautifulSoup

out = Path("data/sp-pmi-history")
out.mkdir(parents=True, exist_ok=True)
records = []
for sector in ("manufacturing", "services"):
    slug = "markit-manufacturing-pmi" if sector == "manufacturing" else "markit-services-pmi"
    base = f"https://www.mql5.com/en/economic-calendar/united-states/{slug}"
    page, pages = 1, 1
    seen = set()
    while page <= pages:
        url = base if page == 1 else f"{base}/history?page={page}"
        req = Request(url, headers={"User-Agent": "Mozilla/5.0", "X-Requested-With": "XMLHttpRequest"})
        with urlopen(req, timeout=30) as response:
            html = response.read().decode("utf-8")
        (out / f"{sector}-{page}.html").write_text(html, encoding="utf-8")
        soup = BeautifulSoup(html, "html.parser")
        pages = max([pages] + [int(x) for x in re.findall(r"loadEventHistory\((\d+)\)", html)])
        items = soup.select(".event-table-history__item")
        if not items:
            raise RuntimeError(f"No historical rows in {url}")
        for item in items:
            period = item.select_one(".event-table-history__period").get_text(" ", strip=True)
            if "prelim" in period.lower():
                continue
            date = datetime.strptime(period, "%b %Y").strftime("%Y-%m-01")
            value = float(item.select_one(".event-table-history__actual").get_text(strip=True))
            released = datetime.fromtimestamp(int(item.select_one(".event-table-history__date")["data-date"])/1000, timezone.utc).isoformat()
            if date in seen or not 0 <= value <= 100:
                raise RuntimeError(f"Duplicate/invalid final value {sector} {date}")
            seen.add(date)
            records.append(dict(metricId=f"us-sp-global-{sector}-pmi", periodDate=date, value=value, releasedAt=released, sourceUrl=url))
        print(sector, page, "of", pages, "final months", len(seen))
        page += 1
records.sort(key=lambda r: (r["metricId"], r["periodDate"]))
(out / "final-releases.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
print("Final release records:", len(records))
