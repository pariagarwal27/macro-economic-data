"""Use macro.db final values for shared US PCE revised-value periods."""
import json
import sys
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HISTORY = ROOT / 'data/dashboard-release-history.db'
MACRO = ROOT / 'data/macro.db'


def is_pce(metric_id):
    return 'pce' in metric_id or metric_id == 'us-personal-spending'


def is_nyfed_trade(metric_id, name):
    ident = metric_id.lower()
    return ('nyfed' in ident or 'empire' in ident or 'ny fed' in name.lower()
            or 'import' in ident or 'export' in ident)


def main():
    scope = sys.argv[1] if len(sys.argv) > 1 else 'pce'
    assert scope in ('pce', 'nyfed-trade')
    macro = sqlite3.connect(MACRO.as_uri() + '?mode=ro', uri=True)
    macro.row_factory = sqlite3.Row
    history = sqlite3.connect(HISTORY)
    history.row_factory = sqlite3.Row
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup = HISTORY.with_name(HISTORY.name + f'.before-{scope}-macro-reconcile-{stamp}.bak')
    with sqlite3.connect(backup) as destination:
        history.backup(destination)
    metric_names = {r['id']: r['name'] for r in macro.execute("SELECT id,name FROM metrics WHERE region='US'")
                    if (is_pce(r['id']) if scope == 'pce' else is_nyfed_trade(r['id'],r['name']))}
    changes = []
    untouched_release_fields = {}
    with history:
        for metric_id, name in metric_names.items():
            for row in macro.execute('SELECT date,value FROM observations WHERE metric_id=? AND is_latest=1', (metric_id,)):
                existing = history.execute('''SELECT revised_value,consensus_value,first_release_value
                    FROM metric_period_values WHERE metric_id=? AND reference_period=?''',
                    (metric_id, row['date'])).fetchone()
                if existing is None or existing['revised_value'] is None:
                    continue
                if abs(existing['revised_value'] - row['value']) <= 1e-9:
                    continue
                changes.append({'metric_id': metric_id, 'metric_name': name, 'period': row['date'],
                                'old_revised': existing['revised_value'], 'macro_final': row['value']})
                untouched_release_fields[(metric_id, row['date'])] = (existing['consensus_value'], existing['first_release_value'])
                history.execute('''UPDATE metric_period_values SET revised_value=?
                    WHERE metric_id=? AND reference_period=?''', (row['value'], metric_id, row['date']))
        history.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)',
                        (f'us_{scope}_macro_final_reconciled_at', datetime.now(timezone.utc).isoformat()))
    for change in changes:
        key = (change['metric_id'], change['period'])
        value = history.execute('''SELECT revised_value,consensus_value,first_release_value FROM metric_period_values
            WHERE metric_id=? AND reference_period=?''', key).fetchone()
        assert value['revised_value'] == change['macro_final']
        assert (value['consensus_value'], value['first_release_value']) == untouched_release_fields[key]
    remaining = []
    compared = 0
    for metric_id in metric_names:
        for row in macro.execute('SELECT date,value FROM observations WHERE metric_id=? AND is_latest=1', (metric_id,)):
            value = history.execute('SELECT revised_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                    (metric_id, row['date'])).fetchone()
            if value is None or value[0] is None:
                continue
            compared += 1
            if abs(value[0] - row['value']) > 1e-9:
                remaining.append((metric_id, row['date']))
    assert not remaining and history.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    counts = Counter(change['metric_id'] for change in changes)
    report = {'backup': str(backup), 'source_database': str(MACRO), 'target_database': str(HISTORY),
              'rule': f'US scope {scope}; compare shared periods with a numeric revised_value. Only revised_value changes; consensus and first_release_value are preserved.',
              'changed_metrics': len(counts), 'changed_periods': len(changes), 'compared_periods': compared,
              'remaining_mismatches': len(remaining), 'counts_by_metric': dict(sorted(counts.items())),
              'changes': changes}
    output = ROOT / 'data/reports' / f'us-{scope}-macro-final-reconciliation-{stamp}.json'
    output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k != 'changes'}, indent=2))


if __name__ == '__main__':
    main()
