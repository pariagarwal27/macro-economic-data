# Lagged weather disruption: conditional NFP model sensitivity

Source: BLS, [Work absences due to bad weather from 1994 to 2016](https://www.bls.gov/opub/ted/2017/work-absences-due-to-bad-weather-from-1994-to-2016.htm), published January 25, 2017. The collected file `nfp_model/data/forecast_sources/bls_cps_weather_1994_2016.csv` transcribes the two complete tables (276 months each). Values are in thousands of people: employed workers not at work due to bad weather, and normally full-time workers who worked 1–34 hours due to bad weather. The source measures the household survey reference week, not the establishment-specific CES reference pay period. A weather absence does not necessarily imply a payroll job loss.

## Timing and method

Because CPS weather observations for a month are published with that month's NFP report, using them for that same forecast would leak the target-release information. We use only the immediately preceding reference month's value, and only where its historical NFP release date is strictly earlier than the target release date; otherwise the feature is missing. Both values are added to the original feature-pruned LightGBM on identical chronological training windows and forecast origins. Source series here were collected from a 2017 summary; earlier original vintages were not independently certified. The research database has additional feature and consensus provenance limitations. Bootstrap intervals are descriptive paired three-month blocks; these results do not promote a model.

| Period | Months | Consensus MAE | Original MAE | Weather-augmented MAE | Weather vs original MAE improvement, 95% interval |
|---|---:|---:|---:|---:|---|
| 2011–2013 | 36 | 47.28 | 55.11 | 53.67 | +1.44 [-1.10, +3.75] |
| 2014–2016 | 36 | 44.67 | 49.28 | 49.74 | -0.46 [-1.04, +0.11] |

Units are thousands of jobs. In 2014–2016 the weather model's MAE improvement versus consensus was -5.08k (95% interval -9.55k to -1.17k). These comparisons do not establish an improvement over consensus. The original settings were developed after these periods, so this is a retrospective replay with potential model-selection bias, not an untouched prospective experiment. `monthly_forecasts.csv` and `summary.json` provide forecasts, errors, hashes and measures.

The 2017 table ends in 2016, so it cannot evaluate the model's 2024–2026 misses. Nor can the lagged CPS features test same-month hurricanes or snowstorms. That requires another historical weather dataset and contemporaneous event evidence available before each NFP cutoff; availability and original-vintage extraction still need verification. A timing test covers the combined-release case and ensures that same-day prior outcomes are excluded.
