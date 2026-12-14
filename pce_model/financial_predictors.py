"""Targeted portfolio PPI, equity, deposit-spread and nonprofit predictor experiment."""
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
from backtest import bea_table,monthly_growth,design
from rolling_architecture import fit_macro,rolling_choice
from detailed_flash import signed_fisher
from component_select import one_decimal

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'financial_predictor_results'
TARGETS=[255,256,257,268,342]


def deposit_series(old,new,index):
    old=old.reindex(index);new=new.reindex(index)
    level=old.where(index<pd.Timestamp('2021-04-01'),new)
    regime=pd.Series((index>=pd.Timestamp('2021-04-01')).astype(float),index=index)
    change=level.diff()
    change.loc[regime.diff().fillna(0).ne(0)]=np.nan
    return level,change,regime


def predictors(index):
    def read(sid,frequency=None):
        p=ROOT/'data'/f'{sid}.csv'
        frame=pd.read_csv(p,index_col=0,parse_dates=True)
        s=pd.to_numeric(frame.iloc[:,0],errors='coerce')
        if frequency:s=s.resample('MS').mean()
        return s.reindex(index)
    fed=read('FEDFUNDS');gs2=read('GS2')
    dep,dep_change,regime=deposit_series(read('SAVNRNJ','weekly'),read('SNDR'),index)
    oldppi=monthly_growth(read('WPU402'))
    industryppi=monthly_growth(read('PCU523940523940'))
    stock=monthly_growth(read('SP500','daily'))
    wage=monthly_growth(read('CES6500000003'));allwage=monthly_growth(read('AHETPI'))
    rate=pd.DataFrame({'fed_change':fed.diff(),'gs2_change':gs2.diff(),
                       'yield_spread':gs2-fed}).shift(1)
    deposit=pd.DataFrame({'fed_deposit_spread':fed-dep,'treasury_deposit_spread':gs2-dep,
                          'deposit_change':dep_change,'deposit_definition':regime}).shift(1)
    wages=pd.DataFrame({'health_education_wage':wage,'private_wage':allwage}).shift(1)
    portfolio=pd.DataFrame({'portfolio_ppi_current':oldppi,'portfolio_ppi_lag1':oldppi.shift(1),
                            'portfolio_ppi_lag2':oldppi.shift(2)})
    equity=pd.DataFrame({'sp500_lag1':stock.shift(1),'sp500_lag2':stock.shift(2),
                         'sp500_lag3':stock.shift(3)})
    return {'rates':rate,'deposit_spreads':deposit,'wages':wages,
            'wages_rates':pd.concat([wages,rate],axis=1),
            'wages_deposit':pd.concat([wages,deposit],axis=1),
            'portfolio_ppi':portfolio,
            'portfolio_ppi_equity':pd.concat([portfolio,equity],axis=1),
            'portfolio_industry_ppi':pd.DataFrame({'ppi_current':industryppi,'ppi_lag1':industryppi.shift(1)}),
            'portfolio_equity':equity}


def main():
    OUT.mkdir(exist_ok=True)
    mapping=json.loads((ROOT/'detailed_results/component_mapping.json').read_text())
    lines=[r['line'] for r in mapping]
    prices=bea_table('U20404').loc['2001-01-01':'2026-10-01'];idx=prices.index
    rates=prices.apply(monthly_growth)
    spend=bea_table('U20405').reindex(idx)[lines].shift(1).mul([r['sign'] for r in mapping],axis=1)
    current=pd.read_csv(ROOT/'component_selection_results/scored_predictions.csv')
    current=current[current.model=='component_selected'][['date','target','model','prediction','actual']]
    dates=sorted(current.date.unique())
    base=pd.read_csv(ROOT/'detailed_results/component_predictions.csv').set_index(['date','line']).statistical
    correction=pd.read_csv(ROOT/'revised_results/component_changes.csv').set_index(['date','line']).source_cleanup
    base.loc[correction.index]=correction
    selected=pd.read_csv(ROOT/'component_selection_results/selected_component_predictions.csv').set_index(['date','line']).prediction
    # Changes to the benchmark are confined to the five named categories.
    current_components=base.copy()
    current_components.loc[selected.index.intersection(base.index)]=selected.loc[selected.index.intersection(base.index)]
    original_candidates=pd.read_csv(ROOT/'rolling_architecture_results/candidate_forecasts.csv')
    features=predictors(idx);first=idx.get_loc(pd.Timestamp('2013-01-01'))
    config={255:['rates','deposit_spreads'],256:['rates','deposit_spreads'],257:['rates','deposit_spreads'],
            268:['portfolio_ppi','portfolio_ppi_equity','portfolio_industry_ppi','portfolio_equity'],
            342:['wages','wages_rates','wages_deposit']}
    ledger=[];candidate_records=[];replacements={};component_scores=[]
    for line in TARGETS:
        old=original_candidates[(original_candidates.line==line)&~original_candidates.method.isin(['macro','direct_or_sibling'])]
        frame=old.pivot(index='date',columns='method',values='prediction')
        frame.index=pd.to_datetime(frame.index);frame=frame.reindex(idx)
        methods=['incumbent']+[m for m in frame.columns if m!='incumbent']
        y=rates[line].to_numpy();candidates={m:frame[m].to_numpy() for m in methods}
        for name in config[line]:
            x=design(rates[line],features[name]).to_numpy()
            candidates[name]=np.array([fit_macro(y,x,pos) if pos>=first else np.nan for pos in range(len(idx))])
        names=list(candidates);a=np.column_stack(list(candidates.values()))
        for name,values in candidates.items():
            for pos in range(first,len(idx)):
                candidate_records.append(dict(date=str(idx[pos].date()),line=line,method=name,
                    prediction=float(values[pos]),actual=float(y[pos])))
        for ds in dates:
            date=pd.Timestamp(ds);pos=idx.get_loc(date)
            choice=rolling_choice(a,y,pos,60)
            eligible=np.isfinite(a[pos-60:pos]-y[pos-60:pos,None]).all(axis=0)&np.isfinite(a[pos])
            prediction=float(a[pos,choice]);replacements[(ds,line)]=prediction
            ledger.append(dict(date=ds,line=line,selected=names[choice],prediction=prediction,
                actual=float(y[pos]),validation_start=str(idx[pos-60].date()),validation_end=str(idx[pos-1].date()),
                eligible=';'.join(n for n,e in zip(names,eligible) if e),
                latest_training_target=str(idx[pos-1].date()),latest_macro_reference=str(idx[pos-1].date()),
                current_ppi_used=names[choice].startswith('portfolio_ppi') or names[choice]=='portfolio_industry_ppi'))
        for name,values in candidates.items():
            positions=[idx.get_loc(pd.Timestamp(d)) for d in dates]
            valid=np.isfinite(values[positions]);p=values[positions][valid];actual=y[positions][valid]
            component_scores.append(dict(line=line,method=name,n=int(valid.sum()),
                mae_pp=float(np.mean(np.abs(p-actual))) if len(p) else np.nan))
    outputs=[]
    raw_portfolio={r['date']:r['prediction'] for r in candidate_records if r['line']==268 and r['method']=='portfolio_ppi'}
    for ds in dates:
        original=np.array([current_components.loc[(ds,l)] for l in lines])
        changed=original.copy();ppi_only=original.copy()
        for line in TARGETS:changed[lines.index(line)]=replacements[(ds,line)]
        ppi_only[lines.index(268)]=raw_portfolio[ds]
        for target,targetline in [('core',374),('headline',1)]:
            mask=np.array([target=='headline' or not r['excluded_from_core'] for r in mapping])
            weights=spend.loc[ds].to_numpy()[mask]
            old=current[(current.date==ds)&(current.target==target)].iloc[0]
            np.testing.assert_allclose(signed_fisher(original[mask],weights),old.prediction,rtol=0,atol=1e-10)
            for model,values in [('rolling_financial_predictors',changed),('portfolio_ppi_always',ppi_only)]:
                outputs.append(dict(date=ds,target=target,model=model,
                    prediction=signed_fisher(values[mask],weights),actual=float(old.actual)))
    scored=pd.concat([current,pd.DataFrame(outputs)],ignore_index=True)
    scored['correct']=[one_decimal(p)==one_decimal(a) for p,a in zip(scored.prediction,scored.actual)]
    accuracy=[];both=[];pairs=[]
    for (target,model),g in scored.groupby(['target','model']):
        accuracy.append(dict(target=target,model=model,correct=int(g.correct.sum()),n=len(g),
            exact_accuracy_pct=100*g.correct.mean(),mae_pp=float((g.prediction-g.actual).abs().mean())))
        if model!='component_selected':
            b=scored[(scored.target==target)&(scored.model=='component_selected')]
            pair=g.merge(b,on=['date','target'],suffixes=('_new','_old'),validate='one_to_one')
            pairs.append(dict(target=target,model=model,rescued=int((pair.correct_new&~pair.correct_old).sum()),
                              spoiled=int((~pair.correct_new&pair.correct_old).sum())))
    for model,g in scored.groupby('model'):
        b=g.pivot(index='date',columns='target',values='correct').all(axis=1)
        both.append(dict(model=model,correct=int(b.sum()),n=len(b),exact_accuracy_pct=100*b.mean()))
    for name,data in [('accuracy',accuracy),('both_correct',both),('paired_comparison',pairs),
                      ('selection_ledger',ledger),('candidate_forecasts',candidate_records),('component_errors',component_scores)]:
        pd.DataFrame(data).to_csv(OUT/f'{name}.csv',index=False)
    scored.to_csv(OUT/'scored_predictions.csv',index=False)
    features_out={k:{'columns':list(v.columns),'first_complete_month':str(v.dropna().index.min())} for k,v in features.items()}
    (OUT/'specification.json').write_text(json.dumps(dict(config=config,features=features_out,
        validation_months=60,fit_months=120,min_fit_rows=48,selection='component MSE, incumbent first ties',
        current_ppi='post-PPI timing assumed; NSA PPI enters regression with month indicators, not direct SA pass-through',
        macros='prior-month reference only; no future target outcomes',
        deposit_break='SAVNRNJ to SNDR April2021; break change NaN, separate definition indicator',
        AUM='not included: no suitable monthly public historical AUM vintage series acquired',
        limitations=['latest revised data','reused benchmark','not exact BEA reconstruction',
                     'SP500 and industry PPI histories restrict candidate eligibility']),indent=2))
    used=['WPU402','PCU523940523940','SP500','SAVNRNJ','SNDR','FEDFUNDS','GS2','CES6500000003','AHETPI']
    paths=[ROOT/'data'/f'{sid}.csv' for sid in used]+[Path(__file__),ROOT/'rolling_architecture_results/candidate_forecasts.csv']
    (OUT/'input_hashes.json').write_text(json.dumps({str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},indent=2))
    (OUT/'report.txt').write_text('Targeted financial-predictor backtest\n\n'+pd.DataFrame(accuracy).to_string(index=False)+
        '\n\nBoth correct\n'+pd.DataFrame(both).to_string(index=False)+
        '\n\nOnly lines255,256,257,268,342 change; original benchmark is independently replayed for all92 months. '
        'Portfolio PPI is a research predictor, not the current BEA price source. Stock returns are not measured AUM. '
        'Current PPI and one/two month lags are modeled alongside month controls. All non-PPI macro inputs lag at least one month. '
        'Choices use preceding60 calendar months, fixed120-month fits; incomplete candidates excluded; all variants reported. '
        'Macro forecasting and rolling selection exclude target-month PCE. Revised vintages and reused benchmark limit inference.\n',encoding='utf-8')
    print(pd.DataFrame(accuracy).to_string(index=False));print(pd.DataFrame(both).to_string(index=False))
    print(pd.DataFrame(ledger).groupby(['line','selected']).size().to_string())


if __name__=='__main__':main()
