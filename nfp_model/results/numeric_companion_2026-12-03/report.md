# Numeric NFP companion experiment

Same 56 feature slots and saved tree hyperparameters; objective changed to regression_l1; predict surprise versus consensus; at most 120 eligible prior outcomes per origin. No hyperparameter tuning.

| Model | MAE, 58 releases | MAE, later 33 |
|---|---:|---:|
| Numeric companion | 77.54k | 66.57k |
| Consensus | 80.57k | 65.24k |

Current provisional estimate: 112.40 thousand jobs. Hybrid call: beat. Inputs as of 2026-12-03T13:30:11.460Z. Empirical 80% interval: -10.03k to 234.84k.

Numeric accuracy is not the hybrid’s 74.1% historical direction accuracy. Later-period MAE is slightly worse than consensus. The existing direction model and production flags are unchanged.

## Limitations

- Repeatedly inspected historical window, not a new holdout.
- Conditional historical source vintages and consensus.
- Five baseline historical feature slots are entirely missing in this reconstruction.
- The 74.1% figure belongs only to the archived hybrid direction replay.
- Numeric direction can disagree with the hybrid; the number is not adjusted to force agreement.
- Intervals use earlier out-of-sample errors and do not guarantee future coverage.

## Verification

Recomputed MAE and chronological ledger; reloaded 56-feature artifact and scored latest saved live inputs. No classifier or registry modification.
