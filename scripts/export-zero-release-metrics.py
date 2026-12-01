"""Export every metric with no consensus and no first-release values."""
import csv
import sqlite3
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data/dashboard-release-history.db'
OUT = ROOT / 'data/reports'

db = sqlite3.connect(DB)
db.row_factory = sqlite3.Row
rows = list(db.execute('''SELECT m.region,m.category,m.id,m.name,
  (SELECT COUNT(*) FROM metric_period_values v WHERE v.metric_id=m.id) AS stored_periods
  FROM metrics m
  WHERE NOT EXISTS (SELECT 1 FROM metric_period_values v WHERE v.metric_id=m.id
    AND (v.consensus_value IS NOT NULL OR v.first_release_value IS NOT NULL))
  ORDER BY CASE m.region WHEN 'US' THEN 0 WHEN 'UK' THEN 1 WHEN 'EA' THEN 2 ELSE 3 END,
    m.category,m.name,m.id'''))
assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
assert len(rows) == len({row['id'] for row in rows})
counts = Counter(row['region'] for row in rows)
OUT.mkdir(exist_ok=True)
csv_path = OUT / 'zero-consensus-first-release-all-regions.csv'
md_path = OUT / 'zero-consensus-first-release-all-regions.md'
with csv_path.open('w', newline='', encoding='utf-8-sig') as file:
    writer = csv.writer(file)
    writer.writerow(('region', 'category', 'metric_id', 'metric_name', 'stored_periods'))
    for row in rows:
        writer.writerow((row['region'], row['category'], row['id'], row['name'], row['stored_periods']))
lines = [
    '# Metrics with no consensus and no first release values',
    '',
    'A metric appears here only if neither column has a value in any stored period.',
    'A stored-period count of zero means the metric has no period rows yet.',
    '',
    f'Total: **{len(rows)}** metrics. US: **{counts["US"]}**; UK: **{counts["UK"]}**; Euro area: **{counts["EA"]}**.',
]
for region, label in (('US', 'United States'), ('UK', 'United Kingdom'), ('EA', 'Euro area')):
    lines.extend(('', f'## {label} — {counts[region]}'))
    region_rows = [r for r in rows if r['region'] == region]
    for category in dict.fromkeys(r['category'] for r in region_rows):
        subset = [r for r in region_rows if r['category'] == category]
        lines.extend(('', f'### {category.title()} — {len(subset)}', ''))
        lines.extend(f'- {r["name"]} (`{r["id"]}`; {r["stored_periods"]} stored periods)' for r in subset)
md_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
db.close()
print({'total': len(rows), 'by_region': dict(counts), 'csv': str(csv_path), 'markdown': str(md_path)})
