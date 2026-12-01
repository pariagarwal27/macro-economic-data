"""Import dated AHE and total-compensation ECI rate exports with raw provenance."""
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data/dashboard-release-history.db'
FILES = {
    'response_1796021135870.json': ('US Average Hourly Earnings MoM_1M', 'us-ahe-mom', 'monthly'),
    'response_1796021163848.json': ('US Employment Cost Index QoQ SA_1Q', 'us-eci-total-qoq', 'quarterly'),
}


def period_for(row, frequency):
    date = datetime.fromisoformat(row['date'])
    if frequency == 'monthly':
        return date.strftime('%Y-%m-01')
    assert date.month in (3, 6, 9, 12)
    return f'{date.year:04d}-{date.month - 2:02d}-01'


def main():
    now = datetime.now(timezone.utc).isoformat()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    captures = []
    for filename, (code, metric_id, frequency) in FILES.items():
        raw = (Path.home() / 'Downloads' / filename).read_bytes()
        data = json.loads(raw.decode('utf-8-sig'))
        assert data['total_pages'] == 1 and data['count'] == len(data['results'])
        assert data['results']
        unique = {}
        for row in data['results']:
            assert row['qhcode'] == code
            assert row['releasedate'] and isinstance(row['actual'], (int, float)) and math.isfinite(row['actual'])
            assert row['estimates'] is None or isinstance(row['estimates'], (int, float)) and math.isfinite(row['estimates'])
            period = period_for(row, frequency)
            assert datetime.fromisoformat(row['releasedate']) > datetime.fromisoformat(row['date'])
            previous = unique.get(period)
            if previous is not None:
                assert (row['actual'], row['estimates'], row['releasedate']) == (previous['actual'], previous['estimates'], previous['releasedate'])
            else:
                unique[period] = row
        captures.append((filename, raw, hashlib.sha256(raw).hexdigest(), metric_id, frequency, data['results'], unique))

    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    backup = DB.with_name(f'{DB.name}.before-ahe-eci-import-{stamp}.bak')
    with sqlite3.connect(backup) as target:
        db.backup(target)
    archive = ROOT / 'data/user-release-exports' / stamp
    archive.mkdir(parents=True)
    report = {
        'database': str(DB), 'backup': str(backup), 'files': [], 'conflicts': [],
        'source_note': 'Dated QHCode actuals are treated as release actuals, consistent with previous QHCode imports; the export does not independently certify original vintages.',
        'timestamp_note': 'Source release timestamps have no timezone and are preserved exactly.',
    }
    with db:
        db.execute('''INSERT OR IGNORE INTO metrics
          (id,region,category,subcategory,name,short_name,description,source,series_id,
           transform,frequency,unit,importance,official_url,docs_url,release_name)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
          ('us-eci-total-qoq','US','inflation','labor_costs','Employment Cost Index — Total Compensation QoQ',
           'ECI Total QoQ','Quarter-over-quarter percent change in seasonally adjusted total compensation for civilian workers.',
           'fred','ECIALLCIV','pct_change','quarterly','percent','critical','https://www.bls.gov/eci',
           'https://www.bls.gov/news.release/eci.nr0.htm','Employment Cost Index'))
        db.execute('''CREATE TABLE IF NOT EXISTS user_release_export_records (
          source_sha256 TEXT NOT NULL,row_number INTEGER NOT NULL,source_file TEXT NOT NULL,
          qhcode TEXT NOT NULL,metric_id TEXT NOT NULL,reference_period TEXT NOT NULL,
          source_date TEXT NOT NULL,released_at TEXT NOT NULL,actual REAL NOT NULL,
          consensus REAL,raw_json TEXT NOT NULL,imported_at TEXT NOT NULL,
          PRIMARY KEY(source_sha256,row_number))''')
        for filename, raw, digest, metric_id, frequency, rows, unique in captures:
            (archive / filename).write_bytes(raw)
            metric = db.execute('SELECT region,unit,frequency,transform FROM metrics WHERE id=?',(metric_id,)).fetchone()
            assert metric and metric['region']=='US' and metric['unit']=='percent' and metric['frequency']==frequency
            assert metric['transform'] in ('pct_change_mom','pct_change')
            stats = {'file': filename, 'metric_id': metric_id, 'source_rows': len(rows),
                     'unique_periods': len(unique), 'archived_rows_added': 0, 'periods_added': 0,
                     'consensus_filled': 0, 'first_release_filled': 0, 'release_records_added': 0,
                     'conflicts': 0, 'from': min(unique), 'through': max(unique)}
            for i, row in enumerate(rows):
                period = period_for(row, frequency)
                before = db.total_changes
                db.execute('INSERT OR IGNORE INTO user_release_export_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                           (digest,i,filename,row['qhcode'],metric_id,period,row['date'],row['releasedate'],
                            row['actual'],row['estimates'],json.dumps(row),now))
                stats['archived_rows_added'] += db.total_changes-before
            for period, row in unique.items():
                current = db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                     (metric_id,period)).fetchone()
                if current is None:
                    db.execute('INSERT INTO metric_period_values(metric_id,reference_period) VALUES (?,?)',(metric_id,period))
                    stats['periods_added'] += 1
                    current = db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                         (metric_id,period)).fetchone()
                for column, value in (('consensus_value',row['estimates']),('first_release_value',row['actual'])):
                    if value is None:
                        continue
                    if current[column] is None:
                        if column == 'consensus_value':
                            db.execute('''UPDATE metric_period_values SET consensus_value=?,consensus_source=?,consensus_captured_at=?
                              WHERE metric_id=? AND reference_period=?''',(value,'user-qhcode-export',now,metric_id,period))
                            stats['consensus_filled'] += 1
                        else:
                            db.execute('''UPDATE metric_period_values SET first_release_value=?,first_release_at=?
                              WHERE metric_id=? AND reference_period=?''',(value,row['releasedate'],metric_id,period))
                            stats['first_release_filled'] += 1
                    elif abs(current[column]-value)>1e-9:
                        report['conflicts'].append({'metric_id':metric_id,'period':period,'column':column,
                                                    'existing':current[column],'supplied':value})
                        stats['conflicts'] += 1
                note = (f'User QHCode export; file={filename}; sha256={digest}; source_date={row["date"]}; '
                        f'qhcode={row["qhcode"]}; timezone unspecified; actual interpreted as release actual.')
                before = db.total_changes
                db.execute('''INSERT INTO source_release_records(metric_id,reference_period,released_at,value,expected_value,notes)
                  SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM source_release_records WHERE metric_id=?
                  AND reference_period=? AND substr(released_at,1,19)=? AND value=? AND expected_value IS ?)''',
                  (metric_id,period,row['releasedate'],row['actual'],row['estimates'],note,
                   metric_id,period,row['releasedate'],row['actual'],row['estimates']))
                stats['release_records_added'] += db.total_changes-before
            if metric_id == 'us-eci-total-qoq':
                db.execute('''UPDATE metrics SET earliest_available=(SELECT MIN(reference_period) FROM metric_period_values WHERE metric_id=?),
                  observation_count=(SELECT COUNT(*) FROM metric_period_values WHERE metric_id=?),last_ingested_at=? WHERE id=?''',
                  (metric_id,metric_id,now,metric_id))
            report['files'].append(stats)
        db.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)',('user_ahe_eci_last_import',now))
    for _, raw, digest, metric_id, _, _, unique in captures:
        assert db.execute('SELECT COUNT(*) FROM user_release_export_records WHERE source_sha256=?',(digest,)).fetchone()[0] == next(len(rows) for _, r, d, m, _, rows, _ in captures if d==digest)
        for period, row in unique.items():
            saved = db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                               (metric_id,period)).fetchone()
            assert saved['first_release_value'] is not None
            assert row['estimates'] is None or saved['consensus_value'] is not None
    report['verified'] = {mid: dict(db.execute('''SELECT COUNT(*) periods,SUM(consensus_value IS NOT NULL) consensus,
      SUM(first_release_value IS NOT NULL) first_release FROM metric_period_values WHERE metric_id=?''',(mid,)).fetchone())
                          for mid in ('us-ahe-mom','us-eci-total-qoq')}
    db.close()
    output = ROOT / 'data/reports' / f'user-ahe-eci-import-{stamp}.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'report':str(output),**{k:v for k,v in report.items() if k!='conflicts'}},indent=2))


if __name__ == '__main__':
    main()
