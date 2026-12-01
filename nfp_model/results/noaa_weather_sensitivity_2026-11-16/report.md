# NOAA survey-week weather sensitivity for the original NFP model

This is a retrospective sensitivity analysis, **not a verified point-in-time backtest**. NOAA's GHCN daily files and the HURDAT2 best-track archive were downloaded on 2026-11-16 and can contain later quality control or revisions. Observed weather occurred before each modeled release, but historical availability of the exact downloaded values by the forecast cutoff has not been established. The project consensus and other model inputs also retain the provenance limitations in the existing audit.

## Data

Daily NOAA GHCN observations from ten fixed stations were downloaded, with source URLs, capture times, and SHA-256 hashes in `nfp_model/data/forecast_sources/noaa_stations_2026_11_16/manifest.json`. They are Central Park, Boston, Chicago O'Hare, Reagan National, Philadelphia, Detroit, Denver, Minneapolis, Atlanta and Seattle. They are an unweighted convenience sample, not a nationally representative employment-weighted panel. For the Sunday–Saturday week containing the 12th, compute mean station snowfall, precipitation and cold days with daily minimum temperature at or below -5°C. A station contributes only when it has all seven valid measurements for that variable; at least seven stations are required. Current GHCN quality flags are applied. This week is a proxy: BLS CES payroll periods vary by employer.

Atlantic HURDAT2 archive downloaded from `https://www.nhc.noaa.gov/data/hurdat/hurdat2-1851-2025-02272026.txt` on 2026-11-16, SHA-256 `1b9b0c7beed5b4505838658b1d30e159fc84330c60891a58cfcf43ae55c37202`, 7,082,381 bytes. In each reference week, count distinct hurricanes with at least one six-hourly position within 250 km of one of 12 selected coastal population centers, and record the maximum storm wind. This is a deliberately simple proximity proxy: it does not establish U.S. landfall, geographic damage, local wind exposure, or payroll effect. Post-season best tracks can differ from information available in real time. The archive ends in 2025; hurricane fields are missing for 2026, never treated as zero. Pacific storms and other severe weather are not represented in the hurricane proxy.

The generated monthly feature file is `nfp_model/data/forecast_sources/noaa_survey_week_features_2000_2026.csv`. All 108 months in 2017–2025 have all three station metrics; 2026 has nine station-covered months and no hurricane values. Across 2000–2016, 172 of 204 months have all three station metrics; missing inputs are imputed in the same manner as the original model. The timing guard masks all weather when the reference week does not end before the day preceding NFP release. It cannot certify when the historical station observations were disseminated.

## Replay

Each origin uses the original model's training-only correlation pruning, 120-month rolling window and selected LightGBM settings. The augmented models add three station features, or those features plus two hurricane features. Monthly forecasts are in `monthly_forecasts.csv`; all model, coverage and paired bootstrap results are in `summary.json`.

| Target months | n | Consensus MAE | Original MAE | Station features MAE | Station and hurricane MAE |
|---|---:|---:|---:|---:|---:|
| 2017–2019 | 36 | 53.17 | 54.24 | 53.76 | 53.76 |
| 2020–2023 | 48 | 417.81 | 414.52 | 416.53 | 416.53 |
| 2024–2025 | 24 | 56.96 | 59.74 | 62.40 | 62.40 |
| 2026 Jan–Sep | 9 | 87.33 | 85.60 | 81.69 | unavailable |

All values are thousands of jobs. Pandemic shocks dominate 2020–2023. For 2024–2025, the weather-enhanced model's paired MAE improvement over consensus is -5.45k with a 95% three-month block-bootstrap interval of -14.23k to +3.43k. In the nine 2026 months, the station-only model improves on consensus by 5.64k, with an interval of -4.23k to +17.27k. All of these periods have been examined previously and the model specification was selected in later work; none is an untouched prospective holdout. Small sample sizes and retrospective weather records preclude a reliable promotion claim.

The two hurricane features produced exactly the same forecasts as the station-only model. There were only seven reference weeks with a positive hurricane proxy over 2000–2016 and nine over 2017–2025. The model requires 20 observations per leaf, so the rarity of these features prevents isolating the positive events into their own leaves. Consequently this experiment cannot establish that hurricane information is useless. Reducing the leaf size or fitting an event correction would be separate research choices and require fresh evaluation.

As a check, original model forecasts matched the previous original replay exactly for every overlapping month. The targeted timing test checks that weather ending after the cutoff is masked. The NOAA features do not supply a certified real-time snowstorm or hurricane dataset. A valid prospective test needs archived, timely station observations or forecasts and pre-release hurricane advisories at a fixed cutoff, a defensible population weighting, and predeclared model and evaluation settings.
