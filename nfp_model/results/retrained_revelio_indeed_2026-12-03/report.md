# NFP full LightGBM retraining with Indeed and Revelio

This retrains the LightGBM trees, using the saved model hyperparameters and threshold. It is not the earlier correction-only experiment. Each origin uses at most 120 already published outcomes. No hyperparameter search was performed.

| Model | All 58 | Later 33 |
|---|---:|---:|
| baseline | 34/58 (58.6%) | 18/33 (54.5%) |
| plus_indeed | 34/58 (58.6%) | 18/33 (54.5%) |
| plus_revelio | 34/58 (58.6%) | 18/33 (54.5%) |
| plus_both | 34/58 (58.6%) | 18/33 (54.5%) |
| archived_base | 38/58 (65.5%) | 20/33 (60.6%) |
| archived_hybrid | 43/58 (74.1%) | 24/33 (72.7%) |

The added inputs did not change any final calls. Indeed reduced the all-month Brier score from 0.24059 to 0.23884; this small retrospective probability change does not establish reliable predictive improvement. RPLS received no gain/splits: only 13 observations are available and the unchanged recipe requires 25 samples per leaf.

The reconstructed baseline agrees with 54/58 archived base calls. Therefore the comparison with archived performance is not an exact reproduction. Five of the 56 baseline features are entirely missing: forecast_spread, forecast_skewness, forecast_mean_minus_median, ism_services_business_activity, ism_services_new_orders. All 56 feature slots are retained as inputs; unavailable fields remain NaN.

Each of the four final artifacts is fitted on the last 120 labelled rows through 2026-10-02. They are research artifacts, not deployed models. Final fitted models include evaluation outcomes and must not be scored in-sample as backtests.

## Limitations

- Historical 2021-12 through 2026-09 period was repeatedly inspected; no prospective performance claim.
- Indeed inputs are revised retrospective history, not original publication vintages.
- RPLS contains only 13 monthly observations; sparse history and min_child_samples=25 constrain learning.
- Publication dates are conditional; date-only timestamps do not certify original capture before the cutoff.
- 56 feature names are retained. Unavailable measurements stay NaN; no fabricated data.
- Reconstructed baseline does not necessarily reproduce archived scores; paired ablations use the same reconstruction.
- Hybrid corrections are not refitted or applied to candidate outputs; archived hybrid is a separate reference.
- Final fitted artifacts include evaluation outcomes; their training-set predictions are never used for reported accuracy.

## Reproduce

Run `python nfp_model/scripts/retrain_revelio_indeed.py --output NEW_DIRECTORY` from the repository root. Existing output directories are rejected.

Verification checked all 232 chronological monthly fits, saved schemas and parameters, recalculated accuracy, and unchanged source hashes. `training_ledger.csv` records added-feature use at every origin; `feature_importance.csv` records final-fit gain and splits.
