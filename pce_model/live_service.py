"""Official capture and prospective forecast lifecycle; invoked by release worker."""
from pathlib import Path
import argparse
import json
import os
import sqlite3
import hashlib
import uuid
from datetime import datetime, timezone, timedelta
import pandas as pd
import requests
from live_contract import ROOT, MODEL_ID, production_contract, source_ids, model_hash
from live_store import connect, capture, snapshot, write_status, utc_now
from live_forecast import assess_readiness, calculate, calculate_provisional, replay_check

WORKSPACE=ROOT.parent
BEA_CONTRACT=json.loads((ROOT/'live_bea_contract.json').read_text())


def validate_bea_row(table,row):
    expected=BEA_CONTRACT[table]
    code=expected['seriesCodes'].get(str(int(row['LineNumber'])))
    if code!=row.get('SeriesCode') or str(row.get('UNIT_MULT'))!=expected['unitMultiplier'] or row.get('METRIC_NAME')!=expected['metricName']:
        raise ValueError(f'BEA contract identity/unit changed for {table} line {row["LineNumber"]}; mapping review is required')


def load_env():
    for name in ['.env.local','.env']:
        path=WORKSPACE/name
        if path.exists():
            for line in path.read_text(encoding='utf-8-sig').splitlines():
                if '=' not in line or line.lstrip().startswith('#'): continue
                key,value=line.split('=',1)
                if key.strip() in ['BEA_API_KEY','BLS_API_KEY','DATABASE_URL','CALENDAR_DB_PATH']:
                    os.environ.setdefault(key.strip(),value.strip().strip('\"\''))


def database_path():
    from urllib.parse import urlparse,unquote
    configured=os.environ.get('DATABASE_URL')
    if not configured: return WORKSPACE/'data/macro-with-release-history.db'
    if not configured.startswith('file:'): raise ValueError('Live PCE requires the local dashboard database')
    value=unquote(urlparse(configured).path)
    if value.startswith('/') and len(value)>2 and value[2]==':': value=value[1:]
    return Path(value)


def family_release(family):
    path=Path(os.environ.get('CALENDAR_DB_PATH',str(WORKSPACE/'Economic_calendar/economic_calendar.db')))
    if not path.exists(): return None
    with sqlite3.connect(f'file:{path.as_posix()}?mode=ro',uri=True) as db:
        metrics={'pce':['us-pce','us-core-pce'],'cpi':['us-cpi','us-cpi-mom'],'ppi':['us-ppi-final-demand','us-ppi-final-demand-mom']}[family]
        rows=db.execute('SELECT next_release_at FROM calendar WHERE metric_id IN ('+','.join('?' for _ in metrics)+') AND next_release_at IS NOT NULL',metrics).fetchall()
    times=sorted({datetime.fromisoformat(r[0].replace('Z','+00:00')).astimezone(timezone.utc) for r in rows if 'T' in r[0]})
    return times[0].isoformat().replace('+00:00','Z') if times else None


def forecast_window(db):
    release=family_release('pce')
    if not release: return None,'Official PCE release time is not confirmed'
    release_dt=datetime.fromisoformat(release.replace('Z','+00:00'))
    # Follow the dashboard's documented preceding-calendar-month PCE rule.
    target=(pd.Timestamp(release[:10]).replace(day=1)-pd.DateOffset(months=1)).strftime('%Y-%m-01')
    official=db.execute("SELECT MAX(date) FROM observations WHERE metric_id IN ('us-pce','us-core-pce') AND is_latest=1").fetchone()[0]
    captured_official=db.execute("SELECT MAX(period) FROM pce_input_snapshots WHERE series_id IN ('BEA:U20404:1','BEA:U20404:374') AND provider='BEA' AND capture_kind='release-poll'").fetchone()[0]
    if captured_official and captured_official>=target:return None,'The target PCE outcome is already present in the official BEA capture; no retrospective forecast is published'
    if official and official>=target: return None,'The scheduled PCE reference month has already been published'
    if datetime.now(timezone.utc)>=release_dt: return None,'The scheduled PCE release time has passed; no retrospective forecast is published'
    if official and (pd.Timestamp(target)-pd.DateOffset(months=1)).strftime('%Y-%m-01')!=official:
        return None,'PCE calendar and latest official reference month do not align'
    return {'targetMonth':target,'releaseAt':release},None


def point(sid,date,value,provider,seasonal,url,unit='index'):
    return dict(series_id=sid,period=date,value=float(value),provider=provider,seasonal=seasonal,unit=unit,source_url=url)


def required_series():
    lines=[r['line'] for r in production_contract()]
    return {'BLS:'+sid for sid in source_ids()}|{f'BEA:{table}:{line}' for table in ['U20404','U20405'] for line in lines+[1,374]}


def model_snapshot(db,cutoff,target=None):
    target=target or datetime.now(timezone.utc).strftime('%Y-%m-01')
    start=(pd.Timestamp(target)-pd.DateOffset(months=144)).strftime('%Y-%m-01')
    return snapshot(db,cutoff,start,sorted(required_series()))


def seed_training(db):
    if db.execute("SELECT 1 FROM pce_capture_state WHERE family='historical-seed'").fetchone(): return
    now=utc_now(); points=[]
    for table in ['U20404','U20405']:
        rows=json.loads((ROOT/'data'/f'{table}.json').read_text())['Data']
        for row in rows:
            date=row['TimePeriod'].replace('M','-')+'-01'
            if date<'2001-01-01': continue
            try: value=float(row['DataValue'].replace(',',''))
            except (ValueError,AttributeError): continue
            points.append(point(f"BEA:{table}:{int(row['LineNumber'])}",date,value,'BEA','SA','https://apps.bea.gov/iTable/?reqid=19&step=3&isuri=1',
                'index' if table=='U20404' else 'nominal-expenditure-SAAR'))
    for sid in source_ids():
        paths=[ROOT/'data'/f'BLS_{sid}.csv',ROOT/'data'/f'{sid}.csv']
        path=next((p for p in paths if p.exists()),None)
        if path:
            series=pd.read_csv(path,index_col=0,parse_dates=True).iloc[:,0]
            points.extend(point('BLS:'+sid,str(date.date()),value,'BLS','SA' if sid.startswith(('CUSR','WPS')) else 'NSA',f'https://data.bls.gov/timeseries/{sid}')
                for date,value in series.items() if pd.notna(value) and date>=pd.Timestamp('2001-01-01'))
    capture(db,points,now,'historical-download')
    archive=WORKSPACE/'data/pce-ppi-source-history.json'
    if archive.exists():
        points=[]
        for series in json.loads(archive.read_text())['histories']:
            if series['seriesId'] not in source_ids():continue
            points.extend(point('BLS:'+series['seriesId'],p['date'],p['value'],'BLS','NSA',f"https://data.bls.gov/timeseries/{series['seriesId']}") for p in series['points'])
        capture(db,points,now,'historical-download')
    with db: db.execute('INSERT OR REPLACE INTO pce_capture_state(family,last_success) VALUES(?,?)',('historical-seed',now))


def get_json(session,url,**kwargs):
    try:
        response=session.request(url=url,timeout=30,**kwargs)
        if response.status_code!=200: raise RuntimeError(f'Official source HTTP {response.status_code}')
        return response.json()
    except (requests.RequestException,ValueError):
        # Never include an authenticated BEA request URL in errors or logs.
        raise RuntimeError('Official source request failed or returned invalid JSON') from None


def fetch_bls(db,session,family,full):
    ids=[sid for sid in source_ids() if (sid.startswith(('CUUR','CUSR')))==(family=='cpi')]
    year=datetime.now(timezone.utc).year; key=os.environ.get('BLS_API_KEY')
    start=year-13 if full else year-1; span=20 if key else 10; count=50 if key else 25
    for first in range(start,year+1,span):
        for offset in range(0,len(ids),count):
            body={'seriesid':ids[offset:offset+count],'startyear':str(first),'endyear':str(min(year,first+span-1))}
            if key: body['registrationkey']=key
            result=get_json(session,'https://api.bls.gov/publicAPI/v2/timeseries/data/',method='POST',json=body)
            if result.get('status')!='REQUEST_SUCCEEDED': raise RuntimeError('BLS did not accept the capture request; input completeness remains required')
            captured=[]
            for series in result.get('Results',{}).get('series',[]):
                sid=series['seriesID']
                if sid not in ids: raise ValueError('Unexpected BLS series identity')
                for row in series.get('data',[]):
                    month=row['period']
                    if not month.startswith('M') or not 1<=int(month[1:])<=12: continue
                    try: value=float(row['value'])
                    except ValueError: continue
                    captured.append(point('BLS:'+sid,f"{row['year']}-{month[1:]}-01",value,'BLS','SA' if sid.startswith(('CUSR','WPS')) else 'NSA',f'https://data.bls.gov/timeseries/{sid}'))
            capture(db,captured,utc_now(),'release-poll')


def fetch_bea(db,session,full):
    key=os.environ.get('BEA_API_KEY')
    if not key: raise RuntimeError('BEA_API_KEY is required for current detailed PCE price and expenditure snapshots')
    year=datetime.now(timezone.utc).year
    required=required_series()
    for table in ['U20404','U20405']:
        result=get_json(session,'https://apps.bea.gov/api/data',method='GET',params=dict(UserID=key,method='GetData',DataSetName='NIUnderlyingDetail',
            TableName=table,Frequency='M',Year='ALL' if full else f'{year-1},{year}',ResultFormat='JSON'))
        rows=result.get('BEAAPI',{}).get('Results',{}).get('Data',[])
        if not rows: raise RuntimeError(f'BEA {table} returned no detailed observations')
        points=[]
        for row in rows:
            if 'M' not in row['TimePeriod']: continue
            if f"BEA:{table}:{int(row['LineNumber'])}" not in required or row['TimePeriod']<'2001M01':continue
            validate_bea_row(table,row)
            try:value=float(row['DataValue'].replace(',',''))
            except ValueError:continue
            points.append(point(f"BEA:{table}:{int(row['LineNumber'])}",row['TimePeriod'].replace('M','-')+'-01',value,'BEA','SA',
                'https://apps.bea.gov/iTable/?reqid=19&step=3&isuri=1','index' if table=='U20404' else 'nominal-expenditure-SAAR'))
        capture(db,points,utc_now(),'release-poll')


def refresh_family(db,session,family,force=False):
    state=db.execute('SELECT * FROM pce_capture_state WHERE family=?',(family,)).fetchone(); now=datetime.now(timezone.utc)
    release=family_release(family if family!='bea' else 'pce')
    near=bool(release and -300 <= (now-datetime.fromisoformat(release.replace('Z','+00:00'))).total_seconds()<=86400)
    if not force and state:
        next_attempt=state['last_attempt'] if near else state['next_attempt']
        if next_attempt:
            allowed=datetime.fromisoformat(next_attempt.replace('Z','+00:00'))+(timedelta(seconds=60) if near else timedelta())
            if allowed>now:return
    delay=60 if near else 21600
    error=None
    try:
        if family=='bea':fetch_bea(db,session,not state or not state['last_success'])
        else:fetch_bls(db,session,family,not state or not state['last_success'])
    except Exception as exc:
        error=str(exc) if isinstance(exc,(RuntimeError,ValueError)) else type(exc).__name__
        delay=300 if near else 3600
    with db: db.execute('''INSERT INTO pce_capture_state(family,last_attempt,last_success,next_attempt,error) VALUES(?,?,?,?,?)
        ON CONFLICT(family) DO UPDATE SET last_attempt=excluded.last_attempt,last_success=COALESCE(excluded.last_success,pce_capture_state.last_success),next_attempt=excluded.next_attempt,error=excluded.error''',
        (family,utc_now(),None if error else utc_now(),(now+timedelta(seconds=delay)).isoformat().replace('+00:00','Z'),error))


def evaluate_runs(db,points):
    values={(p['series_id'],p['period']):p['value'] for p in points}
    for run in db.execute('SELECT id,target_month,result_json FROM pce_forecast_runs WHERE id NOT IN (SELECT run_id FROM pce_forecast_outcomes)').fetchall():
        target=run['target_month']; previous=(pd.Timestamp(target)-pd.DateOffset(months=1)).strftime('%Y-%m-01'); result=json.loads(run['result_json']); outcomes={}
        for label,line in [('headline',1),('core',374)]:
            current=values.get((f'BEA:U20404:{line}',target)); prior=values.get((f'BEA:U20404:{line}',previous))
            if current and prior:
                from component_select import one_decimal
                actual=(current/prior-1)*100
                outcomes[label]={'mom':actual,'printedMom':one_decimal(actual)/10,'exactMatch':one_decimal(actual)==one_decimal(result['forecasts'][label]['mom'])}
        if len(outcomes)==2:
            with db: db.execute('INSERT OR IGNORE INTO pce_forecast_outcomes VALUES(?,?,?)',(run['id'],utc_now(),json.dumps(outcomes)))


def forecast_snapshot(points,target,readiness):
    lower=(pd.Timestamp(target)-pd.DateOffset(months=144)).strftime('%Y-%m-01')
    selected_sources={'BLS:'+row['sourceId'] for row in readiness['components'] if row['sourceId']}
    required=selected_sources|{sid for sid in required_series() if sid.startswith('BEA:')}
    inputs=[point for point in points if point['series_id'] in required and lower<=point['period']<=target
        and not(point['series_id'].startswith('BEA:') and point['period']>=target)]
    fingerprint=hashlib.sha256(json.dumps(sorted((point['id'],point['payload_hash']) for point in inputs)).encode()).hexdigest()
    return inputs,fingerprint,len(selected_sources)


def cycle(db,fetch=True,force=False):
    seed_training(db)
    window,reason=forecast_window(db)
    points=model_snapshot(db,utc_now(),window['targetMonth'] if window else None)
    saved=db.execute('SELECT status_json FROM pce_forecast_status WHERE id=1').fetchone()
    saved_status=json.loads(saved['status_json']) if saved else {}
    status={'state':'waiting','modelId':MODEL_ID,'modelHash':model_hash(),'targetMonth':window['targetMonth'] if window else None,
        'releaseAt':window['releaseAt'] if window else None,'updatedAt':utc_now(),'message':reason}
    if window:
        status['readiness']=assess_readiness(points,window['targetMonth'])
        if saved_status.get('targetMonth')==window['targetMonth'] and saved_status.get('provisional'):
            status['provisional']=saved_status['provisional']
    write_status(db,status)
    if fetch:
        session=requests.Session();session.trust_env=False
        try:
            for family in ['cpi','ppi','bea']:refresh_family(db,session,family,force)
        finally:session.close()
    now=utc_now();points=model_snapshot(db,now,window['targetMonth'] if window else None);evaluate_runs(db,points)
    # A release or calendar change during capture must close the publication gate.
    window,reason=forecast_window(db)
    status.update(targetMonth=window['targetMonth'] if window else None,releaseAt=window['releaseAt'] if window else None,updatedAt=now,message=reason)
    status['captureStates']=[dict(row) for row in db.execute("SELECT * FROM pce_capture_state WHERE family!='historical-seed'")]
    if any((row.get('error') or '').startswith('BEA contract identity/unit changed') for row in status['captureStates']):
        status.update(state='error',message='The BEA source identity or units changed. Publication is blocked until the versioned mapping is reviewed.')
        write_status(db,status);return status
    if not window:
        status['state']='waiting-for-next-release';status.pop('readiness',None);write_status(db,status);return status
    target=window['targetMonth'];readiness=assess_readiness(points,target);status['readiness']=readiness
    inputs,input_hash,source_count=forecast_snapshot(points,target,readiness)
    if readiness['ready']:
        fingerprint=model_hash();check=db.execute('SELECT report_json FROM pce_model_checks WHERE model_hash=?',(fingerprint,)).fetchone()
        if not check:
            report=replay_check()
            with db:db.execute('INSERT INTO pce_model_checks VALUES(?,?,?)',(fingerprint,utc_now(),json.dumps(report)))
        run=db.execute('SELECT id FROM pce_forecast_runs WHERE target_month=? AND model_hash=? AND input_hash=?',(target,fingerprint,input_hash)).fetchone()
        if not run:
            result=calculate(inputs,target)
            # Fail closed if the published outcome arrived while calculations ran.
            current,_=forecast_window(db)
            if not current or current!=window:raise ValueError('Forecast window closed during calculation')
            with db:db.execute('INSERT OR IGNORE INTO pce_forecast_runs(target_month,model_id,model_hash,input_hash,created_at,release_at,inputs_json,result_json) VALUES(?,?,?,?,?,?,?,?)',
                (target,MODEL_ID,fingerprint,input_hash,utc_now(),window['releaseAt'],json.dumps(inputs),json.dumps(result,allow_nan=False)))
        status.pop('provisional',None)
        status['state']='forecast-ready';status['message']='All required inputs captured; forecast calculated from an immutable snapshot.'
    else:
        try:
            cached=status.get('provisional')
            if cached and cached.get('inputHash')==input_hash and cached.get('modelHash')==status['modelHash']:
                provisional=cached['result']
                created_at=cached['createdAt']
                captured_count=cached['inputCount']
                captured_source_count=cached['sourceSeriesCount']
            else:
                provisional=calculate_provisional(inputs,target)
                created_at=now
                captured_count=len(inputs)
                captured_source_count=source_count
            status['state']='provisional'
            status['provisional']={'createdAt':created_at,'modelHash':provisional['modelHash'],'inputHash':input_hash,
                'inputCount':captured_count,'sourceSeriesCount':captured_source_count,'result':provisional}
            status['message']=f"Provisional estimate from available source history; {readiness['total']-readiness['complete']} current-month inputs are pending. It will update as official observations arrive."
        except ValueError:
            status.pop('provisional',None)
            status['state']='waiting'
            status['message']='Waiting for required model history or prior-month inputs; no provisional estimate is available.'
    write_status(db,status);return status


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--no-fetch',action='store_true');parser.add_argument('--force-fetch',action='store_true');parser.add_argument('--check-model',action='store_true');args=parser.parse_args()
    load_env();db=connect(database_path())
    owner=uuid.uuid4().hex; now=utc_now()
    with db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('DELETE FROM pce_service_lease WHERE expires_at<=?',(now,))
        acquired=db.execute('INSERT OR IGNORE INTO pce_service_lease VALUES(1,?,?)',(owner,(datetime.now(timezone.utc)+timedelta(minutes=10)).isoformat().replace('+00:00','Z'))).rowcount
    if not acquired:
        print(json.dumps({'state':'capture-already-running'}));db.close();return
    try:
        if args.check_model:
            report=replay_check()
            with db:db.execute('INSERT OR REPLACE INTO pce_model_checks VALUES(?,?,?)',(model_hash(),utc_now(),json.dumps(report)))
            print(json.dumps(report));return
        status=cycle(db,not args.no_fetch,args.force_fetch)
        print(json.dumps({'state':status['state'],'targetMonth':status.get('targetMonth'),'complete':status.get('readiness',{}).get('complete'),'total':214}))
    except Exception as exc:
        error=str(exc) if isinstance(exc,(ValueError,RuntimeError)) else type(exc).__name__
        old=db.execute('SELECT status_json FROM pce_forecast_status WHERE id=1').fetchone()
        value=json.loads(old[0]) if old else {}
        write_status(db,{**value,'state':'error','updatedAt':utc_now(),'message':'Forecast capture/calculation failed: '+error})
        print(json.dumps({'state':'error','message':error}));raise SystemExit(1)
    finally:
        with db:db.execute('DELETE FROM pce_service_lease WHERE owner=?',(owner,))
        db.close()


if __name__=='__main__': main()
