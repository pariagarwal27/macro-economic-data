"""Import dated core PCE exports and reconcile revised values to macro.db."""
import hashlib,json,sqlite3
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
FILES={'response_1796027656541.json':('US PCE Core MoM SA_1M','us-core-pce-mom'),
       'response_1796027675234.json':('US PCE Core YoY SA_1M','us-core-pce-yoy')}
def main():
 captures=[]
 for name,(code,mid) in FILES.items():
  raw=(Path.home()/'Downloads'/name).read_bytes();doc=json.loads(raw.decode('utf-8-sig'));rows=doc['results']
  assert doc['count']==len(rows) and doc['total_pages']==1
  unique={}
  for row in rows:
   assert row['qhcode']==code and row['releasedate'] and isinstance(row['actual'],(int,float))
   p=row['date'][:7]+'-01'
   if p in unique:assert all(row[k]==unique[p][k] for k in ('actual','estimates','releasedate'))
   unique[p]=row
  captures.append((name,raw,hashlib.sha256(raw).hexdigest(),mid,rows,unique))
 now=datetime.now(timezone.utc).isoformat();stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
 path=ROOT/'data/dashboard-release-history.db';db=sqlite3.connect(path);db.row_factory=sqlite3.Row
 macro=sqlite3.connect((ROOT/'data/macro.db').as_uri()+'?mode=ro',uri=True);macro.row_factory=sqlite3.Row
 backup=path.with_name(path.name+f'.before-core-pce-reconcile-{stamp}.bak')
 with sqlite3.connect(backup) as target:db.backup(target)
 archive=ROOT/'data/user-us-core-pce-exports'/stamp;archive.mkdir(parents=True)
 report={'backup':str(backup),'files':[],'conflicts_preserved':[],
  'policy':'Dated QHCode actual and estimate populate missing first-release and consensus fields. Shared-period revised values match macro.db final observations, preserving precision; source raw records retained.'}
 with db:
  db.execute('''CREATE TABLE IF NOT EXISTS user_us_core_pce_export_records(
   source_sha256 TEXT,row_number INTEGER,source_file TEXT,metric_id TEXT,reference_period TEXT,
   raw_json TEXT,imported_at TEXT,PRIMARY KEY(source_sha256,row_number))''')
  for name,raw,digest,mid,rows,unique in captures:
   (archive/name).write_bytes(raw)
   stats={'file':name,'metric_id':mid,'source_rows':len(rows),'unique_periods':len(unique),
    'archive_added':0,'consensus_filled':0,'first_release_filled':0,'revised_reconciled':0,'release_records_added':0}
   for i,row in enumerate(rows):
    before=db.total_changes
    db.execute('INSERT OR IGNORE INTO user_us_core_pce_export_records VALUES (?,?,?,?,?,?,?)',
     (digest,i,name,mid,row['date'][:7]+'-01',json.dumps(row),now))
    stats['archive_added']+=db.total_changes-before
   for p,row in unique.items():
    old=db.execute('select consensus_value,first_release_value from metric_period_values where metric_id=? and reference_period=?',(mid,p)).fetchone()
    assert old is not None
    if row['estimates'] is not None:
     if old['consensus_value'] is None:
      db.execute('update metric_period_values set consensus_value=?,consensus_source=?,consensus_captured_at=? where metric_id=? and reference_period=?',
       (row['estimates'],'user-qhcode-export',now,mid,p));stats['consensus_filled']+=1
     elif abs(old['consensus_value']-row['estimates'])>1e-9:
      report['conflicts_preserved'].append({'metric_id':mid,'period':p,'column':'consensus_value','existing':old['consensus_value'],'supplied':row['estimates']})
    if old['first_release_value'] is None:
     db.execute('update metric_period_values set first_release_value=?,first_release_at=? where metric_id=? and reference_period=?',
      (row['actual'],row['releasedate'],mid,p));stats['first_release_filled']+=1
    elif abs(old['first_release_value']-row['actual'])>1e-9:
     report['conflicts_preserved'].append({'metric_id':mid,'period':p,'column':'first_release_value','existing':old['first_release_value'],'supplied':row['actual']})
    before=db.total_changes
    db.execute('''INSERT INTO source_release_records(metric_id,reference_period,released_at,value,expected_value,notes)
     SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM source_release_records WHERE metric_id=? AND reference_period=? AND released_at=? AND value=? AND expected_value IS ?)''',
     (mid,p,row['releasedate'],row['actual'],row['estimates'],f'User QHCode core PCE export; file={name}; sha256={digest}',mid,p,row['releasedate'],row['actual'],row['estimates']))
    stats['release_records_added']+=db.total_changes-before
   for obs in macro.execute('select date,value,released_at,vintage_date from observations where metric_id=? and is_latest=1',(mid,)):
    old=db.execute('select revised_value from metric_period_values where metric_id=? and reference_period=?',(mid,obs['date'])).fetchone()
    if old is not None and old[0]!=obs['value']:
     db.execute('update metric_period_values set revised_value=?,revised_released_at=?,revised_vintage_date=? where metric_id=? and reference_period=?',
      (obs['value'],obs['released_at'],obs['vintage_date'],mid,obs['date']))
     stats['revised_reconciled']+=1
   report['files'].append(stats)
  db.execute('insert or replace into database_metadata values (?,?)',('user_us_core_pce_reconciled_at',now))
 report['verified']={}
 for _,_,digest,mid,rows,unique in captures:
  assert db.execute('select count(*) from user_us_core_pce_export_records where source_sha256=?',(digest,)).fetchone()[0]==len(rows)
  for p,row in unique.items():
   saved=db.execute('select first_release_value,consensus_value from metric_period_values where metric_id=? and reference_period=?',(mid,p)).fetchone()
   assert saved[0] is not None and (row['estimates'] is None or saved[1] is not None)
  compared=0
  for obs in macro.execute('select date,value from observations where metric_id=? and is_latest=1',(mid,)):
   old=db.execute('select revised_value from metric_period_values where metric_id=? and reference_period=?',(mid,obs['date'])).fetchone()
   if old and old[0] is not None:compared+=1;assert abs(old[0]-obs['value'])<=1e-9
  report['verified'][mid]={'compared_periods':compared,'mismatches':0}
 assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
 out=ROOT/'data/reports'/f'user-us-core-pce-reconciliation-{stamp}.json';out.write_text(json.dumps(report,indent=2),encoding='utf-8')
 print(json.dumps({'report':str(out),'files':report['files'],'verified':report['verified'],'conflicts':len(report['conflicts_preserved'])},indent=2))
if __name__=='__main__':main()
