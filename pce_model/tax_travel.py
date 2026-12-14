"""Documented source damping and inverse-error combinations for tax/travel."""
from pathlib import Path
import json
import hashlib
import numpy as np
import pandas as pd
from backtest import bea_table,monthly_growth
from revised_pce import micro_panel,EXCLUDED_POOL
from rolling_architecture import rolling_choice
from aggregate_gate import choose_configuration
from detailed_flash import signed_fisher
from component_select import one_decimal

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'tax_travel_results'
CHILDREN=[335,336,337]


def inverse_error_blend(source,reference,actual,pos):
    if not np.isfinite(reference[pos]):return np.nan,0.
    if pos<12 or not np.isfinite(source[pos]):return float(reference[pos]),0.
    a=source[pos-12:pos]-actual[pos-12:pos]
    b=reference[pos-12:pos]-actual[pos-12:pos]
    if not np.isfinite(a).all() or not np.isfinite(b).all():return float(reference[pos]),0.
    sse_a=float(a@a);sse_b=float(b@b)
    weight=sse_b/(sse_a+sse_b) if sse_a+sse_b>0 else .5
    return float(weight*source[pos]+(1-weight)*reference[pos]),float(weight)


def main():
    OUT.mkdir(exist_ok=True)
    mapping=json.loads((ROOT/'detailed_results/component_mapping.json').read_text());lines=[r['line'] for r in mapping]
    p=bea_table('U20404').loc['2001-01-01':'2026-10-01'];idx=p.index;y=p.apply(monthly_growth)
    spending=bea_table('U20405').reindex(idx);first=idx.get_loc(pd.Timestamp('2013-01-01'))
    positions=range(first,len(idx))
    # Parent334 is replaced, not duplicated, in the paper-method panel.
    panel=[l for l in lines if l!=334]+CHILDREN
    pool=np.array([l not in EXCLUDED_POOL for l in panel]);micro={}
    for suffix,ar in [('mean',False),('ar',True)]:
        micro[suffix],_=micro_panel(y[panel].to_numpy(),pool,ar)
    raw=pd.read_csv(ROOT/'service_gap_results/candidate_forecasts.csv')
    child=pd.read_csv(ROOT/'service_gap_results/travel_child_forecasts.csv')
    def column(frame,line,method):
        rows=frame[(frame.line==line)&(frame.method==method)]
        return pd.Series(rows.prediction.to_numpy(),index=pd.to_datetime(rows.date)).reindex(idx).to_numpy()
    candidates={301:{'baseline':column(raw,301,'incumbent')},334:{'baseline':column(raw,334,'pooled_ar12')}}
    damped=column(raw,301,'x13_bounded_trend');candidates[301]['damped_source']=damped
    tax_blend=np.full(len(idx),np.nan);blend_ledger=[]
    for pos in positions:
        tax_blend[pos],weight=inverse_error_blend(damped,candidates[301]['baseline'],y[301].to_numpy(),pos)
        blend_ledger.append(dict(date=str(idx[pos].date()),line=301,source_weight=weight,
            latest_error_month=str(idx[pos-1].date()),forecast=tax_blend[pos]))
    candidates[301]['adaptive_source_history']=tax_blend
    child_forecasts={}
    for line in CHILDREN:
        j=panel.index(line);source=column(child,line,'enhanced');reference=micro['ar'][:,j]
        adaptive=np.full(len(idx),np.nan)
        for pos in positions:
            adaptive[pos],weight=inverse_error_blend(source,reference,y[line].to_numpy(),pos)
            blend_ledger.append(dict(date=str(idx[pos].date()),line=line,source_weight=weight,
                latest_error_month=str(idx[pos-1].date()),forecast=adaptive[pos]))
        child_forecasts[line]={'iw_ar':reference,'iw_mean':micro['mean'][:,j],'adaptive':adaptive}
    for method in ['iw_ar','iw_mean','adaptive']:
        parent=np.full(len(idx),np.nan)
        for pos in positions:
            values=[child_forecasts[l][method][pos] for l in CHILDREN]
            weights=spending[CHILDREN].shift(1).iloc[pos].to_numpy()
            if np.isfinite(values).all() and np.isfinite(weights).all():parent[pos]=signed_fisher(values,weights)
        candidates[334]['children_'+method]=parent
    current=pd.read_csv(ROOT/'component_selection_results/scored_predictions.csv');current=current[current.model=='component_selected']
    dates=sorted(current.date.unique());selected={};ledger=[];candidate_records=[]
    for line,cand in candidates.items():
        names=list(cand);matrix=np.column_stack(list(cand.values()))
        for method,values in cand.items():
            for pos in positions:candidate_records.append(dict(date=str(idx[pos].date()),line=line,method=method,prediction=float(values[pos]),actual=float(y[line].iloc[pos])))
        for date in dates:
            pos=idx.get_loc(pd.Timestamp(date));which=rolling_choice(matrix,y[line].to_numpy(),pos,60)
            selected[(date,line)]=float(matrix[pos,which])
            ledger.append(dict(date=date,line=line,method=names[which],prediction=float(matrix[pos,which]),
                validation_start=str(idx[pos-60].date()),validation_end=str(idx[pos-1].date())))
    base=pd.read_csv(ROOT/'detailed_results/component_predictions.csv').set_index(['date','line']).statistical
    correction=pd.read_csv(ROOT/'revised_results/component_changes.csv').set_index(['date','line']).source_cleanup;base.loc[correction.index]=correction
    locked=pd.read_csv(ROOT/'component_selection_results/selected_component_predictions.csv').set_index(['date','line']).prediction
    common=base.index.intersection(locked.index);base.loc[common]=locked.loc[common]
    actual=np.zeros((len(dates),2));forecasts=np.zeros((len(dates),4,2));records=[]
    for t,date in enumerate(dates):
        original=np.array([base.loc[(date,l)] for l in lines])
        for j,target in enumerate(['core','headline']):
            old=current[(current.date==date)&(current.target==target)].iloc[0];actual[t,j]=old.actual
            mask=np.array([target=='headline' or not r['excluded_from_core'] for r in mapping])
            weights=spending[lines].shift(1).loc[date].to_numpy()*np.array([r['sign'] for r in mapping]);weights=weights[mask]
            for config in range(4):
                values=original.copy()
                if config&1:values[lines.index(301)]=selected[(date,301)]
                if config&2:values[lines.index(334)]=selected[(date,334)]
                forecasts[t,config,j]=signed_fisher(values[mask],weights)
                records.append(dict(date=date,target=target,configuration=config,prediction=forecasts[t,config,j],actual=old.actual))
            np.testing.assert_allclose(forecasts[t,0,j],old.prediction,rtol=0,atol=1e-10)
    output=[];aggregate_ledger=[]
    labels=['component_selected','rolling_tax','rolling_travel','rolling_tax_travel']
    for t,date in enumerate(dates):
        choice=choose_configuration(forecasts,actual,t)
        aggregate_ledger.append(dict(date=date,configuration=choice,validation_start=dates[t-60] if t>=60 else None,
            validation_end=dates[t-1] if t>=60 else None))
        for j,target in enumerate(['core','headline']):
            for config,model in enumerate(labels):output.append(dict(date=date,target=target,model=model,prediction=forecasts[t,config,j],actual=actual[t,j]))
            output.append(dict(date=date,target=target,model='tax_travel_exact_gate',prediction=forecasts[t,choice,j],actual=actual[t,j]))
    scored=pd.DataFrame(output);scored['correct']=[one_decimal(p)==one_decimal(a) for p,a in zip(scored.prediction,scored.actual)]
    accuracy=[];both=[];pairs=[];rng=np.random.default_rng(71)
    for (target,model),g in scored.groupby(['target','model']):
        accuracy.append(dict(target=target,model=model,correct=int(g.correct.sum()),n=len(g),exact_accuracy_pct=100*g.correct.mean(),mae_pp=float((g.prediction-g.actual).abs().mean())))
        if model=='component_selected':continue
        old=scored[(scored.target==target)&(scored.model=='component_selected')]
        pair=g.merge(old,on=['date','target'],suffixes=('_new','_old')).sort_values('date')
        delta=pair.correct_new.astype(int).to_numpy()-pair.correct_old.astype(int).to_numpy();n=len(delta);draws=[]
        for _ in range(2000):
            starts=rng.integers(0,n,(n+5)//6);sample=np.concatenate([(s+np.arange(6))%n for s in starts])[:n]
            draws.append(delta[sample].mean()*100)
        lo,hi=np.quantile(draws,[.025,.975]);pairs.append(dict(target=target,model=model,rescued=int((delta==1).sum()),spoiled=int((delta==-1).sum()),change_pp=100*delta.mean(),ci95_low_pp=lo,ci95_high_pp=hi))
    for model,g in scored.groupby('model'):
        b=g.pivot(index='date',columns='target',values='correct').all(axis=1)
        both.append(dict(model=model,correct=int(b.sum()),n=len(b),exact_accuracy_pct=100*b.mean()))
    errors=[];cf=pd.DataFrame(candidate_records)
    for (line,method),g in cf[cf.date.isin(dates)].groupby(['line','method']):
        errors.append(dict(line=line,method=method,n=int(g.prediction.notna().sum()),mae_pp=float((g.prediction-g.actual).abs().mean())))
    for name,data in [('accuracy',accuracy),('both_correct',both),('paired_comparison',pairs),('selection_ledger',ledger),('aggregate_ledger',aggregate_ledger),('blend_ledger',blend_ledger),('candidate_forecasts',candidate_records),('component_errors',errors),('configuration_forecasts',records)]:pd.DataFrame(data).to_csv(OUT/f'{name}.csv',index=False)
    scored.to_csv(OUT/'scored_predictions.csv',index=False)
    report='Tax preparation and foreign travel documented-method experiment\n\n'+pd.DataFrame(accuracy).to_string(index=False)+'\n\nBoth correct\n'+pd.DataFrame(both).to_string(index=False)
    report+='\n\nComponent MAE\n'+pd.DataFrame(errors).to_string(index=False)
    report+='\n\nTax: five-year bounded source regression and inverse preceding12-month error combination with historical bridge. '
    report+='Travel: individual/pooled12-month models and inverse-error combination on216-component panel replacing parent with three children; combine source forecasts and IW-AR child forecasts. '
    report+='Source-vs-history blending adapts the published IW principle; it is not the authors exact source model. Category selection uses prior60 calendar months; aggregate exact gate uses prior60 scored months and retains baseline during warmup. '
    report+='All variants reported without selecting a test-wide winner. Latest revised inputs, reused benchmark, estimated airfare weights and generic concurrent X13 limit claims of author replication or live accuracy.\n'
    (OUT/'report.txt').write_text(report,encoding='utf-8')
    files=[Path(__file__),ROOT/'tax_travel_plan.json',ROOT/'service_gap_results/candidate_forecasts.csv',ROOT/'service_gap_results/travel_child_forecasts.csv',ROOT/'data/U20404.json',ROOT/'data/U20405.json']
    (OUT/'input_hashes.json').write_text(json.dumps({str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files},indent=2))
    print(pd.DataFrame(accuracy).to_string(index=False));print(pd.DataFrame(both).to_string(index=False));print(pd.DataFrame(errors).to_string(index=False));print(pd.DataFrame(ledger).groupby(['line','method']).size().to_string())


if __name__=='__main__':main()
