# Historical PCE nowcast backtest

This is a 39-category adaptation of the Flash PCE component/lagged-spending/Fisher architecture, with statistical component bridges in place of the paper's much more granular direct source mapping. It is not an exact replication or a vintage-correct real-time backtest. Aggregation uses a lag-share Fisher approximation because current spending shares are unknown at the forecast cutoff.

## Evaluation

- Target: seasonally adjusted monthly headline and core PCE inflation, in percentage points per month.
- Period: 2019-01-01 through 2026-10-01; 92 scored months per target.
- Training: only preceding PCE observations; 120-calendar-month rolling window, ridge alpha 1.0 fixed before scoring. Training data begin in January 2001.
- Forecast information set: same-reference-month CPI/PPI assumed released; previous-month PCE price/spending data. PCE target-month prices and spending are never prediction inputs.
- Data: latest revised official BEA U20404/U20405 and BLS via FRED; five broad CPI proxies from frozen local BLS snapshots. Revised prices, seasonal factors and expenditure weights contain information unavailable at the original release dates.
- Excluded months: 2025-10-01, 2025-11-01. A missing CPI level prevents a valid one-month change for that month and the next month; no multi-month changes are mislabeled monthly.

## All-period accuracy

MAE and RMSE are percentage points, not percentages of correct predictions. Lower is better. Within-0.05 and within-0.10 columns are percentages of test months.

| target | model | n | mae_pp | rmse_pp | bias_pp | within_005_pct | within_010_pct |
|---|---|---|---|---|---|---|---|
| core | aggregate_cpi_bridge | 92 | 0.0622 | 0.0794 | -0.0105 | 54.3478 | 82.6087 |
| core | component_cpi | 92 | 0.0613 | 0.0783 | -0.0209 | 50.0000 | 82.6087 |
| core | component_cpi_ppi | 92 | 0.0530 | 0.0697 | -0.0117 | 56.5217 | 84.7826 |
| core | component_history_only | 92 | 0.0968 | 0.1351 | -0.0374 | 35.8696 | 68.4783 |
| core | last_month | 92 | 0.0936 | 0.1242 | -0.0021 | 34.7826 | 67.3913 |
| core | trailing_12m_mean | 92 | 0.0947 | 0.1243 | -0.0092 | 30.4348 | 66.3043 |
| headline | aggregate_cpi_bridge | 92 | 0.0523 | 0.0652 | -0.0094 | 51.0870 | 88.0435 |
| headline | component_cpi | 92 | 0.0548 | 0.0694 | -0.0211 | 54.3478 | 88.0435 |
| headline | component_cpi_ppi | 92 | 0.0495 | 0.0637 | -0.0130 | 60.8696 | 91.3043 |
| headline | component_history_only | 92 | 0.1537 | 0.2043 | -0.0428 | 20.6522 | 42.3913 |
| headline | last_month | 92 | 0.1437 | 0.2050 | -0.0037 | 23.9130 | 53.2609 |
| headline | trailing_12m_mean | 92 | 0.1504 | 0.1924 | -0.0145 | 18.4783 | 44.5652 |

## Subperiod accuracy for the CPI/PPI component model

| period | target | n | mae_pp | rmse_pp | bias_pp | within_005_pct | within_010_pct |
|---|---|---|---|---|---|---|---|
| 2019 | core | 12 | 0.0517 | 0.0569 | 0.0281 | 41.6667 | 100.0000 |
| 2019 | headline | 12 | 0.0469 | 0.0528 | 0.0223 | 50.0000 | 100.0000 |
| 2020-2022 | core | 36 | 0.0611 | 0.0820 | -0.0305 | 55.5556 | 77.7778 |
| 2020-2022 | headline | 36 | 0.0555 | 0.0739 | -0.0317 | 58.3333 | 88.8889 |
| 2023-onward | core | 44 | 0.0468 | 0.0614 | -0.0071 | 61.3636 | 86.3636 |
| 2023-onward | headline | 44 | 0.0453 | 0.0570 | -0.0072 | 65.9091 | 90.9091 |

## Paired comparison with aggregate CPI bridge

Positive MAE reduction means the CPI/PPI component model improved accuracy. Confidence intervals use a six-month circular moving-block bootstrap (3,000 samples). These intervals describe this historical sample, not live forecast reliability.

| target | mae_reduction_pp | relative_mae_reduction_pct | ci95_low_pp | ci95_high_pp |
|---|---|---|---|---|
| headline | 0.0028 | 5.3140 | -0.0050 | 0.0105 |
| core | 0.0091 | 14.6655 | 0.0003 | 0.0181 |

## Year-over-year nowcast accuracy

| target | mae_yoy_pp | rmse_yoy_pp |
|---|---|---|
| core | 0.0546 | 0.0716 |
| headline | 0.0510 | 0.0655 |

These are the same month's year-over-year rates calculated using its predicted monthly change and known past index levels; they are not forecasts twelve months ahead.

## Most recent historical predictions

| date | target | prediction | actual | error |
|---|---|---|---|---|
| 2026-05-01 | headline | 0.4155 | 0.4354 | -0.0199 |
| 2026-05-01 | core | 0.2736 | 0.3099 | -0.0363 |
| 2026-06-01 | headline | -0.1075 | -0.1029 | -0.0046 |
| 2026-06-01 | core | 0.1423 | 0.1333 | 0.0090 |
| 2026-07-01 | headline | 0.0618 | 0.0603 | 0.0015 |
| 2026-07-01 | core | 0.1362 | 0.1377 | -0.0015 |
| 2026-08-01 | headline | 0.3007 | 0.3354 | -0.0347 |
| 2026-08-01 | core | 0.2520 | 0.2743 | -0.0223 |
| 2026-09-01 | headline | 0.4532 | 0.4999 | -0.0467 |
| 2026-09-01 | core | 0.2958 | 0.3249 | -0.0291 |
| 2026-10-01 | headline | 0.2540 | 0.3175 | -0.0635 |
| 2026-10-01 | core | 0.2143 | 0.2925 | -0.0782 |

## Largest misses

| date | target | prediction | actual | error |
|---|---|---|---|---|
| 2021-03-01 | core | 0.1881 | 0.4040 | -0.2159 |
| 2020-12-01 | core | 0.0742 | 0.2756 | -0.2014 |
| 2021-03-01 | headline | 0.3467 | 0.5430 | -0.1963 |
| 2020-12-01 | headline | 0.2293 | 0.4190 | -0.1897 |
| 2021-08-01 | core | 0.1565 | 0.3386 | -0.1821 |
| 2023-07-01 | core | 0.2967 | 0.1382 | 0.1585 |
| 2021-08-01 | headline | 0.2450 | 0.4003 | -0.1553 |
| 2023-07-01 | headline | 0.2760 | 0.1337 | 0.1423 |
| 2020-05-01 | core | 0.2343 | 0.1045 | 0.1298 |
| 2020-05-01 | headline | 0.2264 | 0.1002 | 0.1262 |

## Architecture and limitations

Each disjoint PCE category is forecast with its mapped CPI proxies, supplementary PPI proxies where applicable, lagged component inflation, a trailing inflation average, and calendar-month indicators. Standardization and regression fitting use preceding months only. When a source is missing, its column is dropped for that forecast; no future values are backfilled. Source-free components use the same autoregressive/calendar design. This is inspired by microforecasting but does not implement Giacomini–Levin's individual-weighting estimator.

Predicted component price relatives are aggregated with the Flash PCE lag-share Fisher approximation. Both expenditure-share vectors use the previous month's nominal spending shares; exact Fisher aggregation would require current-period shares in the Paasche term. Headline uses all categories; core excludes food/beverages at home, energy goods, electricity and natural gas. Food services remain in core. Category spending reconciles to official totals to within 6 million dollars (rounding) throughout the modeling sample.

As a separate oracle diagnostic (not a forecast), substituting actual component inflation still leaves aggregation error. Using true current shares reduces share-approximation error but cannot eliminate all discrepancies from the coarse category partition and published series:

| target | diagnostic | mae_pp | rmse_pp | max_absolute_error_pp |
|---|---|---|---|---|
| headline | lag_share_approximation | 0.0058 | 0.0128 | 0.0871 |
| headline | two_period_shares | 0.0035 | 0.0060 | 0.0264 |
| core | lag_share_approximation | 0.0033 | 0.0087 | 0.0570 |
| core | two_period_shares | 0.0022 | 0.0035 | 0.0131 |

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
