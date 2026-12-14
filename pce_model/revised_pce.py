"""Exploratory revised-vintage cleanup plus published microforecast formulas."""
from pathlib import Path
import json
import hashlib
import numpy as np
import pandas as pd
from backtest import bea_table,monthly_growth,design
from detailed_flash import load_input,signed_fisher
from exact_pce import fast_forecast,rounded_bin

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'revised_results'
OUT.mkdir(exist_ok=True)
HIGH={342,268,50,334,338,255,256,299,305}
EXCLUDED_POOL={54,302,271,275,279}


def iw_weight(sse_individual,sse_pooled):
    a,b=np.broadcast_arrays(np.asarray(sse_individual,float),np.asarray(sse_pooled,float))
    return np.divide(b,a+b,out=np.full(a.shape,.5),where=(a+b)>0)


def micro_panel(y,pool_mask,ar,return_parts=False):
    """Paper equations1–4,12-month fits and12 preceding genuine forecast errors."""
    y=np.asarray(y,float);n,k=y.shape
    individual=np.full_like(y,np.nan);pooled=np.full_like(y,np.nan);combined=np.full_like(y,np.nan)
    weights=np.full_like(y,np.nan)
    for pos in range(13,n):
        target=y[pos-12:pos];x=y[pos-13:pos-1];last=y[pos-1]
        for j in range(k):
            valid=np.isfinite(target[:,j])&np.isfinite(x[:,j])
            a=target[valid,j];b=x[valid,j]
            if len(a)<2 or not np.isfinite(last[j]):continue
            if ar:
                fit=np.linalg.lstsq(np.column_stack([np.ones(len(b)),b]),a,rcond=None)[0]
                individual[pos,j]=fit@[1,last[j]]
            else:individual[pos,j]=a.mean()
        a=target[:,pool_mask].ravel();b=x[:,pool_mask].ravel();valid=np.isfinite(a)&np.isfinite(b)
        a=a[valid];b=b[valid]
        if ar:
            fit=np.linalg.lstsq(np.column_stack([np.ones(len(b)),b]),a,rcond=None)[0]
            pooled[pos]=fit[0]+fit[1]*last
        else:pooled[pos]=a.mean()
        if pos<25:continue
        err_i=y[pos-12:pos]-individual[pos-12:pos]
        err_p=y[pos-12:pos]-pooled[pos-12:pos]
        complete=np.isfinite(err_i).all(axis=0)&np.isfinite(err_p).all(axis=0)
        wi=iw_weight(np.nansum(err_i**2,axis=0),np.nansum(err_p**2,axis=0))
        weights[pos,complete]=wi[complete]
        combined[pos,complete]=wi[complete]*individual[pos,complete]+(1-wi[complete])*pooled[pos,complete]
    if return_parts:return combined,weights,individual,pooled
    return combined,weights


def source_override(line,date):
    if line in [184,185,186]:return 'PCU622---622---'
    if line==269:return 'PCU5221105221103'
    # Portfolio's revised2021 quantity/implicit-price treatment is explicitly
    # described in BEA's2026 update. Other composite dates are not asserted.
    if line==268 and str(date)[:4]>='2021':return 'HISTORY'
    if line in [299,305]:return 'HISTORY' # Do not treat a generic PPI as the unpublished composite.
    return None


def main():
    mapping=json.loads((ROOT/'detailed_results/component_mapping.json').read_text())
    p=bea_table('U20404').loc['2001-01-01':'2026-10-01'];s=bea_table('U20405').reindex(p.index)
    rates=p.apply(monthly_growth);idx=p.index;lines=[r['line'] for r in mapping]
    matrix=rates[lines].to_numpy();pool=np.array([line not in EXCLUDED_POOL for line in lines])
    micro={};mw={}
    for name,ar in [('iw_mean12',False),('iw_ar12',True)]:micro[name],mw[name]=micro_panel(matrix,pool,ar)
    inputs={};prepared={};history_features={};data_paths=[]
    for row in mapping:
        line=row['line'];y=rates[line];history_features[line]=design(y,pd.DataFrame(index=idx)).to_numpy()
        candidates=list(row['candidate_sources'])
        if line in [184,185,186,269]:candidates=[source_override(line,'2019-01-01')]
        row['revised_sources']=candidates
        for source in candidates:
            if source not in inputs:
                special=ROOT/'data'/f'BLS_{source}.csv'
                if source in ['PCU622---622---','PCU5221105221103']:
                    frame=pd.read_csv(special,index_col=0,parse_dates=True)
                    inputs[source]=monthly_growth(frame.iloc[:,0]).reindex(idx);data_paths.append(special)
                else:
                    inputs[source],path=load_input(source,row['kind'],idx)
                    if path:data_paths.append(path)
            prepared[(line,source)]=design(y,pd.DataFrame({source:inputs[source]})).to_numpy()
    lag=s[[str(i) for i in lines]].shift(1).to_numpy() if isinstance(s.columns[0],str) else s[lines].shift(1).to_numpy()
    lag*=np.array([r['sign'] for r in mapping])
    masks={t:np.array([t=='headline' or not r['excluded_from_core'] for r in mapping]) for t in ['core','headline']}
    old=pd.read_csv(ROOT/'detailed_results/monthly_predictions.csv')
    old=old[old.model=='detailed_statistical_bridge']
    dates=idx[(idx>='2013-01-01')&(idx<='2026-10-01')]
    dates=dates[~dates.isin(pd.to_datetime(['2025-10-01','2025-11-01']))]
    baseline_components=pd.read_csv(ROOT/'detailed_results/component_predictions.csv').set_index(['date','line'])
    outputs=[];components=[]
    for date in dates:
        pos=idx.get_loc(date);base=[];chosen=[]
        for row in mapping:
            line=row['line'];override=source_override(line,str(date.date()))
            source=next((v for v in row['revised_sources'] if pd.notna(inputs[v].loc[date])),None)
            if override=='HISTORY':source=None
            f=history_features[line] if source is None else prepared[(line,source)]
            base.append(fast_forecast(rates[line].to_numpy(),f,pos));chosen.append(source)
        base=np.array(base)
        if date.year>=2019:
            for j,line in enumerate(lines):
                if source_override(line,str(date.date())) is None:
                    previous=baseline_components.loc[(str(date.date()),line),'statistical']
                    if not np.isclose(base[j],previous,atol=1e-10,rtol=0):
                        raise AssertionError(f'Unintended baseline change: {line} {date}')
        variants={'source_cleanup_only':base.copy()}
        for name in ['iw_mean12','iw_ar12']:
            v=base.copy()
            for j,line in enumerate(lines):
                if line in HIGH:
                    if not np.isfinite(micro[name][pos,j]):raise ValueError(f'Missing microforecast {line} {date}')
                    v[j]=micro[name][pos,j]
            variants[name]=v
        if not all(np.isfinite(v).all() for v in variants.values()):raise ValueError('Nonfinite component forecast')
        for target,line in [('headline',1),('core',374)]:
            mask=masks[target];actual=float(rates.loc[date,line])
            for model,v in variants.items():
                pred=signed_fisher(v[mask],lag[pos,mask])
                outputs.append(dict(date=str(date.date()),target=target,model=model,prediction=pred,actual=actual))
        if date.year>=2019:
            for j,row in enumerate(mapping):
                if row['line'] in HIGH|{184,185,186,269}:
                    components.append(dict(date=str(date.date()),line=row['line'],name=row['name'],
                        source=chosen[j] or 'history',source_cleanup=base[j],iw_mean12=variants['iw_mean12'][j],
                        iw_ar12=variants['iw_ar12'][j],actual=float(matrix[pos,j]),
                        mean12_individual_weight=float(mw['iw_mean12'][pos,j]),ar12_individual_weight=float(mw['iw_ar12'][pos,j]),
                        latest_target_month=str(idx[pos-1].date())))
    all_predictions=pd.DataFrame(outputs)
    validation=[];selection={}
    for target in ['core','headline']:
        for model in ['iw_mean12','iw_ar12']:
            g=all_predictions[(all_predictions.target==target)&(all_predictions.model==model)&all_predictions.date.between('2016-01-01','2018-12-01')]
            hits=sum(rounded_bin(x)==rounded_bin(y) for x,y in zip(g.prediction,g.actual))
            validation.append(dict(target=target,model=model,correct=hits,n=len(g),mae=float((g.prediction-g.actual).abs().mean())))
        rows=[r for r in validation if r['target']==target]
        selection[target]=min(rows,key=lambda r:(-r['correct'],r['mae'],r['model']))['model']
    (OUT/'locked_selection.json').write_text(json.dumps(selection,indent=2))
    pd.DataFrame(validation).to_csv(OUT/'validation.csv',index=False)
    all_predictions.to_csv(OUT/'all_predictions.csv',index=False)
    test=all_predictions[all_predictions.date>='2019-01-01'].copy()
    benchmark=old[['date','target','prediction','actual']].copy();benchmark['model']='current_model'
    selected=pd.concat([test[(test.target==t)&(test.model==name)] for t,name in selection.items()]);selected=selected.copy();selected['model']='validation_selected'
    test=pd.concat([benchmark,test,selected],ignore_index=True)
    scores=[]
    for (target,model),g in test.groupby(['target','model']):
        assert len(g)==92
        hits=sum(rounded_bin(x)==rounded_bin(y) for x,y in zip(g.prediction,g.actual))
        scores.append(dict(target=target,model=model,correct=hits,n=len(g),exact_accuracy_pct=hits/len(g)*100,
            mae_pp=float((g.prediction-g.actual).abs().mean())))
    test.to_csv(OUT/'monthly_predictions.csv',index=False);pd.DataFrame(scores).to_csv(OUT/'accuracy.csv',index=False)
    pd.DataFrame(components).to_csv(OUT/'component_changes.csv',index=False)
    dependencies=[ROOT/'revised_pce.py',ROOT/'backtest.py',ROOT/'detailed_flash.py',ROOT/'exact_pce.py',
        ROOT/'data/U20404.json',ROOT/'data/U20405.json',ROOT/'detailed_results/component_mapping.json',
        ROOT/'detailed_results/monthly_predictions.csv']+list(set(data_paths))
    (OUT/'input_hashes.json').write_text(json.dumps({str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest() for path in dependencies},indent=2))
    print('Selection locked on2016–2018:',selection)
    print(pd.DataFrame(scores).to_string(index=False))

if __name__=='__main__':main()
