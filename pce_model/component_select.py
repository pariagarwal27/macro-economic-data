"""Frozen pre-2019 selection of documented forecasts for high-error components."""
from pathlib import Path
from decimal import Decimal,ROUND_HALF_UP
import hashlib
import json
import numpy as np
import pandas as pd
from scipy.stats import binomtest
from backtest import bea_table,monthly_growth,design
from detailed_flash import load_input,signed_fisher
from exact_pce import fast_forecast
from revised_pce import HIGH,EXCLUDED_POOL,micro_panel,source_override

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'component_selection_results'
COMPONENTS=HIGH|{207}
METHODS=['incumbent','individual_mean12','pooled_mean12','iw_mean12',
         'individual_ar12','pooled_ar12','iw_ar12']


def choose_methods(frame,expected_n=72):
    """Only 2013–2018 outcomes enter selection; squared error, incumbent-first ties."""
    validation=frame[frame.date.between('2013-01-01','2018-12-01')].copy()
    if validation.empty:raise ValueError('No historical validation')
    if not np.isfinite(validation[['prediction','actual']]).all().all():
        raise ValueError('Incomplete validation forecasts')
    stats=[];selection={}
    for line,g in validation.groupby('line'):
        dates=None;actuals=None
        for method,h in g.groupby('method'):
            h=h.sort_values('date')
            if len(h)!=expected_n or h.date.duplicated().any():raise ValueError('Incomplete validation months')
            if dates is not None and (h.date.tolist()!=dates or not np.array_equal(h.actual.to_numpy(),actuals)):
                raise ValueError('Unmatched validation targets')
            dates=h.date.tolist();actuals=h.actual.to_numpy()
            stats.append(dict(line=int(line),method=method,n=len(h),mse_pp2=float(((h.prediction-h.actual)**2).mean()),
                              mae_pp=float((h.prediction-h.actual).abs().mean()),validation_end=dates[-1]))
        candidates=[r for r in stats if r['line']==line]
        selection[int(line)]=min(candidates,key=lambda r:(r['mse_pp2'],METHODS.index(r['method'])))['method']
    return selection,pd.DataFrame(stats)


def one_decimal(value):
    return int((Decimal(str(float(value)))*10).quantize(Decimal('1'),rounding=ROUND_HALF_UP))


def md(frame):
    return '\n'.join(['| '+' | '.join(frame.columns)+' |','|'+'|'.join(['---']*len(frame.columns))+'|']+
                     ['| '+' | '.join(f'{v:.4f}' if isinstance(v,float) else str(v) for v in row)+' |'
                      for row in frame.itertuples(index=False,name=None)])


def main():
    OUT.mkdir(exist_ok=True)
    mapping=json.loads((ROOT/'detailed_results/component_mapping.json').read_text())
    lines=[r['line'] for r in mapping];names={r['line']:r['name'] for r in mapping}
    prices=bea_table('U20404').loc['2001-01-01':'2026-10-01']
    spending=bea_table('U20405').reindex(prices.index)
    rates=prices.apply(monthly_growth);idx=rates.index;matrix=rates[lines].to_numpy()
    pool=np.array([line not in EXCLUDED_POOL for line in lines]);candidates={}
    for suffix,ar in [('mean12',False),('ar12',True)]:
        combined,_,individual,pooled=micro_panel(matrix,pool,ar,return_parts=True)
        candidates.update({f'iw_{suffix}':combined,f'individual_{suffix}':individual,f'pooled_{suffix}':pooled})
    previous=pd.read_csv(ROOT/'revised_results/monthly_predictions.csv')
    test_dates=sorted(previous[previous.model=='source_cleanup_only'].date.unique())
    validation_dates=[str(d.date()) for d in idx[(idx>='2013-01-01')&(idx<='2018-12-01')]]
    baseline=pd.read_csv(ROOT/'detailed_results/component_predictions.csv').set_index(['date','line'])
    corrections=pd.read_csv(ROOT/'revised_results/component_changes.csv').set_index(['date','line'])
    source_base=baseline['statistical'].copy()
    source_base.loc[corrections.index]=corrections.source_cleanup
    ledger=[];paths=[]
    for row in mapping:
        line=row['line']
        if line not in COMPONENTS:continue
        y=rates[line];features={};inputs={}
        history=design(y,pd.DataFrame(index=idx)).to_numpy()
        for source in row['candidate_sources']:
            inputs[source],path=load_input(source,row['kind'],idx)
            if path:paths.append(path)
            features[source]=design(y,pd.DataFrame({source:inputs[source]})).to_numpy()
        for date in validation_dates+test_dates:
            pos=idx.get_loc(pd.Timestamp(date))
            source=next((s for s in row['candidate_sources'] if pd.notna(inputs[s].iloc[pos])),None)
            if source_override(line,date)=='HISTORY':source=None
            # Reproduce three held-fixed incumbent snapshots without estimating on test outcomes.
            if date in validation_dates or date in [test_dates[0],test_dates[len(test_dates)//2],test_dates[-1]]:
                replay=fast_forecast(y.to_numpy(),history if source is None else features[source],pos)
                if date in test_dates:
                    np.testing.assert_allclose(replay,source_base.loc[(date,line)],rtol=0,atol=1e-10)
            incumbent=replay if date in validation_dates else source_base.loc[(date,line)]
            for method in METHODS:
                value=incumbent if method=='incumbent' else candidates[method][pos,lines.index(line)]
                ledger.append(dict(date=date,line=line,name=names[line],method=method,prediction=float(value),
                                   actual=float(y.iloc[pos]),latest_target_month=str(idx[pos-1].date())))
    ledger=pd.DataFrame(ledger)
    if not np.isfinite(ledger[['prediction','actual']]).all().all():raise ValueError('Missing component forecasts')
    assert (ledger.latest_target_month<ledger.date).all()
    selection,validation=choose_methods(ledger)
    validation['name']=validation.line.map(names)
    validation['selected']=[selection[line]==method for line,method in zip(validation.line,validation.method)]
    # Persist the locked component choices before producing aggregate test forecasts.
    (OUT/'locked_selection.json').write_text(json.dumps({'validation_start':'2013-01-01',
        'validation_end':'2018-12-01','objective':'component MSE','methods':selection},indent=2))
    validation.to_csv(OUT/'validation.csv',index=False)
    ledger.to_csv(OUT/'component_candidates.csv',index=False)
    selected=ledger[[selection[line]==method for line,method in zip(ledger.line,ledger.method)]]
    selected.to_csv(OUT/'selected_component_predictions.csv',index=False)
    selected=selected.set_index(['date','line'])
    lag=spending[lines].shift(1).mul([r['sign'] for r in mapping],axis=1)
    masks={t:np.array([t=='headline' or not r['excluded_from_core'] for r in mapping]) for t in ['core','headline']}
    outputs=[]
    for date in test_dates:
        original=np.array([source_base.loc[(date,line)] for line in lines]);changed=original.copy()
        for j,line in enumerate(lines):
            if line in COMPONENTS:changed[j]=selected.loc[(date,line),'prediction']
        assert np.array_equal(changed[[l not in COMPONENTS for l in lines]],original[[l not in COMPONENTS for l in lines]])
        for target,line in [('core',374),('headline',1)]:
            mask=masks[target];weight=lag.loc[date].to_numpy()[mask]
            old=previous[(previous.date==date)&(previous.target==target)&(previous.model=='source_cleanup_only')].iloc[0]
            np.testing.assert_allclose(signed_fisher(original[mask],weight),old.prediction,rtol=0,atol=1e-10)
            actual=float(rates.loc[date,line])
            np.testing.assert_allclose(actual,old.actual,rtol=0,atol=1e-12)
            outputs.append(dict(date=date,target=target,model='component_selected',prediction=signed_fisher(changed[mask],weight),actual=actual))
    benchmark=previous[previous.model.isin(['current_model','source_cleanup_only','validation_selected'])].copy()
    benchmark['model']=benchmark.model.replace({'validation_selected':'previous_global_iw'})
    scored=pd.concat([benchmark,pd.DataFrame(outputs)],ignore_index=True)
    assert not scored.duplicated(['date','target','model']).any()
    scored['predicted_print']=[one_decimal(v)/10 for v in scored.prediction]
    scored['actual_print']=[one_decimal(v)/10 for v in scored.actual]
    scored['correct']=scored.predicted_print==scored.actual_print
    scored.to_csv(OUT/'scored_predictions.csv',index=False)
    scores=[];both=[]
    for (target,model),g in scored.groupby(['target','model']):
        assert len(g)==92 and sorted(g.date)==test_dates
        scores.append(dict(target=target,model=model,correct=int(g.correct.sum()),n=len(g),
                           exact_accuracy_pct=g.correct.mean()*100,mae_pp=float((g.prediction-g.actual).abs().mean())))
    for model,g in scored.groupby('model'):
        correct=g.pivot(index='date',columns='target',values='correct').all(axis=1)
        both.append(dict(model=model,correct=int(correct.sum()),n=len(correct),exact_accuracy_pct=correct.mean()*100))
    pairs=[];rng=np.random.default_rng(23)
    for target in ['core','headline']:
        new=scored[(scored.model=='component_selected')&(scored.target==target)]
        for model in ['current_model','source_cleanup_only','previous_global_iw']:
            old=scored[(scored.model==model)&(scored.target==target)]
            pair=new.merge(old,on=['date','target'],suffixes=('_new','_old'),validate='one_to_one').sort_values('date')
            np.testing.assert_allclose(pair.actual_new,pair.actual_old,rtol=0,atol=1e-12)
            delta=pair.correct_new.astype(int).to_numpy()-pair.correct_old.astype(int).to_numpy()
            draws=[]
            for _ in range(5000):
                starts=rng.integers(0,92,16)
                sample=np.concatenate([(s+np.arange(6))%92 for s in starts])[:92]
                draws.append(delta[sample].mean()*100)
            rescued=int((delta==1).sum());spoiled=int((delta==-1).sum());lo,hi=np.quantile(draws,[.025,.975])
            pairs.append(dict(target=target,baseline=model,change_pp=float(delta.mean()*100),rescued=rescued,
                              spoiled=spoiled,ci95_low_pp=float(lo),ci95_high_pp=float(hi),
                              mcnemar_exact_p=float(binomtest(rescued,rescued+spoiled).pvalue) if rescued+spoiled else 1.))
    scores=pd.DataFrame(scores);both=pd.DataFrame(both);pairs=pd.DataFrame(pairs)
    scores.to_csv(OUT/'accuracy.csv',index=False);both.to_csv(OUT/'both_correct.csv',index=False)
    pairs.to_csv(OUT/'paired_comparison.csv',index=False)
    component_errors=[]
    for (line,method),g in ledger[ledger.date>='2019-01-01'].groupby(['line','method']):
        component_errors.append(dict(line=line,name=names[line],method=method,selected=selection[line]==method,
            mse_pp2=float(((g.prediction-g.actual)**2).mean()),mae_pp=float((g.prediction-g.actual).abs().mean())))
    pd.DataFrame(component_errors).to_csv(OUT/'component_test_errors.csv',index=False)
    choices=validation[validation.selected][['line','name','method','n','mse_pp2','mae_pp']]
    report=f'''# Historical per-component method selection

## Exact one-decimal PCE accuracy

{md(scores)}

## Both headline and core correct

{md(both)}

## Locked choices

{md(choices)}

Each component was selected by minimum mean squared forecast error across the same 72 rolling months, January 2013–December 2018. All candidates, including the incumbent, were scored on identical targets and dates. Ties retain the incumbent, then use stable method ordering. Choices are fixed across all 92 scored months (January 2019–October 2026, excluding October/November 2025). Air transportation 207 is included alongside the previous nine high-error replacements because the prior component audit identified it as a major error contributor. There is one component model for both headline and core; no target-specific selection or post-2018 accuracy optimization.

## Methods and retained source corrections

The six published candidates are individual, pooled and inverse-error-weighted forecasts, in intercept-only and AR(1) form. All fit the preceding 12 months. The inverse-error combination uses the preceding 12 genuine forecast errors with individual weight SSE_pool/(SSE_individual+SSE_pool); zero-error ties use 0.5. Methods come from Giacomini and Levin (2023), equations 1–4: https://www.chicagofed.org/publications/economic-perspectives/2023/3 . The 214-component panel excluding five categories remains an adaptation of their 172-series panel.

The incumbent is the existing source-corrected statistical bridge, a retention option rather than a claim of a paper-derived method. The choice of six-year component-MSE selection is our validation protocol, not a published Flash PCE specification. No clipping, output shifts, rounded-output calibration or aggregation-weight tuning is added.

All-hospitals and trust PPIs remain corrected. Portfolio uses own PCE history instead of the old PPI in the revised 2021+ block; legal/association use own histories where official composite weights are unavailable. A selected own-history paper forecast uses no mismatched PPI. Forecasts for all other components remain exactly equal to the source-corrected model, checked at runtime. Signed lagged nominal spending weights and Fisher aggregation are unchanged.

## Matched-pair comparisons

{md(pairs)}

Exact means matching the one-decimal monthly percentage-change number using Decimal ROUND_HALF_UP; this is not a ±0.1pp tolerance score. Confidence intervals use 5000 paired six-month circular block bootstrap draws; McNemar tests compare rescued/spoiled months. Small gains are not proof of live improvement.

## Limitations and verification

These are frozen revised BEA/BLS snapshots, not original release vintages; unavailable official composite weights and historical source specifications remain unresolved. Portfolio's post-2021 source change cannot be validated directly in a pre-2019 period. The high-error component set and candidate architecture were informed by earlier examination of the same test benchmark. Pre-2019 selection prevents direct outcome leakage into this selection but does not turn the reused benchmark into untouched evidence. This is a hybrid research experiment, not exact Flash PCE author replication.

Tests cover past-only method selection, component MSE versus MAE, incomplete validation rejection, tie retention and the published forecast combination. Runtime checks replay incumbent forecasts, match baseline aggregate targets, verify unchanged components, and require strictly preceding component target months. Baseline result files are preserved. component_test_errors.csv exposes all component methods, including deteriorations; these test errors never enter method selection.

Reproduce: `python pce_model/component_select.py` then `python -m unittest discover -s pce_model -p 'test_*.py'`.
'''
    (OUT/'report.md').write_text(report,encoding='utf-8')
    dependencies=[ROOT/'component_select.py',ROOT/'revised_pce.py',ROOT/'backtest.py',ROOT/'detailed_flash.py',
        ROOT/'exact_pce.py',ROOT/'data/U20404.json',ROOT/'data/U20405.json',
        ROOT/'detailed_results/component_mapping.json',ROOT/'detailed_results/component_predictions.csv',
        ROOT/'revised_results/monthly_predictions.csv',ROOT/'revised_results/component_changes.csv']+paths
    (OUT/'input_hashes.json').write_text(json.dumps({str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                                                   for p in sorted(set(dependencies))},indent=2))
    print('Locked choices:',json.dumps(selection,sort_keys=True))
    print(scores.to_string(index=False));print(both.to_string(index=False));print(pairs.to_string(index=False))
    print('Matched targets, unchanged components, incumbent replay and historical cutoffs verified.')

if __name__=='__main__':main()
