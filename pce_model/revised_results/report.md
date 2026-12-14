# Source cleanup and documented microforecast comparison

## Exact one-decimal accuracy

| target | model | correct | n | exact_accuracy_pct | mae_pp |
|---|---|---|---|---|---|
| core | current_model | 51 | 92 | 55.4348 | 0.0474 |
| core | iw_ar12 | 51 | 92 | 55.4348 | 0.0433 |
| core | iw_mean12 | 49 | 92 | 53.2609 | 0.0432 |
| core | source_cleanup_only | 55 | 92 | 59.7826 | 0.0441 |
| core | validation_selected | 49 | 92 | 53.2609 | 0.0432 |
| headline | current_model | 52 | 92 | 56.5217 | 0.0455 |
| headline | iw_ar12 | 56 | 92 | 60.8696 | 0.0388 |
| headline | iw_mean12 | 54 | 92 | 58.6957 | 0.0392 |
| headline | source_cleanup_only | 52 | 92 | 56.5217 | 0.0411 |
| headline | validation_selected | 54 | 92 | 58.6957 | 0.0392 |

The declared primary result is validation_selected. Its method was selected on2016–2018, separately for core and headline, before this run's2019+scores: {"core": "iw_mean12", "headline": "iw_mean12"}. The AR1 alternative is reported transparently and is not substituted merely because of later test accuracy. The source-only run isolates data/source changes from the new component forecasting formulas.

## Paired uncertainty

| target | model | baseline_correct | new_correct | n | baseline_accuracy_pct | new_accuracy_pct | change_pp | rescued | spoiled | ci95_low_pp | ci95_high_pp | mcnemar_exact_p |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| core | iw_ar12 | 51 | 51 | 92 | 55.4348 | 55.4348 | 0.0000 | 13 | 13 | -9.7826 | 10.8696 | 1.0000 |
| core | iw_mean12 | 51 | 49 | 92 | 55.4348 | 53.2609 | -2.1739 | 12 | 14 | -10.8696 | 7.6087 | 0.8450 |
| core | source_cleanup_only | 51 | 55 | 92 | 55.4348 | 59.7826 | 4.3478 | 8 | 4 | -2.1739 | 11.9565 | 0.3877 |
| core | validation_selected | 51 | 49 | 92 | 55.4348 | 53.2609 | -2.1739 | 12 | 14 | -10.8696 | 7.6087 | 0.8450 |
| headline | iw_ar12 | 52 | 56 | 92 | 56.5217 | 60.8696 | 4.3478 | 12 | 8 | -4.3478 | 13.0435 | 0.5034 |
| headline | iw_mean12 | 52 | 54 | 92 | 56.5217 | 58.6957 | 2.1739 | 13 | 11 | -7.6087 | 11.9565 | 0.8388 |
| headline | source_cleanup_only | 52 | 52 | 92 | 56.5217 | 56.5217 | 0.0000 | 9 | 9 | -7.6087 | 8.6957 | 1.0000 |
| headline | validation_selected | 52 | 54 | 92 | 56.5217 | 58.6957 | 2.1739 | 13 | 11 | -7.6087 | 11.9565 | 0.8388 |

Exact hits use Decimal ROUND_HALF_UP at one decimal; ±0.1pp tolerance does not count as an exact match. Bootstrap intervals use5000 paired six-month circular moving-block samples. McNemar exact p-values measure rescued versus spoiled months. A small historical increase is not guaranteed live improvement.

## Both headline and core correct

| model | both_correct | n | accuracy_pct |
|---|---|---|---|
| current_model | 37 | 92 | 40.2174 |
| iw_ar12 | 37 | 92 | 40.2174 |
| iw_mean12 | 34 | 92 | 36.9565 |
| source_cleanup_only | 37 | 92 | 40.2174 |
| validation_selected | 34 | 92 | 36.9565 |

## Implemented corrections

- Replaced general medical/surgical hospital proxy with BLS all-hospitals PPI PCU622---622--- for184–186. Added bank-trust-services PCU5221105221103 for269. Both verified through BLS catalog metadata and collected directly through BLS API.
- Removed the old portfolio PPI from2021 onward, rather than switching only inSeptember2026. BEA's2026 annual-update discussion explicitly describes revised2021 portfolio quantities using the new implicit-price method. Here the price is forecast from its own revised PCE history, not claimed reconstructed from unobserved Census revenue/current CES quantities.
- Stopped treating generic legal PPI as the exact unpublished-weight composite for legal services299 and associated dues305. Their own price histories are forecast instead; no equal constituent weights are invented. Because the complete historical source concordance was not recovered, this conservative source-exclusion policy is applied across the experiment rather than inventing transition dates. It is not a full historical legal-price reconstruction.
- All components outside the declared source corrections retain their baseline forecasts in the source-only variant, including the existing history fallback for missing BLS inputs. The runner checks every unaffected component against the saved baseline. The paper's sibling fallback is not added here, so its grouping choices cannot confound this comparison.

## Documented forecast changes

For NPISH342, portfolio268, software50, foreign travel334/338, imputed banking255/256, legal299 and association dues305, the two candidates implement Microforecasting Inflation's12-month OLS formulas: component-specific and pooled forecasts combined using inverse prior12 out-of-sample squared forecast errors. The weight on the individual model is SSE_pool/(SSE_individual+SSE_pool); both-zero ties use0.5. Two published forms are tested: intercept-only and AR1. No rounded-output calibration, learned offset, forecast clipping or new ridge penalty is added to these replacements.

The pool is the existing214-component partition excluding the paper's five named problematic categories (motorcycles, employment agencies, life insurance, net health insurance, net motor insurance). This is an adaptation of its equations, not its172-series replication. The unaffected observable-price block retains the old statistical bridge, including its approximate seasonal/calendar controls; this experiment is a documented-method hybrid, not exact Flash PCE replication. No improvement claim is made for unreported alternatives.

## Validation

| target | model | correct | n | mae |
|---|---|---|---|---|
| core | iw_mean12 | 28 | 36 | 0.0324 |
| core | iw_ar12 | 26 | 36 | 0.0343 |
| headline | iw_mean12 | 27 | 36 | 0.0297 |
| headline | iw_ar12 | 26 | 36 | 0.0307 |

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
