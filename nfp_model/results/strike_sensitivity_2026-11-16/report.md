# Original NFP model: large misses and strike sensitivity

Units are thousands of jobs. Forecast error is forecast minus first-release actual. The 2024–September 2026 diagnostic months were previously inspected. Historical macro inputs, consensus cutoff and the strike table's preliminary vintages are not fully certified. The BLS release documents below are published after the forecast cutoff and are used only to explain releases, never as predictor inputs.

| Target month | Actual | Consensus | Original | Original error | Strike-augmented | BLS release context |
|---|---:|---:|---:|---:|---:|---|
| 2024-10 | 12 | 100 | 159.77 | +147.77 | 155.44 | Manufacturing employment declined due to strike activity. Hurricanes Helene and Milton affected the period, but BLS could not isolate their net payroll effect; October's initial collection rate was well below average, with the short collection period a larger influence. [BLS PDF](https://www.bls.gov/news.release/archives/empsit_11012024.pdf) |
| 2024-08 | 142 | 165 | 211.55 | +69.55 | 213.50 | BLS reported 142k payroll growth and downward revisions to the prior two months; the contemporaneous release does not establish a specific cause for the model's miss. [BLS PDF](https://www.bls.gov/news.release/archives/empsit_09062024.pdf) |
| 2025-08 | 22 | 75 | 115.98 | +93.98 | 111.39 | The release reported weak total payrolls, with healthcare gains offset in part by declines in federal government and mining. This describes the release, not a causal explanation of the forecast error. [BLS PDF](https://www.bls.gov/news.release/archives/empsit_09052025.pdf) |
| 2024-11 | 227 | 220 | 268.77 | +41.77 | 267.37 | Transportation equipment manufacturing gained 32k, reflecting the return of workers after strikes. The model adjustment was still too high; BLS does not establish that this caused the miss. [BLS PDF](https://www.bls.gov/news.release/archives/empsit_12062024.pdf) |
| 2025-07 | 73 | 105 | 137.61 | +64.61 | 158.58 | The release described little payroll growth and large downward revisions to May and June, released simultaneously with July. Those revisions were not available to the model before that release. [BLS PDF](https://www.bls.gov/news.release/archives/empsit_08012025.pdf) |
| 2024-04 | 175 | 240 | 271.52 | +96.52 | See monthly CSV | Payroll gains were below the prior 12-month average; the release does not identify a cause of the model's error. [BLS PDF](https://www.bls.gov/news.release/archives/empsit_05032024.pdf) |
| 2026-02 | -92 | 55 | 84.00 | +176.00 | 71.36 | Healthcare employment fell, including a physician-office loss primarily due to strike activity; information and federal government also trended down. [BLS PDF](https://www.bls.gov/news.release/archives/empsit_03062026.pdf) |

Over the 33 diagnostic months the original model's mean forecast error was +10.45k versus consensus -14.94k. This describes the pattern, not its underlying cause. Original and consensus forecast errors, monthly inputs, and model adjustments alone cannot establish why consensus knew or missed information.

## Strike sensitivity

The current BLS historical table was transcribed into monthly totals; no listed large strike was encoded as zero listed workers, not proof of no strikes. Workers in large strikes idle during the reference pay period do not equal net national payroll impact; replacement workers and coverage matter. The BLS table is a current history, not the preliminary historical report as available at each cutoff. Thus this is a retrospective sensitivity with possible look-ahead, not a valid point-in-time backtest. Source: https://www.bls.gov/ces/publications/strike-history.htm

The experiment adds three features—current listed strike workers, prior month's listed workers, and change—to the original training-only-pruned feature set. LightGBM settings and 120-calendar-month windows are unchanged. Fits are rerun at each origin using earlier outcomes, and both model variants use identical observations.

| Period | Months | Consensus MAE | Original MAE | Strike-augmented MAE |
|---|---:|---:|---:|---:|
| 2021–2023 | 36 | 146.92 | 143.18 | 144.28 |
| 2024–Sep 2026 | 33 | 65.24 | 66.79 | 67.01 |

For 2024 onward, the augmented model's MAE improvement over original was -0.22k, paired 95% three-month block-bootstrap interval -2.58k to +2.12k; its improvement over consensus was -1.77k, interval -8.90k to +5.57k. These intervals are descriptive given the previously inspected period and vintage limitations. Oct 2024 forecast changed from 159.77 to 155.44 and Feb 2026 from 84.00 to 71.36; neither beat consensus. See `monthly_strike_sensitivity.csv` and `summary.json` for all periods and monthly values. Original forecasts were checked against the existing replay: maximum difference 0.

## Weather evidence and next step

No reliable weather-model comparison was run: a complete weather input with historical cutoff provenance, the relevant survey reference timing and unaffected months has not been assembled. October 2024 is one informative event, not an adequate training series. NOAA storm tracks are revised post-season, so retrospective tracks should be labeled as such and compared against archived contemporaneous advisories. A credible next test requires predeclared storm and winter-weather measures, matching reference periods, archived contemporaneous strike reports and consistent consensus snapshots. Avoid interpreting BLS weather commentary published with NFP as a pre-release feature.
