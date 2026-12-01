# Recency half-life test for the original NFP LightGBM

Training examples receive weight proportional to 2^(-(age in calendar months - 1)/half-life), normalized to mean one within each fit. A 36-month-old observation consequently has half the relative weight of an otherwise comparable observation 36 months newer. The same 120-calendar-month training window, target (first-release surprise against consensus), training-only correlation pruning, unweighted median imputation and scaling, and original LightGBM settings are used for every candidate. Only the model sample weights change. The unweighted original is a separate baseline and matches the earlier saved replay on all 105 overlapping origins.

| Half-life in months | 2021–2023 validation MAE | 2024–Sep 2026 diagnostic MAE |
|---|---:|---:|
| Consensus | 146.92 | 65.24 |
| Original, unweighted | 143.18 | 66.79 |
| 12 | 147.63 | 70.17 |
| 24 | 147.40 | 72.60 |
| 36 | 139.73 | 73.02 |
| 60 | 143.05 | 67.96 |
| 120 | 145.68 | 68.62 |

Values are thousands of jobs. Validation selected 36 months, but that candidate worsened MAE in the 33 diagnostic months relative to both the unweighted original and consensus. Its diagnostic paired three-month block-bootstrap 95% interval for MAE improvement over consensus was -16.07k to +1.03k. Multiple half-lives were examined; reported intervals do not correct for candidate search. Historical vintages and consensus cutoff are not fully verified. The original specification and 2024–2026 period have been inspected previously, so neither period is a new untouched prospective holdout. The live model and its promotion gate are unchanged.

Monthly forecasts and signed errors are available in `monthly_forecasts.csv`; `summary.json` provides RMSE, bias, paired bootstrap intervals, source hashes, and full limitations. Reproduce via `python nfp_model/scripts/half_life_experiment.py --inputs nfp_model/results/full_reconstruction_2026-11-16/conditional_inputs.csv --metadata nfp_model/results/full_reconstruction_2026-11-16/metadata.json --output NEW_DIRECTORY`.
