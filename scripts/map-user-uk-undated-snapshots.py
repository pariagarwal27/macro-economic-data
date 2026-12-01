"""Map the three previously archived, undated UK exports into queryable DB series."""
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data/dashboard-release-history.db'
FILES = {
    'response_1796025721442.json': ('UK Employment Change SA_1M', 'uk-lfs-employment-change-3m3m', 'employment'),
    'response_1796025773478.json': ('UK PPI Input Prices YoY NSA_1M', 'uk-ppi-input-yoy', 'percent'),
    'response_1796025762662.json': ('UK PPI Input Prices MoM NSA_1M', 'uk-ppi-input-mom', 'percent'),
}


def month_before(source_date):
    first = datetime.fromisoformat(source_date).replace(day=1)
    return (first - timedelta(days=1)).strftime('%Y-%m-01')


def period_of(row, kind):
    return month_before(row['date']) if kind == 'employment' else datetime.fromisoformat(row['date']).strftime('%Y-%m-01')


def main():
    captures = []
    for filename, (code, mid, kind) in FILES.items():
        raw = (Path.home() / 'Downloads' / filename).read_bytes()
        data = json.loads(raw.decode('utf-8-sig'))
        rows = data['results']
        assert data['total_pages'] == 1 and data['count'] == len(rows) and rows
        periods = set()
        for row in rows:
            assert row['qhcode'] == code and row['releasedate'] is None and row['estimates'] is None
            assert isinstance(row['actual'], (int, float)) and math.isfinite(row['actual'])
            period = period_of(row, kind)
            assert period not in periods
            periods.add(period)
        captures.append((filename, raw, hashlib.sha256(raw).hexdigest(), mid, kind, rows))

    now = datetime.now(timezone.utc).isoformat()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    backup = DB.with_name(f'{DB.name}.before-uk-undated-mapping-{stamp}.bak')
    with sqlite3.connect(backup) as destination:
        db.backup(destination)
    report = {
        'database': str(DB), 'backup': str(backup), 'files': [],
        'employment_mapping': 'QHCode source month is one month after ONS MGRZ observation month. Values are 3-month differences in persons, converted to thousands. This is distinct from the existing one-month LFS and PAYE employment-change metrics.',
        'ppi_mapping': 'Undated QHCode Input PPI actuals are stored as source snapshots against the matching metric and month. The more precise ONS revised values remain intact; forecasts and dated first releases cannot be inferred.',
        'release_note': 'These three exports have no forecast or releasedate fields. No consensus or first-release values are created from them.',
    }
    with db:
        db.execute('''INSERT OR IGNORE INTO metrics(
          id,region,category,subcategory,name,short_name,description,source,series_id,
          transform,frequency,unit,importance,official_url,docs_url,release_name)
          SELECT ?,region,category,subcategory,?,?,?,source,series_id,
          'diff_3m',frequency,unit,'supporting',official_url,docs_url,release_name
          FROM metrics WHERE id='uk-lfs-employment-change' ''',
          ('uk-lfs-employment-change-3m3m', 'UK Employment Change (3-month change)',
           'Employment 3m Change',
           'Change in the seasonally adjusted ONS LFS three-month employment estimate from three months earlier, ages 16 and over, in thousands. QHCode labels each value one month after its ending observation month.'))
        metric = db.execute('SELECT region,series_id,transform,unit FROM metrics WHERE id=?',
                            ('uk-lfs-employment-change-3m3m',)).fetchone()
        assert metric and tuple(metric) == ('UK', 'MGRZ', 'diff_3m', 'thousands')
        db.execute('''CREATE TABLE IF NOT EXISTS user_uk_source_snapshot_values (
          source_sha256 TEXT NOT NULL,row_number INTEGER NOT NULL,source_file TEXT NOT NULL,
          qhcode TEXT NOT NULL,metric_id TEXT NOT NULL,reference_period TEXT NOT NULL,
          source_date TEXT NOT NULL,source_actual REAL NOT NULL,normalized_value REAL NOT NULL,
          imported_at TEXT NOT NULL,PRIMARY KEY(source_sha256,row_number))''')
        for filename, raw, digest, mid, kind, rows in captures:
            stats = {'file': filename, 'metric_id': mid, 'source_rows': len(rows),
                     'snapshot_rows_added': 0, 'periods_added': 0,
                     'latest_values_added': 0, 'existing_official_values_preserved': 0,
                     'from': min(period_of(r, kind) for r in rows),
                     'through': max(period_of(r, kind) for r in rows)}
            if kind != 'employment':
                metric = db.execute('SELECT region,series_id,unit,transform FROM metrics WHERE id=?', (mid,)).fetchone()
                expected = ('UK', 'GHIP', 'percent', 'pct_change_yoy' if mid.endswith('-yoy') else 'pct_change_mom')
                assert metric and tuple(metric) == expected
            for i, row in enumerate(rows):
                period = period_of(row, kind)
                value = row['actual'] / 1000 if kind == 'employment' else row['actual']
                before = db.total_changes
                db.execute('INSERT OR IGNORE INTO user_uk_source_snapshot_values VALUES (?,?,?,?,?,?,?,?,?,?)',
                           (digest, i, filename, row['qhcode'], mid, period, row['date'], row['actual'], value, now))
                stats['snapshot_rows_added'] += db.total_changes - before
                current = db.execute('SELECT revised_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                     (mid, period)).fetchone()
                if current is None:
                    assert kind == 'employment'
                    db.execute('INSERT INTO metric_period_values(metric_id,reference_period) VALUES (?,?)', (mid, period))
                    stats['periods_added'] += 1
                    current = db.execute('SELECT revised_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                         (mid, period)).fetchone()
                if current['revised_value'] is None:
                    db.execute('''UPDATE metric_period_values SET revised_value=?
                      WHERE metric_id=? AND reference_period=?''', (value, mid, period))
                    stats['latest_values_added'] += 1
                else:
                    stats['existing_official_values_preserved'] += 1
            report['files'].append(stats)
        db.execute('''UPDATE user_uk_ppi_employment_export_records
          SET metric_id='uk-lfs-employment-change-3m3m',
              reference_period=(SELECT s.reference_period FROM user_uk_source_snapshot_values s
                WHERE s.source_sha256=user_uk_ppi_employment_export_records.source_sha256
                AND s.row_number=user_uk_ppi_employment_export_records.row_number)
          WHERE source_file='response_1796025721442.json' AND metric_id IS NULL''')
        report['raw_employment_rows_mapped'] = db.execute('''SELECT COUNT(*)
          FROM user_uk_ppi_employment_export_records
          WHERE source_file='response_1796025721442.json'
          AND metric_id='uk-lfs-employment-change-3m3m' ''').fetchone()[0]
        assert report['raw_employment_rows_mapped'] == 321
        db.execute('''UPDATE metrics SET earliest_available=(SELECT MIN(reference_period) FROM metric_period_values
          WHERE metric_id=metrics.id),observation_count=(SELECT COUNT(*) FROM metric_period_values
          WHERE metric_id=metrics.id),last_ingested_at=? WHERE id=?''',
          (now, 'uk-lfs-employment-change-3m3m'))
        db.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)', ('user_uk_undated_snapshot_mapping_last_import', now))

    for _, _, digest, mid, kind, rows in captures:
        assert db.execute('SELECT COUNT(*) FROM user_uk_source_snapshot_values WHERE source_sha256=?',
                          (digest,)).fetchone()[0] == len(rows)
        if kind == 'employment':
            assert db.execute('SELECT COUNT(*) FROM metric_period_values WHERE metric_id=? AND revised_value IS NOT NULL',
                              (mid,)).fetchone()[0] == len(rows)
    assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    report['verified'] = {mid: dict(db.execute('''SELECT COUNT(*) periods,
      SUM(revised_value IS NOT NULL) latest,SUM(consensus_value IS NOT NULL) consensus,
      SUM(first_release_value IS NOT NULL) first_release
      FROM metric_period_values WHERE metric_id=?''', (mid,)).fetchone())
      for _, _, _, mid, _, _ in captures}
    output = ROOT / 'data/reports' / f'user-uk-undated-snapshot-mapping-{stamp}.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    db.close()
    print(json.dumps({'report': str(output), 'files': report['files'],
                      'raw_employment_rows_mapped': report['raw_employment_rows_mapped'],
                      'verified': report['verified']}, indent=2))


if __name__ == '__main__':
    main()
