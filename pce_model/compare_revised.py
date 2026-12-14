"""Independent paired exact-hit evaluation of revised-source experiment."""
from pathlib import Path
from decimal import Decimal,ROUND_HALF_UP
import json
import numpy as np
import pandas as pd
from scipy.stats import binomtest

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'revised_results'

def rounded(v):return int((Decimal(str(float(v)))*10).quantize(Decimal('1'),rounding=ROUND_HALF_UP))

def md(frame):
    rows=['| '+' | '.join(frame.columns)+' |','|'+'|'.join(['---']*len(frame.columns))+'|']
    for row in frame.itertuples(index=False,name=None):
        rows.append('| '+' | '.join(f'{x:.4f}' if isinstance(x,float) else str(x) for x in row)+' |')
    return '\n'.join(rows)

def main():
    p=pd.read_csv(OUT/'monthly_predictions.csv');selection=json.loads((OUT/'locked_selection.json').read_text())
    assert not p.duplicated(['date','target','model']).any()
    assert np.isfinite(p[['prediction','actual']]).all().all()
    p['correct']=[rounded(a)==rounded(b) for a,b in zip(p.prediction,p.actual)]
    p['predicted_print']=[rounded(v)/10 for v in p.prediction]
    p['actual_print']=[rounded(v)/10 for v in p.actual]
    p.to_csv(OUT/'scored_predictions.csv',index=False)
    old=p[p.model=='current_model'];pairs=[];rng=np.random.default_rng(91)
    for (target,model),g in p.groupby(['target','model']):
        if model=='current_model':continue
        joint=g.merge(old[old.target==target],on=['date','target'],suffixes=('_new','_old'),validate='one_to_one')
        assert len(joint)==len(g)==92
        assert np.allclose(joint.actual_new,joint.actual_old,rtol=0,atol=1e-12)
        delta=joint.correct_new.astype(int).to_numpy()-joint.correct_old.astype(int).to_numpy()
        n=len(delta);draws=[]
        for _ in range(5000):
            starts=rng.integers(0,n,size=int(np.ceil(n/6)))
            indices=np.concatenate([(s+np.arange(6))%n for s in starts])[:n]
            draws.append(delta[indices].mean()*100)
        low,high=np.quantile(draws,[.025,.975]);rescued=int((delta==1).sum());spoiled=int((delta==-1).sum())
        pairs.append(dict(target=target,model=model,baseline_correct=int(joint.correct_old.sum()),
            new_correct=int(joint.correct_new.sum()),n=n,baseline_accuracy_pct=joint.correct_old.mean()*100,
            new_accuracy_pct=joint.correct_new.mean()*100,change_pp=float(delta.mean()*100),
            rescued=rescued,spoiled=spoiled,ci95_low_pp=float(low),ci95_high_pp=float(high),
            mcnemar_exact_p=float(binomtest(rescued,rescued+spoiled).pvalue) if rescued+spoiled else 1.0))
    pairs=pd.DataFrame(pairs);pairs.to_csv(OUT/'paired_comparison.csv',index=False)
    both=[]
    for model,g in p.groupby('model'):
        w=g.pivot(index='date',columns='target',values='correct');hits=int(w.all(axis=1).sum())
        both.append(dict(model=model,both_correct=hits,n=len(w),accuracy_pct=hits/len(w)*100))
    pd.DataFrame(both).to_csv(OUT/'both_correct.csv',index=False)
    ledger=pd.read_csv(OUT/'component_changes.csv')
    assert (ledger.latest_target_month<ledger.date).all()
    assert ledger[['mean12_individual_weight','ar12_individual_weight']].ge(0).all().all()
    assert ledger[['mean12_individual_weight','ar12_individual_weight']].le(1).all().all()
    validation=pd.read_csv(OUT/'validation.csv')
    for target,model in selection.items():
        expected=validation[validation.target==target].sort_values(['correct','mae','model'],ascending=[False,True,True]).iloc[0].model
        assert model==expected
    baseline_components=pd.read_csv(ROOT/'detailed_results/component_predictions.csv')
    details=ledger.merge(baseline_components[['date','line','statistical','lagged_signed_spending']],on=['date','line'],validate='one_to_one')
    changes=[]
    for (line,name),g in details.groupby(['line','name']):
        changes.append(dict(line=line,name=name,old_component_mae_pp=float((g.statistical-g.actual).abs().mean()),
            cleanup_component_mae_pp=float((g.source_cleanup-g.actual).abs().mean()),
            iw_mean12_component_mae_pp=float((g.iw_mean12-g.actual).abs().mean()),
            iw_ar12_component_mae_pp=float((g.iw_ar12-g.actual).abs().mean())))
    pd.DataFrame(changes).to_csv(OUT/'component_accuracy_changes.csv',index=False)
    primary=p[p.model=='validation_selected'].copy()
    joined=primary.merge(old[['date','target','predicted_print','correct']],on=['date','target'],suffixes=('_new','_old'))
    joined[joined.predicted_print_new!=joined.predicted_print_old].to_csv(OUT/'changed_months.csv',index=False)
    scores=pd.read_csv(OUT/'accuracy.csv')
    report=f'''# Source cleanup and documented microforecast comparison

## Exact one-decimal accuracy

{md(scores)}

The declared primary result is validation_selected. Its method was selected on2016–2018, separately for core and headline, before this run's2019+scores: {json.dumps(selection)}. The AR1 alternative is reported transparently and is not substituted merely because of later test accuracy. The source-only run isolates data/source changes from the new component forecasting formulas.

## Paired uncertainty

{md(pairs)}

Exact hits use Decimal ROUND_HALF_UP at one decimal; ±0.1pp tolerance does not count as an exact match. Bootstrap intervals use5000 paired six-month circular moving-block samples. McNemar exact p-values measure rescued versus spoiled months. A small historical increase is not guaranteed live improvement.

## Both headline and core correct

{md(pd.DataFrame(both))}

## Implemented corrections

- Replaced general medical/surgical hospital proxy with BLS all-hospitals PPI PCU622---622--- for184–186. Added bank-trust-services PCU5221105221103 for269. Both verified through BLS catalog metadata and collected directly through BLS API.
- Removed the old portfolio PPI from2021 onward, rather than switching only inSeptember2026. BEA's2026 annual-update discussion explicitly describes revised2021 portfolio quantities using the new implicit-price method. Here the price is forecast from its own revised PCE history, not claimed reconstructed from unobserved Census revenue/current CES quantities.
- Stopped treating generic legal PPI as the exact unpublished-weight composite for legal services299 and associated dues305. Their own price histories are forecast instead; no equal constituent weights are invented. Because the complete historical source concordance was not recovered, this conservative source-exclusion policy is applied across the experiment rather than inventing transition dates. It is not a full historical legal-price reconstruction.
- All components outside the declared source corrections retain their baseline forecasts in the source-only variant, including the existing history fallback for missing BLS inputs. The runner checks every unaffected component against the saved baseline. The paper's sibling fallback is not added here, so its grouping choices cannot confound this comparison.

## Documented forecast changes

For NPISH342, portfolio268, software50, foreign travel334/338, imputed banking255/256, legal299 and association dues305, the two candidates implement Microforecasting Inflation's12-month OLS formulas: component-specific and pooled forecasts combined using inverse prior12 out-of-sample squared forecast errors. The weight on the individual model is SSE_pool/(SSE_individual+SSE_pool); both-zero ties use0.5. Two published forms are tested: intercept-only and AR1. No rounded-output calibration, learned offset, forecast clipping or new ridge penalty is added to these replacements.

The pool is the existing214-component partition excluding the paper's five named problematic categories (motorcycles, employment agencies, life insurance, net health insurance, net motor insurance). This is an adaptation of its equations, not its172-series replication. The unaffected observable-price block retains the old statistical bridge, including its approximate seasonal/calendar controls; this experiment is a documented-method hybrid, not exact Flash PCE replication. No improvement claim is made for unreported alternatives.

## Validation

{md(validation)}

All component fits and forecast-error weights use strictly preceding targets. The current month's expenditure weights are never used. The high-error component set was chosen from a previous examination of this same historical benchmark, so results are exploratory; even pre-2019 method selection does not make the later period globally untouched.

## Vintage limitation

The BEA target and spending snapshots are frozen and identical to the baseline for all92 scored months, January2019–October2026, excludingOctober/November2025. This experiment corrects known source treatment against that revised-data vintage; it does not recover first-release prices or all historical source mappings. Newly retrieved BLS source histories are revised histories, not original release vintages. Reference-month availability assumes the prior PCE release and same-month CPI/PPI are available. Published BEA seasonal specifications and some composite weights remain unavailable. The remaining vintage limitations cannot truthfully be called fully fixed.

## Verification and outputs

Independent exact rounding and matched-pair checks confirm identical actuals. Forecast-error weights are bounded and the ledger uses preceding target months. Original baseline files remain unchanged. component_accuracy_changes.csv lists actual changes in per-component error, including deteriorations; lower aggregate MAE does not necessarily imply more exact rounded hits.

Reproduce: python pce_model/revised_pce.py; python pce_model/compare_revised.py. New source data are under data/BLS_PCU622---622---.csv and data/BLS_PCU5221105221103.csv. input_hashes.json records raw snapshots and code.

References:
- https://www.chicagofed.org/publications/economic-perspectives/2023/3 (equations1–4)
- https://apps.bea.gov/scb/issues/2026/09-september/0926-nea-annual-update.htm (portfolio revision, unpublished legal/software composite weights)
- https://www.chicagofed.org/publications/chicago-fed-letter/2026/529 (lagged shares, missing source treatment)
'''
    (OUT/'report.md').write_text(report,encoding='utf-8')
    print('Independent rounding, matched targets, method selection, historical cutoffs and IW-weight checks passed.')
    print(pairs[pairs.model=='validation_selected'].to_string(index=False));print(pd.DataFrame(both).to_string(index=False))

if __name__=='__main__':main()
