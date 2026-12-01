"""Backfill UK headline and ex-fuel retail release fields from QHCode exports."""
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data/dashboard-release-history.db'
FILES = {
    'response_1796024655020.json': ('UK Retail Sales YoY_1M', ('uk-retail-sales-total-yoy',)),
    'response_1796024643855.json': ('UK Retail Sales YoY (Pr)_1M', ('uk-retail-sales-ex-fuel-yoy',)),
    'response_1796024629639.json': ('UK Retail Sales MoM (Pr)_1M', ('uk-retail-sales-ex-fuel',)),
    'response_1796024612846.json': ('UK Retail Sales MoM_1M', ('uk-retail-sales-mom','uk-retail-sales-total-ex-fuel')),
}


def main():
    captures=[]
    for filename,(code,targets) in FILES.items():
        raw=(Path.home()/'Downloads'/filename).read_bytes()
        data=json.loads(raw.decode('utf-8-sig'))
        rows=data['results']
        assert data['total_pages']==1 and data['count']==len(rows) and rows
        unique={}
        for row in rows:
            assert row['qhcode']==code and row['releasedate']
            assert isinstance(row['actual'],(int,float)) and math.isfinite(row['actual'])
            assert isinstance(row['estimates'],(int,float)) and math.isfinite(row['estimates'])
            date=datetime.fromisoformat(row['date'])
            released=datetime.fromisoformat(row['releasedate'])
            assert released > date
            period=date.strftime('%Y-%m-01')
            previous=unique.get(period)
            if previous:
                assert (previous['actual'],previous['estimates'],previous['releasedate'][:10]) == (
                    row['actual'],row['estimates'],row['releasedate'][:10])
            else:
                unique[period]=row
        captures.append((filename,raw,hashlib.sha256(raw).hexdigest(),targets,rows,unique))

    now=datetime.now(timezone.utc).isoformat()
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    db=sqlite3.connect(DB)
    db.row_factory=sqlite3.Row
    backup=DB.with_name(f'{DB.name}.before-uk-retail-import-{stamp}.bak')
    with sqlite3.connect(backup) as target:
        db.backup(target)
    archive=ROOT/'data/user-uk-retail-exports'/stamp
    archive.mkdir(parents=True)
    report={
        'database':str(DB),'backup':str(backup),'files':[],'conflicts':[],
        'mapping_note':'The regular QHCode series match ONS headline volume rates; the (Pr) series match ONS ex-fuel volume rates. (Pr) is not treated as a release stage.',
        'timestamp_note':'QHCode release times have no timezone; preserved as supplied without inventing an offset.',
        'first_release_note':'Dated QHCode actuals are interpreted as release actuals. The export alone does not independently certify historic vintages.',
    }
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS user_uk_retail_export_records (
          source_sha256 TEXT NOT NULL,row_number INTEGER NOT NULL,source_file TEXT NOT NULL,
          qhcode TEXT NOT NULL,metric_ids TEXT NOT NULL,reference_period TEXT NOT NULL,
          source_date TEXT NOT NULL,released_at TEXT NOT NULL,actual REAL NOT NULL,
          consensus REAL NOT NULL,raw_json TEXT NOT NULL,imported_at TEXT NOT NULL,
          PRIMARY KEY(source_sha256,row_number))''')
        for filename,raw,digest,targets,rows,unique in captures:
            (archive/filename).write_bytes(raw)
            stats={'file':filename,'targets':list(targets),'source_rows':len(rows),
                   'unique_periods':len(unique),'archived_rows_added':0,'periods_added':0,
                   'consensus_filled':0,'first_release_filled':0,'release_records_added':0,
                   'conflicts':0,'from':min(unique),'through':max(unique)}
            for mid in targets:
                metric=db.execute('SELECT region,unit,frequency,transform FROM metrics WHERE id=?',(mid,)).fetchone()
                assert metric and tuple(metric)==('UK','percent','monthly','published_rate')
            for i,row in enumerate(rows):
                period=datetime.fromisoformat(row['date']).strftime('%Y-%m-01')
                before=db.total_changes
                db.execute('INSERT OR IGNORE INTO user_uk_retail_export_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                           (digest,i,filename,row['qhcode'],json.dumps(targets),period,row['date'],
                            row['releasedate'],row['actual'],row['estimates'],json.dumps(row),now))
                stats['archived_rows_added']+=db.total_changes-before
            for mid in targets:
                for period,row in unique.items():
                    current=db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                       (mid,period)).fetchone()
                    if current is None:
                        db.execute('INSERT INTO metric_period_values(metric_id,reference_period) VALUES (?,?)',(mid,period))
                        stats['periods_added']+=1
                        current=db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                           (mid,period)).fetchone()
                    for column,value in (('consensus_value',row['estimates']),('first_release_value',row['actual'])):
                        if current[column] is None:
                            if column=='consensus_value':
                                db.execute('''UPDATE metric_period_values SET consensus_value=?,consensus_source=?,consensus_captured_at=?
                                  WHERE metric_id=? AND reference_period=?''',
                                  (value,'user-qhcode-export',now,mid,period))
                                stats['consensus_filled']+=1
                            else:
                                db.execute('''UPDATE metric_period_values SET first_release_value=?,first_release_at=?
                                  WHERE metric_id=? AND reference_period=?''',
                                  (value,row['releasedate'],mid,period))
                                stats['first_release_filled']+=1
                        elif abs(current[column]-value)>1e-9:
                            report['conflicts'].append({'metric_id':mid,'period':period,'column':column,
                                                        'existing':current[column],'supplied':value})
                            stats['conflicts']+=1
                    note=(f'User QHCode UK retail export; file={filename}; sha256={digest}; '
                          f'qhcode={row["qhcode"]}; source_date={row["date"]}; timezone unspecified.')
                    before=db.total_changes
                    db.execute('''INSERT INTO source_release_records(metric_id,reference_period,released_at,value,expected_value,notes)
                      SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM source_release_records WHERE metric_id=?
                      AND reference_period=? AND substr(released_at,1,10)=? AND value=? AND expected_value IS ?)''',
                      (mid,period,row['releasedate'],row['actual'],row['estimates'],note,
                       mid,period,row['releasedate'][:10],row['actual'],row['estimates']))
                    stats['release_records_added']+=db.total_changes-before
            report['files'].append(stats)
        db.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)',('user_uk_retail_last_import',now))
    for _,_,digest,targets,rows,unique in captures:
        assert db.execute('SELECT COUNT(*) FROM user_uk_retail_export_records WHERE source_sha256=?',(digest,)).fetchone()[0]==len(rows)
        for mid in targets:
            for period in unique:
                saved=db.execute('SELECT consensus_value,first_release_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',
                                 (mid,period)).fetchone()
                assert saved and saved['consensus_value'] is not None and saved['first_release_value'] is not None
    assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    mids=sorted({mid for _,_,_,targets,_,_ in captures for mid in targets})
    report['verified']={mid:dict(db.execute('''SELECT COUNT(*) periods,SUM(consensus_value IS NOT NULL) consensus,
      SUM(first_release_value IS NOT NULL) first_release FROM metric_period_values WHERE metric_id=?''',(mid,)).fetchone())
      for mid in mids}
    db.close()
    output=ROOT/'data/reports'/f'user-uk-retail-import-{stamp}.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'report':str(output),**{k:v for k,v in report.items() if k!='conflicts'}},indent=2))


if __name__=='__main__':
    main()
