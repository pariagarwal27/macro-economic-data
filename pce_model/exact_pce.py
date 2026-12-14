"""Past-only calibration of exact one-decimal PCE decisions."""
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
from scipy.special import ndtr
from backtest import bea_table, monthly_growth, design
from detailed_flash import load_input, signed_fisher

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'exact_results'
OUT.mkdir(exist_ok=True)


def rounded_bin(value):
    return int((Decimal(str(float(value)))*10).quantize(Decimal('1'),rounding=ROUND_HALF_UP))


def fast_forecast(y,features,pos,window=120):
    start=max(0,pos-window);x=features[start:pos];target=y[start:pos]
    columns=np.isfinite(features[pos]) & (np.isfinite(x).sum(axis=0)>=48)
    x=x[:,columns];valid=np.isfinite(target)&np.isfinite(x).all(axis=1)
    x=x[valid];target=target[valid]
    if len(x)<48:return float(np.nanmean(y[max(0,pos-12):pos]))
    mean=x.mean(axis=0);scale=x.std(axis=0);scale[scale<1e-10]=1
    x=(x-mean)/scale
    coef=np.linalg.solve(x.T@x+np.eye(x.shape[1]),x.T@(target-target.mean()))
    return float(target.mean()+((features[pos,columns]-mean)/scale)@coef)


def generate_calibration_forecasts():
    path=OUT/'calibration_base_predictions.csv'
    manifest_path=OUT/'calibration_provenance.json'
    dependencies=[ROOT/'exact_pce.py',ROOT/'backtest.py',ROOT/'detailed_flash.py',ROOT/'detailed_results/component_mapping.json',
        ROOT/'detailed_results/monthly_predictions.csv']
    original_hashes=json.loads((ROOT/'detailed_results/input_hashes.json').read_text())
    dependencies += [ROOT/name for name in original_hashes]
    provenance={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in dependencies}
    if path.exists() and manifest_path.exists():
        saved=json.loads(manifest_path.read_text())
        if saved.get('dependencies')==provenance and saved.get('forecast_hash')==hashlib.sha256(path.read_bytes()).hexdigest():
            return pd.read_csv(path)
    mapping=json.loads((ROOT/'detailed_results/component_mapping.json').read_text())
    p=bea_table('U20404').loc['2001-01-01':'2026-10-01'];s=bea_table('U20405').reindex(p.index)
    rates=p.apply(monthly_growth);index=p.index
    inputs={};prepared={};fallback={};targets={}
    for row in mapping:
        line=row['line'];y=rates[line];targets[line]=y.to_numpy()
        fallback[line]=design(y,pd.DataFrame(index=index)).to_numpy()
        for source in row['candidate_sources']:
            if source not in inputs:inputs[source]=load_input(source,row['kind'],index)[0]
            prepared[(line,source)]=design(y,pd.DataFrame({source:inputs[source]})).to_numpy()
    # These replay dates test numerical equivalence, not performance or settings.
    checks=pd.to_datetime(['2019-01-01','2021-03-01','2026-10-01'])
    dates=index[(index>='2013-01-01')&(index<'2019-01-01')].union(checks)
    rows=[];check_rows=[]
    lag_spend=s[[r['line'] for r in mapping]].shift(1).to_numpy()*np.array([r['sign'] for r in mapping])
    masks={t:np.array([t=='headline' or not r['excluded_from_core'] for r in mapping]) for t in ['core','headline']}
    for date in dates:
        pos=index.get_loc(date);forecasts=[]
        for row in mapping:
            line=row['line'];source=next((v for v in row['candidate_sources'] if pd.notna(inputs[v].loc[date])),None)
            if row.get('historical_source_change') and line==268 and date>=pd.Timestamp('2026-09-01'):source=None
            f=fallback[line] if source is None else prepared[(line,source)]
            forecasts.append(fast_forecast(targets[line],f,pos))
        for target,line in [('headline',1),('core',374)]:
            mask=masks[target]
            pred=signed_fisher(np.array(forecasts)[mask],lag_spend[pos,mask])
            record=dict(date=str(date.date()),target=target,prediction=pred,actual=float(rates.loc[date,line]))
            if date in checks:check_rows.append(record)
            else:rows.append(record)
        if date.month==12:print('Generated calibration',date.strftime('%Y-%m'),flush=True)
    old=pd.read_csv(ROOT/'detailed_results/monthly_predictions.csv')
    old=old[old.model=='detailed_statistical_bridge']
    replay=pd.DataFrame(check_rows).merge(old,on=['date','target'],validate='one_to_one',suffixes=('_replay','_saved'))
    assert len(replay)==6
    assert np.allclose(replay.prediction_replay,replay.prediction_saved,rtol=0,atol=1e-12)
    replay.to_csv(OUT/'numerical_replay_check.csv',index=False)
    frame=pd.DataFrame(rows);frame.to_csv(path,index=False)
    manifest_path.write_text(json.dumps(dict(dependencies=provenance,
        forecast_hash=hashlib.sha256(path.read_bytes()).hexdigest()),indent=2))
    return frame


def policy_candidates():
    out=[dict(kind='baseline')]
    out += [dict(kind='offset',window=w) for w in [120,72,48,24]]
    out += [dict(kind='kernel',window=w,bandwidth=b) for w in [120,60,36] for b in [.06,.03,.015]]
    return out


def decide(history,current_prediction,date,policy):
    baseline=rounded_bin(current_prediction)
    if policy['kind']=='baseline':return baseline
    train=history.loc[history.index<date].tail(policy['window']).dropna(subset=['prediction','actual'])
    if len(train)<24:return baseline
    pred=train.prediction.to_numpy();actual=train.actual.to_numpy()
    if policy['kind']=='offset':
        offsets=np.round(np.arange(-.05,.0501,.005),3)
        actual_bin=np.array([rounded_bin(v) for v in actual])
        hits=[sum(rounded_bin(v+off)==a for v,a in zip(pred,actual_bin)) for off in offsets]
        # Stable tie-breaking prefers the least adjustment, then positive offset.
        best=min(range(len(offsets)),key=lambda i:(-hits[i],abs(offsets[i]),-offsets[i]))
        return rounded_bin(current_prediction+offsets[best])
    if policy['kind']=='kernel':
        residual=actual-pred
        bins=np.arange(baseline-5,baseline+6)
        centers=bins/10
        z=centers[:,None]-current_prediction-residual[None,:]
        probability=(ndtr((z+.05)/policy['bandwidth'])-ndtr((z-.05)/policy['bandwidth'])).mean(axis=1)
        best=min(range(len(bins)),key=lambda i:(-probability[i],abs(centers[i]-current_prediction),abs(bins[i]-baseline)))
        return int(bins[best])
    raise ValueError('Unknown exact-decision policy')


def main():
    pre=generate_calibration_forecasts()
    saved=pd.read_csv(ROOT/'detailed_results/monthly_predictions.csv')
    saved=saved[saved.model=='detailed_statistical_bridge'][['date','target','prediction','actual']]
    history=pd.concat([pre,saved],ignore_index=True)
    history['date']=pd.to_datetime(history.date)
    assert not history.duplicated(['date','target']).any()
    configs=policy_candidates();validation=[];selection={}
    for target in ['core','headline']:
        h=history[history.target==target].set_index('date').sort_index()
        tuning=h.loc[h.index<'2019-01-01']
        assert tuning.index.max()<pd.Timestamp('2019-01-01')
        val=tuning.loc['2016-01-01':'2018-12-01']
        for config_id,policy in enumerate(configs):
            decisions=[decide(tuning,float(row.prediction),date,policy) for date,row in val.iterrows()]
            actual=[rounded_bin(v) for v in val.actual]
            correct=int(np.equal(decisions,actual).sum())
            validation.append(dict(target=target,config_id=config_id,policy=json.dumps(policy,sort_keys=True),
                n=len(val),correct=correct,accuracy_pct=correct/len(val)*100,
                mean_bin_distance=float(np.abs(np.array(decisions)-actual).mean())))
        scores=[r for r in validation if r['target']==target]
        winner=min(scores,key=lambda r:(-r['correct'],r['mean_bin_distance'],r['config_id']))
        selection[target]=dict(config_id=winner['config_id'],policy=configs[winner['config_id']],
            validation_correct=winner['correct'],validation_months=winner['n'])
    # Persist the pre-2019 selection before calculating any 2019+ accuracy.
    pd.DataFrame(validation).to_csv(OUT/'validation_scores.csv',index=False)
    (OUT/'locked_selection.json').write_text(json.dumps(selection,indent=2))
    predictions=[];candidate_scores=[]
    for target in ['core','headline']:
        h=history[history.target==target].set_index('date').sort_index()
        test=h.loc[h.index>='2019-01-01']
        assert len(test)==92
        for date,row in test.iterrows():
            selected=selection[target]['policy']
            new=decide(h,float(row.prediction),date,selected)
            old=rounded_bin(row.prediction);actual=rounded_bin(row.actual)
            predictions.append(dict(date=str(date.date()),target=target,base_prediction=float(row.prediction),
                actual=float(row.actual),actual_print=actual/10,baseline_print=old/10,optimized_print=new/10,
                baseline_correct=old==actual,optimized_correct=new==actual,
                changed=new!=old,latest_allowed_outcome=str((date-pd.offsets.MonthBegin()).date()),
                policy=json.dumps(selected,sort_keys=True)))
        # All locked candidates are reported as diagnostics, never used to replace
        # the selected primary policy based on test performance.
        for config_id,policy in enumerate(configs):
            decisions=[decide(h,float(r.prediction),date,policy) for date,r in test.iterrows()]
            correct=sum(v==rounded_bin(a) for v,a in zip(decisions,test.actual))
            candidate_scores.append(dict(target=target,config_id=config_id,policy=json.dumps(policy,sort_keys=True),
                n=len(test),correct=correct,accuracy_pct=100*correct/len(test),selected=config_id==selection[target]['config_id']))
    pd.DataFrame(predictions).to_csv(OUT/'monthly_predictions.csv',index=False)
    pd.DataFrame(candidate_scores).to_csv(OUT/'candidate_test_scores.csv',index=False)
    hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [
        ROOT/'exact_pce.py',ROOT/'detailed_results/monthly_predictions.csv',
        ROOT/'detailed_results/input_hashes.json',OUT/'calibration_base_predictions.csv',OUT/'locked_selection.json']}
    (OUT/'input_and_code_hashes.json').write_text(json.dumps(hashes,indent=2))
    print('PRE-2019 LOCKED SELECTION',json.dumps(selection,indent=2))
    frame=pd.DataFrame(predictions)
    for target,g in frame.groupby('target'):
        print(target,'baseline',int(g.baseline_correct.sum()),'optimized',int(g.optimized_correct.sum()),'n',len(g),flush=True)


if __name__=='__main__':main()
