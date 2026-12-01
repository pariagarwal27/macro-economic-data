"""Import the six supplied PCE exports, preserving existing values and raw evidence."""
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data/dashboard-release-history.db'
FILES = ['1796020389878', '1796020412214', '1796020441561', '1796020467026', '1796020493581', '1796020510834']
MAPPING = {
    'US PCE Core MoM SA_1M': 'us-core-pce-mom',
    'US PCE Core YoY SA_1M': 'us-core-pce-yoy',
    'US PCE MoM SA_1M': 'us-pce-mom',
}
REASONS = {
    'US Dallas PCE Fed NSA_1M': 'Rate basis not specified; existing Dallas metrics require 12-month or effective monthly rates. Release date and consensus absent.',
    'US PCE Supercore YoY_1M': 'No matching Supercore YoY rate metric; core-ex-housing index is a different measure. Release date and consensus absent.',
    'US Personal Spending MoM SA_1M': 'Nominal/real basis not specified; existing us-personal-spending explicitly measures real consumption.',
}

def main():
    now = datetime.now(timezone.utc).isoformat()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    captures = []
    for number in FILES:
        path = Path.home() / 'Downloads' / f'response_{number}.json'
        raw = path.read_bytes()
        data = json.loads(raw.decode('utf-8-sig'))
        assert data['total_pages'] == 1 and data['count'] == len(data['results'])
        captures.append((path, raw, hashlib.sha256(raw).hexdigest(), data['results']))
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    backup = DB.with_name(f'{DB.name}.before-user-pce-{stamp}.bak')
    with sqlite3.connect(backup) as b:
        c.backup(b)
    report = {'target': str(DB), 'backup': str(backup), 'files': [], 'conflicts': [],
              'timestamp_note': 'Source timestamps have no timezone; preserved as supplied without inventing a UTC offset.',
              'first_release_note': 'Dated actuals interpreted as release actuals, consistent with the previous QHCode import. Files do not independently certify original vintages.'}
    archive = ROOT / 'data/user-pce-exports' / stamp
    archive.mkdir(parents=True)
    with c:
        c.execute('''CREATE TABLE IF NOT EXISTS user_pce_export_records (
          source_sha256 TEXT NOT NULL, row_number INTEGER NOT NULL, source_file TEXT NOT NULL,
          qhcode TEXT NOT NULL, reference_period TEXT NOT NULL, source_date TEXT NOT NULL,
          released_at TEXT, actual REAL, consensus REAL, metric_id TEXT,
          mapping_status TEXT NOT NULL, mapping_note TEXT, raw_json TEXT NOT NULL,
          imported_at TEXT NOT NULL, PRIMARY KEY(source_sha256,row_number))''')
        for path, raw, digest, rows in captures:
            (archive / path.name).write_bytes(raw)
            stats = dict(file=path.name, qhcode=rows[0]['qhcode'], rows=len(rows),
                         metric_id=MAPPING.get(rows[0]['qhcode']), consensus_filled=0,
                         first_release_filled=0, new_periods=0, release_records_added=0,
                         archived_rows_added=0, conflicts=0)
            for i, row in enumerate(rows):
                code = row['qhcode']
                assert code in MAPPING or code in REASONS
                period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
                for field in ('actual', 'estimates'):
                    assert row[field] is None or isinstance(row[field], (int, float)) and math.isfinite(row[field])
                mid = MAPPING.get(code)
                reason = REASONS.get(code, 'Exact monthly percent-rate mapping; actual to first release and estimates to consensus; fill missing fields only.')
                before = c.total_changes
                c.execute('''INSERT OR IGNORE INTO user_pce_export_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                          (digest, i, path.name, code, period, row['date'], row['releasedate'], row['actual'], row['estimates'], mid,
                           'mapped' if mid else 'pending_mapping', reason, json.dumps(row), now))
                stats['archived_rows_added'] += c.total_changes - before
                if not mid:
                    continue
                metric = c.execute('SELECT region,unit,frequency,transform FROM metrics WHERE id=?', (mid,)).fetchone()
                assert metric and metric['region']=='US' and metric['unit']=='percent' and metric['frequency']=='monthly'
                assert row['releasedate'] and datetime.fromisoformat(row['releasedate']) > datetime.fromisoformat(period)
                existing = c.execute('SELECT * FROM metric_period_values WHERE metric_id=? AND reference_period=?', (mid, period)).fetchone()
                if existing is None:
                    c.execute('INSERT INTO metric_period_values(metric_id,reference_period) VALUES (?,?)', (mid, period))
                    stats['new_periods'] += 1
                    existing = c.execute('SELECT * FROM metric_period_values WHERE metric_id=? AND reference_period=?', (mid, period)).fetchone()
                for column, field, timestamp in [('consensus_value','estimates','consensus_captured_at'), ('first_release_value','actual','first_release_at')]:
                    value = row[field]
                    if value is None:
                        continue
                    if existing[column] is None:
                        if column == 'consensus_value':
                            c.execute('UPDATE metric_period_values SET consensus_value=?,consensus_source=?,consensus_captured_at=? WHERE metric_id=? AND reference_period=?', (value,'user-qhcode-export',now,mid,period))
                            stats['consensus_filled'] += 1
                        else:
                            c.execute('UPDATE metric_period_values SET first_release_value=?,first_release_at=? WHERE metric_id=? AND reference_period=?', (value,row['releasedate'],mid,period))
                            stats['first_release_filled'] += 1
                    elif abs(existing[column]-value)>1e-9:
                        report['conflicts'].append(dict(metric_id=mid,period=period,column=column,existing=existing[column],supplied=value))
                        stats['conflicts'] += 1
                if row['actual'] is not None:
                    note = f'User QHCode export; file={path.name}; sha256={digest}; source_date={row["date"]}; qhcode={code}; timestamp timezone unspecified; actual interpreted as release actual.'
                    before = c.total_changes
                    c.execute('''INSERT INTO source_release_records(metric_id,reference_period,released_at,value,expected_value,notes)
                      SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM source_release_records
                      WHERE metric_id=? AND reference_period=? AND substr(released_at,1,19)=? AND value=? AND expected_value IS ?)''',
                      (mid,period,row['releasedate'],row['actual'],row['estimates'],note,mid,period,row['releasedate'],row['actual'],row['estimates']))
                    stats['release_records_added'] += c.total_changes-before
            stats['period_from'] = min(r['date'][:7] for r in rows)
            stats['period_to'] = max(r['date'][:7] for r in rows)
            if not stats['metric_id']:
                stats['pending_reason'] = REASONS[rows[0]['qhcode']]
            report['files'].append(stats)
        c.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)', ('user_pce_exports_last_import',now))
    report['post_import'] = [dict(r) for r in c.execute('''SELECT metric_id,COUNT(*) periods,SUM(consensus_value IS NOT NULL) consensus_filled,
      SUM(first_release_value IS NOT NULL) first_release_filled FROM metric_period_values
      WHERE metric_id IN ('us-core-pce-mom','us-core-pce-yoy','us-pce-mom') GROUP BY metric_id''')]
    c.close()
    output = ROOT / 'data/reports' / f'user-pce-import-{stamp}.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'report':str(output),**report},indent=2))

if __name__ == '__main__':
    main()
