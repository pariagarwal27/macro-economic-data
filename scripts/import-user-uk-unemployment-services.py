"""Archive two QHCode UK exports and backfill dated unemployment releases."""
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data/dashboard-release-history.db'
FILES = {
    'response_1796024787256.json': ('UK Unemployment Rate_1M', 'uk-unemployment'),
    'response_1796024844733.json': ('UK Services YoY SA_1M', None),
}


def period_of(row):
    return datetime.fromisoformat(row['date']).strftime('%Y-%m-01')


def main():
    captures = []
    for filename, (code, metric_id) in FILES.items():
        raw = (Path.home() / 'Downloads' / filename).read_bytes()
        document = json.loads(raw.decode('utf-8-sig'))
        rows = document['results']
        assert document['total_pages'] == 1 and document['count'] == len(rows) and rows
        periods = set()
        for row in rows:
            assert row['qhcode'] == code
            assert isinstance(row['actual'], (float, int)) and math.isfinite(row['actual'])
            assert row['estimates'] is None or isinstance(row['estimates'], (float, int)) and math.isfinite(row['estimates'])
            period = period_of(row)
            assert period not in periods
            periods.add(period)
            if row['releasedate']:
                assert datetime.fromisoformat(row['releasedate']) > datetime.fromisoformat(row['date'])
            if metric_id is None:
                assert row['releasedate'] is None and row['estimates'] is None
        captures.append((filename, raw, hashlib.sha256(raw).hexdigest(), metric_id, rows))

    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    now = datetime.now(timezone.utc).isoformat()
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    backup = DB.with_name(f'{DB.name}.before-uk-unemployment-import-{stamp}.bak')
    with sqlite3.connect(backup) as destination:
        db.backup(destination)
    archive = ROOT / 'data/user-uk-exports' / stamp
    archive.mkdir(parents=True)
    report = {
        'database': str(DB), 'backup': str(backup), 'files': [], 'conflicts_preserved': [],
        'services_note': 'UK Services YoY SA is an output measure, not Services CPI. Its export has no estimates or release dates; raw rows are archived pending a matching metric and vintage evidence.',
        'timestamp_note': 'QHCode release time has no timezone; retained as supplied.',
    }
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS user_uk_unemployment_services_export_records (
          source_sha256 TEXT NOT NULL, row_number INTEGER NOT NULL, source_file TEXT NOT NULL,
          qhcode TEXT NOT NULL, metric_id TEXT, reference_period TEXT NOT NULL,
          source_date TEXT NOT NULL, released_at TEXT, actual REAL NOT NULL,
          consensus REAL, raw_json TEXT NOT NULL, imported_at TEXT NOT NULL,
          PRIMARY KEY(source_sha256,row_number))''')
        for filename, raw, digest, metric_id, rows in captures:
            (archive / filename).write_bytes(raw)
            stats = {'file': filename, 'metric_id': metric_id, 'source_rows': len(rows),
                     'archived_rows_added': 0, 'first_release_filled': 0,
                     'consensus_filled': 0, 'release_records_added': 0,
                     'conflicts_preserved': 0, 'undated_rows': 0,
                     'from': min(period_of(r) for r in rows),
                     'through': max(period_of(r) for r in rows)}
            if metric_id:
                metric = db.execute('SELECT region,frequency,unit,series_id FROM metrics WHERE id=?', (metric_id,)).fetchone()
                assert metric and tuple(metric) == ('UK', 'monthly', 'percent', 'MGSX')
            for i, row in enumerate(rows):
                period = period_of(row)
                before = db.total_changes
                db.execute('INSERT OR IGNORE INTO user_uk_unemployment_services_export_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                           (digest, i, filename, row['qhcode'], metric_id, period, row['date'],
                            row['releasedate'], row['actual'], row['estimates'], json.dumps(row), now))
                stats['archived_rows_added'] += db.total_changes - before
                if not row['releasedate']:
                    stats['undated_rows'] += 1
                    continue
                if not metric_id:
                    continue
                current = db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                     (metric_id, period)).fetchone()
                assert current is not None
                for column, value in (('consensus_value', row['estimates']), ('first_release_value', row['actual'])):
                    if value is None:
                        continue
                    if current[column] is None:
                        if column == 'consensus_value':
                            db.execute('''UPDATE metric_period_values SET consensus_value=?,consensus_source=?,consensus_captured_at=?
                              WHERE metric_id=? AND reference_period=?''',
                              (value, 'user-qhcode-export', now, metric_id, period))
                            stats['consensus_filled'] += 1
                        else:
                            db.execute('''UPDATE metric_period_values SET first_release_value=?,first_release_at=?
                              WHERE metric_id=? AND reference_period=?''',
                              (value, row['releasedate'], metric_id, period))
                            stats['first_release_filled'] += 1
                    elif abs(current[column] - value) > 1e-9:
                        report['conflicts_preserved'].append({'metric_id': metric_id, 'reference_period': period,
                                                              'column': column, 'existing': current[column],
                                                              'supplied': value, 'supplied_release': row['releasedate']})
                        stats['conflicts_preserved'] += 1
                note = (f'User QHCode UK Unemployment Rate export; file={filename}; sha256={digest}; '
                        f'source_date={row["date"]}; timezone unspecified.')
                before = db.total_changes
                db.execute('''INSERT INTO source_release_records(metric_id,reference_period,released_at,value,expected_value,notes)
                  SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM source_release_records WHERE metric_id=?
                  AND reference_period=? AND substr(released_at,1,10)=? AND value=? AND expected_value IS ?)''',
                  (metric_id, period, row['releasedate'], row['actual'], row['estimates'], note,
                   metric_id, period, row['releasedate'][:10], row['actual'], row['estimates']))
                stats['release_records_added'] += db.total_changes - before
            report['files'].append(stats)
        db.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)', ('user_uk_unemployment_services_last_import', now))
    for _, _, digest, _, rows in captures:
        assert db.execute('SELECT COUNT(*) FROM user_uk_unemployment_services_export_records WHERE source_sha256=?',
                          (digest,)).fetchone()[0] == len(rows)
    assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    report['verified_unemployment'] = dict(db.execute('''SELECT COUNT(*) periods,
      SUM(consensus_value IS NOT NULL) consensus,SUM(first_release_value IS NOT NULL) first_release
      FROM metric_period_values WHERE metric_id='uk-unemployment' ''').fetchone())
    output = ROOT / 'data/reports' / f'user-uk-unemployment-services-import-{stamp}.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    db.close()
    print(json.dumps({'report': str(output), 'files': report['files'],
                      'verified_unemployment': report['verified_unemployment'],
                      'conflicts_preserved': len(report['conflicts_preserved'])}, indent=2))


if __name__ == '__main__':
    main()
