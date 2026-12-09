# NFP LightGBM models

The dashboard now shows an experimental binary NFP direction signal instead of a LightGBM jobs-number estimate. Its label is `beat` when the first-release NFP is strictly above same-month consensus, and `at-or-below` otherwise. The older numeric model remains in the research scripts and artifacts but is no longer connected to the dashboard.

## Dashboard direction classifier

### Local deployment and verification status

Official-source ingestion now maintains `nfp_input_history` automatically. Triggers record every insert/update for the model's registered raw metrics in `observations` and `releases`; existing history is backfilled once during installation and repeated installation is idempotent. Values, publication and capture times, declared source, units and revisions are retained. The forecast reads this history rather than today's latest dashboard values, and saves the selected history IDs/provenance in its snapshot. Both publication and actual capture must precede the forecast cutoff. Unknown timezone/publication times remain archived but are excluded from inference. Backfilled records are captured today, never assigned a historical capture time. These records remain `capture_only_unverified`; saving data does not certify original first prints or missing consensus. Existing ADP industry and CES capture tables continue to supply their specialized inputs. Model weights and the historical 43/58 recipe remain frozen.

The full model is deployed locally at `http://localhost:3000` using the isolated `.next-nfp-production-official` build. `scripts/nfp-live-worker.ts` polls every minute and writes its current model identity, input coverage, missing features and forecast result to `data/reports/nfp-live-worker.json`. Local process IDs and API verification are in `data/reports/nfp-local/`. These background processes require this computer to remain running; they are not a Windows startup service.

Official BLS and ISM backfill raised populated input coverage from 16/56 to 35/56. The import saved 23 document-derived rows: all 11 October sector changes, and current/previous manufacturing and services components. The user then authorized the existing Investing archive for historical consensus. `scripts/backfill-nfp-consensus-history.ts` imported 34 pairs, cross-checking six first-print actuals against accessible BLS archive headlines and retaining conditional provenance for the others. This completed the surprise-history features and raised coverage to 50/56. Documents, source URL, capture time, hash, reference-month checks, units, numeric extraction and BLS sector-sum checks are retained. Historical consensus vintages remain conditional; this does not enable verified production.

During the forecast window the worker retries BLS/ISM reports every five minutes. ISM JavaScript shells use the existing headless Chrome dependency. Wrong-year and future reference months are rejected. ADP polling saves the published headline and original report alongside all ten industry figures; it never substitutes weekly NER Pulse values or a rounded sector sum. A real October ADP report parsed successfully with its 86,000 headline and ten sectors. November ADP was not yet available at the audit. The next forecast remains blocked until its monthly headline/industry report is published and captured. Three missing forecast-dispersion fields remain NaN, which the frozen model supports within its existing coverage gate. `scripts/check-next-nfp-readiness.ts` confirmed a 53/56-input call with synthetic ADP only in memory; no simulated forecast was persisted. This is an experimental forecast path, not a certification of complete historical evidence.

Future surprise features use the saved pre-release consensus snapshots, matched to explicit reference months, rather than mutable post-release calendar forecasts. The authorized archived first-print/consensus pairs take precedence over revised dashboard payroll values. No historical capture time is backdated. ADP captured on its publication day is usable once captured, while captures after the final cutoff are rejected.

To rebuild this local deployment in PowerShell, set `$env:NEXT_DIST_DIR='.next-nfp-production-official'`, then run `npm run build`. Serve it with the same environment using `npm start -- -H 127.0.0.1 -p 3000`; run `npm run nfp:worker` separately. Do not start a second instance if those processes already exist. The normal release worker also contains the full scoring path on its next restart. The hash now uses recursively sorted JSON so bundler property reordering does not invalidate the selected model.

### Selected historical candidate (2026-12-01)

`results/active_nfp_direction_model.json` records the final full shadow model `nfp_adp_breadth_hybrid_43_of_58`. The live worker and replay now share `src/lib/nfp-full-corrections.ts`: similar-month votes, shrunk vote-bucket override, claims corroboration, agreement log-odds correction, trailing 12-outcome majority correction, and the fixed ADP filter. The shared scorer reproduces all five saved stage calls for every release: 43/58 correct (74.1%), with 24/33 correct in the later segment. See `results/full_direction_parity.json` for all calls and errors. This reproduction uses the original archived chronological LightGBM scores and reconstructed historical features; it does not demonstrate that today's final LightGBM trees would generate those old scores or that the current live ingestion reproduces historical source vintages. Future accuracy is unverified.

The scheduled worker captures all ten ADP industry values with source date, capture time, URL and SHA-256, and records every forecast's stage trace and model hash. Future forecasts use the current frozen LightGBM trees and final fitted correction parameters, with live inputs and the latest 12 known first-print outcomes. Similar-month training history and paired model history are frozen at the artifact training end; newly released outcomes update the live majority signal but do not automatically retrain the fitted correction models. Missing consensus, ADP evidence or 12-outcome history suppresses the call. The hybrid emits a direction rather than inventing a calibrated combined probability; component scores remain in the trace. Production evidence remains `not_ready`, so forecasts remain experimental shadow records.

Run `npm run check:nfp-full-model` for parity, temporal-exclusion and wrapper checks. The command writes `results/full_direction_parity.json`. `python nfp_model/scripts/export_full_direction.py` regenerates the fitted correction states and replay inputs from the research database; changing these artifacts requires updating the registry hash and rerunning parity before use. Historical fitted states contain model coefficients, not month-to-answer lookup rules. Replay inputs and expected outcomes are test data and are not imported by the live scorer.

The candidate replay and its row-level calls are in `results/later_adp_breadth_correction.csv`; its evaluator is `scripts/evaluate_later_adp_breadth.py`. It combines the frozen LightGBM with conditional historical overrides. The ADP logistic correction was fit on only 13 eligible releases. ADP capture is now connected to the live shadow worker; continue collecting prospective records and verify predictor vintages and consensus before treating the full replay score as prospective evidence or enabling production forecasts.

`scripts/retrain_direction_classifier.py` retrains `nfp_beat_miss_lgbm` from `data/databases/nfp_new.sqlite3`. At each historical origin it fits on the prior 120 eligible outcomes. It selects LightGBM settings and a probability threshold using only 2021–2023 validation balanced accuracy, with Brier score and model simplicity as tie-breakers. The current artifact is `results/nfp-direction-classifier-2026-11-17.json`; its separate registry explicitly keeps it experimental and shadow-only.

The retrained candidate selected depth 1, two leaves, 50 trees, and a 0.65 beat-probability threshold. On the 33-release 2024–September 2026 diagnostic it achieved 36.4% accuracy and 41.0% balanced accuracy, below the 57.6% always-beat accuracy baseline. This diagnostic period has already been inspected, historical consensus and source vintages are conditional, and the result does not support reliable calls or a promise of perfect classification. The dashboard displays the probability and binary call as experimental, with the diagnostic limitation alongside it. It requires at least 80% feature coverage and an available same-month consensus.

The direction signal is stored in `nfp_direction_runs`; it does not store a predicted payroll level. Production promotion remains off until point-in-time consensus and source evidence are verified and prospective shadow performance justifies promotion.

## Input repair and chronological rebuild (2026-11-18)

The full audit and all 20 errors in the selected 58-release model are recorded in `results/failure_audit_2026-11-18/report.txt`; the interactive monthly table is `results/compact_rebuild_2026-11-18-v4/report.html`. The review found a strong Beat bias, 29 zero-gain features in the selected 56-input fit, and an incomplete dashboard feature builder. Retrospective BLS release notes are context only; they do not establish what was knowable before a forecast.

`contracts/compact-v1.json` defines the candidate feature units, reference-month ages and evidence requirements. `scripts/nfp_input_contract.py` and `src/lib/nfp-input-contract.ts` enforce timezone-aware publication/capture cutoffs, explicit target month, source hashes, source-specific verification attestations and stable schedule identity. The verified forecast boundary requires schedule announcement/capture evidence before the cutoff. It rejects late or unverifiable observations; conditional historical reconstructions remain research only. The existing database often lacks captured vintages, consensus snapshots and precise weekly reference coverage, so its research results do not certify point-in-time inputs.

`scripts/rebuild_nfp_direction.py --output NEW_DIRECTORY --fit-as-of 2026-11-18T08:00:00Z` replays six registered candidates chronologically. Each training outcome and threshold-selection forecast must precede the forecast cutoff. The current replay selected balanced logistic regression, but the selector scored 32/58 (55.2%) with 1/19 misses detected, versus 38/58 (65.5%) and 4/19 misses for the frozen dashboard model. The candidate fails the replacement screen and was not promoted. Its result does not support an 80–90% accuracy claim. `scripts/freeze_nfp_shadow.py` can preserve a future source-verified record without overwrite; candidate forecasts remain explicitly unverified because training history is conditional.

Forecast scheduling now needs an Investing calendar row that includes an explicit NFP `periodDate` matching the scheduled release timestamp. The importer preserves `periodDate` when supplied. It will not infer the payroll month from the release date when that mapping is absent. The existing calendar currently has no explicit period field for the upcoming release, and the active model registry still says `dashboard_evidence_contract: not_ready`; consequently no verified live NFP call is enabled. Collect timestamped, source-hashed evidence and prospective frozen forecasts before evaluating promotion.

## Legacy numeric model research

The revised_no_indeed_pruned model predicts first-release monthly NFP change (in thousands) by learning the surprise versus the month's consensus.

## Procedure

- Training labels: first-release NFP change minus same-month consensus.
- Training window: last 120 eligible monthly rows for the current October 2026 fit; the forecasting runner applies the selected configuration's window.
- Per-origin feature selection: rank candidates by absolute Spearman correlation with training-only surprise; for pairs correlated at 0.90 or more, keep the stronger representative.
- Candidate set: the numeric historical predictor families plus regime and surprise-history features; all Indeed retrospective revised fields are excluded.
- LightGBM: depth 2, 4 leaves, 20 minimum samples per leaf, 100 trees, learning rate 0.03.
- Output: current consensus plus the fitted surprise estimate; the October 2026 run used a surprise multiplier of 1.0.
- The previous experimental dashboard applied the full predicted surprise (multiplier 1.0); the dashboard now uses the direction classifier described above.
- The original, release-aware command is scripts/forecast_nfp.py. It accepts a timestamped evidence manifest and refuses forecasts when the model registry or input-evidence checks fail.

The SQLite file and source audit inputs under data/ are copied from the first-release model workspace. The revised-macro database is not used.

## Legacy numeric model status

The legacy registry `results/active_nfp_model.json` keeps `forecast_allowed: false`. Its 33-month diagnostic had MAE 66.79 thousand jobs versus consensus MAE 65.24 thousand. It is not used by the current dashboard direction path.

## Dependencies

Install requirements.txt in the dashboard's Python runtime. The dashboard deployment has not yet been configured to install these packages or run this model. lightgbm is pinned to 4.7.0; other package versions use compatible ranges because the original run did not record a complete Python lockfile.

A live run requires a timezone-aware JSON manifest with target month, scheduled release time, 8:00 p.m. Eastern cutoff, and verified source observations. See scripts/forecast_nfp.py and scripts/nfp_release_pipeline.py for the exact schema and checks.

## Consensus research comparison

Run `python nfp_model/scripts/consensus_research.py` from the repository root to replay the current LightGBM, compact LightGBM and compact Ridge surprise models, fixed consensus blends, a prior-only rolling blend and a rolling median surprise baseline. Results include paired three-month block-bootstrap intervals and are written under `results/consensus_research_2026-11-12/`. The weights and feature sets are research comparisons, not a certified model-selection procedure. The historical database retains the provenance limitations above, and the 2024–2026 period is already inspected; neither a favorable score nor an interval establishes prospective outperformance. The existing live registry and gate remain unchanged. A credible prospective evaluation still needs archived, timestamped consensus and original-vintage feature evidence, including ISM and event data, collected at a consistent cutoff.

## Source capture for point-in-time research

`scripts/point_in_time_archive.py` captures source bytes by SHA-256 and records an observation with its publication time and actual capture time. It rejects naive timestamps and nonfinite values; snapshot reads verify both record and source hashes and exclude captures after the cutoff. Example: `python nfp_model/scripts/point_in_time_archive.py --archive nfp_model/data/pit_archive --source source.html --observation observation.json`. The JSON requires `feature`, `value`, `reference_month`, `published_at`, and `source_url`. The command uses the current UTC capture time; downloading historical documents today cannot certify historical availability. Capture alone does not verify that a value was correctly extracted or that the publication timestamp is genuine, so records are labeled `source_capture_only` and do not satisfy the live model's verified evidence contract.

### Point-in-time compact-model research

To use the archive in a sequential comparison, also include `target_month` in every captured observation. Record feature names from `FEATURES` in `scripts/pit_research.py` and capture consensus as `current_consensus` with its reference month equal to the target month. Capture a first-release NFP outcome as `first_print` with both months equal to the target month. All values must use the training feature units (payroll and claims in thousands). Verify extraction, source release time, units, and first-print identity independently; the archive only proves the bytes and capture time.

Supply an origins JSON array such as `[{"target_month":"2026-11","release_at":"2026-12-04T13:30:00Z"}]`, using verified scheduled release timestamps. Run:

```
python nfp_model/scripts/pit_research.py --archive nfp_model/data/pit_archive --origins origins.json --output research.json --score-as-of 2027-01-01T00:00:00Z
```

Each input must have been published and captured by 8 p.m. Eastern on the day before its origin's release. The runner compares consensus, compact LightGBM and compact Ridge with a 120-row window and at least 60 earlier captured outcomes. It reports symmetric 80% intervals after 12 earlier forecast errors and scores paired MAE, RMSE, bias, interval coverage, width and interval score when outcomes are available. Intervals are empirical and their future coverage is not guaranteed. An output file is created only if the path is new. These are retrospective replays, not records proving a forecast was generated before release; prospective shadow forecasts must be frozen separately. Historical records captured today cannot provide historical point-in-time coverage, and the pipeline does not automatically fetch or verify sources.

To preserve a prospective shadow record, run the same command with `--freeze-current` before the final origin's cutoff and without a future scoring time. The output includes `frozen_shadow` with the generation timestamp and evidence captured by that time. Keep the file immutable. Prior errors used for calibration are retrospective replays, explicitly labeled as such; capture and extraction remain independently verifiable operator responsibilities.

For a separate conditional diagnostic using the existing project database and its audit masks, run `python nfp_model/scripts/reconstruct_conditional_inputs.py --output NEW_DIRECTORY`, followed by `python nfp_model/scripts/compare_conditional_inputs.py --inputs NEW_DIRECTORY/conditional_inputs.csv --output NEW_RESULTS_DIRECTORY`. The reconstruction does not certify source vintages or the consensus cutoff. The comparison uses up to 120 eligible earlier rows, at least 60 for training, and prior forecast errors for its intervals. Results must not be labeled verified point-in-time results or used to promote a model.

For an event signal, the BLS CES strike report (https://www.bls.gov/ces/publications/strike-report.htm) is a potential official source for workers idle during the survey reference period. Its preliminary numbers exclude smaller strikes and may not reflect replacement workers. Capture and verify each report's publication time, reference period and parsed value before using it; absence of a report is missing data, not a zero. Historical pages and the current report cannot by themselves establish their earlier vintages. Automated capture, value verification, consensus snapshots and integration with a frozen prospective forecast remain to be built.
