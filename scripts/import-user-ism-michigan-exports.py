"""Backfill ISM releases and archive Michigan long-term expectation releases."""
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data/dashboard-release-history.db'
FILES = {
    'response_1796022177210.json': ('US ISM Manufacturing Index_1M', 'us-ism-manufacturing-pmi', 'index', True),
    'response_1796022194813.json': ('US ISM Services Index_1M', 'us-ism-services-pmi', 'index', True),
    'response_1796022213677.json': ('US ISM Manufacturing Employment_1M', 'us-ism-manufacturing-employment', 'index', True),
    'response_1796022228366.json': ('US ISM Services Employment_1M', 'us-ism-services-employment', 'index', True),
    'response_1796022257135.json': ('US University of Michigan 5-10Y Inflation Expectations_1M', 'us-umich-inflation-exp-5y', 'percent', False),
}


def main():
    now = datetime.now(timezone.utc).isoformat()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    captures = []
    for filename, (code, metric_id, unit, first_release_safe) in FILES.items():
        raw = (Path.home() / 'Downloads' / filename).read_bytes()
        data = json.loads(raw.decode('utf-8-sig'))
        assert data['total_pages'] == 1 and data['count'] == len(data['results']) and data['results']
        unique = {}
        for row in data['results']:
            assert row['qhcode'] == code and row['releasedate']
            assert isinstance(row['actual'], (int, float)) and math.isfinite(row['actual'])
            assert row['estimates'] is None or isinstance(row['estimates'], (int, float)) and math.isfinite(row['estimates'])
            datetime.fromisoformat(row['releasedate'])
            period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
            previous = unique.get(period)
            if previous is None:
                unique[period] = row
            else:
                assert (previous['actual'],previous['estimates'],previous['releasedate']) == (row['actual'],row['estimates'],row['releasedate'])
        captures.append((filename,raw,hashlib.sha256(raw).hexdigest(),metric_id,unit,first_release_safe,data['results'],unique))

    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    backup = DB.with_name(f'{DB.name}.before-ism-michigan-import-{stamp}.bak')
    with sqlite3.connect(backup) as target:
        db.backup(target)
    archive = ROOT / 'data/user-release-exports' / stamp
    archive.mkdir(parents=True)
    report = {
        'database': str(DB), 'backup': str(backup), 'files': [], 'conflicts': [],
        'policy': 'ISM dated actuals fill first release and estimates fill consensus. Michigan 5–10Y dated actuals are archived as release records; first release is filled only from an earlier, explicitly preliminary official source record.',
        'timestamp_note': 'QHCode release timestamps have no timezone and are preserved as supplied.',
    }
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS user_release_export_records (
          source_sha256 TEXT NOT NULL,row_number INTEGER NOT NULL,source_file TEXT NOT NULL,
          qhcode TEXT NOT NULL,metric_id TEXT NOT NULL,reference_period TEXT NOT NULL,
          source_date TEXT NOT NULL,released_at TEXT NOT NULL,actual REAL NOT NULL,
          consensus REAL,raw_json TEXT NOT NULL,imported_at TEXT NOT NULL,
          PRIMARY KEY(source_sha256,row_number))''')
        for filename,raw,digest,metric_id,unit,first_release_safe,rows,unique in captures:
            (archive / filename).write_bytes(raw)
            metric = db.execute('SELECT region,unit,frequency FROM metrics WHERE id=?',(metric_id,)).fetchone()
            assert metric and (metric['region'],metric['unit'],metric['frequency']) == ('US',unit,'monthly')
            stats = {'file':filename,'metric_id':metric_id,'source_rows':len(rows),'unique_periods':len(unique),
                     'archived_rows_added':0,'periods_added':0,'consensus_filled':0,'first_release_filled':0,
                     'official_preliminary_first_release_filled':0,'release_records_added':0,'conflicts':0,
                     'from':min(unique),'through':max(unique)}
            for i,row in enumerate(rows):
                period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
                before = db.total_changes
                db.execute('INSERT OR IGNORE INTO user_release_export_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                           (digest,i,filename,row['qhcode'],metric_id,period,row['date'],row['releasedate'],
                            row['actual'],row['estimates'],json.dumps(row),now))
                stats['archived_rows_added'] += db.total_changes-before
            for period,row in unique.items():
                current = db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                     (metric_id,period)).fetchone()
                if current is None:
                    db.execute('INSERT INTO metric_period_values(metric_id,reference_period) VALUES (?,?)',(metric_id,period))
                    stats['periods_added'] += 1
                    current = db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                         (metric_id,period)).fetchone()
                if row['estimates'] is not None:
                    if current['consensus_value'] is None:
                        db.execute('''UPDATE metric_period_values SET consensus_value=?,consensus_source=?,consensus_captured_at=?
                          WHERE metric_id=? AND reference_period=?''',
                          (row['estimates'],'user-qhcode-export',now,metric_id,period))
                        stats['consensus_filled'] += 1
                    elif abs(current['consensus_value']-row['estimates']) > 1e-9:
                        report['conflicts'].append({'metric_id':metric_id,'period':period,'column':'consensus_value',
                                                    'existing':current['consensus_value'],'supplied':row['estimates']})
                        stats['conflicts'] += 1
                if first_release_safe:
                    assert datetime.fromisoformat(row['releasedate']) > datetime.fromisoformat(row['date'])
                    if current['first_release_value'] is None:
                        db.execute('''UPDATE metric_period_values SET first_release_value=?,first_release_at=?
                          WHERE metric_id=? AND reference_period=?''',
                          (row['actual'],row['releasedate'],metric_id,period))
                        stats['first_release_filled'] += 1
                    elif abs(current['first_release_value']-row['actual']) > 1e-9:
                        report['conflicts'].append({'metric_id':metric_id,'period':period,'column':'first_release_value',
                                                    'existing':current['first_release_value'],'supplied':row['actual']})
                        stats['conflicts'] += 1
                else:
                    preliminary = db.execute('''SELECT value,released_at FROM source_release_records WHERE metric_id=?
                      AND reference_period=? AND (notes LIKE '%release-stage:flash%' OR notes LIKE '%preliminary%')
                      ORDER BY released_at LIMIT 1''',(metric_id,period)).fetchone()
                    if preliminary and current['first_release_value'] is None:
                        db.execute('''UPDATE metric_period_values SET first_release_value=?,first_release_at=?
                          WHERE metric_id=? AND reference_period=?''',
                          (preliminary['value'],preliminary['released_at'],metric_id,period))
                        stats['official_preliminary_first_release_filled'] += 1
                note = (f'User QHCode export; file={filename}; sha256={digest}; source_date={row["date"]}; '
                        f'qhcode={row["qhcode"]}; timezone unspecified; '
                        + ('actual interpreted as ISM release actual.' if first_release_safe else 'Michigan release stage not certified; not used as first release.'))
                before = db.total_changes
                db.execute('''INSERT INTO source_release_records(metric_id,reference_period,released_at,value,expected_value,notes)
                  SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM source_release_records WHERE metric_id=?
                  AND reference_period=? AND substr(released_at,1,19)=? AND value=? AND expected_value IS ?)''',
                  (metric_id,period,row['releasedate'],row['actual'],row['estimates'],note,
                   metric_id,period,row['releasedate'],row['actual'],row['estimates']))
                stats['release_records_added'] += db.total_changes-before
            if first_release_safe:
                db.execute('''UPDATE metrics SET earliest_available=(SELECT MIN(reference_period) FROM metric_period_values WHERE metric_id=?),
                  observation_count=(SELECT COUNT(*) FROM metric_period_values WHERE metric_id=?),last_ingested_at=? WHERE id=?''',
                  (metric_id,metric_id,now,metric_id))
            report['files'].append(stats)
        db.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)',('user_ism_michigan_last_import',now))
    for _,_,digest,metric_id,_,first_release_safe,rows,unique in captures:
        assert db.execute('SELECT COUNT(*) FROM user_release_export_records WHERE source_sha256=?',(digest,)).fetchone()[0] == len(rows)
        for period,row in unique.items():
            saved = db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                               (metric_id,period)).fetchone()
            assert saved and (row['estimates'] is None or saved['consensus_value'] is not None)
            assert not first_release_safe or saved['first_release_value'] is not None
    report['verified'] = {mid:dict(db.execute('''SELECT COUNT(*) periods,SUM(consensus_value IS NOT NULL) consensus,
      SUM(first_release_value IS NOT NULL) first_release FROM metric_period_values WHERE metric_id=?''',(mid,)).fetchone())
                          for mid in (x[1] for x in FILES.values())}
    db.close()
    output = ROOT / 'data/reports' / f'user-ism-michigan-import-{stamp}.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'report':str(output),**{k:v for k,v in report.items() if k!='conflicts'}},indent=2))


if __name__ == '__main__':
    main()
