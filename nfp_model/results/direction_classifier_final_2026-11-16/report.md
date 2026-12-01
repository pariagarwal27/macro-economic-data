# NFP beat/miss classifier candidate

This experiment trains directly on the requested direction: first-release NFP strictly above the same-month consensus. A fixed 50% threshold always turns the classifier probability into one of two calls: `above` or `below_or_equal`. The exact historical calls and probabilities are in `test_probabilities.csv`.

## Procedure

At each historical origin, the script refits on the previous 120 eligible rows. It compares shallow LightGBM classifiers with and without class balancing. It selects settings by 2021–2023 validation balanced accuracy, then reports diagnostic performance on 2024–September 2026. The selected configuration is depth 1, two leaves, 50 trees, and 20 minimum samples per leaf. The final 120-row classifier is exported to `nfp_model/results/nfp-direction-classifier.json` for review.

## Diagnostic outcome

The selected classifier called `above` in 30 of 33 test months. Accuracy was 54.5%, balanced accuracy 48.3%, and AUC 0.297. The always-above baseline scored 57.6% accuracy and 50.0% balanced accuracy. Confusion counts: 17 correct above calls, 13 false above calls, 2 missed above outcomes, and 1 correct below-or-equal call. The classifier reliably produces a binary output, but this period does not show useful directional skill beyond the baseline.

## Deployment status

This is a research candidate, not a validated live forecast. Historical consensus and feature values are not fully verified at the cutoff; 2024 onward was already inspected in prior project work; and the selected model did not beat the baseline. The candidate artifact is not wired into the dashboard and the active registry remains unchanged. Its predictions should not be presented as a reliable direction call or combined with the existing point forecast as though they were validated.
