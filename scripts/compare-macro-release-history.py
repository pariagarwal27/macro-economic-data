"""Read-only comparison of current macro observations with revised release history."""
import csv
import json
import math
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/reports/macro-vs-release-history'
OUT.mkdir(parents=True, exist_ok=True)


def connect(filename):
    connection = sqlite3.connect((ROOT / 'data' / filename).as_uri() + '?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def period(date, frequency):
    # Preserve stored period keys: some quarterly surveys contain distinct
    # observations in two months of one quarter, which must not be collapsed.
    return date


def write_csv(name, fields, rows):
    with (OUT / name).open('w', newline='', encoding='utf-8-sig') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    macro = connect('macro.db')
    history = connect('dashboard-release-history.db')
    assert macro.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert history.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    catalogs = [{r['id']: dict(r) for r in db.execute('SELECT * FROM metrics')}
                for db in (macro, history)]
    current, revised = {}, {}
    collisions = []
    for db, catalog, target, sql, date_column in (
        (macro, catalogs[0], current, 'SELECT metric_id,date,value FROM observations WHERE is_latest=1', 'date'),
        (history, catalogs[1], revised, 'SELECT metric_id,reference_period,revised_value FROM metric_period_values', 'reference_period'),
    ):
        for row in db.execute(sql):
            mid = row['metric_id']
            key = (mid, period(row[date_column], catalog[mid]['frequency']))
            if key in target:
                collisions.append({'metric_id': mid, 'period': key[1], 'database': 'macro' if db is macro else 'history'})
            target[key] = (row['value'] if db is macro else row['revised_value'], row[date_column])
    assert not collisions, f'Ambiguous normalized reference periods: {collisions[:5]}'
    shared = catalogs[0].keys() & catalogs[1].keys()
    metadata = []
    for mid in sorted(shared):
        for field in ('region', 'series_id', 'transform', 'frequency', 'unit'):
            if catalogs[0][mid][field] != catalogs[1][mid][field]:
                metadata.append({'metric_id': mid, 'field': field, 'macro': catalogs[0][mid][field], 'history': catalogs[1][mid][field]})
    mismatches, missing = [], []
    counts = defaultdict(Counter)
    exact_differences = 0
    for key in sorted(current.keys() | revised.keys()):
        mid, ref = key
        definition = catalogs[0].get(mid) or catalogs[1][mid]
        region = definition['region']
        old, new = current.get(key), revised.get(key)
        if old is None or new is None or new[0] is None:
            reason = 'missing_macro_period' if old is None else 'missing_history_period' if new is None else 'null_revised_value'
            counts[region][reason] += 1
            missing.append({'region': region, 'metric_id': mid, 'metric_name': definition['name'],
                            'period': ref, 'reason': reason, 'macro_value': old[0] if old else None,
                            'revised_value': new[0] if new else None})
            continue
        counts[region]['compared_periods'] += 1
        if old[0] != new[0]:
            exact_differences += 1
        # A tiny absolute tolerance avoids false differences from binary float serialization.
        if not math.isclose(old[0], new[0], rel_tol=0, abs_tol=1e-9):
            counts[region]['mismatching_periods'] += 1
            mismatches.append({'region': region, 'metric_id': mid, 'metric_name': definition['name'],
                               'period': ref, 'macro_date': old[1], 'history_date': new[1],
                               'macro_value': old[0], 'revised_value': new[0],
                               'difference_macro_minus_revised': old[0] - new[0]})
        else:
            counts[region]['matching_periods'] += 1
    grouped = defaultdict(list)
    for row in mismatches:
        grouped[row['metric_id']].append(row)
    summaries = []
    for mid, values in grouped.items():
        definition = catalogs[0][mid]
        maximum = max(values, key=lambda r: abs(r['difference_macro_minus_revised']))
        summaries.append({'region': definition['region'], 'metric_id': mid, 'metric_name': definition['name'],
                          'mismatching_periods': len(values), 'first_mismatch': values[0]['period'],
                          'last_mismatch': values[-1]['period'],
                          'max_absolute_difference': abs(maximum['difference_macro_minus_revised'])})
    order = {'US': 0, 'UK': 1, 'EA': 2}
    summaries.sort(key=lambda r: (order.get(r['region'], 9), r['metric_name'], r['metric_id']))
    for r in summaries:
        counts[r['region']]['mismatching_metrics'] += 1
    only_metrics = []
    for label, index, other in (('macro_only', 0, 1), ('history_only', 1, 0)):
        for mid in sorted(catalogs[index].keys() - catalogs[other].keys()):
            d = catalogs[index][mid]
            only_metrics.append({'database': label, 'region': d['region'], 'metric_id': mid, 'metric_name': d['name']})
    write_csv('mismatching-metrics.csv', ['region','metric_id','metric_name','mismatching_periods','first_mismatch','last_mismatch','max_absolute_difference'], summaries)
    write_csv('all-value-mismatches.csv', ['region','metric_id','metric_name','period','macro_date','history_date','macro_value','revised_value','difference_macro_minus_revised'], mismatches)
    write_csv('missing-periods.csv', ['region','metric_id','metric_name','period','reason','macro_value','revised_value'], missing)
    write_csv('metadata-differences.csv', ['metric_id','field','macro','history'], metadata)
    write_csv('metrics-present-in-one-database.csv', ['database','region','metric_id','metric_name'], only_metrics)
    summary = {'compared_at_utc': datetime.now(timezone.utc).isoformat(),
               'macro_database': str(ROOT / 'data/macro.db'),
               'history_database': str(ROOT / 'data/dashboard-release-history.db'),
               'macro_current_periods': len(current), 'history_periods': len(revised),
               'comparison': 'Exact metric ID and stored reference-period key; current observations is_latest=1 vs revised_value; absolute tolerance 1e-9. Distinct dates and YYYY-Qn keys are preserved, not collapsed.',
               'regions': dict(counts), 'mismatching_metrics': len(summaries),
               'mismatching_periods': len(mismatches), 'exact_numeric_differences': exact_differences,
               'metadata_differences': metadata, 'metrics_in_one_database': only_metrics}
    (OUT / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    lines = ['# Macro final values versus release-history revised values', '', summary['comparison'], '',
             'Only periods with a numeric value in both databases are classified as value mismatches. Missing periods and metadata differences are supplied in separate CSV files.', '']
    for region in ('US','UK','EA'):
        selected = [r for r in summaries if r['region'] == region]
        lines.extend([f'## {region}: {len(selected)} metrics', '', '| Metric | ID | Mismatching periods | First | Last |', '|---|---|---:|---|---|'])
        for row in selected:
            lines.append(f'| {row["metric_name"]} | {row["metric_id"]} | {row["mismatching_periods"]} | {row["first_mismatch"]} | {row["last_mismatch"]} |')
        lines.append('')
    (OUT / 'mismatching-metrics.md').write_text('\n'.join(lines), encoding='utf-8')
    macro.close()
    history.close()
    print(json.dumps({k: v for k,v in summary.items() if k not in ('metadata_differences','metrics_in_one_database')}, indent=2))
    print('metadata_differences', len(metadata), 'metrics_in_one_database', len(only_metrics))


if __name__ == '__main__':
    main()
