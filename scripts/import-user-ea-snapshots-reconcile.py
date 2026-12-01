"""Archive EA snapshots and reconcile shared revised values to macro.db."""
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DB=ROOT/'data/dashboard-release-history.db'
FILES={
 'response_1796027421591.json':('EU HICP CPI MoM Final NSA_1M','ea-hicp-mom'),
 'response_1796027401487.json':('EU Employment YoY Final SA_1Q','ea-employment-yoy'),
 'response_1796027387272.json':('EU Employment QoQ Final SA_1Q','ea-employment-qoq'),
 'response_1796027358431.json':('EU HICP CPI YoY Final NSA_1M','ea-hicp-yoy'),
}


def period_of(row,mid):
 date=datetime.fromisoformat(row['date'])
 if mid in ('ea-employment-yoy','ea-employment-qoq'):
  assert date.month in (3,6,9,12)
  return f'{date.year:04d}-{date.month-2:02d}-01'
 return date.strftime('%Y-%m-01')


def main():
 captures=[]
 for filename,(code,mid) in FILES.items():
  raw=(Path.home()/'Downloads'/filename).read_bytes()
  doc=json.loads(raw.decode('utf-8-sig'));rows=doc['results']
  assert doc['count']==len(rows) and doc['total_pages']==1
  seen=set()
  for row in rows:
   assert row['qhcode']==code and row['releasedate'] is None and row['estimates'] is None
   assert isinstance(row['actual'],(int,float)) and math.isfinite(row['actual'])
   period=period_of(row,mid)
   assert period not in seen
   seen.add(period)
  captures.append((filename,raw,hashlib.sha256(raw).hexdigest(),mid,rows))
 stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
 now=datetime.now(timezone.utc).isoformat()
 db=sqlite3.connect(DB);db.row_factory=sqlite3.Row
 macro=sqlite3.connect((ROOT/'data/macro.db').as_uri()+'?mode=ro',uri=True);macro.row_factory=sqlite3.Row
 backup=DB.with_name(DB.name+f'.before-ea-snapshot-reconcile-{stamp}.bak')
 with sqlite3.connect(backup) as dest:db.backup(dest)
 archive=ROOT/'data/user-ea-snapshot-exports'/stamp;archive.mkdir(parents=True)
 report={'backup':str(backup),'files':[],'changes':[],
  'policy':'Undated exports retained as source snapshots. Existing common-period revised values synchronized to macro.db current observations per user instruction; snapshot actuals fill only periods absent from macro.db and without an existing revised value. Consensus and first release not inferred.',
  'mapping_note':'Provider EU labels mapped to existing euro-area metrics. Quarterly period-end source dates map to the quarter-start key used in both databases. Raw source values remain independent of reconciled official final values.'}
 with db:
  db.execute('''CREATE TABLE IF NOT EXISTS user_ea_snapshot_export_records (
   source_sha256 TEXT,row_number INTEGER,source_file TEXT,metric_id TEXT,
   reference_period TEXT,source_actual REAL,raw_json TEXT,imported_at TEXT,
   PRIMARY KEY(source_sha256,row_number))''')
  for filename,raw,digest,mid,rows in captures:
   (archive/filename).write_bytes(raw)
   metric=db.execute('select region,unit from metrics where id=?',(mid,)).fetchone()
   assert metric and metric['region']=='EA' and metric['unit']==('index' if mid=='ea-esi' else 'percent')
   stats={'file':filename,'metric_id':mid,'source_rows':len(rows),'archived_added':0,'snapshot_latest_values_added':0,'revised_values_reconciled':0,'snapshot_disagreements_with_macro':0}
   for i,row in enumerate(rows):
    p=period_of(row,mid)
    before=db.total_changes
    db.execute('INSERT OR IGNORE INTO user_ea_snapshot_export_records VALUES (?,?,?,?,?,?,?,?)',
     (digest,i,filename,mid,p,row['actual'],json.dumps(row),now))
    stats['archived_added']+=db.total_changes-before
    official=macro.execute('select value from observations where metric_id=? and date=? and is_latest=1',(mid,p)).fetchone()
    if official and abs(official[0]-row['actual'])>1e-9:stats['snapshot_disagreements_with_macro']+=1
    old=db.execute('select revised_value from metric_period_values where metric_id=? and reference_period=?',(mid,p)).fetchone()
    if not official and (old is None or old[0] is None):
     db.execute('INSERT OR IGNORE INTO metric_period_values(metric_id,reference_period) VALUES (?,?)',(mid,p))
     db.execute('UPDATE metric_period_values SET revised_value=? WHERE metric_id=? AND reference_period=?',(row['actual'],mid,p))
     stats['snapshot_latest_values_added']+=1
   for final in macro.execute('select date,value,released_at,vintage_date from observations where metric_id=? and is_latest=1',(mid,)):
    old=db.execute('select revised_value from metric_period_values where metric_id=? and reference_period=?',(mid,final['date'])).fetchone()
    if old is None:continue
    if old[0]!=final['value']:
     report['changes'].append({'metric_id':mid,'period':final['date'],'old_revised':old[0],'new_revised':final['value'],'basis':'macro.db current observation'})
     db.execute('UPDATE metric_period_values SET revised_value=?,revised_released_at=?,revised_vintage_date=? WHERE metric_id=? AND reference_period=?',
      (final['value'],final['released_at'],final['vintage_date'],mid,final['date']))
     stats['revised_values_reconciled']+=1
   report['files'].append(stats)
  db.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)',('user_ea_snapshot_reconciled_at',now))
 report['verified']={}
 for _,_,digest,mid,rows in captures:
  assert db.execute('select count(*) from user_ea_snapshot_export_records where source_sha256=?',(digest,)).fetchone()[0]==len(rows)
  compared=0
  for r in macro.execute('select date,value from observations where metric_id=? and is_latest=1',(mid,)):
   saved=db.execute('select revised_value from metric_period_values where metric_id=? and reference_period=?',(mid,r['date'])).fetchone()
   if saved and saved[0] is not None:
    compared+=1
    assert abs(saved[0]-r['value'])<=1e-9
  report['verified'][mid]={'compared_periods':compared,'remaining_mismatches':0}
 assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
 path=ROOT/'data/reports'/f'user-ea-snapshot-reconciliation-{stamp}.json'
 path.write_text(json.dumps(report,indent=2),encoding='utf-8')
 print(json.dumps({'report':str(path),'files':report['files'],'verified':report['verified']},indent=2))


if __name__=='__main__':main()
