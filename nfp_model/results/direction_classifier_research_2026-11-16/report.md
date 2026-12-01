# NFP beat/miss classifier research

## Question

Predict whether the first NFP release is strictly above the same-month consensus available before release. This is a binary direction target, separate from forecasting the size of the NFP number.

## Method

The research script refits a rolling 120-month classifier at each origin. It compares four shallow LightGBM classifiers and selects the setting with the lowest Brier score on 2021–2023 validation months. A regularized logistic classifier is also included as a simple benchmark. The selected model and logistic classifier are scored at a fixed 50% probability threshold on 2024–September 2026. This is a conditional historical replay only; consensus and all feature vintages are not fully verified at the project cutoff.

## Results

The validation-selected LightGBM was depth 1, two leaves, 50 trees, and 20 minimum samples per leaf. On 2024–September 2026 it predicted above consensus in 30 of 33 months and achieved 54.5% accuracy, compared with 57.6% for the always-above baseline. Balanced accuracy was 48.3%; AUC was 0.297. Its confusion counts were 17 correct above calls, 13 false above calls, 2 missed beats, and 1 correct below call.

The logistic classifier called above in all 33 months, matching the always-above baseline's 57.6% accuracy and 50% balanced accuracy. Neither tested classifier demonstrates useful out-of-sample direction skill on this diagnostic period.

The existing 100-tree regression model also predicted above consensus for all 33 months in the same test. Its above/below hit rate therefore matched the always-above baseline: 19 of 33, or 57.6%.

## Decision

Do not promote this classifier, publish a model direction call, or turn on the exact regression estimate. The recent period was already inspected in prior work, the conditional input vintages are not certified at forecast time, and the new classifier did not beat the simple direction baseline. A candidate that always says “above” is not a direction fix.

The appropriate next step is to collect immutable pre-release snapshots of consensus and every selected feature at the intended cutoff, then issue prospective shadow probabilities before each release. Promotion requires evidence that a frozen direction model beats the majority-class baseline out of sample and has usable probability calibration. The production forecast registry remains unchanged.
