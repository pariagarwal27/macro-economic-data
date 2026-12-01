"""Report US metrics with no populated consensus or first-release values."""
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

root = Path(__file__).resolve().parents[1]
db_path = root / 'data/dashboard-release-history.db'
output = root / 'data/reports/us-zero-consensus-first-release-2026-11-29.md'

with sqlite3.connect(db_path) as db:
    rows = db.execute('''
        SELECT m.id, m.name, m.category, m.subcategory, m.frequency,
               COUNT(v.reference_period) AS periods,
               SUM(v.consensus_value IS NOT NULL) AS consensus_count,
               SUM(v.first_release_value IS NOT NULL) AS first_release_count,
               MIN(v.reference_period), MAX(v.reference_period)
        FROM metrics AS m
        LEFT JOIN metric_period_values AS v ON v.metric_id = m.id
        WHERE m.region = 'US'
        GROUP BY m.id
        HAVING consensus_count = 0 AND first_release_count = 0
        ORDER BY m.category, m.subcategory, m.name, m.id
    ''').fetchall()
    total_us = db.execute("SELECT COUNT(*) FROM metrics WHERE region='US'").fetchone()[0]

with_rows = [row for row in rows if row[5] > 0]
no_rows = [row for row in rows if row[5] == 0]
counts = Counter(row[2] for row in rows)
lines = [
    '# US metrics with no consensus or first release values',
    '',
    f'Generated: {datetime.now(timezone.utc).isoformat()} from `{db_path.name}`.',
    '',
    'Definition: both columns have zero non-NULL values across the entire stored history. A numeric zero counts as a filled value.',
    f'Total: **{len(rows)} of {total_us} US metrics**. **{len(with_rows)}** have observation rows; **{len(no_rows)}** have no observation rows.',
    f'By category: growth **{counts["growth"]}**, inflation **{counts["inflation"]}**, jobs **{counts["jobs"]}**.',
    '',
    '## Metrics with observation rows',
    '',
    '| Category | Subcategory | Metric | ID | Frequency | Rows | First period | Last period |',
    '|---|---|---|---|---|---:|---|---|',
]
for mid, name, category, subcategory, frequency, periods, _, _, first, last in with_rows:
    clean_name = name.replace('\ufffd', '—').replace('|', '\\|')
    lines.append(f'| {category} | {subcategory} | {clean_name} | `{mid}` | {frequency} | {periods} | {first} | {last} |')
lines += [
    '',
    '## Metrics with no observation rows',
    '',
    '| Category | Subcategory | Metric | ID | Frequency |',
    '|---|---|---|---|---|',
]
for mid, name, category, subcategory, frequency, *_ in no_rows:
    clean_name = name.replace('\ufffd', '—').replace('|', '\\|')
    lines.append(f'| {category} | {subcategory} | {clean_name} | `{mid}` | {frequency} |')
output.parent.mkdir(exist_ok=True)
output.write_text('\n'.join(lines) + '\n', encoding='utf-8')
print(f'{output}\nUS metrics: {total_us}; zero in both: {len(rows)}; with rows: {len(with_rows)}; no rows: {len(no_rows)}; by category: {dict(counts)}')
