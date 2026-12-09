# NFP prediction in the calendar sidebar

The user requested automatic use of today's claims and ISM Services releases and an NFP prediction row in the economic calendar sidebar. After reviewing a direction-only preview, they requested a jobs-number experiment using the same inputs as well.

## Approach

Use the selected `nfp_adp_breadth_hybrid_43_of_58` and its saved forecast snapshots. The existing release worker already captures claims, refreshes official ISM documents and reruns NFP every minute. Expose the matching upcoming-release snapshot through the calendar API and render a distinct prediction row in the sidebar.

Updated proposed approach: retain the original hybrid direction model and add a separately labelled experimental numeric regression companion using the same 56 feature slots. Predict surprise versus consensus with LightGBM regression-L1, then add current consensus. Do not derive a jobs number from the binary classifier score or force the regression estimate to match its direction. The research run is in `nfp_model/results/numeric_companion_2026-12-03/`; later-period MAE is 66.57k versus consensus 65.24k, so there is no demonstrated improvement over consensus in that segment. The 74.1% label applies only to the direction replay.

## Behavior

- Show `NFP prediction` for US/All filters in the upcoming diary, with the payroll target month and scheduled release date.
- Display `Beat consensus` or `At or below consensus`, the consensus value, forecast timestamp and experimental status.
- Proposed addition awaiting design approval: show a separate `Experimental estimate` rounded to the nearest 1k jobs, with an expandable numeric backtest and empirical error interval. It must not carry a 74.1% accuracy label. If the numeric estimate implies the opposite direction, disclose the disagreement. Save its input hash, model identity, generation time and cutoff separately; do not overwrite original direction outputs or official release values.
- Show explicit pending status until December 3 claims reference periods and November ISM Services observations have been captured. Do not describe a provisional call as final.
- Read readiness from input provenance and reference periods in the saved snapshot, not feature count alone. The three dispersion fields remain missing by user choice.
- Reject a snapshot for another release, target month, model hash, or one created after release. Do not calculate or refresh forecasts during a calendar GET request.
- Existing calendar polling updates the row after the worker saves new inputs. Existing model cutoffs remain enforced.
- Capture errors remain visible in worker reports and must not imply successful ingestion. Investigate the ISM fetch failure and ensure claims/ISM inputs reach the saved model snapshot.
- No change to model weights, correction rules, production permission, consensus provider selection or existing calendar event values.

## Verification

Test matching and stale/late snapshot rejection, reference-period readiness, country/tab visibility and empty/waiting states. Run existing frozen-model parity checks and targeted TypeScript checks. Fetch available official inputs and inspect the resulting stored forecast. November Services may still be unpublished during implementation; show pending until actual source data arrives.
