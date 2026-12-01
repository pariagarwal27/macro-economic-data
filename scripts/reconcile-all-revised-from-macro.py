"""Set every shared revised history value to the current macro.db final value."""
import csv
import json
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MACRO = ROOT / 'data/macro.db'
HISTORY = ROOT / 'data/dashboard-release-history.db'
REPORTS = ROOT / 'data/reports'
TOLERANCE = 1e-9


def main():
    macro = sqlite3.connect(MACRO.as_uri() + '?mode=ro', uri=True)
    macro.row_factory = sqlite3.Row
    history = sqlite3.connect(HISTORY)
    history.row_factory = sqlite3.Row
    assert macro.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert history.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup = HISTORY.with_name(HISTORY.name + f'.before-all-macro-final-reconcile-{stamp}.bak')
    with sqlite3.connect(backup) as destination:
        history.backup(destination)
    names = {r['id']: (r['region'], r['name']) for r in macro.execute('SELECT id,region,name FROM metrics')}
    changes = []
    with history:
        for observation in macro.execute('SELECT metric_id,date,value FROM observations WHERE is_latest=1'):
            mid = observation['metric_id']
            current = history.execute('''SELECT revised_value,consensus_value,first_release_value
                FROM metric_period_values WHERE metric_id=? AND reference_period=?''',
                (mid, observation['date'])).fetchone()
            if current is None or current['revised_value'] is None:
                continue
            old = current['revised_value']
            if abs(old - observation['value']) <= TOLERANCE:
                continue
            region, name = names[mid]
            changes.append({'region': region, 'metric_id': mid, 'metric_name': name,
                            'period': observation['date'], 'old_revised': old,
                            'macro_final': observation['value'],
                            'consensus_before': current['consensus_value'],
                            'first_release_before': current['first_release_value']})
            history.execute('UPDATE metric_period_values SET revised_value=? WHERE metric_id=? AND reference_period=?',
                            (observation['value'], mid, observation['date']))
        history.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)',
                        ('all_macro_final_reconciled_at', datetime.now(timezone.utc).isoformat()))
    for change in changes:
        saved = history.execute('''SELECT revised_value,consensus_value,first_release_value
            FROM metric_period_values WHERE metric_id=? AND reference_period=?''',
            (change['metric_id'], change['period'])).fetchone()
        assert saved['revised_value'] == change['macro_final']
        assert saved['consensus_value'] == change['consensus_before']
        assert saved['first_release_value'] == change['first_release_before']
    compared = 0
    remaining = []
    for observation in macro.execute('SELECT metric_id,date,value FROM observations WHERE is_latest=1'):
        saved = history.execute('SELECT revised_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                (observation['metric_id'], observation['date'])).fetchone()
        if saved is None or saved[0] is None:
            continue
        compared += 1
        if abs(saved[0] - observation['value']) > TOLERANCE:
            remaining.append((observation['metric_id'], observation['date']))
    assert not remaining and history.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    by_region = Counter(x['region'] for x in changes)
    by_metric = Counter((x['region'], x['metric_id'], x['metric_name']) for x in changes)
    summary = {'backup': str(backup), 'macro_database': str(MACRO), 'history_database': str(HISTORY),
               'rule': 'For shared metric IDs and periods with non-null values in both databases, copy macro.db current observation value to history revised_value; preserve consensus and first release.',
               'changed_periods': len(changes), 'changed_metrics': len(by_metric),
               'changed_periods_by_region': dict(by_region), 'compared_periods': compared,
               'remaining_numeric_mismatches': len(remaining)}
    REPORTS.mkdir(exist_ok=True)
    report = REPORTS / f'all-macro-final-reconciliation-{stamp}.json'
    report.write_text(json.dumps({**summary, 'changes': changes}, indent=2), encoding='utf-8')
    table = REPORTS / f'all-macro-final-reconciliation-{stamp}.csv'
    with table.open('w', newline='', encoding='utf-8-sig') as handle:
        writer = csv.DictWriter(handle, fieldnames=['region','metric_id','metric_name','period','old_revised','macro_final'])
        writer.writeheader()
        writer.writerows({key: row[key] for key in writer.fieldnames} for row in changes)
    print(json.dumps({**summary, 'report': str(report), 'csv': str(table),
                      'changed_metrics_by_region': dict(Counter(region for region, _, _ in by_metric))}, indent=2))


if __name__ == '__main__':
    main()
