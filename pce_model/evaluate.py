"""Independent arithmetic checks and a readable report from saved predictions."""
from pathlib import Path
import hashlib
import json
import sqlite3
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
OUT = ROOT/'results'


def table(frame):
    columns = list(frame.columns)
    rows = ['| ' + ' | '.join(columns) + ' |', '|' + '|'.join(['---']*len(columns)) + '|']
    for row in frame.itertuples(index=False,name=None):
        rows.append('| ' + ' | '.join(f'{v:.4f}' if isinstance(v,float) else str(v) for v in row) + ' |')
    return '\n'.join(rows)


def main():
    p = pd.read_csv(OUT/'monthly_predictions.csv')
    scores = pd.read_csv(OUT/'accuracy.csv')
    meta = json.loads((OUT/'summary.json').read_text())
    ledger = pd.read_csv(OUT/'training_ledger.csv')
    assert (ledger.latest_training_target < ledger.date).all()
    assert (ledger.latest_weight_month < ledger.date).all()
    assert not p.duplicated(['date','target','model']).any()
    assert np.isfinite(p[['prediction','actual','prediction_yoy','actual_yoy']]).all().all()
    for (target, model),g in p.groupby(['target','model']):
        row = scores[(scores.period=='all') & (scores.target==target) & (scores.model==model)].iloc[0]
        e = g.prediction.to_numpy()-g.actual.to_numpy()
        assert len(g)==row.n
        assert abs(np.mean(np.abs(e))-row.mae_pp)<1e-12
        assert abs(np.sqrt(np.mean(e*e))-row.rmse_pp)<1e-12
    # Independent PCE levels from FRED must agree with BEA targets.
    bea = pd.read_csv(OUT/'bea_price_levels.csv',index_col=0,parse_dates=True)
    source_checks=[]
    for series,line in [('PCEPI','1'),('PCEPILFE','374')]:
        fred = pd.read_csv(ROOT/'data'/f'{series}.csv',index_col=0,parse_dates=True).iloc[:,0]
        common = bea.index.intersection(fred.index)
        max_gap=float((bea.loc[common,line]-fred.loc[common]).abs().max())
        assert max_gap<0.002
        source_checks.append(dict(series=series,bea_line=line,n=len(common),max_index_gap=max_gap))
    pd.DataFrame(source_checks).to_csv(OUT/'target_crosscheck.csv',index=False)
    # Moving-block paired bootstrap: uncertainty about MAE reduction vs aggregate CPI bridge.
    # Same test months, six-month blocks, deterministic seed; no model tuning.
    rng = np.random.default_rng(42)
    paired=[]
    for target in ['headline','core']:
        g=p[p.target==target]
        wide=g.pivot(index='date',columns='model',values='error').sort_index()
        n=len(wide)
        base=wide.aggregate_cpi_bridge.abs().to_numpy()
        model=wide.component_cpi_ppi.abs().to_numpy()
        delta=base-model
        boot=[]
        for _ in range(3000):
            starts=rng.integers(0,n,size=int(np.ceil(n/6)))
            sample=np.concatenate([(s+np.arange(6))%n for s in starts])[:n]
            boot.append(float(delta[sample].mean()))
        lo,hi=np.quantile(boot,[.025,.975])
        paired.append(dict(target=target,mae_reduction_pp=float(delta.mean()),
            relative_mae_reduction_pct=float(100*(1-model.mean()/base.mean())),
            ci95_low_pp=float(lo),ci95_high_pp=float(hi)))
    pd.DataFrame(paired).to_csv(OUT/'paired_comparison.csv',index=False)
    # Save recent examples and largest errors without selecting a more flattering model.
    chosen=p[p.model=='component_cpi_ppi'].copy()
    chosen['abs_error']=chosen.error.abs()
    worst=chosen.sort_values('abs_error',ascending=False).groupby('target',sort=False).head(5)
    worst.to_csv(OUT/'worst_months.csv',index=False)
    recent=chosen.sort_values('date').groupby('target',sort=False).tail(6)
    recent.to_csv(OUT/'recent_predictions.csv',index=False)
    yoy=[]
    for target,g in chosen.groupby('target'):
        e=g.prediction_yoy-g.actual_yoy
        yoy.append(dict(target=target,mae_yoy_pp=float(e.abs().mean()),rmse_yoy_pp=float(np.sqrt((e**2).mean()))))
    pd.DataFrame(yoy).to_csv(OUT/'yoy_accuracy.csv',index=False)
    # Oracle diagnostic only: actual target-month component prices/spending are
    # used to quantify aggregation approximation, never to generate predictions.
    mapping=json.loads((OUT/'component_mapping.json').read_text())
    spending=pd.read_csv(OUT/'bea_nominal_spending.csv',index_col=0,parse_dates=True)
    rates=bea.pct_change(fill_method=None)*100
    oracle=[]
    dates=pd.to_datetime(chosen.date.unique())
    for target,line in [('headline','1'),('core','374')]:
        cols=[str(g['line']) for g in mapping if target=='headline' or not g['excluded_from_core']]
        old=spending[cols].shift(1).loc[dates]
        old=old.div(old.sum(axis=1),axis=0)
        current=spending[cols].loc[dates]
        current=current.div(current.sum(axis=1),axis=0)
        relatives=1+rates.loc[dates,cols]/100
        laspeyres=(old*relatives).sum(axis=1)
        for name,w in [('lag_share_approximation',old),('two_period_shares',current)]:
            prediction=100*(np.sqrt(laspeyres/(w/relatives).sum(axis=1))-1)
            e=prediction-rates.loc[dates,line]
            oracle.append(dict(target=target,diagnostic=name,mae_pp=float(e.abs().mean()),
                rmse_pp=float(np.sqrt((e**2).mean())),max_absolute_error_pp=float(e.abs().max())))
    pd.DataFrame(oracle).to_csv(OUT/'oracle_aggregation_check.csv',index=False)
    # Archive hashes of every raw input actually used, including local snapshots.
    files={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in (ROOT/'data').iterdir() if f.name!='manifest.json'}
    (OUT/'input_hashes.json').write_text(json.dumps(files,indent=2))
    provenance=[]
    with sqlite3.connect(f'file:{ROOT.parent / "data/macro.db"}?mode=ro',uri=True) as conn:
        for f in (ROOT/'data').glob('local_*.csv'):
            metric=f.stem.removeprefix('local_')
            row=conn.execute('select series_id,name,source,last_ingested_at from metrics where id=?',(metric,)).fetchone()
            provenance.append(dict(file=f.name,metric_id=metric,bls_series_id=row[0],name=row[1],provider=row[2],
                database_last_ingested_at=row[3],snapshot_sha256=files[f.name],
                provenance='Frozen extraction from local database; original per-file retrieval time not recorded'))
    (OUT/'local_source_provenance.json').write_text(json.dumps(provenance,indent=2))
    report=f'''# Historical PCE nowcast backtest

This is a 39-category adaptation of the Flash PCE component/lagged-spending/Fisher architecture, with statistical component bridges in place of the paper's much more granular direct source mapping. It is not an exact replication or a vintage-correct real-time backtest. Aggregation uses a lag-share Fisher approximation because current spending shares are unknown at the forecast cutoff.

## Evaluation

- Target: seasonally adjusted monthly headline and core PCE inflation, in percentage points per month.
- Period: {meta['start']} through {meta['end']}; {len(chosen[chosen.target=='core'])} scored months per target.
- Training: only preceding PCE observations; 120-calendar-month rolling window, ridge alpha 1.0 fixed before scoring. Training data begin in January 2001.
- Forecast information set: same-reference-month CPI/PPI assumed released; previous-month PCE price/spending data. PCE target-month prices and spending are never prediction inputs.
- Data: latest revised official BEA U20404/U20405 and BLS via FRED; five broad CPI proxies from frozen local BLS snapshots. Revised prices, seasonal factors and expenditure weights contain information unavailable at the original release dates.
- Excluded months: {', '.join(meta['skipped_months']) or 'none'}. A missing CPI level prevents a valid one-month change for that month and the next month; no multi-month changes are mislabeled monthly.

## All-period accuracy

MAE and RMSE are percentage points, not percentages of correct predictions. Lower is better. Within-0.05 and within-0.10 columns are percentages of test months.

{table(scores[scores.period=='all'].drop(columns='period'))}

## Subperiod accuracy for the CPI/PPI component model

{table(scores[(scores.model=='component_cpi_ppi') & (scores.period!='all')].drop(columns=['model']))}

## Paired comparison with aggregate CPI bridge

Positive MAE reduction means the CPI/PPI component model improved accuracy. Confidence intervals use a six-month circular moving-block bootstrap (3,000 samples). These intervals describe this historical sample, not live forecast reliability.

{table(pd.DataFrame(paired))}

## Year-over-year nowcast accuracy

{table(pd.DataFrame(yoy))}

These are the same month's year-over-year rates calculated using its predicted monthly change and known past index levels; they are not forecasts twelve months ahead.

## Most recent historical predictions

{table(recent[['date','target','prediction','actual','error']])}

## Largest misses

{table(worst[['date','target','prediction','actual','error']])}

## Architecture and limitations

Each disjoint PCE category is forecast with its mapped CPI proxies, supplementary PPI proxies where applicable, lagged component inflation, a trailing inflation average, and calendar-month indicators. Standardization and regression fitting use preceding months only. When a source is missing, its column is dropped for that forecast; no future values are backfilled. Source-free components use the same autoregressive/calendar design. This is inspired by microforecasting but does not implement Giacomini–Levin's individual-weighting estimator.

Predicted component price relatives are aggregated with the Flash PCE lag-share Fisher approximation. Both expenditure-share vectors use the previous month's nominal spending shares; exact Fisher aggregation would require current-period shares in the Paasche term. Headline uses all categories; core excludes food/beverages at home, energy goods, electricity and natural gas. Food services remain in core. Category spending reconciles to official totals to within {meta['expenditure_partition_max_gap_millions']:.0f} million dollars (rounding) throughout the modeling sample.

As a separate oracle diagnostic (not a forecast), substituting actual component inflation still leaves aggregation error. Using true current shares reduces share-approximation error but cannot eliminate all discrepancies from the coarse category partition and published series:

{table(pd.DataFrame(oracle))}

Healthcare PPI proxies cover physicians, home health care, hospitals and nursing homes; air transportation uses scheduled passenger airline PPI. Securities services and portfolio management use WPU401 and WPU402. Medical laboratories use physician PPI as an approximate proxy; broad insurance, other services, goods groups and some financial fees also have imperfect mappings. Calendar indicators approximate seasonal adjustment; they do not reproduce BEA's adjustment procedure. The September 2026 changes to portfolio management and other source data can create breaks.

The simpler aggregate CPI bridge is a paper-informed benchmark, not an exact implementation of the Cleveland Fed DMS model. The repository's CPI nowcaster informed the separation of data collection and backtesting; its MIDAS/XGBoost code was not copied because the present forecast cutoff already has monthly CPI/PPI observations. No historical first-release accuracy is claimed. A fully faithful replication would need historical source mappings, detailed BLS inputs, seasonal-adjustment procedures and release vintages.

## Verification

Fisher formula identity, missing-month handling, future-target invariance and spending partition tests pass. Saved predictions independently reconcile to saved MAE/RMSE; the training ledger places all target observations and spending weights before the forecast month. BEA target levels cross-check against separately downloaded FRED PCEPI/PCEPILFE. Metrics use identical months for every model. No model is selected or tuned on the reported test scores.

## Reproduce

From the workspace root: `python pce_model/collect.py`, `python -m unittest discover -s pce_model -p test_backtest.py`, `python pce_model/backtest.py`, then `python pce_model/evaluate.py`. Python dependencies: numpy, pandas, requests; openpyxl is needed only to inspect the downloaded BEA mapping workbook. A configured BEA API key is used for collection, never stored in output. Cached inputs make reruns independent of subsequent revisions.

## References

- [Barlevy et al., Flash PCE (2026)](https://www.chicagofed.org/publications/chicago-fed-letter/2026/529), including its technical appendix.
- [Knotek and Zaman, Nowcasting Inflation (2024)](https://www.clevelandfed.org/publications/working-paper/wp-2406-nowcasting-inflation).
- [Giacomini and Levin, Microforecasting Inflation (2023)](https://www.chicagofed.org/publications/economic-perspectives/2023/3).
- [BEA PCE price-source mapping](https://www.bea.gov/help/faq/521).
- [CPI nowcaster repository](https://github.com/aarifah0/cpi-nowcaster).
'''
    (OUT/'report.md').write_text(report,encoding='utf-8')
    print('Independent metric, timing, uniqueness, finite-value, and target cross-checks passed.')
    print(pd.DataFrame(paired).to_string(index=False))
    print('Most recent predictions:\n'+recent[['date','target','prediction','actual','error']].to_string(index=False))


if __name__=='__main__':
    main()
