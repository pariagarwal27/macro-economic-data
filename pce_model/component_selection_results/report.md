# Historical per-component method selection

## Exact one-decimal PCE accuracy

| target | model | correct | n | exact_accuracy_pct | mae_pp |
|---|---|---|---|---|---|
| core | component_selected | 57 | 92 | 61.9565 | 0.0427 |
| core | current_model | 51 | 92 | 55.4348 | 0.0474 |
| core | previous_global_iw | 49 | 92 | 53.2609 | 0.0432 |
| core | source_cleanup_only | 55 | 92 | 59.7826 | 0.0441 |
| headline | component_selected | 53 | 92 | 57.6087 | 0.0402 |
| headline | current_model | 52 | 92 | 56.5217 | 0.0455 |
| headline | previous_global_iw | 54 | 92 | 58.6957 | 0.0392 |
| headline | source_cleanup_only | 52 | 92 | 56.5217 | 0.0411 |

## Both headline and core correct

| model | correct | n | exact_accuracy_pct |
|---|---|---|---|
| component_selected | 40 | 92 | 43.4783 |
| current_model | 37 | 92 | 40.2174 |
| previous_global_iw | 34 | 92 | 36.9565 |
| source_cleanup_only | 37 | 92 | 40.2174 |

## Locked choices

| line | name | method | n | mse_pp2 | mae_pp |
|---|---|---|---|---|---|
| 50 | Computer software and accessories | incumbent | 72 | 1.7557 | 1.0275 |
| 207 | Air transportation | incumbent | 72 | 0.5094 | 0.5801 |
| 255 | Commercial banks | individual_ar12 | 72 | 0.5575 | 0.5343 |
| 256 | Other depository institutions and regulated investment companies | iw_mean12 | 72 | 0.4080 | 0.5099 |
| 268 | Portfolio management and investment advice services | incumbent | 72 | 0.0808 | 0.2225 |
| 299 | Legal services | iw_mean12 | 72 | 0.3387 | 0.3820 |
| 305 | Professional association dues | iw_mean12 | 72 | 0.3389 | 0.3825 |
| 334 | Foreign travel by U.S. residents | pooled_ar12 | 72 | 0.5519 | 0.5835 |
| 338 | Less: Expenditures in the United States by nonresidents | pooled_ar12 | 72 | 0.3111 | 0.4269 |
| 342 | Final consumption expenditures of nonprofit institutions serving households (NPISH) | iw_ar12 | 72 | 0.2695 | 0.3599 |

Each component was selected by minimum mean squared forecast error across the same 72 rolling months, January 2013–December 2018. All candidates, including the incumbent, were scored on identical targets and dates. Ties retain the incumbent, then use stable method ordering. Choices are fixed across all 92 scored months (January 2019–October 2026, excluding October/November 2025). Air transportation 207 is included alongside the previous nine high-error replacements because the prior component audit identified it as a major error contributor. There is one component model for both headline and core; no target-specific selection or post-2018 accuracy optimization.

## Methods and retained source corrections

The six published candidates are individual, pooled and inverse-error-weighted forecasts, in intercept-only and AR(1) form. All fit the preceding 12 months. The inverse-error combination uses the preceding 12 genuine forecast errors with individual weight SSE_pool/(SSE_individual+SSE_pool); zero-error ties use 0.5. Methods come from Giacomini and Levin (2023), equations 1–4: https://www.chicagofed.org/publications/economic-perspectives/2023/3 . The 214-component panel excluding five categories remains an adaptation of their 172-series panel.

The incumbent is the existing source-corrected statistical bridge, a retention option rather than a claim of a paper-derived method. The choice of six-year component-MSE selection is our validation protocol, not a published Flash PCE specification. No clipping, output shifts, rounded-output calibration or aggregation-weight tuning is added.

All-hospitals and trust PPIs remain corrected. Portfolio uses own PCE history instead of the old PPI in the revised 2021+ block; legal/association use own histories where official composite weights are unavailable. A selected own-history paper forecast uses no mismatched PPI. Forecasts for all other components remain exactly equal to the source-corrected model, checked at runtime. Signed lagged nominal spending weights and Fisher aggregation are unchanged.

## Matched-pair comparisons

| target | baseline | change_pp | rescued | spoiled | ci95_low_pp | ci95_high_pp | mcnemar_exact_p |
|---|---|---|---|---|---|---|---|
| core | current_model | 6.5217 | 12 | 6 | -2.1739 | 15.2174 | 0.2379 |
| core | source_cleanup_only | 2.1739 | 6 | 4 | -5.4348 | 8.6957 | 0.7539 |
| core | previous_global_iw | 8.6957 | 12 | 4 | 1.0870 | 16.3043 | 0.0768 |
| headline | current_model | 1.0870 | 8 | 7 | -7.6087 | 8.6957 | 1.0000 |
| headline | source_cleanup_only | 1.0870 | 5 | 4 | -5.4348 | 7.6087 | 1.0000 |
| headline | previous_global_iw | -1.0870 | 7 | 8 | -8.6957 | 6.5217 | 1.0000 |

Exact means matching the one-decimal monthly percentage-change number using Decimal ROUND_HALF_UP; this is not a ±0.1pp tolerance score. Confidence intervals use 5000 paired six-month circular block bootstrap draws; McNemar tests compare rescued/spoiled months. Small gains are not proof of live improvement.

## Limitations and verification

These are frozen revised BEA/BLS snapshots, not original release vintages; unavailable official composite weights and historical source specifications remain unresolved. Portfolio's post-2021 source change cannot be validated directly in a pre-2019 period. The high-error component set and candidate architecture were informed by earlier examination of the same test benchmark. Pre-2019 selection prevents direct outcome leakage into this selection but does not turn the reused benchmark into untouched evidence. This is a hybrid research experiment, not exact Flash PCE author replication.

Tests cover past-only method selection, component MSE versus MAE, incomplete validation rejection, tie retention and the published forecast combination. Runtime checks replay incumbent forecasts, match baseline aggregate targets, verify unchanged components, and require strictly preceding component target months. Baseline result files are preserved. component_test_errors.csv exposes all component methods, including deteriorations; these test errors never enter method selection.

Reproduce: `python pce_model/component_select.py` then `python -m unittest discover -s pce_model -p 'test_*.py'`.
