"""Independent exact-print scoring for locked and exploratory optimization trials."""
import json
from decimal import Decimal,ROUND_HALF_UP
import numpy as np
import pandas as pd
from scipy.stats import binomtest
from exact_pce import ROOT,OUT


def to_bin(value):
    return int((Decimal(str(float(value)))*10).quantize(Decimal('1'),rounding=ROUND_HALF_UP))


def md(frame):
    text=['| '+' | '.join(frame.columns)+' |','|'+'|'.join(['---']*len(frame.columns))+'|']
    for row in frame.itertuples(index=False,name=None):
        text.append('| '+' | '.join(f'{v:.2f}' if isinstance(v,float) else str(v) for v in row)+' |')
    return '\n'.join(text)


def main():
    static=pd.read_csv(OUT/'monthly_predictions.csv')
    adaptive=pd.read_csv(OUT/'adaptive_monthly_predictions.csv')
    base=pd.read_csv(ROOT/'detailed_results/monthly_predictions.csv')
    base=base[base.model=='detailed_statistical_bridge']
    assert len(static)==len(adaptive)==len(base)==184
    results=[];pairs=[];joint=[];rng=np.random.default_rng(73)
    for name,frame in [('locked_static',static),('exploratory_adaptive',adaptive)]:
        assert not frame.duplicated(['date','target']).any()
        matched=frame.merge(base,on=['date','target'],suffixes=('_new','_saved'),validate='one_to_one')
        assert len(matched)==184
        assert np.allclose(matched.actual_new,matched.actual_saved,rtol=0,atol=1e-12)
        assert np.allclose(matched.base_prediction,matched.prediction,rtol=0,atol=1e-12)
        truth=np.array([to_bin(v) for v in frame.actual]);old=np.array([to_bin(v) for v in frame.base_prediction])
        new=np.array([to_bin(v) for v in frame.optimized_print])
        assert np.array_equal(frame.baseline_correct,old==truth)
        assert np.array_equal(frame.optimized_correct,new==truth)
        date_col='latest_allowed_outcome' if name=='locked_static' else 'latest_used_outcome'
        assert (frame[date_col]<frame.date).all()
        for target,g in frame.groupby('target'):
            old_correct=g.baseline_correct.to_numpy(bool);new_correct=g.optimized_correct.to_numpy(bool)
            n=len(g);rescued=int((~old_correct&new_correct).sum());spoiled=int((old_correct&~new_correct).sum())
            diff=new_correct.astype(float)-old_correct.astype(float);samples=[]
            for _ in range(5000):
                starts=rng.integers(0,n,int(np.ceil(n/6)))
                indices=np.concatenate([(s+np.arange(6))%n for s in starts])[:n]
                samples.append(diff[indices].mean()*100)
            low,high=np.quantile(samples,[.025,.975])
            pairs.append(dict(experiment=name,target=target,n=n,baseline_correct=int(old_correct.sum()),
                optimized_correct=int(new_correct.sum()),baseline_accuracy_pct=float(old_correct.mean()*100),
                optimized_accuracy_pct=float(new_correct.mean()*100),change_pp=float(diff.mean()*100),
                rescued=rescued,spoiled=spoiled,ci95_low_pp=float(low),ci95_high_pp=float(high),
                mcnemar_exact_p=float(binomtest(rescued,rescued+spoiled,.5).pvalue) if rescued+spoiled else 1.0))
            for period,start,end in [('all','2019-01-01','2026-10-01'),
                ('2019-2022','2019-01-01','2022-12-01'),('2023-onward','2023-01-01','2026-10-01')]:
                part=g[g.date.between(start,end)]
                for model,col in [('current_model','baseline_correct'),(name,'optimized_correct')]:
                    results.append(dict(experiment=name,period=period,target=target,model=model,n=len(part),
                        correct=int(part[col].sum()),accuracy_pct=float(part[col].mean()*100)))
        for model,col in [('current_model','baseline_correct'),(name,'optimized_correct')]:
            wide=frame.pivot(index='date',columns='target',values=col)
            correct=int(wide.all(axis=1).sum())
            joint.append(dict(experiment=name,model=model,n=len(wide),both_correct=correct,accuracy_pct=correct/len(wide)*100))
    pd.DataFrame(results).to_csv(OUT/'accuracy.csv',index=False)
    pairs=pd.DataFrame(pairs);pairs.to_csv(OUT/'paired_comparison.csv',index=False)
    joint=pd.DataFrame(joint);joint.to_csv(OUT/'both_correct_accuracy.csv',index=False)
    changes=adaptive[adaptive.changed].copy();changes.to_csv(OUT/'changed_months.csv',index=False)
    selection=json.loads((OUT/'locked_selection.json').read_text())
    adaptive_selection=json.loads((OUT/'adaptive_locked_selection.json').read_text())
    report=f'''# Exact one-decimal PCE prediction optimization

## Result

Optimizing the output decision did not produce a reliable overall improvement. The initial locked calibration retained ordinary rounding for both targets. An exploratory adaptive extension gained one correct core month but lost two correct headline months. Retain the existing model pending stronger validation; do not market this as an accuracy upgrade.

Exact accuracy means the predicted and actual monthly PCE rates match after rounding to one decimal with ROUND_HALF_UP. This is not a tolerance-band metric. For example, predicted0.2% versus actual0.3% is wrong. Actuals are revised historical PCE, not original first-release prints.

## Paired accuracy on the same 92 months

{md(pairs)}

The change is in percentage points of exact-hit accuracy. Bootstrap intervals use 5,000 paired six-month circular block samples. The exact McNemar p-value tests the imbalance between newly correct and newly wrong months. These are retrospective diagnostics, not guarantees of future hit rates.

## Both core and headline correct in the same month

{md(joint)}

## What was optimized

The 214-component statistical bridge and raw inputs were left unchanged. Its continuous nowcast feeds a decision layer choosing the reported tenth:

1. Ordinary rounding: benchmark.
2. Rolling exact-hit offset: choose an adjustment from -0.05 to +0.05 percentage points in 0.005 steps that maximizes prior exact matches. Windows:24,48,72,120 prior available forecasts. Ties prefer the smallest adjustment.
3. Residual probability bins: form a Gaussian kernel distribution from prior observed forecast errors; choose the0.1-wide bin with greatest probability mass. Windows:36,60,120; smoothing bandwidths:0.015,0.03,0.06 percentage points. It chooses a likely printed number rather than rounding the conditional mean.

All14 static policies were defined before scoring. Separate settings for headline and core were chosen on2016–2018 rolling validation with initial2013–2015 calibration. The pre-2019 validation selected ordinary rounding for both targets:

```json
{json.dumps(selection,indent=2)}
```

After this null static result was observed, an adaptive expert-selector extension was added. It compares the previous exact-hit records of the same14 experts and chooses one each month. Its rolling-score windows were12,24,36,60 previous available outcomes; baseline bonuses were0,0.5,1 correct predictions. Meta-settings were selected on2016–2018 only:

```json
{json.dumps(adaptive_selection,indent=2)}
```

The adaptive extension is explicitly exploratory because its architecture was introduced after observing the first experiment's test result. It is not an untouched confirmatory holdout, even though every monthly decision and every setting selection uses earlier outcomes only. Both attempts are retained; no test-winning candidate silently replaces the locked result. The complete static candidate diagnostics are in candidate_test_scores.csv.

## Backtest discipline and limitations

- Generated72 pre-2019 monthly base forecasts per target with the original component estimator and lagged expenditure weights. A faster numerical replay matches six saved target/date forecasts within1e-12 percentage points; unit tests also compare estimators under missing data.
- Model selection uses2016–2018 exact matches, and no2019-or-later outcomes. Later calibration updates use only earlier observed monthly outcomes. No current/future target enters its own prediction.
- Assumed decision time is after the reference month's CPI/PPI releases and before its PCE release. All earlier monthly PCE outcomes are assumed available. Actual historical release timestamps and exceptional publication delays were not reconstructed.
- Evaluation uses the same92 reference months, January2019–October2026, as the existing model. October/November2025 remain excluded.
- Cache reuse verifies generating code (including imported modules), mapping, raw input hashes, saved original predictions, and calibration CSV hash.
- Revised-data histories and seasonal factors include later information unavailable at original release time. The same historical benchmark was examined in earlier experiments, and choosing the existing base architecture involved those experiments. These exact-hit numbers are not live first-release trading accuracy.

## Verification and files

Independent scoring recomputes one-decimal outputs and hits, checks identical date/target pairs and actual vintages, and verifies historical outcome cutoffs. Tests cover rounding boundaries, most-probable bins, missing-data numerical replay, future-outcome invariance and the adaptive expert decision. Files include monthly_predictions.csv (initial locked trial), adaptive_monthly_predictions.csv (exploratory extension), paired_comparison.csv, accuracy.csv, changed_months.csv, both_correct_accuracy.csv and locked selection records.

Reproduce from the workspace root: `python pce_model/exact_pce.py`, `python pce_model/adaptive_exact.py`, `python pce_model/compare_exact.py`. Original model outputs under detailed_results remain unchanged.
'''
    (OUT/'report.md').write_text(report,encoding='utf-8')
    print('Independent exact-print, matched-pair, frozen-target and historical timing checks passed.')
    print(pairs.to_string(index=False));print(joint.to_string(index=False))


if __name__=='__main__':main()
