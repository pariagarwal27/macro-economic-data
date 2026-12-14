"""Past-only rolling validation of direct prices, sibling outages and macro inputs.

Research extension, latest-revised data; not a real-time author replication.
All component rates are monthly percent changes throughout this module.
"""
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
from backtest import bea_table, monthly_growth, design
from detailed_flash import load_input, signed_fisher
from exact_pce import fast_forecast
from revised_pce import micro_panel, EXCLUDED_POOL, source_override
from flash_architecture import build_registry
from component_select import one_decimal

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'rolling_architecture_results'
VALIDATION=60
MICRO_LINES={50,207,255,256,268,299,305,334,338,342,180,181,301,328,224}
MACRO_GROUPS={342:'wages',255:'rates',256:'rates',257:'rates',268:'rates',334:'fx',338:'fx'}


def rolling_choice(predictions,actual,pos,window=VALIDATION):
    """Common complete prior calendar window, present forecast availability, incumbent ties."""
    if pos<window:return 0
    errors=predictions[pos-window:pos]-actual[pos-window:pos,None]
    complete=np.isfinite(errors).all(axis=0)&np.isfinite(predictions[pos])
    loss=np.full(predictions.shape[1],np.inf)
    loss[complete]=np.mean(errors[:,complete]**2,axis=0)
    if not np.isfinite(loss).any():return 0
    return int(np.argmin(loss))


def fit_macro(y,features,pos):
    """Fixed ridge1 fit, standardized only on preceding complete observations."""
    a=features[max(0,pos-120):pos];b=y[max(0,pos-120):pos]
    if not np.isfinite(features[pos]).all():return np.nan
    keep=np.isfinite(a).all(axis=1)&np.isfinite(b)
    a=a[keep];b=b[keep]
    if len(b)<48:return np.nan
    mean=a.mean(0);scale=a.std(0);scale[scale<1e-10]=1
    a=(a-mean)/scale
    beta=np.linalg.solve(a.T@a+np.eye(a.shape[1]),a.T@(b-b.mean()))
    return float(b.mean()+((features[pos]-mean)/scale)@beta)


def macro_inputs(index):
    def read(sid,daily=False):
        d=pd.read_csv(ROOT/'data'/f'{sid}.csv',index_col=0,parse_dates=True)
        s=pd.to_numeric(d.iloc[:,0],errors='coerce')
        if daily:s=s.resample('MS').mean()
        return s.reindex(index)
    wage=monthly_growth(read('AHETPI'));sector=monthly_growth(read('CES6500000003'))
    fed=read('FEDFUNDS');treasury=read('GS2')
    dollar=monthly_growth(read('DTWEXBGS',True))
    return {
        'wages':pd.DataFrame({'private_wage_growth':wage,'education_health_wage_growth':sector}).shift(1),
        'rates':pd.DataFrame({'fedfunds_change':fed.diff(),'gs2_change':treasury.diff(),
                             'treasury_fedfunds_spread_change':(treasury-fed).diff()}).shift(1),
        'fx':pd.DataFrame({'broad_dollar_growth':dollar}).shift(1)}


def main():
    OUT.mkdir(exist_ok=True)
    mapping=json.loads((ROOT/'detailed_results/component_mapping.json').read_text())
    registry={r['line']:r for r in build_registry()}
    lines=[r['line'] for r in mapping]
    prices=bea_table('U20404').loc['2001-01-01':'2026-10-01']
    rates=prices.apply(monthly_growth);idx=rates.index;matrix=rates[lines].to_numpy()
    spending=bea_table('U20405').reindex(idx)
    lag=spending[lines].shift(1).mul([r['sign'] for r in mapping],axis=1)
    candidates={};macro=macro_inputs(idx)
    old=pd.read_csv(ROOT/'component_selection_results/scored_predictions.csv')
    benchmark=old[old.model=='component_selected'].copy()
    test_dates=pd.to_datetime(sorted(benchmark.date.unique()))
    first=idx.get_loc(pd.Timestamp('2013-01-01'))
    source_rates={};direct={};source_ledger=[]
    # Existing corrected component forecasts are replayed rather than modified.
    base=pd.read_csv(ROOT/'detailed_results/component_predictions.csv').set_index(['date','line']).statistical
    correction=pd.read_csv(ROOT/'revised_results/component_changes.csv').set_index(['date','line']).source_cleanup
    base.loc[correction.index]=correction
    for j,row in enumerate(mapping):
        line=row['line'];y=matrix[:,j];hist=design(rates[line],pd.DataFrame(index=idx)).to_numpy()
        reg=registry[line];sources={}
        ids=list(row['candidate_sources'])
        override=source_override(line,'2019-01-01')
        if override and override!='HISTORY':ids=[override]
        for sid in ids:
            special=ROOT/'data'/f'BLS_{sid}.csv'
            if sid in ['PCU622---622---','PCU5221105221103']:
                d=pd.read_csv(special,index_col=0,parse_dates=True)
                x=monthly_growth(pd.to_numeric(d.iloc[:,0],errors='coerce')).reindex(idx)
            else:x,_=load_input(sid,row['kind'],idx)
            sources[sid]=(x,design(rates[line],pd.DataFrame({sid:x})).to_numpy())
        inc=np.full(len(idx),np.nan);raw=np.full(len(idx),np.nan)
        for pos in range(first,len(idx)):
            date=idx[pos];ds=str(date.date())
            sid=next((s for s,(x,f) in sources.items() if pd.notna(x.iloc[pos])),None)
            if source_override(line,ds)=='HISTORY':sid=None
            f=hist if sid is None else sources[sid][1]
            if (ds,line) in base.index:
                inc[pos]=base.loc[(ds,line)]
                if date in [test_dates[0],test_dates[len(test_dates)//2],test_dates[-1]]:
                    np.testing.assert_allclose(inc[pos],fast_forecast(y,f,pos),rtol=0,atol=1e-10)
            else:inc[pos]=fast_forecast(y,f,pos)
            # No implicit substitution of NSA for SA in a clean direct-price candidate.
            if reg['ready_for_exact_replication'] and reg['route']=='direct':
                exact=sources.get(reg['source_id'])
                if exact is not None:raw[pos]=exact[0].iloc[pos]
        candidates[line]={'incumbent':inc}
        source_rates[line]=raw
        if reg['ready_for_exact_replication'] and reg['route']=='direct':direct[line]=raw.copy()
        if line in MACRO_GROUPS:
            x=design(rates[line],macro[MACRO_GROUPS[line]]).to_numpy()
            candidates[line]['macro']=np.array([fit_macro(y,x,p) if p>=first else np.nan for p in range(len(idx))])
        if j%50==0:print('Prepared components',j+1,flush=True)
    # Fill actual source outages from contemporaneously observed siblings only.
    for line,values in direct.items():
        parent=registry[line]['parent_line']
        donors=[other for other in direct if other!=line and parent is not None
                and registry[other]['parent_line']==parent]
        for pos in range(first,len(idx)):
            if np.isfinite(values[pos]):continue
            available=[d for d in donors if np.isfinite(source_rates[d][pos])]
            w=np.array([lag.iloc[pos,lines.index(d)] for d in available])
            if len(w) and w.sum()>0:
                values[pos]=float(w@np.array([source_rates[d][pos] for d in available])/w.sum())
                source_ledger.append(dict(date=str(idx[pos].date()),line=line,donors=available,
                                          rule='weighted_observed_same_parent'))
        candidates[line]['direct_or_sibling']=values
    pool=np.array([l not in EXCLUDED_POOL for l in lines])
    for suffix,ar in [('mean12',False),('ar12',True)]:
        combined,_,individual,pooled=micro_panel(matrix,pool,ar,return_parts=True)
        for j,line in enumerate(lines):
            if line not in MICRO_LINES:continue
            for name,data in [('individual',individual),('pooled',pooled),('iw',combined)]:
                candidates[line][f'{name}_{suffix}']=data[:,j]
    variants={'rolling_history':set(),'rolling_direct':{'direct_or_sibling'},
              'rolling_macro':{'macro'},'rolling_full':{'macro','direct_or_sibling'}}
    chosen={model:np.full_like(matrix,np.nan) for model in variants};decisions=[];forecasts=[]
    for j,line in enumerate(lines):
        methods=list(candidates[line]);a=np.column_stack([candidates[line][m] for m in methods])
        for model,extras in variants.items():
            allowed=[m for m in methods if m not in ['macro','direct_or_sibling'] or m in extras]
            cols=[methods.index(m) for m in allowed];p=a[:,cols]
            for date in test_dates:
                pos=idx.get_loc(date);which=rolling_choice(p,matrix[:,j],pos)
                chosen[model][pos,j]=p[pos,which]
                decisions.append(dict(date=str(date.date()),line=line,model=model,method=allowed[which],
                    validation_start=str(idx[pos-60].date()),validation_end=str(idx[pos-1].date()),
                    latest_training_target=str(idx[pos-1].date()),macro_latest_reference=str(idx[pos-1].date()),
                    prediction=float(p[pos,which]),actual=float(matrix[pos,j])))
        # Save raw candidates so selection can be audited independently.
        for name,values in candidates[line].items():
            for pos in range(first,len(idx)):
                forecasts.append(dict(date=str(idx[pos].date()),line=line,method=name,
                                      prediction=float(values[pos]),actual=float(matrix[pos,j])))
    output=[]
    for date in test_dates:
        pos=idx.get_loc(date)
        for target,target_line in [('core',374),('headline',1)]:
            mask=np.array([target=='headline' or not r['excluded_from_core'] for r in mapping])
            actual=float(rates.loc[date,target_line])
            prior=benchmark[(benchmark.date==str(date.date()))&(benchmark.target==target)].iloc[0]
            np.testing.assert_allclose(actual,prior.actual,rtol=0,atol=1e-12)
            for model in variants:
                value=signed_fisher(chosen[model][pos,mask],lag.loc[date].to_numpy()[mask])
                output.append(dict(date=str(date.date()),target=target,model=model,prediction=value,actual=actual))
    combined=pd.concat([benchmark[['date','target','model','prediction','actual']],pd.DataFrame(output)],ignore_index=True)
    combined['correct']=[one_decimal(p)==one_decimal(a) for p,a in zip(combined.prediction,combined.actual)]
    scores=[];both=[];pairs=[];rng=np.random.default_rng(53)
    for (target,model),g in combined.groupby(['target','model']):
        assert len(g)==len(test_dates)
        scores.append(dict(target=target,model=model,correct=int(g.correct.sum()),n=len(g),
            exact_accuracy_pct=100*g.correct.mean(),mae_pp=float((g.prediction-g.actual).abs().mean())))
        if model=='component_selected':continue
        b=combined[(combined.model=='component_selected')&(combined.target==target)]
        pair=g.merge(b,on=['date','target'],suffixes=('_new','_old'),validate='one_to_one').sort_values('date')
        delta=pair.correct_new.astype(int).to_numpy()-pair.correct_old.astype(int).to_numpy();n=len(delta)
        draws=[]
        for _ in range(2000):
            starts=rng.integers(0,n,(n+5)//6)
            sample=np.concatenate([(s+np.arange(6))%n for s in starts])[:n]
            draws.append(delta[sample].mean()*100)
        lo,hi=np.quantile(draws,[.025,.975])
        pairs.append(dict(target=target,model=model,rescued=int((delta==1).sum()),spoiled=int((delta==-1).sum()),
                          change_pp=100*delta.mean(),ci95_low_pp=lo,ci95_high_pp=hi))
    for model,g in combined.groupby('model'):
        correct=g.pivot(index='date',columns='target',values='correct').all(axis=1)
        both.append(dict(model=model,correct=int(correct.sum()),n=len(correct),exact_accuracy_pct=100*correct.mean()))
    pd.DataFrame(scores).to_csv(OUT/'accuracy.csv',index=False)
    pd.DataFrame(both).to_csv(OUT/'both_correct.csv',index=False)
    pd.DataFrame(pairs).to_csv(OUT/'paired_comparison.csv',index=False)
    combined.to_csv(OUT/'scored_predictions.csv',index=False)
    ledger=pd.DataFrame(decisions)
    assert (ledger.validation_end<ledger.date).all() and (ledger.latest_training_target<ledger.date).all()
    ledger.to_csv(OUT/'selection_ledger.csv',index=False)
    pd.DataFrame(forecasts).to_csv(OUT/'candidate_forecasts.csv',index=False)
    pd.DataFrame(source_ledger,columns=['date','line','donors','rule']).to_csv(OUT/'sibling_imputations.csv',index=False)
    ledger.groupby(['model','method']).size().rename('component_months').to_csv(OUT/'method_usage.csv')
    inputs=list((ROOT/'data').glob('*.csv'))+[ROOT/'data/U20404.json',ROOT/'data/U20405.json',Path(__file__)]
    (OUT/'input_hashes.json').write_text(json.dumps({str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},indent=2))
    (OUT/'report.txt').write_text(
        'Rolling PCE architecture research backtest\n\n'+pd.DataFrame(scores).to_string(index=False)+
        '\n\nBoth correct\n'+pd.DataFrame(both).to_string(index=False)+
        '\n\nPaired exact comparisons\n'+pd.DataFrame(pairs).to_string(index=False)+
        '\n\nMethods: fixed 60 calendar month component-MSE validation; fixed 120 month ridge fits; all macro inputs lagged one month. '
        'Incomplete validation candidates cannot win. Historical targets are excluded from current-month fits and selection. '
        'Direct prices limited to mapping candidates without flagged source/seasonal gaps. '
        'No output offsets, rounded-output calibration, pandemic exclusion, aggregate winner tuning or changing Fisher weights. '
        'All variants reported; winner not deployed automatically.\n\n'
        'Limits: latest revised histories, not release vintages; source concordance not fully reconstructed; reused historical test set. '
        'Macro proxies are research inputs, not exact BEA formulas. Rate proxies are not measured bank net interest margins. '
        'The downloaded SNDR savings-rate series starts in April 2021 and was excluded before examining scores because it cannot support the historical validation window. '
        'Foreign travel remains grouped because detailed composite weights are unavailable. '
        'No full X-13 replication or full Cleveland DMS implementation is claimed.\n',encoding='utf-8')
    print(pd.DataFrame(scores).to_string(index=False));print(pd.DataFrame(both).to_string(index=False))


if __name__=='__main__':main()
