# Rare-event LightGBM experiment

This is retrospective research, not a point-in-time certified forecast. It compares consensus with the original model and five predeclared variants on the same origins, using the prior 120 calendar months and training-only feature pruning. Tree depth, leaf count, learning rate and tree count are held fixed; the minimum child sample is 20, 10, or 5. The no-event 10 and 5 variants isolate the effect of tree flexibility. Event variants append BLS current strike workers, the month-to-month change, and NOAA hurricane proximity count. Event splits report the number of tree splits across all fitted monthly models, not the number of events or causal effect.

| Model | 2021–2023 MAE | 2024–2025 MAE |
|---|---:|---:|
| Consensus | 146.92 | 56.96 |
| Original (leaf 20) | 143.18 | 59.74 |
| Leaf 10, no events | 142.86 | 64.50 |
| Leaf 5, no events | 147.39 | 75.71 |
| Events, leaf 20 | 144.16 | 59.61 |
| Events, leaf 10 | 143.72 | 62.10 |
| Events, leaf 5 | 145.50 | 75.98 |

MAE units are thousands of jobs. The validation-selected model is leaf 10 without events; its later MAE was 64.50 versus consensus 56.96. The best later event variant, leaf 20, had MAE 59.61; that was 0.13k below the original and 2.65k above consensus. Its paired 95% three-month block-bootstrap interval for MAE improvement versus consensus was -11.23k to +5.95k. Choosing it after inspecting the diagnostic period would be hindsight selection.

During the 2024–2025 diagnostic months, leaf 20 used no hurricane splits; leaf 10 used 70 across 24 separately fitted forests; leaf 5 used 118. Strike feature splits also occurred. Event split counts establish that trees used those features, not that these splits correctly modeled the events. In October 2024, actual was 12k, consensus 100k, original 159.77k, event leaf 20 155.44k, event leaf 10 160.68k and event leaf 5 144.83k. In November 2024, event leaf 5 forecast 320.96k compared with actual 227k and consensus 220k.

Historical input values, consensus snapshots, NOAA hurricane best tracks and BLS strike history are not certified at the historical cutoff. The hurricane series stops in 2025, so 2026 is omitted. Hurricane proximity to 12 coastal cities and large-strike workers are imperfect proxies. The existing selected original model and all comparison periods were inspected before this experiment; there is no untouched holdout. Multiple candidates were examined and bootstrap intervals do not adjust for model selection. Do not promote any variant on these results.

`monthly_forecasts.csv` contains each model's forecast and input flags; `summary.json` contains errors, paired intervals, hashes, and split counts by event. Original forecasts agree exactly with the earlier saved original replay on all overlapping months.
