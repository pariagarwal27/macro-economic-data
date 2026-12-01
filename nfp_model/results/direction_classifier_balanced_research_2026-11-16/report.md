# NFP beat/miss direction experiment

The model target is `first-release NFP > same-month consensus`. A direction call is always produced by assigning the model's probability to `above` at or above 50%, otherwise `below_or_equal`.

The script refits a rolling 120-month LightGBM classifier at each month. It tests shallow depth 1 and 2 models with 50 or 100 trees, with and without balanced class weights. It selects the model with the highest balanced accuracy on 2021–2023 validation months. The chosen model is depth 1, two leaves, 50 trees, no class weights.

On the 2024–September 2026 diagnostic period, the validation-selected classifier called `above` in 30 of 33 months, with 54.5% accuracy and 48.3% balanced accuracy. The always-above baseline was 57.6% accurate and 50.0% balanced accurate. Confusion counts: 17 correctly called above, 13 false above calls, 2 missed above outcomes, and 1 correctly called below. The direction model therefore has a forced binary output, but this experiment does not show that it predicts direction better than the simple baseline.

The validation-selected classifier and regularized logistic comparison both use a 50% probability threshold. For diagnostic testing only, each row in `test_probabilities.csv` now includes a forced `direction_call` and probability. Historical consensus and feature vintages are conditional rather than fully certified at the forecast cutoff, the 2024–2026 period was already inspected in prior project work, and the result is not an untouched holdout. This candidate is not promoted; do not interpret its output as a verified live forecast.
