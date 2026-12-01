"""Backfill UK PMI consensus and dated release actuals from user QHCode exports."""
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data/dashboard-release-history.db'
FILES = {
    'response_1796025430058.json': ('UK PMI Services_1M', 'uk-sp-global-services-pmi', 'GBPMIS=ECI'),
    'response_1796025420907.json': ('UK PMI Manufacturing_1M', 'uk-sp-global-manufacturing-pmi', 'GBPMIM=ECI'),
    'response_1796025407452.json': ('UK PMI Composite_1M', 'uk-sp-global-composite-pmi', 'GBCPMI=ECI'),
}


def main():
    captures = []
    for filename, (code, metric_id, series_id) in FILES.items():
        raw = (Path.home() / 'Downloads' / filename).read_bytes()
        data = json.loads(raw.decode('utf-8-sig'))
        rows = data['results']
        assert data['total_pages'] == 1 and data['count'] == len(rows) and rows
        periods = set()
        for row in rows:
            assert row['qhcode'] == code and row['releasedate']
            assert isinstance(row['actual'], (int, float)) and math.isfinite(row['actual'])
            assert isinstance(row['estimates'], (int, float)) and math.isfinite(row['estimates'])
            period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
            # Flash PMI can be published before the reference month has ended.
            assert datetime.fromisoformat(row['releasedate']) >= datetime.fromisoformat(period)
            assert period not in periods
            periods.add(period)
        captures.append((filename, raw, hashlib.sha256(raw).hexdigest(), metric_id, series_id, rows))

    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    now = datetime.now(timezone.utc).isoformat()
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    backup = DB.with_name(f'{DB.name}.before-uk-pmi-import-{stamp}.bak')
    with sqlite3.connect(backup) as destination:
        db.backup(destination)
    archive = ROOT / 'data/user-uk-pmi-exports' / stamp
    archive.mkdir(parents=True)
    report = {
        'database': str(DB), 'backup': str(backup), 'files': [], 'conflicts': [],
        'mapping_note': 'QHCode UK PMI monthly releases mapped to corresponding S&P Global PMI metrics.',
        'vintage_note': 'The supplied dated actual is stored as the first actual available in this export. Some rows are flash releases before month-end; the export does not identify release stage or prove an earlier flash release was absent for other months.',
        'timestamp_note': 'Release times have no timezone; preserved as supplied.',
    }
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS user_uk_pmi_export_records (
          source_sha256 TEXT NOT NULL,row_number INTEGER NOT NULL,source_file TEXT NOT NULL,
          qhcode TEXT NOT NULL,metric_id TEXT NOT NULL,reference_period TEXT NOT NULL,
          source_date TEXT NOT NULL,released_at TEXT NOT NULL,actual REAL NOT NULL,
          consensus REAL NOT NULL,raw_json TEXT NOT NULL,imported_at TEXT NOT NULL,
          PRIMARY KEY(source_sha256,row_number))''')
        for filename, raw, digest, metric_id, series_id, rows in captures:
            (archive / filename).write_bytes(raw)
            metric = db.execute('SELECT region,series_id,frequency,unit,transform FROM metrics WHERE id=?',
                                (metric_id,)).fetchone()
            assert metric and tuple(metric) == ('UK', series_id, 'monthly', 'index', 'level')
            stats = {'file': filename, 'metric_id': metric_id, 'source_rows': len(rows),
                     'archived_rows_added': 0, 'periods_added': 0,
                     'consensus_filled': 0, 'first_release_filled': 0,
                     'release_records_added': 0, 'conflicts': 0,
                     'from': min(r['date'][:7] for r in rows),
                     'through': max(r['date'][:7] for r in rows)}
            for i, row in enumerate(rows):
                period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
                before = db.total_changes
                db.execute('INSERT OR IGNORE INTO user_uk_pmi_export_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                           (digest, i, filename, row['qhcode'], metric_id, period, row['date'],
                            row['releasedate'], row['actual'], row['estimates'], json.dumps(row), now))
                stats['archived_rows_added'] += db.total_changes - before
                current = db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                     (metric_id, period)).fetchone()
                if current is None:
                    db.execute('INSERT INTO metric_period_values(metric_id,reference_period) VALUES (?,?)',
                               (metric_id, period))
                    stats['periods_added'] += 1
                    current = db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                         (metric_id, period)).fetchone()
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
                        report['conflicts'].append({'metric_id': metric_id, 'period': period,
                                                    'column': column, 'existing': current[column],
                                                    'supplied': value})
                        stats['conflicts'] += 1
                note = (f'User QHCode UK PMI export; file={filename}; sha256={digest}; '
                        f'qhcode={row["qhcode"]}; source_date={row["date"]}; stage unspecified; timezone unspecified.')
                before = db.total_changes
                db.execute('''INSERT INTO source_release_records(metric_id,reference_period,released_at,value,expected_value,notes)
                  SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM source_release_records WHERE metric_id=?
                  AND reference_period=? AND substr(released_at,1,10)=? AND value=? AND expected_value IS ?)''',
                  (metric_id, period, row['releasedate'], row['actual'], row['estimates'], note,
                   metric_id, period, row['releasedate'][:10], row['actual'], row['estimates']))
                stats['release_records_added'] += db.total_changes - before
            report['files'].append(stats)
        db.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)', ('user_uk_pmi_last_import', now))

    for _, _, digest, metric_id, _, rows in captures:
        assert db.execute('SELECT COUNT(*) FROM user_uk_pmi_export_records WHERE source_sha256=?',
                          (digest,)).fetchone()[0] == len(rows)
        for row in rows:
            period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
            actual = db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                (metric_id, period)).fetchone()
            assert actual and actual['consensus_value'] is not None and actual['first_release_value'] is not None
    assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    report['verified'] = {metric_id: dict(db.execute('''SELECT COUNT(*) periods,
      SUM(consensus_value IS NOT NULL) consensus,SUM(first_release_value IS NOT NULL) first_release
      FROM metric_period_values WHERE metric_id=?''', (metric_id,)).fetchone())
      for _, _, _, metric_id, _, _ in captures}
    output = ROOT / 'data/reports' / f'user-uk-pmi-import-{stamp}.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    db.close()
    print(json.dumps({'report': str(output), 'files': report['files'],
                      'verified': report['verified'], 'conflicts': len(report['conflicts'])}, indent=2))


if __name__ == '__main__':
    main()
