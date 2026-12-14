"""Published Flash PCE aggregation and missing-BLS rules only.

Inflation inputs are decimal rates, not percent. This module deliberately has no
regression, residual correction, tuned rounding, or guessed BEA-only forecast.
"""
from pathlib import Path
import json
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'published_rules_results'


def flash_fisher(component_inflation,lagged_shares):
    """Chicago Fed Letter529 technical appendix equation3.

    Callers supply the expenditure shares calculated for the target aggregate.
    Unknown component prices cannot be silently omitted or reweighted away.
    """
    r=np.asarray(component_inflation,float);s=np.asarray(lagged_shares,float)
    if r.shape!=s.shape or not np.isfinite(r).all() or not np.isfinite(s).all():
        raise ValueError('All component prices and expenditure shares are required')
    if not np.isclose(s.sum(),1,rtol=0,atol=1e-10) or np.any(r<=-1):
        raise ValueError('Shares must sum to one; rates must be decimal changes above -1')
    l=float(s@(1+r));inv_p=float(s@(1/(1+r)))
    if l<=0 or inv_p<=0:raise ValueError('Nonpositive price-index basket')
    return float(np.sqrt(l/inv_p)-1)


def missing_bls_price(sibling_inflation,lagged_sibling_expenditures):
    """Article's expenditure-weighted average of available same-parent siblings."""
    rates=np.asarray(sibling_inflation,float);spend=np.asarray(lagged_sibling_expenditures,float)
    valid=np.isfinite(rates)&np.isfinite(spend)
    if not valid.any() or spend[valid].sum()<=0:
        raise ValueError('No usable same-parent sibling prices; unresolved, not a guessed fallback')
    return float(np.dot(rates[valid],spend[valid])/spend[valid].sum())


def audit():
    OUT.mkdir(exist_ok=True)
    mapping=json.loads((ROOT/'detailed_results/component_mapping.json').read_text())
    spending=pd.read_csv(ROOT/'results/bea_nominal_spending.csv',index_col=0,parse_dates=True)
    dates=pd.to_datetime(pd.read_csv(ROOT/'detailed_results/monthly_predictions.csv').date.unique())
    rows=[];weights=[]
    for component in mapping:
        issues=[]
        if component['kind']=='univariate':issues.append('Flash article does not specify exact univariate estimator')
        if component.get('proxy'):issues.append('Prior proxy is not an exact documented source replication')
        if 'BEA' in component['seasonal']:issues.append('BEA seasonal-adjustment specification needed')
        if component.get('historical_source_change'):issues.append('Historical source concordance needed')
        rows.append(dict(line=component['line'],name=component['name'],source=component['source'],
            seasonal=component['seasonal'],status='unresolved' if issues else 'mapping candidate; source equivalence still to verify',
            issues='; '.join(issues)))
    for target in ['headline','core']:
        members=[r for r in mapping if target=='headline' or not r['excluded_from_core']]
        columns=[str(r['line']) for r in members]
        lag=spending[columns].shift(1).loc[dates].mul([r['sign'] for r in members],axis=1)
        shares=lag.div(lag.sum(axis=1),axis=0)
        assert np.allclose(shares.sum(axis=1),1,rtol=0,atol=1e-12)
        for date in dates:
            for r in members:
                weights.append(dict(date=str(date.date()),target=target,line=r['line'],name=r['name'],
                    expenditure_month=str((date-pd.offsets.MonthBegin()).date()),
                    lagged_nominal_expenditure=float(lag.loc[date,str(r['line'])]),
                    expenditure_share=float(shares.loc[date,str(r['line'])])))
    pd.DataFrame(weights).to_csv(OUT/'lagged_expenditure_weights.csv',index=False)
    pd.DataFrame(rows).to_csv(OUT/'replication_gaps.csv',index=False)
    report='''# Published-method audit

Sources reread: Chicago Fed Letter529 (Flash PCE), its two-page technical appendix, Economic Perspectives2023No3 (Microforecasting Inflation), Cleveland Fed WP24-06 (Nowcasting Inflation).

Flash PCE uses previous-month nominal expenditure shares in appendix equation3. These are time-varying BEA shares, not a fixed numerical weight vector published in the paper. lagged_expenditure_weights.csv exports this rule on the existing214-category partition; it does not establish that the partition equals the authors' undisclosed implementation.

The article specifies direct BLS price inputs with applicable BEA seasonal adjustments, univariate forecasting for BEA-only components, and expenditure-weighted available siblings within the same BEA aggregate for missing BLS values. The exact univariate estimator, all composite-source weights, historical source concordance and series-specific seasonal-adjustment settings are not supplied in the article or two-page appendix.

The prior ridge penalty1,120-month regressions, month/source residual corrections, optimized offsets, kernel output bins and adaptive expert bonuses were implementation choices, not Flash PCE formulas. They are excluded from published_rules.py. Previous accuracy results describe those approximations and must not be relabeled Flash PCE replication accuracy.

Microforecasting Inflation separately specifies12-month OLS component/panel models and inverse prior12-month forecast squared-error weights. It uses172 selected components after exclusions. Its inverse-error forecast weights are distinct from consumption expenditure shares. Substituting that estimator into Flash PCE would create a cross-paper hybrid, not replicate either paper; no such substitution has been silently made.

The formula engine rejects missing component inflation rather than discarding unknown prices or renormalizing a partial basket. Full strict-replication backtest: not produced. replication_gaps.csv identifies categories requiring missing specifications or source corrections. Formula tests verify the published aggregation and same-parent missing-price rule. Earlier experimental results remain preserved.

References:
- https://www.chicagofed.org/publications/chicago-fed-letter/2026/529
- https://www.chicagofed.org/-/media/publications/chicago-fed-letter/2026/cfl529-appendix.pdf
- https://www.chicagofed.org/publications/economic-perspectives/2023/3
- https://www.clevelandfed.org/publications/working-paper/wp-2406-nowcasting-inflation
'''
    (OUT/'audit.md').write_text(report,encoding='utf-8')
    print('Saved published-formula engine, actual lagged-weight table and replication-gap audit.')
    print('Categories with unresolved specifications:',sum(r['status']=='unresolved' for r in rows))
    print('Full strict Flash PCE accuracy: unavailable; incomplete specification.')


if __name__=='__main__':audit()
