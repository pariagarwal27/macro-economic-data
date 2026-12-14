# Exact one-decimal PCE optimization

Retain the corrected 214-category statistical bridge and frozen inputs. Add an aggregate decision layer targeting matches to the actual rate rounded to one decimal (Decimal ROUND_HALF_UP), rather than minimizing continuous MAE.

Generate past-only base forecasts for 2013–2018 using the same component estimator and lagged weights. Independently check a faster numerical replay against saved forecasts. Use 2013–2015 as initial calibration and 2016–2018 for chronological policy selection. Freeze candidate definitions before evaluating 2019–October 2026. Each policy may update its calibration history using only already-observed outcomes.

Candidates: unchanged rounding; a rolling offset chosen to maximize prior exact matches; a residual-kernel distribution that chooses the most probable 0.1-wide output bin. Predeclare windows and bandwidths in code; select policies separately for headline and core on pre-2019 exact hits. Report the selected policy, all locked test scores, paired accuracy changes and uncertainty, plus both-correct months. Do not choose test winners as primary results.

Preserve original outputs. Save new code/results under pce_model/exact_results. Test decimal boundaries, probability bins, future-target invariance, past-only selection and estimator replay. This remains revised-data retrospective analysis; the later benchmark was examined in previous experiments and is not a globally untouched holdout.

Exploratory extension: static pre-2019 selection retained baseline rounding for both targets, leaving later scores unchanged. Subsequently test an adaptive expert selector with a fixed library of those same 14 rules. Select its rolling-score window (12/24/36/60 prior available outcomes) and baseline bonus (0/0.5/1 correct predictions) on pre-2019 validation. Report both attempts, and label the adaptive expansion exploratory because it was introduced after observing the static experiment's null result.
