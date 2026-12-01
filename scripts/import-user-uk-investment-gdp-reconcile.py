"""Import user UK investment snapshots and preliminary GDP releases."""
import hashlib,json,sqlite3
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
FILES={
 'response_1796027528593.json':('UK Business Investment QoQ SA_1Q','uk-business-investment-qoq',False),
 'response_1796027551273.json':('UK Business Investment YoY SA_1Q','uk-business-investment-yoy',False),
 'response_1796027603670.json':('UK Real GDP QoQ (Pr)_1Q','uk-gdp-qoq',True),
}
def period(r):
 d=datetime.fromisoformat(r['date']);assert d.month in (3,6,9,12)
 return f'{d.year:04d}-{d.month-2:02d}-01'
def main():
 captures=[]
 for name,(code,mid,dated) in FILES.items():
  raw=(Path.home()/'Downloads'/name).read_bytes();doc=json.loads(raw.decode('utf-8-sig'));rows=doc['results']
  assert len(rows)==doc['count'] and doc['total_pages']==1
  seen=set()
  for r in rows:
   assert r['qhcode']==code and isinstance(r['actual'],(int,float))
   assert (r['releasedate'] is not None)==dated
   if not dated:assert r['estimates'] is None
   p=period(r);assert p not in seen;seen.add(p)
  captures.append((name,raw,hashlib.sha256(raw).hexdigest(),mid,dated,rows))
 stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ');now=datetime.now(timezone.utc).isoformat()
 path=ROOT/'data/dashboard-release-history.db';db=sqlite3.connect(path);db.row_factory=sqlite3.Row
 macro=sqlite3.connect((ROOT/'data/macro.db').as_uri()+'?mode=ro',uri=True);macro.row_factory=sqlite3.Row
 backup=path.with_name(path.name+f'.before-uk-investment-gdp-{stamp}.bak')
 with sqlite3.connect(backup) as target:db.backup(target)
 archive=ROOT/'data/user-uk-investment-gdp-exports'/stamp;archive.mkdir(parents=True)
 report={'backup':str(backup),'files':[],'conflicts_preserved':[],
  'exception':'UK Business Investment YoY Q2 2026 remains 5.2%, the independently verified revised ONS figure; macro.db has provisional 0.8%.',
  'policy':'Undated snapshots archived without inferring release fields. Dated GDP preliminary actuals and forecasts fill missing release fields. Revised values on shared periods follow macro.db except verified ONS Business Investment YoY Q2 2026.'}
 with db:
  db.execute('''CREATE TABLE IF NOT EXISTS user_uk_investment_gdp_export_records(
   source_sha256 TEXT,row_number INTEGER,source_file TEXT,metric_id TEXT,reference_period TEXT,
   actual REAL,estimate REAL,released_at TEXT,raw_json TEXT,imported_at TEXT,
   PRIMARY KEY(source_sha256,row_number))''')
  for name,raw,digest,mid,dated,rows in captures:
   (archive/name).write_bytes(raw)
   stats={'file':name,'metric_id':mid,'rows':len(rows),'archived_added':0,'consensus_filled':0,'first_release_filled':0,'revised_reconciled':0,'conflicts':0}
   for i,r in enumerate(rows):
    p=period(r);before=db.total_changes
    db.execute('INSERT OR IGNORE INTO user_uk_investment_gdp_export_records VALUES (?,?,?,?,?,?,?,?,?,?)',
     (digest,i,name,mid,p,r['actual'],r['estimates'],r['releasedate'],json.dumps(r),now))
    stats['archived_added']+=db.total_changes-before
    if not dated:continue
    old=db.execute('select consensus_value,first_release_value from metric_period_values where metric_id=? and reference_period=?',(mid,p)).fetchone()
    assert old is not None
    for column,value in [('consensus_value',r['estimates']),('first_release_value',r['actual'])]:
     if value is None:continue
     if old[column] is None:
      if column=='consensus_value':
       db.execute('update metric_period_values set consensus_value=?,consensus_source=?,consensus_captured_at=? where metric_id=? and reference_period=?',(value,'user-qhcode-export',now,mid,p));stats['consensus_filled']+=1
      else:
       db.execute('update metric_period_values set first_release_value=?,first_release_at=? where metric_id=? and reference_period=?',(value,r['releasedate'],mid,p));stats['first_release_filled']+=1
     elif abs(old[column]-value)>1e-9:
      report['conflicts_preserved'].append({'metric_id':mid,'period':p,'column':column,'existing':old[column],'supplied':value});stats['conflicts']+=1
    db.execute('''INSERT INTO source_release_records(metric_id,reference_period,released_at,value,expected_value,notes)
     SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM source_release_records WHERE metric_id=? AND reference_period=? AND released_at=? AND value=? AND expected_value IS ?)''',
     (mid,p,r['releasedate'],r['actual'],r['estimates'],f'User QHCode UK GDP preliminary export; file={name}; sha256={digest}',mid,p,r['releasedate'],r['actual'],r['estimates']))
   for obs in macro.execute('select date,value,released_at,vintage_date from observations where metric_id=? and is_latest=1',(mid,)):
    p=obs['date']
    if mid=='uk-business-investment-yoy' and p=='2026-04-01':continue
    old=db.execute('select revised_value from metric_period_values where metric_id=? and reference_period=?',(mid,p)).fetchone()
    if old is not None and old[0]!=obs['value']:
     db.execute('update metric_period_values set revised_value=?,revised_released_at=?,revised_vintage_date=? where metric_id=? and reference_period=?',
      (obs['value'],obs['released_at'],obs['vintage_date'],mid,p));stats['revised_reconciled']+=1
   report['files'].append(stats)
  db.execute('insert or replace into database_metadata values (?,?)',('user_uk_investment_gdp_reconciled_at',now))
 report['verified']={}
 for _,_,digest,mid,dated,rows in captures:
  assert db.execute('select count(*) from user_uk_investment_gdp_export_records where source_sha256=?',(digest,)).fetchone()[0]==len(rows)
  mismatches=[]
  for obs in macro.execute('select date,value from observations where metric_id=? and is_latest=1',(mid,)):
   old=db.execute('select revised_value from metric_period_values where metric_id=? and reference_period=?',(mid,obs['date'])).fetchone()
   if old and old[0] is not None and abs(old[0]-obs['value'])>1e-9:mismatches.append(obs['date'])
  assert mismatches==(['2026-04-01'] if mid=='uk-business-investment-yoy' else [])
  report['verified'][mid]={'remaining_mismatch_periods':mismatches}
 assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
 output=ROOT/'data/reports'/f'user-uk-investment-gdp-reconcile-{stamp}.json';output.write_text(json.dumps(report,indent=2),encoding='utf-8')
 print(json.dumps({'report':str(output),'files':report['files'],'verified':report['verified']},indent=2))
if __name__=='__main__':main()
