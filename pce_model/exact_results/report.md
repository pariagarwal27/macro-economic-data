# Exact one-decimal PCE prediction optimization

## Result

Optimizing the output decision did not produce a reliable overall improvement. The initial locked calibration retained ordinary rounding for both targets. An exploratory adaptive extension gained one correct core month but lost two correct headline months. Retain the existing model pending stronger validation; do not market this as an accuracy upgrade.

Exact accuracy means the predicted and actual monthly PCE rates match after rounding to one decimal with ROUND_HALF_UP. This is not a tolerance-band metric. For example, predicted0.2% versus actual0.3% is wrong. Actuals are revised historical PCE, not original first-release prints.

## Paired accuracy on the same 92 months

| experiment | target | n | baseline_correct | optimized_correct | baseline_accuracy_pct | optimized_accuracy_pct | change_pp | rescued | spoiled | ci95_low_pp | ci95_high_pp | mcnemar_exact_p |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| locked_static | core | 92 | 51 | 51 | 55.43 | 55.43 | 0.00 | 0 | 0 | 0.00 | 0.00 | 1.00 |
| locked_static | headline | 92 | 52 | 52 | 56.52 | 56.52 | 0.00 | 0 | 0 | 0.00 | 0.00 | 1.00 |
| exploratory_adaptive | core | 92 | 51 | 52 | 55.43 | 56.52 | 1.09 | 3 | 2 | -2.17 | 4.35 | 1.00 |
| exploratory_adaptive | headline | 92 | 52 | 50 | 56.52 | 54.35 | -2.17 | 3 | 5 | -11.98 | 6.52 | 0.73 |

The change is in percentage points of exact-hit accuracy. Bootstrap intervals use 5,000 paired six-month circular block samples. The exact McNemar p-value tests the imbalance between newly correct and newly wrong months. These are retrospective diagnostics, not guarantees of future hit rates.

## Both core and headline correct in the same month

| experiment | model | n | both_correct | accuracy_pct |
|---|---|---|---|---|
| locked_static | current_model | 92 | 37 | 40.22 |
| locked_static | locked_static | 92 | 37 | 40.22 |
| exploratory_adaptive | current_model | 92 | 37 | 40.22 |
| exploratory_adaptive | exploratory_adaptive | 92 | 36 | 39.13 |

## What was optimized

The 214-component statistical bridge and raw inputs were left unchanged. Its continuous nowcast feeds a decision layer choosing the reported tenth:

1. Ordinary rounding: benchmark.
2. Rolling exact-hit offset: choose an adjustment from -0.05 to +0.05 percentage points in 0.005 steps that maximizes prior exact matches. Windows:24,48,72,120 prior available forecasts. Ties prefer the smallest adjustment.
3. Residual probability bins: form a Gaussian kernel distribution from prior observed forecast errors; choose the0.1-wide bin with greatest probability mass. Windows:36,60,120; smoothing bandwidths:0.015,0.03,0.06 percentage points. It chooses a likely printed number rather than rounding the conditional mean.

All14 static policies were defined before scoring. Separate settings for headline and core were chosen on2016–2018 rolling validation with initial2013–2015 calibration. The pre-2019 validation selected ordinary rounding for both targets:

```json
{
  "core": {
    "config_id": 0,
    "policy": {
      "kind": "baseline"
    },
    "validation_correct": 26,
    "validation_months": 36
  },
  "headline": {
    "config_id": 0,
    "policy": {
      "kind": "baseline"
    },
    "validation_correct": 27,
    "validation_months": 36
  }
}
```

After this null static result was observed, an adaptive expert-selector extension was added. It compares the previous exact-hit records of the same14 experts and chooses one each month. Its rolling-score windows were12,24,36,60 previous available outcomes; baseline bonuses were0,0.5,1 correct predictions. Meta-settings were selected on2016–2018 only:

```json
{
  "core": {
    "config_id": 10,
    "settings": {
      "window": 12,
      "baseline_bonus": 0.5
    },
    "validation_correct": 27,
    "validation_n": 36,
    "validation_baseline_correct": 26
  },
  "headline": {
    "config_id": 0,
    "settings": {
      "window": 60,
      "baseline_bonus": 1.0
    },
    "validation_correct": 27,
    "validation_n": 36,
    "validation_baseline_correct": 27
  }
}
```

The adaptive extension is explicitly exploratory because its architecture was introduced after observing the first experiment's test result. It is not an untouched confirmatory holdout, even though every monthly decision and every setting selection uses earlier outcomes only. Both attempts are retained; no test-winning candidate silently replaces the locked result. The complete static candidate diagnostics are in candidate_test_scores.csv.

## Backtest discipline and limitations

- Generated72 pre-2019 monthly base forecasts per target with the original component estimator and lagged expenditure weights. A faster numerical replay matches six saved target/date forecasts within1e-12 percentage points; unit tests also compare estimators under missing data.
- Model selection uses2016–2018 exact matches, and no2019-or-later outcomes. Later calibration updates use only earlier observed monthly outcomes. No current/future target enters its own prediction.
- Assumed decision time is after the reference month's CPI/PPI releases and before its PCE release. All earlier monthly PCE outcomes are assumed available. Actual historical release timestamps and exceptional publication delays were not reconstructed.
- Evaluation uses the same92 reference months, January2019–October2026, as the existing model. October/November2025 remain excluded.
- Cache reuse verifies generating code (including imported modules), mapping, raw input hashes, saved original predictions, and calibration CSV hash.
- Revised-data histories and seasonal factors include later information unavailable at original release time. The same historical benchmark was examined in earlier experiments, and choosing the existing base architecture involved those experiments. These exact-hit numbers are not live first-release trading accuracy.

## Verification and files

Independent scoring recomputes one-decimal outputs and hits, checks identical date/target pairs and actual vintages, and verifies historical outcome cutoffs. Tests cover rounding boundaries, most-probable bins, missing-data numerical replay, future-outcome invariance and the adaptive expert decision. Files include monthly_predictions.csv (initial locked trial), adaptive_monthly_predictions.csv (exploratory extension), paired_comparison.csv, accuracy.csv, changed_months.csv, both_correct_accuracy.csv and locked selection records.

Reproduce from the workspace root: `python pce_model/exact_pce.py`, `python pce_model/adaptive_exact.py`, `python pce_model/compare_exact.py`. Original model outputs under detailed_results remain unchanged.
