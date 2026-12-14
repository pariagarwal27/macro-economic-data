"""Read-only numerical audit and priorities for PCE optimization research."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from published_rules import flash_fisher

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'resource_audit_results'

def main():
    OUT.mkdir(exist_ok=True)
    mapping=json.loads((ROOT/'detailed_results/component_mapping.json').read_text())
    byline={r['line']:r for r in mapping}
    spending=pd.read_csv(ROOT/'results/bea_nominal_spending.csv',index_col=0,parse_dates=True)
    prices=pd.read_csv(ROOT/'results/bea_price_levels.csv',index_col=0,parse_dates=True)
    components=pd.read_csv(ROOT/'detailed_results/component_predictions.csv')
    checks=[];rankings=[]
    for target,line in [('headline','1'),('core','374')]:
        members=[r for r in mapping if target=='headline' or not r['excluded_from_core']]
        cols=[str(r['line']) for r in members];sign=np.array([r['sign'] for r in members])
        signed=spending[cols].mul(sign,axis=1)
        gap=(signed.sum(axis=1)-spending[line]).loc['2009':]
        assert gap.abs().max()<30
        checks.append(dict(check='disjoint spending partition',target=target,max_absolute_gap_million=float(gap.abs().max()),
            max_relative_gap_pct=float((gap.abs()/spending.loc[gap.index,line]*100).max())))
        g=components.copy() if target=='headline' else components[components.line.map(lambda i:not byline[i]['excluded_from_core'])].copy()
        total=g.groupby('date').lagged_signed_spending.transform('sum')
        g['weight']=g.lagged_signed_spending/total
        assert np.allclose(g.groupby('date').weight.sum(),1,atol=1e-12,rtol=0)
        g['linear_error_contribution_pp']=g.weight*(g.statistical-g.actual)
        grouped=g.groupby(['line','name']).agg(average_weight=('weight','mean'),
            mean_abs_linear_error_pp=('linear_error_contribution_pp',lambda v:v.abs().mean()),
            signed_bias_pp=('linear_error_contribution_pp','mean')).reset_index()
        grouped['target']=target
        rankings.append(grouped.sort_values('mean_abs_linear_error_pp',ascending=False))
    ranking=pd.concat(rankings,ignore_index=True)
    ranking.to_csv(OUT/'component_error_priorities.csv',index=False)
    # Independent quantities-based Fisher identity for the forecast's lag-share
    # assumption: current nominal category shares equal lagged nominal shares.
    rng=np.random.default_rng(88);max_gap=0.0
    for _ in range(100):
        p0=rng.uniform(.5,2,8);p1=p0*rng.uniform(.9,1.1,8)
        nominal0=rng.uniform(1,100,8);q0=nominal0/p0
        nominal1=nominal0.copy();q1=nominal1/p1
        laspeyres=(p1@q0)/(p0@q0);paasche=(p1@q1)/(p0@q1)
        expected=np.sqrt(laspeyres*paasche)-1
        actual=flash_fisher(p1/p0-1,nominal0/nominal0.sum())
        max_gap=max(max_gap,abs(expected-actual))
    assert max_gap<1e-12
    checks.append(dict(check='Fisher against independent price/quantity formula',target='all',max_absolute_gap=max_gap))
    assert len({r['line'] for r in mapping})==len(mapping)
    assert not byline[235]['excluded_from_core'] if 235 in byline else all(not r['excluded_from_core'] for r in mapping if 235<=r['line']<=251)
    pd.DataFrame(checks).to_csv(OUT/'weight_formula_checks.csv',index=False)
    report='''# PCE resources and component/weight audit

This is a research and numerical audit, not a newly optimized model or backtest. The existing baseline scores and predictions are preserved.

## Official resources and concrete implications

1. BEA current source guide, https://www.bea.gov/help/faq/521 : primary category-to-CPI/PPI mapping; use with the correct historical vintage. The old2011 BLS ELI concordance, https://www.bls.gov/cpi/additional-resources/pce-cpi-code-mapping.htm , is valuable for many-to-many relationships, but it is not an up-to-date series-ID/seasonal-adjustment specification and does not supply all composite weights.
2. BEA annual update2026, https://apps.bea.gov/scb/issues/2026/09-september/0926-nea-annual-update.htm : portfolio-management deflation now derives prices implicitly from nominal revenue and CES-based quantity extrapolation; legal-services prices use five specified PPIs; software reflects a changed product scope. The legal-composite weights are explicitly based on unpublished detailed benchmark IO items. Exact public constituent weights cannot be inferred merely from knowing the five series. The update revised historical estimates, so changing source rules only when the reference month reaches September2026 is not enough to harmonize a revised-data backtest. Exact back-cast dates and vintages must be verified; do not assume every change applies to the whole update window.
3. BEA CPI/PCE reconciliation paper, https://www.bea.gov/sites/default/files/papers/P2007-4.pdf , and FAQ555, https://www.bea.gov/help/faq/555 : separate formula, weight, scope and other effects. CPI expenditure weights must not be used as PCE spending weights. An arbitrary fixed formula-effect subtraction is not Fisher aggregation.
4. BEA market-based PCE, https://www.bea.gov/help/faq/83 : public auxiliary target separating most observable-CPI/PPI-priced spending from many imputed categories. It is a diagnostic target, not a replacement for headline/core PCE. Aggregate indexes cannot be split/recombined by naive linear subtraction; retain granular Fisher aggregation. Cached BEA tables already include the market-based aggregates (price lines377/402).
5. Cleveland Fed nowcasting, https://www.clevelandfed.org/indicators-and-data/inflation-nowcasting : independent publication-time benchmark, with displayed first-available actuals and documented special handling of the missing October2025 CPI. A benchmark comparison must align forecast cutoff and outcome vintage; copying today's nowcast/history is not a historical release replay.
6. BEA revision analysis, https://apps.bea.gov/scb/issues/2024/08-august/0824-revisions-to-gdp-gdi.htm : quantify first-release-to-latest differences before optimizing exact rounded prints. A rounded revised target can differ from the original print.
7. Giacomini/Levin Microforecasting Inflation, https://www.chicagofed.org/publications/economic-perspectives/2023/3 : a separately documented alternative using12-month component/panel OLS and inverse past forecast-error weights. Forecast-combination weights and PCE expenditure weights serve different purposes. Applying this to the current214 categories would be a declared adaptation, not a172-component replication or exact Flash PCE implementation.
8. Boaretto/Medeiros, https://arxiv.org/abs/2308.11173 : disaggregated ML evidence is from Brazil, with gains at intermediate/longer horizons. It is not evidence that a US monthly exact-PCE classifier improves. Treat only as experimental-method background.
9. San Francisco Fed component contributions, https://www.frbsf.org/research-and-insights/data-and-indicators/pce-inflation-contributions-from-goods-and-services/ : useful independent checks for housing/core-goods/nonhousing-services/food-energy grouping, rather than a direct prediction formula.

## Numerical findings

The214-category nominal expenditure partition reconciles headline/core to within rounding. Shares use previous-month current-dollar spending, including subtraction signs, and sum to1 separately for each aggregate. Core removes the designated food/energy categories while retaining food services. The lag-share Fisher implementation matches an independently calculated Laspeyres/Paasche price-and-quantity formula on100 synthetic baskets. These checks validate the aggregation arithmetic under its assumptions, not the missing input-price forecasts or author replication.

component_error_priorities.csv ranks each category by the mean absolute value of lagged-share times component forecast error, using the saved92-month experiment. This is a first-order diagnostic; it is not an exact additive decomposition of nonlinear Fisher error. Absolute contributions do not add to aggregate MAE because errors cancel and Fisher is nonlinear. It uses realized targets solely for diagnosis, not as forecast inputs or as a guaranteed future ranking.

Highest priorities in the existing core backtest: NPISH, portfolio-management services, computer software/accessories, air transportation, foreign travel by US residents, and imputed commercial-bank services. Fixing observable/imputed source treatment and vintage alignment is more directly motivated by these results than increasing the number of generic predictors.

## Ordered optimization work justified by this audit

1. Establish first-release vs latest-vintage target series and a historical forecast cutoff; keep the old92-month experiment as a development benchmark, not an untouched holdout.
2. Harmonize the price-source methodology and target vintage, especially the2026 revisions. Expand official hospital and trust sources already verified; do not replace unpublished composite weights with equal weights.
3. Reconcile the observable-price block against market-based PCE and known BEA components, then diagnose the imputed block separately. This isolates where forecasts are actually needed.
4. Apply documented within-parent missing-source averaging, keeping BEA-only univariate forecasting separate; a missing BLS observation and an intrinsically imputed BEA price are different cases.
5. Evaluate an explicitly labeled published-formula fallback alternative against the baseline; exact-one-decimal scoring and paired uncertainty come after this data/methodology cleanup. No accuracy improvement is claimed by this audit.
'''
    (OUT/'research_and_audit.md').write_text(report,encoding='utf-8')
    print(pd.DataFrame(checks).to_string(index=False))
    print(ranking[ranking.target=='core'].head(6).to_string(index=False))

if __name__=='__main__':main()
