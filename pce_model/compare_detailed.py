"""Verify paired forecasts and report all detailed-model comparisons."""
import json
from pathlib import Path
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'detailed_results'


def md(frame):
    rows=['| '+' | '.join(frame.columns)+' |','|'+'|'.join(['---']*len(frame.columns))+'|']
    for row in frame.itertuples(index=False,name=None):
        rows.append('| '+' | '.join(f'{x:.4f}' if isinstance(x,float) else str(x) for x in row)+' |')
    return '\n'.join(rows)


def main():
    p=pd.read_csv(OUT/'monthly_predictions.csv');a=pd.read_csv(OUT/'accuracy.csv')
    meta=json.loads((OUT/'summary.json').read_text())
    assert not p.duplicated(['date','target','model']).any()
    assert np.isfinite(p[['prediction','actual','error']]).all().all()
    original=p[p.model=='original_39_component']
    assert len(original)==184
    for model,g in p.groupby('model'):
        joint=g.merge(original,on=['date','target'],suffixes=('_new','_old'),validate='one_to_one')
        assert len(joint)==184==len(g)
        assert np.allclose(joint.actual_new,joint.actual_old,atol=1e-12,rtol=0)
    for (target,model),g in p.groupby(['target','model']):
        error=g.prediction.to_numpy()-g.actual.to_numpy()
        score=a[(a.period=='all')&(a.target==target)&(a.model==model)].iloc[0]
        assert abs(np.abs(error).mean()-score.mae_pp)<1e-12
        assert abs(np.sqrt((error*error).mean())-score.rmse_pp)<1e-12
    components=pd.read_csv(OUT/'component_predictions.csv')
    assert (components.latest_training_month<components.date).all()
    rng=np.random.default_rng(1234);paired=[]
    for target in ['core','headline']:
        g=p[p.target==target];wide=g.pivot(index='date',columns='model',values='error').sort_index()
        base=wide.original_39_component.to_numpy();n=len(base)
        for model in wide.columns:
            if model=='original_39_component':continue
            new=wide[model].to_numpy();delta=np.abs(base)-np.abs(new);boot=[]
            for _ in range(3000):
                starts=rng.integers(0,n,int(np.ceil(n/6)))
                indices=np.concatenate([(start+np.arange(6))%n for start in starts])[:n]
                boot.append(float(delta[indices].mean()))
            low,high=np.quantile(boot,[.025,.975])
            paired.append(dict(target=target,model=model,n=n,
                old_mae_pp=float(np.abs(base).mean()),new_mae_pp=float(np.abs(new).mean()),
                mae_improvement_pct=float(100*(1-np.abs(new).mean()/np.abs(base).mean())),
                rmse_improvement_pct=float(100*(1-np.sqrt(np.mean(new*new))/np.sqrt(np.mean(base*base)))),
                mae_reduction_pp=float(delta.mean()),ci95_low_pp=float(low),ci95_high_pp=float(high)))
    paired=pd.DataFrame(paired);paired.to_csv(OUT/'paired_comparison.csv',index=False)
    primary=p[p.model=='detailed_flash_adjusted'].copy()
    primary['abs_error']=primary.error.abs()
    worst=primary.sort_values('abs_error',ascending=False).groupby('target').head(5)
    worst.to_csv(OUT/'worst_months.csv',index=False)
    recent=primary.sort_values('date').groupby('target').tail(6)
    recent.to_csv(OUT/'recent_predictions.csv',index=False)
    # Diagnostic only: actual component prices quantify the residual aggregation
    # approximation. They never enter any model's prediction.
    bea=pd.read_csv(ROOT/'results/bea_price_levels.csv',index_col=0,parse_dates=True)
    spending=pd.read_csv(ROOT/'results/bea_nominal_spending.csv',index_col=0,parse_dates=True)
    mapping=json.loads((OUT/'component_mapping.json').read_text())
    dates=pd.to_datetime(sorted(primary.date.unique()));growth=bea.pct_change(fill_method=None)*100
    oracle=[]
    for target,line in [('headline','1'),('core','374')]:
        rows=[r for r in mapping if target=='headline' or not r['excluded_from_core']]
        cols=[str(r['line']) for r in rows];sign=np.array([r['sign'] for r in rows])
        lag=spending[cols].mul(sign,axis=1).shift(1).loc[dates];lag=lag.div(lag.sum(axis=1),axis=0)
        current=spending[cols].mul(sign,axis=1).loc[dates];current=current.div(current.sum(axis=1),axis=0)
        relative=1+growth.loc[dates,cols]/100
        for method,weights in [('lagged_shares',lag),('actual_current_shares',current)]:
            pred=100*(np.sqrt((lag*relative).sum(axis=1)/(weights/relative).sum(axis=1))-1)
            error=pred-growth.loc[dates,line]
            oracle.append(dict(target=target,method=method,mae_pp=float(error.abs().mean()),
                rmse_pp=float(np.sqrt((error**2).mean())),max_error_pp=float(error.abs().max())))
    pd.DataFrame(oracle).to_csv(OUT/'oracle_aggregation_check.csv',index=False)
    coverage=pd.read_csv(OUT/'source_coverage.csv').groupby('target').agg(
        net_weight_pct=('direct_price_net_weight_pct','mean'),
        gross_weight_pct=('direct_price_gross_weight_pct','mean')).reset_index()
    audit=[]
    for row in mapping:
        sid=row['source_id']
        if sid is None:continue
        path=ROOT/'data'/(f'BLS_{sid}.meta.json' if row['kind']=='CPI' else f'{sid}.meta.json')
        if path.exists():
            source=json.loads(path.read_text())
            title=source.get('series_title',source.get('title',''))
            item=source.get('item','')
            if row['kind']=='CPI':assert item.lower()==row['bls_item'].lower()
            audit.append(dict(line=row['line'],pce_component=row['name'],source_id=sid,source_title=title,
                metadata_status='validated CPI item' if row['kind']=='CPI' else 'official FRED title recorded',proxy=row['proxy']))
        else:
            audit.append(dict(line=row['line'],pce_component=row['name'],source_id=sid,source_title='',
                metadata_status='unavailable source; monthly fallback required',proxy=row['proxy']))
    pd.DataFrame(audit).to_csv(OUT/'source_audit.csv',index=False)
    report=f'''# Detailed Flash PCE historical comparison

## Experiment

Expanded from 39 to {meta['categories']} disjoint PCE categories. The source mapping specifies {meta['cpi_categories']} CPI-backed categories with {meta['unique_cpi_sources']} distinct primary CPI series and {meta['ppi_categories']} PPI-backed categories with {meta['unique_ppi_sources']} distinct PPI series. Unmatched categories are forecast from their own history. Source availability is checked each month; missing sources fall back to NSA (where available) or a univariate forecast.

The evaluation uses exactly the same {meta['test_months']} months, {meta['start']} to {meta['end']}, and the same frozen BEA price/spending vintage as the original backtest. October and November 2025 remain excluded. Targets are seasonally adjusted monthly headline/core PCE inflation. All errors are monthly percentage points.

## All-period scores

{md(a[a.period=='all'].drop(columns='period'))}

## Paired comparison with the saved 39-category model

Positive improvement percentages mean lower error. Confidence intervals concern the reduction in average absolute error, using 3,000 paired six-month circular block-bootstrap samples.

{md(paired)}

## Primary model by subperiod

The primary architecture is `detailed_flash_adjusted`, specified before the new scores were computed. All alternatives are shown above; no winning variant is silently substituted.

{md(a[(a.model=='detailed_flash_adjusted')&(a.period!='all')].drop(columns='model'))}

## Detailed statistical bridge by subperiod

This comparator retains learned source-to-PCE coefficients rather than imposing direct pass-through. Its scores are reported separately from the primary Flash-style variant.

{md(a[(a.model=='detailed_statistical_bridge')&(a.period!='all')].drop(columns='model'))}

## What changed

- Replaced most broad CPI/PPI regression proxies with documented component source series. CPI observations come directly from BLS with returned catalog descriptions, rather than assuming FRED carries every detailed CPI. Manual aliases resolve spelling or terminology changes; the downloaded mapping records each choice.
- Split goods into detailed vehicles, furnishings, electronics, food, clothing and other items; split services into detailed housing, health care, recreation, meals/accommodation, financial fees and other services.
- Added detailed PPI measures for physicians, medical laboratories/diagnostic imaging, domestic passenger air travel, separate brokerage/dealer services, insurance and employment placement. Some matches remain approximate (e.g. general medical/surgical hospital PPI for hospital categories).
- Direct models use coefficient-one pass-through of observed monthly source inflation. The adjusted version adds an average historical PCE/source wedge for that calendar month, estimated from the preceding 120 calendar months and shrunk toward the overall wedge with a three-observation prior. This approximates BEA seasonal/source adjustments; it is not BEA's X-13 procedure.
- Source-free categories use the original past-only univariate calendar/autoregressive model. A separately reported statistical variant estimates a detailed single-source bridge; it does not claim direct accounting replication.
- Aggregation uses the Flash PCE Fisher approximation with lagged nominal shares for both baskets. Subtraction categories are retained with signed spending weights. Food-at-home/beverages, energy goods, electricity and natural gas are excluded from core; meals remain in core.
- The old dental category used hospital CPI SEMD. The new mapping uses verified dental CPI SEMC02. The old nursing PPI covered Medicare/Medicaid only; the new mapping uses total nursing-care PPI PCU623110623110. Old predictions remain untouched; this comparison captures source corrections as well as increased granularity. Neither source correction was selected on prediction accuracy.

## Observed-source coverage

Average shares of spending for which a current source price is actually available:

{md(coverage)}

## Oracle aggregation diagnostic (not a forecast)

These rows substitute actual detailed PCE component inflation only to quantify the index aggregation approximation. Those actuals are never prediction inputs.

{md(pd.DataFrame(oracle))}

## Recent historical predictions

{md(recent[['date','target','prediction','actual','error']])}

## Largest misses of the primary model

{md(worst[['date','target','prediction','actual','error']])}

## Limits

This remains a revised-data, post-CPI/PPI nowcast experiment. It is not a vintage-correct first-release replay, and historical release calendars are assumed rather than reconstructed. The 2026 BEA source map is not a complete historical concordance; source changes in software, legal and portfolio-management categories limit fidelity. Portfolio PPI is explicitly disabled from September 2026 after the BEA methodology change. A price-source workbook is a mapping guide, not published weights for every composite; unresolved composites remain univariate. The same historical benchmark has now been revisited, so it is not a new untouched holdout. Future live validation is needed before treating the measured improvement as a trading result.

## Files and reproduction

`monthly_predictions.csv` contains all old/new predictions on matched months. `component_predictions.csv` records each component, chosen monthly source and lagged signed expenditure. `component_mapping.json` records the full map and proxy flags. `source_coverage.csv`, `paired_comparison.csv`, `accuracy.csv` and `input_hashes.json` support the comparison.

Source collection: run `python pce_model/detailed_sources.py --collect` to resolve/download the detailed map. BLS and FRED API keys are read from the existing local configuration and never saved. The BLS item-code reference was obtained from a public mirror, then matched source names were checked against BLS API catalog descriptions. `source_audit.csv` records official source titles. Run `python -m unittest discover -s pce_model -p "test_*.py"`, `python pce_model/detailed_flash.py`, then `python pce_model/compare_detailed.py`. Cached BEA/source files preserve the experiment's vintage.

## References

- [Flash PCE and its technical appendix](https://www.chicagofed.org/publications/chicago-fed-letter/2026/529).
- [BEA PCE price source mapping](https://www.bea.gov/help/faq/521).
- [BLS Public Data API](https://www.bls.gov/developers/).
'''
    (OUT/'report.md').write_text(report,encoding='utf-8')
    print('Passed matched-month, frozen-target, uniqueness, finite-value, timing, and independent metric checks.')
    print(paired.to_string(index=False))
    print('Coverage\n'+coverage.to_string(index=False))


if __name__=='__main__':main()
