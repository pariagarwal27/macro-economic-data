# Below-consensus NFP: report review and classifier research

## Scope and label

Reviewed every strict below-consensus month in the model's 120-month window (October 2016–September 2026): 49 months. The target is first-release payroll change < the stored same-month consensus. Exact ties would be a separate neutral outcome; this window has none.

BLS's archived first-release narratives were checked month by month. The full ledger with actual, consensus, surprise, the BLS report link, and a plain-language report summary is `below_consensus_report_review.csv`. These report explanations were reviewed after the fact and are not model features.

## Patterns in the BLS reports

- Most misses are ordinary forecast errors: NFP still rose, but growth was slower than the consensus. BLS usually lists which industries gained or lost rather than explaining why the market's consensus was too high.
- Several misses have explicit exceptional context: BLS tied September 2017's payroll fall to Hurricanes Irma/Harvey; October 2023 and October 2024 manufacturing weakness to strike activity; March/December 2020 to COVID-19; February 2026 physician-office losses to strikes; and October 2025 to delayed collection during the federal shutdown.
- Revisions are material context, but revisions published alongside a report happen after the target payroll has already been estimated. They cannot be treated as a pre-release predictor for that same month's first print.
- A recurring general pattern is slowing trend / offsets across sectors; it is too broad to act as a reliable direction rule on its own.
- In the stored 49 below cases, actual payrolls were still positive in 43 months; only 6 were job losses. Twelve misses were within 25,000 jobs, while 15 were at least 100,000 below consensus. The target is about beating an estimate, not whether the economy added jobs.

Representative official reports checked:

- [September 2017: BLS described a likely hurricane reduction in payroll employment](https://www.bls.gov/news.release/archives/empsit_10062017.htm)
- [October 2023: BLS attributed manufacturing declines to strike activity](https://www.bls.gov/news.release/archives/empsit_11032023.htm)
- [October 2024: BLS reported strike-related manufacturing losses and said hurricane effects could not be quantified nationally](https://www.bls.gov/news.release/archives/empsit_11012024.htm)
- [October and November 2025: BLS documented delayed publication and extended collection during the shutdown](https://www.bls.gov/news.release/archives/empsit_12162025.htm)
- [February 2026: BLS linked physician-office job losses to strike activity](https://www.bls.gov/news.release/archives/empsit_03062026.htm)
- [June 2026: BLS cited weaker-than-usual seasonal hiring in leisure and hospitality](https://www.bls.gov/news.release/archives/empsit_07022026.htm)
- [BLS Employment Situation archive: all monthly releases](https://www.bls.gov/bls/news-release/empsit.htm)

Review-pattern counts (labels are a rough grouping of BLS narrative, not a causal model):

- `broad_growth_below_expectation`: 1
- `explicit_hurricane`: 1
- `explicit_strike`: 2
- `ordinary_mix`: 7
- `ordinary_mix_revisions`: 3
- `pandemic_recovery`: 3
- `pandemic_recovery_mixed`: 1
- `pandemic_recovery_slowdown`: 3
- `pandemic_shock`: 2
- `seasonal_hiring`: 1
- `sector_offset`: 5
- `sector_offset_revisions`: 6
- `shutdown_delayed_release`: 1
- `slower_trend`: 5
- `slower_trend_revisions`: 4
- `small_miss`: 1
- `strike_and_hurricanes`: 1
- `temporary_government`: 1
- `temporary_rebound`: 1

## Walk-forward training

The classifier target was changed for this research run to `1 = first release below same-month consensus` and `0 = at/above`. At each origin the model used only the previous rolling 120 eligible months. Settings/features were selected on 2021–2023 validation; 2024–September 2026 is reported as a diagnostic period that has been inspected in earlier project work, so it is not an untouched test.

Selected candidate: `expanded_logistic`, probability-below threshold `0.35`. Validation metrics: `{"months": 36, "actual_below": 11, "predicted_below": 22, "threshold": 0.34999999999999987, "accuracy_pct": 58.33, "balanced_accuracy_pct": 64.91, "below_precision_pct": 40.91, "below_recall_pct": 81.82, "below_f1_pct": 54.55, "specificity_pct": 48.0, "brier_score": 0.2321, "roc_auc": 0.5636, "average_precision": 0.365, "confusion": {"true_not_below": 12, "false_below_alarm": 13, "missed_below": 2, "caught_below": 9}}`. Diagnostic metrics at the validation-selected threshold: `{"months": 33, "actual_below": 14, "predicted_below": 9, "threshold": 0.34999999999999987, "accuracy_pct": 48.48, "balanced_accuracy_pct": 44.92, "below_precision_pct": 33.33, "below_recall_pct": 21.43, "below_f1_pct": 26.09, "specificity_pct": 68.42, "brier_score": 0.2841, "roc_auc": 0.4398, "average_precision": 0.4059, "confusion": {"true_not_below": 13, "false_below_alarm": 6, "missed_below": 11, "caught_below": 3}}`. Diagnostic metrics at 0.50: `{"months": 33, "actual_below": 14, "predicted_below": 2, "threshold": 0.5, "accuracy_pct": 57.58, "balanced_accuracy_pct": 50.94, "below_precision_pct": 50.0, "below_recall_pct": 7.14, "below_f1_pct": 12.5, "specificity_pct": 94.74, "brier_score": 0.2841, "roc_auc": 0.4398, "average_precision": 0.4059, "confusion": {"true_not_below": 18, "false_below_alarm": 1, "missed_below": 13, "caught_below": 1}}`.

The 33-month diagnostic contains 14 strict below outcomes. The latest rolling training window contains 49 below and 71 above outcomes; imbalance is modest. The main failure is weak/noisy separation and threshold calibration, not a severe class-count imbalance.

## Data and deployment limits

- Historical consensus snapshots and several input vintages are not independently certified at the live forecast cutoff. The accuracy numbers are conditional on the stored dataset, not a verified real-time replay.
- October 2025 is especially unusual: BLS published October's first payroll estimate late with November on December 16. BLS says collection windows were extended and that the shutdown's payroll impact could not be precisely quantified. The local release calendar correctly associates this row with the combined release, but its consensus timing needs separate provenance validation.
- The classifier artifact is stored for research. It is not wired into the dashboard or promoted. A small, previously inspected diagnostic is not evidence that the model can reliably identify the next below-consensus report.
- BLS sector narratives describe components of the final estimate. Feeding them into a forecast of that same release would be target leakage; only separately timestamped pre-release evidence about likely sector changes could be used.

## Files

- `below_consensus_report_review.csv`: all 49 reviewed below outcomes and BLS links.
- `walkforward_test_predictions.csv`: monthly probabilities and calls for the diagnostic months.
- `summary.json`: configurations and validation/diagnostic metrics.
- `below_consensus_candidate.joblib`: selected fitted candidate, research only.
