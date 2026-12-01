# Miss-detection optimization check (2026-11-18)

## Decision

No candidate was promoted. The best new research option is a past-only adaptive blend: it raises the matched-window accuracy by one call while preserving the frozen model's Miss calls, and improves both accuracy and Miss catches on the recent diagnostic. The evidence is too small and conditional to justify a live change. The active dashboard model and threshold remain unchanged.

The historical comparison is conditional: stored consensus snapshots and some predictor vintages are not verified as having been available at each forecast cutoff. The 2024–2026 diagnostic period has also been inspected in previous work, so it is not an untouched test.

## Matched 58-release comparison

| Forecast rule | Correct | Accuracy | Misses caught | Miss recall | Beats caught |
| --- | ---: | ---: | ---: | ---: | ---: |
| Current frozen model, existing cutoff | 38/58 | 65.5% | 4/19 | 21.1% | 34/39 |
| Always Beat baseline | 39/58 | 67.2% | 0/19 | 0.0% | 39/39 |
| Past-only adaptive blend | 39/58 | 67.2% | 4/19 | 21.1% | 35/39 |
| Balanced shallow tree, threshold 0.415 | 40/58 | 69.0% | 2/19 | 10.5% | 38/39 |

The tree threshold was selected on 2021–2023 forecasts only, maximizing miss-sensitive balanced accuracy while requiring validation accuracy at least as high as the prior-majority calls. It achieved 26/36 correct and caught 2/11 misses on that validation period. On 2024–September 2026 it scored 20/33, with 1/14 misses caught; the always-Beat baseline scored 19/33. Applying it to the matched 58 releases gains two correct calls over the frozen model, but catches two fewer misses. It therefore does not satisfy the requested joint improvement.

## Best research candidate: past-only adaptive blend

The reproducible run is `adaptive_blend/summary.json`, with one row per release in `adaptive_blend/adaptive_blend_predictions.csv`. For each forecast, it searches blend weights between the frozen dashboard score and the chronological balanced-logistic Beat probability using only up to the prior 24 matched outcomes. It starts adapting after 12 prior rows, requires the selected rule to match or beat the prior-window majority accuracy, then ranks by balanced accuracy, Miss recall, and overall accuracy. Earlier rows use the frozen model as a fallback.

| Period | Adaptive blend | Frozen model | Always Beat |
| --- | --- | --- | --- |
| Matched 58 | 39/58 (67.2%); 4/19 Misses caught | 38/58 (65.5%); 4/19 caught | 39/58 (67.2%); 0/19 caught |
| 2024–Sep 2026 | 21/33 (63.6%); 2/14 Misses caught | 20/33 (60.6%); 1/14 caught | 19/33 (57.6%); 0/14 caught |

This is the first past-only strategy that improves the frozen model's total accuracy while keeping its overall Miss count, and it gains one additional Miss call on the recent slice without losing any of that slice's Beats. It remains exploratory: only 58 matched months are available, the choice of rolling window/search grid was made during this investigation, the recent slice has already been inspected, and original input vintages are uncertified. It should be shadow-scored prospectively before any dashboard switch. The model still catches only 21.1% of all 19 misses in the full comparison, far short of reliable balanced classification or an 80–90% accuracy claim.

## Miss-heavy alternatives

- Raising the frozen model's cutoff catches more misses but lowers accuracy sharply. At the cutoff that caught 9/14 recent misses, it tied the 19/33 always-Beat accuracy and had no advantage over that baseline.
- A past-only logistic ensemble of the six candidate scores, trained with balanced class weights and refit on prior 120 forecasts, caught 9/19 misses in the matched 58 but made only 27/58 correct (46.6%). On 2024 onward it caught 5/14 misses and made 14/33 correct (42.4%).
- A below-consensus classifier selected on 2021–2023 validation caught 3/14 recent misses at its validation-selected threshold and made 16/33 correct (48.5%). At probability cutoff 0.50 it caught 1/14 and made 19/33 correct (57.6%), matching the always-Beat baseline without improving miss recall meaningfully.
- A 60/40 blend of the frozen score and balanced-logistic score at a 0.50 cutoff reaches 39/58 correct and catches 4/19 misses. On the earlier 2021–2023 slice it ties the frozen model's 18/25 accuracy but catches 2/5 misses versus the frozen model's 3/5. It scores 21/33 and catches 2/14 on the later diagnostic versus the frozen model's 20/33 and 1/14. This is a useful shadow candidate, but the weight was identified from the full 58-release comparison and its earlier-slice miss recall is worse; it is not eligible for deployment.
- When the blend weight and cutoff are selected using only the earlier slice to maximize balanced accuracy, the chosen blend is nearly the frozen model (97.5/2.5, cutoff 0.535). That setting scores 35/58 and 19/33 on the later diagnostic. This reinforces that the apparent 60/40 gain depends on hindsight selection.

## What this means for the next iteration

Class balancing and threshold changes can force more Miss calls, but they mostly trade correct Beat calls for false Miss calls. Current features do not provide stable out-of-time separation for the miss class. The practical next improvement is to build a release-time archive of the actual consensus snapshot and every predictor as it was published, then add new pre-release information only when its timing and source are verifiable. In particular, post-release BLS narratives, revisions, or later provider updates must not be used to explain or predict the same first-release result.

The input-repair and chronological rebuild work remains in research mode. It should not be described as an 80–90% accurate model: the available 58-release benchmark is small, and no evaluated option supports that claim.
