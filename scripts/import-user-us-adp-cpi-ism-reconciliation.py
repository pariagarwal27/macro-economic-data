"""Import dated QHCode records; align comparable revised values to macro.db."""
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data/dashboard-release-history.db'
FILES = {
    'response_1796026990207.json': ('US ADP Employment (Change)_1M', 'us-adp-change'),
    'response_1796027148849.json': ('US CPI MoM SA_1M', 'us-cpi-mom'),
    'response_1796027181633.json': ('US ISM Manufacturing New Orders_1M', 'us-ism-manufacturing-new-orders'),
}


def main():
    captures = []
    for filename, (code, mid) in FILES.items():
        raw = (Path.home() / 'Downloads' / filename).read_bytes()
        data = json.loads(raw.decode('utf-8-sig'))
        rows = data['results']
        assert data['total_pages'] == 1 and data['count'] == len(rows)
        unique = {}
        for row in rows:
            assert row['qhcode'] == code and row['releasedate']
            assert isinstance(row['actual'], (int, float)) and math.isfinite(row['actual'])
            assert row['estimates'] is None or isinstance(row['estimates'], (int, float)) and math.isfinite(row['estimates'])
            period = row['date'][:7] + '-01'
            if period in unique:
                assert all(row[k] == unique[period][k] for k in ('actual','estimates','releasedate'))
            unique[period] = row
        captures.append((filename, raw, hashlib.sha256(raw).hexdigest(), mid, rows, unique))
    now = datetime.now(timezone.utc).isoformat()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    macro = sqlite3.connect((ROOT/'data/macro.db').as_uri()+'?mode=ro', uri=True)
    macro.row_factory = sqlite3.Row
    backup = DB.with_name(DB.name + f'.before-adp-cpi-ism-reconcile-{stamp}.bak')
    with sqlite3.connect(backup) as destination:
        db.backup(destination)
    archive = ROOT/'data/user-us-adp-cpi-ism-exports'/stamp
    archive.mkdir(parents=True)
    report = {'backup':str(backup),'files':[],'changes':[],
              'policy':'Supplied dated actuals and forecasts update the release fields. Revised values for ADP and CPI are reconciled to macro.db current observations, preserving their final-vintage precision. ISM New Orders is a distinct index and has no macro.db counterpart. Raw records and all changed values are retained.'}
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS user_us_reconciliation_export_records (
          source_sha256 TEXT,row_number INTEGER,source_file TEXT,metric_id TEXT,reference_period TEXT,
          raw_json TEXT,imported_at TEXT,PRIMARY KEY(source_sha256,row_number))''')
        db.execute('''INSERT OR IGNORE INTO metrics
          (id,region,category,subcategory,name,short_name,description,source,series_id,transform,
           frequency,unit,importance,official_url,docs_url,release_name)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
          ('us-ism-manufacturing-new-orders','US','growth','manufacturing','US ISM Manufacturing New Orders',
           'ISM New Orders','ISM Manufacturing New Orders diffusion index; distinct from manufacturers new orders percentage change.',
           'ism','NAPMNEWO','level','monthly','index','high','https://www.ismworld.org/',
           'https://www.ismworld.org/','ISM Manufacturing PMI'))
        for filename,raw,digest,mid,rows,unique in captures:
            (archive/filename).write_bytes(raw)
            stats={'file':filename,'metric_id':mid,'source_rows':len(rows),'unique_periods':len(unique),
                   'first_release_updates':0,'consensus_updates':0,'revised_updates':0,'macro_missing_periods':0}
            for i,row in enumerate(rows):
                db.execute('INSERT OR IGNORE INTO user_us_reconciliation_export_records VALUES (?,?,?,?,?,?,?)',
                           (digest,i,filename,mid,row['date'][:7]+'-01',json.dumps(row),now))
            for period,row in unique.items():
                db.execute('INSERT OR IGNORE INTO metric_period_values(metric_id,reference_period) VALUES (?,?)',(mid,period))
                old=dict(db.execute('SELECT * FROM metric_period_values WHERE metric_id=? AND reference_period=?',(mid,period)).fetchone())
                values={'first_release_value':row['actual'],'first_release_at':row['releasedate']}
                if row['estimates'] is not None:
                    values.update(consensus_value=row['estimates'],consensus_source='user-qhcode-export',consensus_captured_at=now)
                if mid=='us-ism-manufacturing-new-orders' and old['revised_value'] is None:
                    values.update(revised_value=row['actual'],revised_released_at=row['releasedate'])
                changed={k:{'before':old[k],'after':v} for k,v in values.items() if old[k]!=v}
                if changed:
                    report['changes'].append({'metric_id':mid,'period':period,'fields':changed})
                    db.execute('UPDATE metric_period_values SET '+','.join(k+'=?' for k in values)+' WHERE metric_id=? AND reference_period=?',(*values.values(),mid,period))
                    stats['first_release_updates']+=int('first_release_value' in changed)
                    stats['consensus_updates']+=int('consensus_value' in changed)
                note=f'User QHCode reconciliation export; file={filename}; sha256={digest}; qhcode={row["qhcode"]}; source_date={row["date"]}; timezone unspecified.'
                db.execute('''INSERT INTO source_release_records(metric_id,reference_period,released_at,value,expected_value,notes)
                  SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM source_release_records WHERE metric_id=? AND reference_period=? AND released_at=? AND value=? AND expected_value IS ?)''',
                  (mid,period,row['releasedate'],row['actual'],row['estimates'],note,mid,period,row['releasedate'],row['actual'],row['estimates']))
            if mid!='us-ism-manufacturing-new-orders':
                for final in macro.execute('SELECT date,value,released_at,vintage_date FROM observations WHERE metric_id=? AND is_latest=1',(mid,)):
                    old=db.execute('SELECT revised_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',(mid,final['date'])).fetchone()
                    if old is None:continue
                    if old[0]!=final['value']:
                        report['changes'].append({'metric_id':mid,'period':final['date'],'fields':{'revised_value':{'before':old[0],'after':final['value']}},'basis':'macro.db current observation'})
                        db.execute('UPDATE metric_period_values SET revised_value=?,revised_released_at=?,revised_vintage_date=? WHERE metric_id=? AND reference_period=?',
                                   (final['value'],final['released_at'],final['vintage_date'],mid,final['date']))
                        stats['revised_updates']+=1
                stats['macro_missing_periods']=sum(macro.execute('SELECT 1 FROM observations WHERE metric_id=? AND date=? AND is_latest=1',(mid,p)).fetchone() is None for p in unique)
            report['files'].append(stats)
        db.execute('INSERT OR REPLACE INTO database_metadata VALUES (?,?)',('user_us_adp_cpi_ism_reconciled_at',now))
    report['verified']={}
    for _,_,digest,mid,rows,unique in captures:
        assert db.execute('SELECT COUNT(*) FROM user_us_reconciliation_export_records WHERE source_sha256=?',(digest,)).fetchone()[0]==len(rows)
        for p,r in unique.items():
            saved=db.execute('SELECT first_release_value,consensus_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',(mid,p)).fetchone()
            assert saved[0]==r['actual'] and (r['estimates'] is None or saved[1]==r['estimates'])
        mismatch=compared=0
        for r in macro.execute('SELECT date,value FROM observations WHERE metric_id=? AND is_latest=1',(mid,)):
            value=db.execute('SELECT revised_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',(mid,r['date'])).fetchone()
            if value and value[0] is not None:
                compared+=1;mismatch+=int(abs(value[0]-r['value'])>1e-9)
        assert mismatch==0
        report['verified'][mid]={'compared_periods':compared,'remaining_value_mismatches':mismatch}
    assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    output=ROOT/'data/reports'/f'user-us-adp-cpi-ism-reconciliation-{stamp}.json'
    output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({'report':str(output),'files':report['files'],'verified':report['verified']},indent=2))


if __name__=='__main__':main()
