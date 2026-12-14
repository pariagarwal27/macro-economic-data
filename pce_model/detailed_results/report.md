# Detailed Flash PCE historical comparison

## Experiment

Expanded from 39 to 214 disjoint PCE categories. The source mapping specifies 165 CPI-backed categories with 128 distinct primary CPI series and 20 PPI-backed categories with 16 distinct PPI series. Unmatched categories are forecast from their own history. Source availability is checked each month; missing sources fall back to NSA (where available) or a univariate forecast.

The evaluation uses exactly the same 92 months, 2019-01-01 to 2026-10-01, and the same frozen BEA price/spending vintage as the original backtest. October and November 2025 remain excluded. Targets are seasonally adjusted monthly headline/core PCE inflation. All errors are monthly percentage points.

## All-period scores

| target | model | n | mae_pp | rmse_pp | bias_pp | within_005_pct | within_010_pct |
|---|---|---|---|---|---|---|---|
| core | detailed_flash_adjusted | 92 | 0.0548 | 0.0695 | -0.0070 | 55.4348 | 85.8696 |
| core | detailed_raw_pass_through | 92 | 0.0659 | 0.0824 | -0.0034 | 42.3913 | 79.3478 |
| core | detailed_statistical_bridge | 92 | 0.0474 | 0.0591 | -0.0123 | 63.0435 | 89.1304 |
| core | original_39_component | 92 | 0.0530 | 0.0697 | -0.0117 | 56.5217 | 84.7826 |
| headline | detailed_flash_adjusted | 92 | 0.0519 | 0.0654 | -0.0096 | 56.5217 | 88.0435 |
| headline | detailed_raw_pass_through | 92 | 0.0621 | 0.0761 | -0.0065 | 42.3913 | 80.4348 |
| headline | detailed_statistical_bridge | 92 | 0.0455 | 0.0558 | -0.0144 | 58.6957 | 94.5652 |
| headline | original_39_component | 92 | 0.0495 | 0.0637 | -0.0130 | 60.8696 | 91.3043 |

## Paired comparison with the saved 39-category model

Positive improvement percentages mean lower error. Confidence intervals concern the reduction in average absolute error, using 3,000 paired six-month circular block-bootstrap samples.

| target | model | n | old_mae_pp | new_mae_pp | mae_improvement_pct | rmse_improvement_pct | mae_reduction_pp | ci95_low_pp | ci95_high_pp |
|---|---|---|---|---|---|---|---|---|---|
| core | detailed_flash_adjusted | 92 | 0.0530 | 0.0548 | -3.2505 | 0.1730 | -0.0017 | -0.0136 | 0.0104 |
| core | detailed_raw_pass_through | 92 | 0.0530 | 0.0659 | -24.2935 | -18.2138 | -0.0129 | -0.0250 | 0.0001 |
| core | detailed_statistical_bridge | 92 | 0.0530 | 0.0474 | 10.6938 | 15.1856 | 0.0057 | -0.0028 | 0.0139 |
| headline | detailed_flash_adjusted | 92 | 0.0495 | 0.0519 | -4.8444 | -2.7537 | -0.0024 | -0.0131 | 0.0083 |
| headline | detailed_raw_pass_through | 92 | 0.0495 | 0.0621 | -25.2845 | -19.4485 | -0.0125 | -0.0233 | -0.0013 |
| headline | detailed_statistical_bridge | 92 | 0.0495 | 0.0455 | 8.1014 | 12.3789 | 0.0040 | -0.0035 | 0.0117 |

## Primary model by subperiod

The primary architecture is `detailed_flash_adjusted`, specified before the new scores were computed. All alternatives are shown above; no winning variant is silently substituted.

| period | target | n | mae_pp | rmse_pp | bias_pp | within_005_pct | within_010_pct |
|---|---|---|---|---|---|---|---|
| 2019 | core | 12 | 0.0406 | 0.0497 | 0.0144 | 58.3333 | 91.6667 |
| 2019 | headline | 12 | 0.0376 | 0.0458 | 0.0122 | 75.0000 | 100.0000 |
| 2020-2022 | core | 36 | 0.0495 | 0.0623 | -0.0145 | 58.3333 | 88.8889 |
| 2020-2022 | headline | 36 | 0.0504 | 0.0635 | -0.0209 | 58.3333 | 88.8889 |
| 2023-onward | core | 44 | 0.0629 | 0.0791 | -0.0066 | 52.2727 | 81.8182 |
| 2023-onward | headline | 44 | 0.0571 | 0.0713 | -0.0062 | 50.0000 | 84.0909 |

## Detailed statistical bridge by subperiod

This comparator retains learned source-to-PCE coefficients rather than imposing direct pass-through. Its scores are reported separately from the primary Flash-style variant.

| period | target | n | mae_pp | rmse_pp | bias_pp | within_005_pct | within_010_pct |
|---|---|---|---|---|---|---|---|
| 2019 | core | 12 | 0.0401 | 0.0478 | 0.0130 | 66.6667 | 100.0000 |
| 2019 | headline | 12 | 0.0374 | 0.0441 | 0.0111 | 66.6667 | 100.0000 |
| 2020-2022 | core | 36 | 0.0498 | 0.0595 | -0.0184 | 61.1111 | 88.8889 |
| 2020-2022 | headline | 36 | 0.0509 | 0.0603 | -0.0251 | 52.7778 | 94.4444 |
| 2023-onward | core | 44 | 0.0474 | 0.0615 | -0.0141 | 63.6364 | 86.3636 |
| 2023-onward | headline | 44 | 0.0434 | 0.0547 | -0.0127 | 61.3636 | 93.1818 |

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

| target | net_weight_pct | gross_weight_pct |
|---|---|---|
| core | 85.2720 | 83.5452 |
| headline | 85.3496 | 83.8179 |

## Oracle aggregation diagnostic (not a forecast)

These rows substitute actual detailed PCE component inflation only to quantify the index aggregation approximation. Those actuals are never prediction inputs.

| target | method | mae_pp | rmse_pp | max_error_pp |
|---|---|---|---|---|
| headline | lagged_shares | 0.0062 | 0.0141 | 0.0828 |
| headline | actual_current_shares | 0.0042 | 0.0080 | 0.0421 |
| core | lagged_shares | 0.0040 | 0.0106 | 0.0785 |
| core | actual_current_shares | 0.0028 | 0.0051 | 0.0219 |

## Recent historical predictions

| date | target | prediction | actual | error |
|---|---|---|---|---|
| 2026-05-01 | headline | 0.4666 | 0.4354 | 0.0312 |
| 2026-05-01 | core | 0.3330 | 0.3099 | 0.0231 |
| 2026-06-01 | headline | -0.0699 | -0.1029 | 0.0329 |
| 2026-06-01 | core | 0.1942 | 0.1333 | 0.0609 |
| 2026-07-01 | headline | 0.1192 | 0.0603 | 0.0589 |
| 2026-07-01 | core | 0.1951 | 0.1377 | 0.0574 |
| 2026-08-01 | headline | 0.2119 | 0.3354 | -0.1235 |
| 2026-08-01 | core | 0.1384 | 0.2743 | -0.1359 |
| 2026-09-01 | headline | 0.5242 | 0.4999 | 0.0243 |
| 2026-09-01 | core | 0.3521 | 0.3249 | 0.0273 |
| 2026-10-01 | headline | 0.3275 | 0.3175 | 0.0100 |
| 2026-10-01 | core | 0.3200 | 0.2925 | 0.0274 |

## Largest misses of the primary model

| date | target | prediction | actual | error |
|---|---|---|---|---|
| 2025-04-01 | core | 0.0467 | 0.3037 | -0.2569 |
| 2025-04-01 | headline | 0.0115 | 0.2336 | -0.2221 |
| 2022-07-01 | headline | -0.0562 | 0.1184 | -0.1746 |
| 2022-07-01 | core | 0.1642 | 0.3369 | -0.1727 |
| 2023-09-01 | core | 0.1841 | 0.3268 | -0.1427 |
| 2026-08-01 | core | 0.1384 | 0.2743 | -0.1359 |
| 2025-07-01 | core | 0.3176 | 0.1823 | 0.1352 |
| 2023-09-01 | headline | 0.2507 | 0.3795 | -0.1288 |
| 2025-07-01 | headline | 0.2640 | 0.1389 | 0.1251 |
| 2026-08-01 | headline | 0.2119 | 0.3354 | -0.1235 |

## Limits

This remains a revised-data, post-CPI/PPI nowcast experiment. It is not a vintage-correct first-release replay, and historical release calendars are assumed rather than reconstructed. The 2026 BEA source map is not a complete historical concordance; source changes in software, legal and portfolio-management categories limit fidelity. Portfolio PPI is explicitly disabled from September 2026 after the BEA methodology change. A price-source workbook is a mapping guide, not published weights for every composite; unresolved composites remain univariate. The same historical benchmark has now been revisited, so it is not a new untouched holdout. Future live validation is needed before treating the measured improvement as a trading result.

## Files and reproduction

`monthly_predictions.csv` contains all old/new predictions on matched months. `component_predictions.csv` records each component, chosen monthly source and lagged signed expenditure. `component_mapping.json` records the full map and proxy flags. `source_coverage.csv`, `paired_comparison.csv`, `accuracy.csv` and `input_hashes.json` support the comparison.

Source collection: run `python pce_model/detailed_sources.py --collect` to resolve/download the detailed map. BLS and FRED API keys are read from the existing local configuration and never saved. The BLS item-code reference was obtained from a public mirror, then matched source names were checked against BLS API catalog descriptions. `source_audit.csv` records official source titles. Run `python -m unittest discover -s pce_model -p "test_*.py"`, `python pce_model/detailed_flash.py`, then `python pce_model/compare_detailed.py`. Cached BEA/source files preserve the experiment's vintage.

## References

- [Flash PCE and its technical appendix](https://www.chicagofed.org/publications/chicago-fed-letter/2026/529).
- [BEA PCE price source mapping](https://www.bea.gov/help/faq/521).
- [BLS Public Data API](https://www.bls.gov/developers/).
