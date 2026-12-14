"""Targeted missing-source, source-wedge, concurrent X13 and travel backtest."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
import subprocess
import numpy as np
import pandas as pd
from backtest import bea_table,monthly_growth,design
from detailed_flash import signed_fisher
from rolling_architecture import fit_macro,rolling_choice
from exact_pce import fast_forecast
from flash_architecture import hierarchy
from mapping_audit import build_audited_mapping
from component_select import one_decimal

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'service_gap_results'
EXE=ROOT/'vendor/x13b61/x13as_ascii.exe'
SERVICE_LINES=[180,181,224,301]
TRAVEL_LINES=[335,336,337]


def bounded_bridge(y,x,pos):
    a=x[max(0,pos-60):pos];b=y[max(0,pos-60):pos]
    valid=np.isfinite(a)&np.isfinite(b);a=a[valid];b=b[valid]
    if len(a)<24 or not np.isfinite(x[pos]):return np.nan
    variance=np.sum((a-a.mean())**2)
    slope=np.clip(np.sum((a-a.mean())*(b-b.mean()))/variance,0,1) if variance>1e-10 else 0
    return float(b.mean()+slope*(x[pos]-a.mean()))


def constrained_blend(y,x,z,pos):
    a=x[max(0,pos-120):pos];b=z[max(0,pos-120):pos];target=y[max(0,pos-120):pos]
    valid=np.isfinite(a)&np.isfinite(b)&np.isfinite(target)
    if valid.sum()<48 or not np.isfinite([x[pos],z[pos]]).all():return np.nan
    delta=a[valid]-b[valid];den=delta@delta
    weight=float(np.clip(delta@(target[valid]-b[valid])/den,0,1)) if den>1e-10 else .5
    return float(weight*x[pos]+(1-weight)*z[pos])


def seasonal_wedge(y,x,index,pos):
    start=max(0,pos-60);gap=y[start:pos]-x[start:pos]
    valid=np.isfinite(gap)
    if valid.sum()<24 or not np.isfinite(x[pos]):return np.nan
    same=(index[start:pos].month==index[pos].month)&valid
    correction=(gap[same].sum()+3*gap[valid].mean())/(same.sum()+3)
    return float(x[pos]+correction)


def medical_substitute(line,observed,weights,tree):
    """Nearest informative actual ancestor, restricted to healthcare subtree."""
    parent=tree[line]['parent_line']
    while parent is not None and parent not in [151,150,1]:
        donors=[]
        for other,value in observed.items():
            if other==line or not np.isfinite(value):continue
            ancestor=other
            while ancestor is not None and ancestor!=parent:ancestor=tree[ancestor]['parent_line']
            if ancestor==parent and weights.get(other,0)>0:donors.append(other)
        if donors:
            w=np.array([weights[d] for d in donors]);v=np.array([observed[d] for d in donors])
            return float(w@v/w.sum()),sorted(donors),parent
        if parent==172:break
        parent=tree[parent]['parent_line']
    return np.nan,[],None


def read_level(sid,index):
    options=[ROOT/'data'/f'BLS_{sid}.csv',ROOT/'data'/f'{sid}.csv']
    p=next((p for p in options if p.exists()),None)
    if p is None:return pd.Series(np.nan,index=index)
    frame=pd.read_csv(p,index_col=0,parse_dates=True)
    return pd.to_numeric(frame.iloc[:,0],errors='coerce').reindex(index)


def concurrent_x13(sid,levels,index,first):
    """Re-estimate seasonal factors on each source prefix; no whole-sample filtering."""
    work=OUT/'x13_work'/sid;work.mkdir(parents=True,exist_ok=True)
    result=np.full(len(index),np.nan);ledger=[]
    for pos in range(first,len(index)):
        raw=levels.iloc[:pos+1]
        if pd.isna(raw.iloc[-1]):continue
        raw=raw.loc[raw.first_valid_index():].interpolate(limit_area='inside')
        if len(raw)<60 or raw.isna().any() or (raw<=0).any():continue
        start=f'{raw.index[0].year}.{raw.index[0].month}'
        spec='series { start='+start+' period=12 data=(\n'+'\n'.join(f'{v:.10f}' for v in raw)+'\n) }\n'
        spec+='transform { function=log }\narima { model=(0 1 1)(0 1 1) }\nx11 { save=(d11) }\n'
        (work/'series.spc').write_text(spec)
        output=work/'series.d11'
        if output.exists():output.unlink()
        try:
            process=subprocess.run([str(EXE.resolve()),'series'],cwd=work,capture_output=True,text=True,timeout=20)
            if process.returncode!=0 or not output.exists():raise ValueError('X13 estimation failed')
            rows=[]
            for text in output.read_text().splitlines():
                match=re.match(r'^\s*(\d{6})\s+([-+0-9.Ee]+)',text)
                if match:rows.append((match.group(1),float(match.group(2))))
            assert rows[-1][0]==index[pos].strftime('%Y%m')
            result[pos]=100*(rows[-1][1]/rows[-2][1]-1)
            ledger.append(dict(source=sid,date=str(index[pos].date()),latest_source_month=str(raw.index[-1].date()),
                specification_sha256=hashlib.sha256(spec.encode()).hexdigest(),status='ok'))
        except (ValueError,subprocess.TimeoutExpired,AssertionError):
            ledger.append(dict(source=sid,date=str(index[pos].date()),status='failed'))
    print('Concurrent X13 completed',sid,'origins',len(ledger),flush=True)
    return sid,result,ledger


def main():
    OUT.mkdir(exist_ok=True)
    prices=bea_table('U20404').loc['2001-01-01':'2026-10-01'];idx=prices.index
    rates=prices.apply(monthly_growth);spend=bea_table('U20405').reindex(idx)
    mapping=json.loads((ROOT/'detailed_results/component_mapping.json').read_text());lines=[r['line'] for r in mapping]
    audited=build_audited_mapping();tree=hierarchy()
    first=idx.get_loc(pd.Timestamp('2013-01-01'));positions=range(first,len(idx))
    # Forecast definitions fixed in service_gaps_plan.json before scoring.
    sources=['CUUR0000SEMC04','CUUR0000SS68023','CUUR0000SS62055','PCU4811114811112','EIUIV142']
    levels={sid:read_level(sid,idx) for sid in sources}
    raw={sid:monthly_growth(s).to_numpy() for sid,s in levels.items()}
    with ThreadPoolExecutor(max_workers=5) as pool:
        completed=list(pool.map(lambda sid:concurrent_x13(sid,levels[sid],idx,first),sources))
    adjusted={sid:values for sid,values,_ in completed}
    seasonal_ledger=[row for _,_,ledger in completed for row in ledger]
    pd.DataFrame(seasonal_ledger).to_csv(OUT/'x13_origins.csv',index=False)
    source_table=pd.DataFrame({f'{s}_raw':raw[s] for s in sources},index=idx)
    for s in sources:source_table[f'{s}_concurrent_x13']=adjusted[s]
    source_table.to_csv(OUT/'source_monthly_changes.csv')
    observed_sources={r['line']:monthly_growth(read_level(r['source_id'],idx)).to_numpy()
        for r in audited if r['mapping_type']=='direct' and r['line'] not in [180,181]}
    medical=raw['CUUR0000SEMC04'].copy();outages=[]
    for pos in positions:
        if np.isfinite(medical[pos]):continue
        observed={line:values[pos] for line,values in observed_sources.items()}
        weights={line:float(spend[line].shift(1).iloc[pos]) for line in observed}
        val,donors,parent=medical_substitute(180,observed,weights,tree)
        medical[pos]=val
        outages.append(dict(date=str(idx[pos].date()),group=parent,donors=';'.join(map(str,donors)),prediction=val))
    pd.DataFrame(outages).to_csv(OUT/'medical_outages.csv',index=False)
    existing=pd.read_csv(ROOT/'rolling_architecture_results/candidate_forecasts.csv')
    candidates={}
    for line,sid in [(180,'CUUR0000SEMC04'),(181,'CUUR0000SEMC04'),(224,'CUUR0000SS62055'),(301,'CUUR0000SS68023')]:
        old=existing[(existing.line==line)&~existing.method.isin(['macro','direct_or_sibling'])]
        pivot=old.pivot(index='date',columns='method',values='prediction');pivot.index=pd.to_datetime(pivot.index)
        pivot=pivot.reindex(idx);methods=['incumbent']+[n for n in pivot.columns if n!='incumbent']
        cand={n:pivot[n].to_numpy() for n in methods};y=rates[line].to_numpy()
        source=medical if line in [180,181] else raw[sid]
        for label,values in [('source_parent',source),('x13',adjusted[sid])]:
            direct=np.full(len(idx),np.nan);wedge=direct.copy();trend=direct.copy()
            for pos in positions:
                fallback=float(np.nanmean(y[max(0,pos-12):pos]))
                direct[pos]=values[pos] if np.isfinite(values[pos]) else fallback
                w=seasonal_wedge(y,values,idx,pos);t=bounded_bridge(y,values,pos)
                wedge[pos]=w if np.isfinite(w) else fallback
                trend[pos]=t if np.isfinite(t) else fallback
            cand[label]=direct;cand[label+'_wedge']=wedge
            if line==301:cand[label+'_bounded_trend']=trend
        candidates[line]=cand
    # Disaggregate outgoing travel into passenger fares, travel abroad, students.
    child_predictions={}
    frame=pd.read_csv(ROOT/'data/DTWEXBGS.csv',index_col=0,parse_dates=True)
    fx=monthly_growth(pd.to_numeric(frame.iloc[:,0],errors='coerce').resample('MS').mean().reindex(idx)).shift(1)
    for line in TRAVEL_LINES:
        y=rates[line].to_numpy();hist=design(rates[line],pd.DataFrame(index=idx)).to_numpy()
        f=design(rates[line],pd.DataFrame({'dollar_lag1':fx},index=idx)).to_numpy()
        history=np.full(len(idx),np.nan);enhanced=history.copy()
        for pos in positions:
            history[pos]=fast_forecast(y,hist,pos)
            if line==335:
                value=constrained_blend(y,adjusted['EIUIV142'],adjusted['PCU4811114811112'],pos)
                if not np.isfinite(value):value=bounded_bridge(y,adjusted['PCU4811114811112'],pos)
            else:value=fit_macro(y,f,pos)
            enhanced[pos]=value if np.isfinite(value) else history[pos]
        child_predictions[line]={'history':history,'enhanced':enhanced}
    parent_old=existing[(existing.line==334)&~existing.method.isin(['macro','direct_or_sibling'])]
    pivot=parent_old.pivot(index='date',columns='method',values='prediction');pivot.index=pd.to_datetime(pivot.index);pivot=pivot.reindex(idx)
    candidates[334]={n:pivot[n].to_numpy() for n in ['incumbent']+[m for m in pivot.columns if m!='incumbent']}
    for method in ['history','enhanced']:
        parent=np.full(len(idx),np.nan)
        for pos in positions:
            values=[child_predictions[l][method][pos] for l in TRAVEL_LINES]
            w=spend[TRAVEL_LINES].shift(1).iloc[pos].to_numpy()
            if np.isfinite(values).all() and np.isfinite(w).all():parent[pos]=signed_fisher(values,w)
        candidates[334]['children_'+method]=parent
    current=pd.read_csv(ROOT/'component_selection_results/scored_predictions.csv')
    current=current[current.model=='component_selected'][['date','target','model','prediction','actual']]
    dates=sorted(current.date.unique());ledger=[];selected={};raw_records=[]
    for line,cand in candidates.items():
        names=list(cand);a=np.column_stack(list(cand.values()));y=rates[line].to_numpy()
        for name,values in cand.items():
            for pos in positions:raw_records.append(dict(date=str(idx[pos].date()),line=line,method=name,prediction=float(values[pos]),actual=float(y[pos])))
        for ds in dates:
            pos=idx.get_loc(pd.Timestamp(ds));which=rolling_choice(a,y,pos,60)
            selected[(ds,line)]=float(a[pos,which])
            ledger.append(dict(date=ds,line=line,method=names[which],prediction=float(a[pos,which]),actual=float(y[pos]),
                validation_start=str(idx[pos-60].date()),validation_end=str(idx[pos-1].date()),latest_target_month=str(idx[pos-1].date())))
    base=pd.read_csv(ROOT/'detailed_results/component_predictions.csv').set_index(['date','line']).statistical
    correction=pd.read_csv(ROOT/'revised_results/component_changes.csv').set_index(['date','line']).source_cleanup;base.loc[correction.index]=correction
    chosen=pd.read_csv(ROOT/'component_selection_results/selected_component_predictions.csv').set_index(['date','line']).prediction
    common=base.index.intersection(chosen.index);base.loc[common]=chosen.loc[common]
    variants={'rolling_services':SERVICE_LINES,'rolling_travel':[334],'rolling_all_gaps':SERVICE_LINES+[334]}
    output=[]
    for ds in dates:
        original=np.array([base.loc[(ds,l)] for l in lines]);pos=idx.get_loc(pd.Timestamp(ds))
        for target in ['core','headline']:
            mask=np.array([target=='headline' or not r['excluded_from_core'] for r in mapping])
            w=spend[lines].shift(1).loc[ds].to_numpy()*np.array([r['sign'] for r in mapping]);w=w[mask]
            old=current[(current.date==ds)&(current.target==target)].iloc[0]
            np.testing.assert_allclose(signed_fisher(original[mask],w),old.prediction,rtol=0,atol=1e-10)
            for model,changes in variants.items():
                values=original.copy()
                for line in changes:values[lines.index(line)]=selected[(ds,line)]
                output.append(dict(date=ds,target=target,model=model,prediction=signed_fisher(values[mask],w),actual=float(old.actual)))
    scored=pd.concat([current,pd.DataFrame(output)],ignore_index=True)
    scored['correct']=[one_decimal(p)==one_decimal(a) for p,a in zip(scored.prediction,scored.actual)]
    accuracy=[];both=[];pairs=[]
    for (target,model),g in scored.groupby(['target','model']):
        accuracy.append(dict(target=target,model=model,correct=int(g.correct.sum()),n=len(g),exact_accuracy_pct=100*g.correct.mean(),mae_pp=float((g.prediction-g.actual).abs().mean())))
        if model!='component_selected':
            old=scored[(scored.target==target)&(scored.model=='component_selected')]
            p=g.merge(old,on=['date','target'],suffixes=('_new','_old'),validate='one_to_one')
            pairs.append(dict(target=target,model=model,rescued=int((p.correct_new&~p.correct_old).sum()),spoiled=int((~p.correct_new&p.correct_old).sum())))
    for model,g in scored.groupby('model'):
        b=g.pivot(index='date',columns='target',values='correct').all(axis=1)
        both.append(dict(model=model,correct=int(b.sum()),n=len(b),exact_accuracy_pct=100*b.mean()))
    for name,data in [('accuracy',accuracy),('both_correct',both),('paired_comparison',pairs),('selection_ledger',ledger),('candidate_forecasts',raw_records)]:pd.DataFrame(data).to_csv(OUT/f'{name}.csv',index=False)
    errors=[]
    candidate_frame=pd.DataFrame(raw_records)
    for (line,method),g in candidate_frame[candidate_frame.date.isin(dates)].groupby(['line','method']):
        errors.append(dict(line=line,method=method,n=len(g),mae_pp=float((g.prediction-g.actual).abs().mean()),
                           mse_pp2=float(((g.prediction-g.actual)**2).mean())))
    pd.DataFrame(errors).to_csv(OUT/'component_errors.csv',index=False)
    selection_frame=pd.DataFrame(ledger)
    assert (selection_frame.validation_end<selection_frame.date).all()
    assert (selection_frame.latest_target_month<selection_frame.date).all()
    seasonal_frame=pd.DataFrame(seasonal_ledger)
    ok=seasonal_frame[seasonal_frame.status=='ok']
    assert (ok.latest_source_month<=ok.date).all()
    scored.to_csv(OUT/'scored_predictions.csv',index=False)
    child_rows=[dict(date=str(idx[pos].date()),line=l,method=m,prediction=float(v[pos])) for l,d in child_predictions.items() for m,v in d.items() for pos in positions]
    pd.DataFrame(child_rows).to_csv(OUT/'travel_child_forecasts.csv',index=False)
    pd.DataFrame(ledger).groupby(['line','method']).size().rename('months').to_csv(OUT/'method_usage.csv')
    files=[Path(__file__),EXE,ROOT/'service_gaps_plan.json',ROOT/'data/U20404.json',ROOT/'data/U20405.json',
           ROOT/'rolling_architecture_results/candidate_forecasts.csv',ROOT/'component_selection_results/scored_predictions.csv',
           ROOT/'component_selection_results/selected_component_predictions.csv',ROOT/'revised_results/component_changes.csv',
           ROOT/'detailed_results/component_predictions.csv']+list((ROOT/'data').glob('*.csv'))
    (OUT/'input_hashes.json').write_text(json.dumps({str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files},indent=2))
    report='Service gap backtest\n\n'+pd.DataFrame(accuracy).to_string(index=False)+'\n\nBoth correct\n'+pd.DataFrame(both).to_string(index=False)
    report+='\n\nFixed past60-month component MSE selection; fit120 months; all same92 scored months. Original baseline independently replayed. '
    report+='Concurrent Census X13 build61, fixed airline model, is a research specification; unpublished BEA seasonal settings are not reproduced exactly. '
    report+='Medical donors climb only to the nearest informative healthcare ancestor; source NSA rates used as published. Donor grouping beyond immediate parent is an explicit adaptation. '
    report+='Tax trend slope bounded0..1; seasonal/source wedge uses only prior residuals. Airfare blend weights fitted from past outcomes, not official BEA weights. '
    report+='Travel335/336/337 forecast separately, combined with lagged spending. FX is lagged one month. No target-month PCE or spending is read by any forecast. '
    report+='Latest revised inputs, assumed CPI/PPI/import availability, reused test benchmark; not a release-vintage backtest. No automatic winner deployment.\n'
    report+='\nX13 origin status counts\n'+seasonal_frame.groupby(['source','status']).size().to_string()
    (OUT/'report.txt').write_text(report,encoding='utf-8')
    print(pd.DataFrame(accuracy).to_string(index=False));print(pd.DataFrame(both).to_string(index=False));print(pd.DataFrame(ledger).groupby(['line','method']).size().to_string())


if __name__=='__main__':main()
