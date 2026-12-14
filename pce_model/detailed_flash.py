"""Granular Flash-PCE-style price mapping; compare without altering the original run."""
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
from backtest import bea_table, monthly_growth, component_forecast, design, metrics, ROOT, DATA

OUT=ROOT/'detailed_results'
OUT.mkdir(exist_ok=True)
WINDOW=120
SEASONAL_PRIOR=3.0


def signed_fisher(rates,spending):
    """Lag-share Flash PCE approximation, including subtraction categories."""
    r=np.asarray(rates,float);w=np.asarray(spending,float)
    if not np.isfinite(r).all() or not np.isfinite(w).all() or w.sum()<=0 or (r<=-100).any():
        raise ValueError('Invalid Fisher inputs')
    w=w/w.sum();rel=1+r/100
    laspeyres=w@rel;inverse_paasche=w@(1/rel)
    if laspeyres<=0 or inverse_paasche<=0:raise ValueError('Nonpositive index basket')
    return float(100*(np.sqrt(laspeyres/inverse_paasche)-1))


def direct_forecast(y,x,date,window=WINDOW):
    """Coefficient-one price pass-through plus a past-only seasonal/source wedge.

    The month-specific residual mean is shrunk toward the overall historical
    residual by three observations. This approximates source adjustments; it
    does not reproduce BEA X-13 seasonal adjustment.
    """
    if pd.isna(x.loc[date]):raise ValueError('Current source observation unavailable')
    history=(y-x).loc[y.index<date].tail(window).dropna()
    if len(history)<24:return float(x.loc[date])
    same_month=history[history.index.month==date.month]
    correction=(same_month.sum()+SEASONAL_PRIOR*history.mean())/(len(same_month)+SEASONAL_PRIOR)
    return float(x.loc[date]+correction)


def load_input(series_id,kind,index):
    path=DATA/(f'BLS_{series_id}.csv' if kind=='CPI' else f'{series_id}.csv')
    if not path.exists():return pd.Series(np.nan,index=index),None
    frame=pd.read_csv(path,index_col=0,parse_dates=True)
    return monthly_growth(pd.to_numeric(frame.iloc[:,0],errors='coerce')).reindex(index),path


def forecast_month(mapping,rates,spend,inputs,date,prepared=None,fallback_features=None):
    """Forecast without reading target-month PCE prices or spending."""
    prepared={} if prepared is None else prepared
    fallback_features={} if fallback_features is None else fallback_features
    variants={m:[] for m in ['detailed_raw_pass_through','detailed_flash_adjusted','detailed_statistical_bridge']}
    details=[];observed=[]
    for row in mapping:
        line=row['line'];y=rates[line]
        source=next((s for s in row['candidate_sources'] if pd.notna(inputs[s].loc[date])),None)
        if row.get('historical_source_change') and line==268 and date>=pd.Timestamp('2026-09-01'):
            source=None
        empty=pd.DataFrame(index=rates.index)
        fallback=component_forecast(y,empty,date,features=fallback_features.get(line))
        if source is None:
            raw=adjusted=statistical=fallback
        else:
            raw=float(inputs[source].loc[date])
            adjusted=direct_forecast(y,inputs[source],date)
            statistical=component_forecast(y,pd.DataFrame({source:inputs[source]}),date,
                features=prepared.get((line,source)))
        for model,value in zip(variants,[raw,adjusted,statistical]):variants[model].append(value)
        observed.append(source is not None)
        details.append(dict(line=line,source=source or 'univariate',raw=raw,adjusted=adjusted,statistical=statistical))
    weights=spend[[r['line'] for r in mapping]].shift(1).loc[date].to_numpy(float)
    weights*=np.array([r['sign'] for r in mapping])
    predictions={}
    for target in ['headline','core']:
        mask=np.array([target=='headline' or not r['excluded_from_core'] for r in mapping])
        predictions[target]={model:signed_fisher(np.array(values)[mask],weights[mask]) for model,values in variants.items()}
    return predictions,details,observed


def run():
    mapping=json.loads((DATA/'detailed_component_mapping.json').read_text())
    prices=bea_table('U20404').loc['2001-01-01':'2026-10-01']
    spend=bea_table('U20405').reindex(prices.index)
    rates=prices.apply(monthly_growth)
    original=pd.read_csv(ROOT/'results/monthly_predictions.csv')
    dates=pd.to_datetime(sorted(original.date.unique()))
    groups=[r['line'] for r in mapping];sign=np.array([r['sign'] for r in mapping])
    partition=spend[groups].mul(sign,axis=1)
    for target,line in [('headline',1),('core',374)]:
        cols=[r['line'] for r in mapping if target=='headline' or not r['excluded_from_core']]
        gap=(partition[cols].sum(axis=1)-spend[line]).abs()
        if gap.loc['2009':].max()>30:raise ValueError(f'{target} partition does not reconcile')
    # Keep every source variant separate, so an NSA fallback gets its own history
    # of PCE/source differences rather than being spliced into an SA series.
    inputs={};paths={};prepared={};fallback_features={}
    for row in mapping:
        line=row['line'];y=rates[line]
        fallback_features[line]=design(y,pd.DataFrame(index=prices.index))
        ids=[]
        if row['source_id']:
            ids.append(row['source_id'])
            if row['kind']=='CPI' and ids[0].startswith('CUSR'):
                ids.append(ids[0].replace('CUSR','CUUR',1))
        for source in ids:
            if source not in inputs:
                inputs[source],path=load_input(source,row['kind'],prices.index)
                if path:paths[source]=path
            prepared[(line,source)]=design(y,pd.DataFrame({source:inputs[source]}))
        row['candidate_sources']=ids
    predictions=[];component_rows=[];coverage_rows=[]
    for date in dates:
        month_predictions,details,observed=forecast_month(mapping,rates,spend,inputs,date,prepared,fallback_features)
        for row,detail in zip(mapping,details):
            line=row['line'];y=rates[line]
            component_rows.append(dict(date=str(date.date()),line=line,name=row['name'],
                kind=row['kind'],source=detail['source'],raw=detail['raw'],adjusted=detail['adjusted'],
                statistical=detail['statistical'],actual=float(y.loc[date]),
                lagged_signed_spending=float(partition[line].shift(1).loc[date]),
                latest_training_month=str((date-pd.offsets.MonthBegin()).date())))
        for target,line in [('headline',1),('core',374)]:
            mask=np.array([target=='headline' or not r['excluded_from_core'] for r in mapping])
            w=partition.shift(1).loc[date].to_numpy(float)[mask]
            actual=float(rates.loc[date,line])
            old=original[(original.target==target)&(original.date==str(date.date()))]
            if len(old)!=6 or not np.allclose(old.actual,actual,atol=1e-12,rtol=0):raise ValueError('Target vintage changed')
            for model,pred in month_predictions[target].items():
                predictions.append(dict(date=str(date.date()),target=target,model=model,
                    prediction=pred,actual=actual,error=pred-actual))
            obs=np.array(observed)[mask]
            coverage_rows.append(dict(date=str(date.date()),target=target,
                direct_price_net_weight_pct=float(w[obs].sum()/w.sum()*100),
                direct_price_gross_weight_pct=float(np.abs(w[obs]).sum()/np.abs(w).sum()*100),
                mapped_categories=int(obs.sum()),total_categories=int(mask.sum())))
        if date.month==12:print('Finished detailed',date.strftime('%Y-%m'),flush=True)
    new=pd.DataFrame(predictions)
    old=original[original.model=='component_cpi_ppi'][new.columns].copy()
    old['model']='original_39_component'
    combined=pd.concat([old,new],ignore_index=True)
    combined.to_csv(OUT/'monthly_predictions.csv',index=False)
    pd.DataFrame(component_rows).to_csv(OUT/'component_predictions.csv',index=False)
    coverage=pd.DataFrame(coverage_rows)
    coverage.to_csv(OUT/'source_coverage.csv',index=False)
    summary=[]
    for label,start,end in [('all','2019-01-01','2026-10-01'),('2019','2019-01-01','2019-12-01'),
        ('2020-2022','2020-01-01','2022-12-01'),('2023-onward','2023-01-01','2026-10-01')]:
        sub=combined[combined.date.between(start,end)]
        for (target,model),g in sub.groupby(['target','model']):
            summary.append(dict(period=label,target=target,model=model,**metrics(g)))
    accuracy=pd.DataFrame(summary);accuracy.to_csv(OUT/'accuracy.csv',index=False)
    (OUT/'component_mapping.json').write_text(json.dumps(mapping,indent=2))
    used={str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest() for path in paths.values()}
    for source,path in paths.items():
        metadata_path=path.with_suffix('.meta.json')
        if metadata_path.exists():used[str(metadata_path.relative_to(ROOT))]=hashlib.sha256(metadata_path.read_bytes()).hexdigest()
    for name in ['U20404.json','U20405.json','bea_source_mapping.xlsx','detailed_component_mapping.json']:
        used['data/'+name]=hashlib.sha256((DATA/name).read_bytes()).hexdigest()
    (OUT/'input_hashes.json').write_text(json.dumps(used,indent=2))
    metadata=dict(categories=len(mapping),cpi_categories=sum(r['kind']=='CPI' for r in mapping),
        ppi_categories=sum(r['kind']=='PPI' for r in mapping),unique_cpi_sources=len({r['source_id'] for r in mapping if r['kind']=='CPI'}),
        unique_ppi_sources=len({r['source_id'] for r in mapping if r['kind']=='PPI'}),
        test_months=len(dates),start=str(dates.min().date()),end=str(dates.max().date()),
        training_window_months=WINDOW,seasonal_prior_observations=SEASONAL_PRIOR,
        average_net_source_coverage=coverage.groupby('target').direct_price_net_weight_pct.mean().to_dict(),
        limitations=['Latest revised inputs, not first-release vintages',
            'Current source map with limited historical overrides; not a full historical map reconstruction',
            'Past-only residual correction approximates BEA seasonal adjustment; no X-13 replication',
            'Some PPI matches remain proxies, recorded in the mapping',
            'Repeated historical benchmark, not a new untouched holdout'],
        source_audit='Original dental category used hospital CPI SEMD; detailed mapping uses dental SEMC02. Original nursing PPI covered Medicare/Medicaid only; detailed mapping uses total nursing-care PPI. Original scores preserved.')
    (OUT/'summary.json').write_text(json.dumps(metadata,indent=2))
    print(accuracy[accuracy.period=='all'].to_string(index=False))
    print(json.dumps(metadata,indent=2))


if __name__=='__main__':run()
