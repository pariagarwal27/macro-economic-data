"""Backfill Michigan 1Y preliminary vintages without inventing release times."""
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data/dashboard-release-history.db'
METRIC_ID = 'us-umich-inflation-exp-1y'
FILES = {
    'response_1796022407447.json': ('US University of Michigan 1Y Inflation Expectations_1M', 'final'),
    'response_1796022443738.json': ('US 1Y Inflation Expectations Prelim NSA_1M', 'preliminary'),
}


def main():
    now = datetime.now(timezone.utc).isoformat()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    captures = []
    for filename, (code, stage) in FILES.items():
        raw = (Path.home() / 'Downloads' / filename).read_bytes()
        data = json.loads(raw.decode('utf-8-sig'))
        assert data['count'] == len(data['results']) and data['total_pages'] == 1 and data['results']
        seen = set()
        for row in data['results']:
            assert row['qhcode'] == code
            assert isinstance(row['actual'], (int, float)) and math.isfinite(row['actual'])
            assert row['estimates'] is None or isinstance(row['estimates'], (int, float)) and math.isfinite(row['estimates'])
            assert (row['releasedate'] is None) == (stage == 'preliminary')
            if stage == 'preliminary':
                assert row['estimates'] is None
            else:
                datetime.fromisoformat(row['releasedate'])
            period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
            assert period not in seen
            seen.add(period)
        captures.append((filename,raw,hashlib.sha256(raw).hexdigest(),stage,data['results']))

    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    metric = db.execute('SELECT region,unit,frequency FROM metrics WHERE id=?',(METRIC_ID,)).fetchone()
    assert metric and tuple(metric) == ('US','percent','monthly')
    backup = DB.with_name(f'{DB.name}.before-umich-1y-import-{stamp}.bak')
    with sqlite3.connect(backup) as target:
        db.backup(target)
    archive = ROOT / 'data/user-release-exports' / stamp
    archive.mkdir(parents=True)
    report = {
        'database':str(DB),'backup':str(backup),'files':[],'conflicts':[],
        'policy':'Preliminary-stage actuals fill missing first_release_value; no release time inferred. Dated final actuals are stored as release records, not first releases. Final estimates fill missing consensus only.',
    }
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS user_umich_export_records (
          source_sha256 TEXT NOT NULL,row_number INTEGER NOT NULL,source_file TEXT NOT NULL,
          stage TEXT NOT NULL,qhcode TEXT NOT NULL,metric_id TEXT NOT NULL,
          reference_period TEXT NOT NULL,source_date TEXT NOT NULL,released_at TEXT,
          actual REAL NOT NULL,consensus REAL,raw_json TEXT NOT NULL,imported_at TEXT NOT NULL,
          PRIMARY KEY(source_sha256,row_number))''')
        for filename,raw,digest,stage,rows in captures:
            (archive / filename).write_bytes(raw)
            stats={'file':filename,'stage':stage,'source_rows':len(rows),'archived_rows_added':0,
                   'periods_added':0,'consensus_filled':0,'first_release_filled':0,
                   'first_release_times_filled_from_official':0,'release_records_added':0,
                   'conflicts':0,'from':min(r['date'][:7] for r in rows),
                   'through':max(r['date'][:7] for r in rows)}
            for i,row in enumerate(rows):
                period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
                before = db.total_changes
                db.execute('INSERT OR IGNORE INTO user_umich_export_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                           (digest,i,filename,stage,row['qhcode'],METRIC_ID,period,row['date'],
                            row['releasedate'],row['actual'],row['estimates'],json.dumps(row),now))
                stats['archived_rows_added'] += db.total_changes-before
                current = db.execute('SELECT consensus_value,first_release_value,first_release_at FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                     (METRIC_ID,period)).fetchone()
                if current is None:
                    db.execute('INSERT INTO metric_period_values(metric_id,reference_period) VALUES (?,?)',(METRIC_ID,period))
                    stats['periods_added'] += 1
                    current = db.execute('SELECT consensus_value,first_release_value,first_release_at FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                         (METRIC_ID,period)).fetchone()
                if stage == 'preliminary':
                    if current['first_release_value'] is None:
                        official = db.execute('''SELECT released_at,value FROM source_release_records WHERE metric_id=?
                          AND reference_period=? AND (notes LIKE '%release-stage:flash%' OR notes LIKE '%preliminary%')
                          ORDER BY released_at LIMIT 1''',(METRIC_ID,period)).fetchone()
                        released_at = official['released_at'] if official and abs(official['value']-row['actual'])<=1e-9 else None
                        db.execute('''UPDATE metric_period_values SET first_release_value=?,first_release_at=?
                          WHERE metric_id=? AND reference_period=?''',(row['actual'],released_at,METRIC_ID,period))
                        stats['first_release_filled'] += 1
                        stats['first_release_times_filled_from_official'] += released_at is not None
                    elif abs(current['first_release_value']-row['actual'])>1e-9:
                        report['conflicts'].append({'period':period,'column':'first_release_value',
                                                    'existing':current['first_release_value'],'supplied':row['actual']})
                        stats['conflicts'] += 1
                else:
                    if row['estimates'] is not None:
                        if current['consensus_value'] is None:
                            db.execute('''UPDATE metric_period_values SET consensus_value=?,consensus_source=?,consensus_captured_at=?
                              WHERE metric_id=? AND reference_period=?''',
                              (row['estimates'],'user-qhcode-export',now,METRIC_ID,period))
                            stats['consensus_filled'] += 1
                        elif abs(current['consensus_value']-row['estimates'])>1e-9:
                            report['conflicts'].append({'period':period,'column':'consensus_value',
                                                        'existing':current['consensus_value'],'supplied':row['estimates']})
                            stats['conflicts'] += 1
                    note=(f'[release-stage:final] User QHCode export; file={filename}; sha256={digest}; '
                          f'source_date={row["date"]}; qhcode={row["qhcode"]}; timezone unspecified.')
                    before = db.total_changes
                    db.execute('''INSERT INTO source_release_records(metric_id,reference_period,released_at,value,expected_value,notes)
                      SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM source_release_records WHERE metric_id=?
                      AND reference_period=? AND substr(released_at,1,10)=? AND value=? AND expected_value IS ?)''',
                      (METRIC_ID,period,row['releasedate'],row['actual'],row['estimates'],note,
                       METRIC_ID,period,row['releasedate'][:10],row['actual'],row['estimates']))
                    stats['release_records_added'] += db.total_changes-before
            report['files'].append(stats)
        db.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)',('user_umich_1y_last_import',now))
    for _,_,digest,stage,rows in captures:
        assert db.execute('SELECT COUNT(*) FROM user_umich_export_records WHERE source_sha256=?',(digest,)).fetchone()[0] == len(rows)
        for row in rows:
            period = datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
            saved = db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                               (METRIC_ID,period)).fetchone()
            assert saved and (stage != 'preliminary' or saved['first_release_value'] is not None)
            assert row['estimates'] is None or saved['consensus_value'] is not None
    report['verified'] = dict(db.execute('''SELECT COUNT(*) periods,SUM(consensus_value IS NOT NULL) consensus,
      SUM(first_release_value IS NOT NULL) first_release,SUM(first_release_at IS NOT NULL) first_release_times
      FROM metric_period_values WHERE metric_id=?''',(METRIC_ID,)).fetchone())
    db.close()
    output = ROOT / 'data/reports' / f'user-umich-1y-import-{stamp}.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'report':str(output),**{k:v for k,v in report.items() if k!='conflicts'}},indent=2))


if __name__ == '__main__':
    main()
