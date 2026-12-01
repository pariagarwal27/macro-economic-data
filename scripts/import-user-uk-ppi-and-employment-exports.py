"""Archive UK QHCode exports and backfill dated Output PPI YoY releases."""
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data/dashboard-release-history.db'
FILES = {
    'response_1796025721442.json': ('UK Employment Change SA_1M', None, 'undated'),
    'response_1796025787409.json': ('UK PPI Output Prices YoY_1M', 'uk-ppi-output-yoy', 'dated'),
    'response_1796025773478.json': ('UK PPI Input Prices YoY NSA_1M', 'uk-ppi-input-yoy', 'undated'),
    'response_1796025762662.json': ('UK PPI Input Prices MoM NSA_1M', 'uk-ppi-input-mom', 'undated'),
}


def period_of(row):
    return datetime.fromisoformat(row['date']).strftime('%Y-%m-01')


def main():
    captures = []
    for filename, (qhcode, metric_id, mode) in FILES.items():
        raw = (Path.home() / 'Downloads' / filename).read_bytes()
        data = json.loads(raw.decode('utf-8-sig'))
        rows = data['results']
        assert data['total_pages'] == 1 and data['count'] == len(rows) and rows
        seen = set()
        for row in rows:
            assert row['qhcode'] == qhcode
            assert isinstance(row['actual'], (int, float)) and math.isfinite(row['actual'])
            period = period_of(row)
            assert period not in seen
            seen.add(period)
            if mode == 'dated':
                assert row['releasedate'] and isinstance(row['estimates'], (int, float))
                assert math.isfinite(row['estimates'])
                assert datetime.fromisoformat(row['releasedate']) > datetime.fromisoformat(row['date'])
            else:
                assert row['releasedate'] is None and row['estimates'] is None
        captures.append((filename, raw, hashlib.sha256(raw).hexdigest(), metric_id, mode, rows))

    now = datetime.now(timezone.utc).isoformat()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    backup = DB.with_name(f'{DB.name}.before-uk-ppi-employment-import-{stamp}.bak')
    with sqlite3.connect(backup) as destination:
        db.backup(destination)
    archive = ROOT / 'data/user-uk-ppi-employment-exports' / stamp
    archive.mkdir(parents=True)
    report = {
        'database': str(DB), 'backup': str(backup), 'files': [], 'conflicts_preserved': [],
        'policy': 'Dated Output PPI YoY actuals and estimates fill missing first-release and consensus fields. Undated exports are archived without inferring a release vintage or forecast. Employment Change mapping is unresolved because the two existing metrics have different definitions.',
        'vintage_note': 'QHCode dated actuals are used as release actuals; the export alone does not independently certify historic vintages.',
        'timestamp_note': 'QHCode release times have no timezone; preserved as supplied.',
    }
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS user_uk_ppi_employment_export_records (
          source_sha256 TEXT NOT NULL,row_number INTEGER NOT NULL,source_file TEXT NOT NULL,
          qhcode TEXT NOT NULL,metric_id TEXT,reference_period TEXT NOT NULL,
          source_date TEXT NOT NULL,released_at TEXT,actual REAL NOT NULL,
          consensus REAL,raw_json TEXT NOT NULL,imported_at TEXT NOT NULL,
          PRIMARY KEY(source_sha256,row_number))''')
        for filename, raw, digest, metric_id, mode, rows in captures:
            (archive / filename).write_bytes(raw)
            stats = {'file': filename, 'metric_id': metric_id, 'mode': mode,
                     'source_rows': len(rows), 'archived_rows_added': 0,
                     'consensus_filled': 0, 'first_release_filled': 0,
                     'release_records_added': 0, 'conflicts_preserved': 0,
                     'from': min(period_of(r) for r in rows),
                     'through': max(period_of(r) for r in rows)}
            if metric_id:
                metric = db.execute('SELECT region,frequency,unit,transform FROM metrics WHERE id=?',
                                    (metric_id,)).fetchone()
                expected_transform = 'pct_change_yoy' if metric_id.endswith('-yoy') else 'pct_change_mom'
                assert metric and tuple(metric) == ('UK', 'monthly', 'percent', expected_transform)
            for i, row in enumerate(rows):
                period = period_of(row)
                before = db.total_changes
                db.execute('INSERT OR IGNORE INTO user_uk_ppi_employment_export_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                           (digest, i, filename, row['qhcode'], metric_id, period, row['date'],
                            row['releasedate'], row['actual'], row['estimates'], json.dumps(row), now))
                stats['archived_rows_added'] += db.total_changes - before
                if mode != 'dated':
                    continue
                current = db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                     (metric_id, period)).fetchone()
                assert current is not None
                for column, value in (('consensus_value', row['estimates']), ('first_release_value', row['actual'])):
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
                        report['conflicts_preserved'].append({'metric_id': metric_id, 'period': period,
                                                              'column': column, 'existing': current[column],
                                                              'supplied': value})
                        stats['conflicts_preserved'] += 1
                note = (f'User QHCode UK Output PPI YoY export; file={filename}; sha256={digest}; '
                        f'qhcode={row["qhcode"]}; source_date={row["date"]}; timezone unspecified.')
                before = db.total_changes
                db.execute('''INSERT INTO source_release_records(metric_id,reference_period,released_at,value,expected_value,notes)
                  SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM source_release_records WHERE metric_id=?
                  AND reference_period=? AND substr(released_at,1,10)=? AND value=? AND expected_value IS ?)''',
                  (metric_id, period, row['releasedate'], row['actual'], row['estimates'], note,
                   metric_id, period, row['releasedate'][:10], row['actual'], row['estimates']))
                stats['release_records_added'] += db.total_changes - before
            report['files'].append(stats)
        db.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)', ('user_uk_ppi_employment_exports_last_import', now))

    for _, _, digest, metric_id, mode, rows in captures:
        assert db.execute('SELECT COUNT(*) FROM user_uk_ppi_employment_export_records WHERE source_sha256=?',
                          (digest,)).fetchone()[0] == len(rows)
        if mode == 'dated':
            for row in rows:
                saved = db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                   (metric_id, period_of(row))).fetchone()
                assert saved and saved['consensus_value'] is not None and saved['first_release_value'] is not None
    assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    report['verified'] = {mid: dict(db.execute('''SELECT COUNT(*) periods,
      SUM(consensus_value IS NOT NULL) consensus,SUM(first_release_value IS NOT NULL) first_release
      FROM metric_period_values WHERE metric_id=?''', (mid,)).fetchone())
      for mid in ('uk-ppi-input-mom', 'uk-ppi-input-yoy', 'uk-ppi-output-yoy')}
    output = ROOT / 'data/reports' / f'user-uk-ppi-employment-import-{stamp}.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    db.close()
    print(json.dumps({'report': str(output), 'files': report['files'],
                      'verified': report['verified'],
                      'conflicts_preserved': len(report['conflicts_preserved'])}, indent=2))


if __name__ == '__main__':
    main()
