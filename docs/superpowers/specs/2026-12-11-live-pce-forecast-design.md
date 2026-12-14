# Live PCE forecast in US Prices & Inflation

## Requested result

Add one PCE forecast row to the US CPI & PCE readings table. Opening it displays headline and core monthly forecasts, derived yearly forecasts where the required historical aggregate index levels are available, readiness, source inputs, component calculations, weights and methodology. Keep forecasts separate from official BEA observations and the existing historical comparison chart.

## Model decision

Use the existing retained `component_selected` model, not the worse-performing financial or tax/travel experiments. Its 214 components comprise 165 CPI-mapped, 20 PPI-mapped and 29 historical-only components. Lock the component method selections and source corrections in a versioned input contract. The Chicago Fed framework informs the model; the existing statistical bridges and selection procedures are project adaptations, not a claim of exact author replication.

Before publication, run the production adapter on saved historical inputs and reproduce the retained model's component and aggregate predictions. Resolve differences between the old candidate-source mapping and the later source audit explicitly. Do not silently substitute currently available dashboard series or switch model methods.

## Capture and readiness

1. Maintain dedicated append-only PCE input snapshots in SQLite. Capture original precision before dashboard rounding. Record canonical source ID, source provider, reference month, raw index/value, seasonal status, unit, publication time when verified, capture time, vintage, source URL and payload hash. Do not label a historical download as an original release vintage.
2. Register the required canonical CPI/PPI inputs with their corresponding release families. Reuse dashboard fetching where the source and seasonal treatment match exactly. Fetch missing source inputs separately through the existing release worker; keep them internal to the model rather than adding more front-page indicators.
3. Store BEA detailed component price histories and expenditure histories with capture vintages. For target month t, use component outcomes and expenditure weights only through t-1. Known BEA-only components deliberately use their contracted history methods; they do not wait for target-month BEA outcomes.
4. Assess completeness against the model contract, not the presence of headline CPI/PPI releases. Check every required component's source path, target-month and comparison-month index levels, usable training history and lagged expenditure weights. Alternative source paths must be explicitly approved in the contract, with their applicable dates and seasonal status.
5. A missing input yields a visible waiting state and a list of missing inputs. No stale-month replacement, zero-filling, invented weights, or silent fallback. Capture and calculate within the existing worker's release cycle, with retry/recovery after restart. Timing is limited by source availability and polling, rather than a promise of instantaneous observation.

## Forecast lifecycle

- Detect the next unreleased PCE reference month from the BEA release calendar and stored official reference periods. Fail closed on ambiguous calendar/period alignment.
- Once the input contract is complete, create an immutable snapshot and run the versioned model using only that snapshot. No network access or file-cache refresh during calculation.
- Store full-precision headline/core forecasts, one-decimal displayed values, derived YoY values where possible, all 214 component forecasts, lagged signed expenditure weights, selected source/method, formula parameters, input IDs/hash, model/code hash and calculation time.
- Serialize runs with a database lease/unique run key. Repeating the same model and input hash produces no duplicate. New published revisions may create an explicitly labelled updated run; preserve the original forecast and its inputs.
- Do not generate a supposed prospective forecast after the target's BEA outcome is published. Once BEA publishes, retain the original run and display the official result and exact-one-decimal comparison separately.
- Retry operational failures without presenting a stale previous-month forecast as the current prediction. Record failures and missing dependencies visibly.

## User interface

The additional table row is called **PCE forecast**, displays its target month and status, and is labelled **Model estimate**. While waiting it shows no numeric estimate. The detail panel includes headline/core monthly estimates, available yearly estimates, the input completion checklist, captured source values and times, the component mapping/method table, lagged weight/contribution explanations, the signed Fisher aggregation formula, model version and run history. No uncalibrated confidence percentage or revised-data backtest score is presented as live accuracy.

## Verification before enabling automatic publication

- Historical adapter replay agrees with the retained component and aggregate forecasts.
- Removing a required input prevents prediction; unrelated optional indicators do not block it.
- Wrong-month, wrong-seasonal-status, future-captured and post-cutoff inputs are rejected.
- Target-month BEA prices/spending cannot enter features, weights or validation.
- Full input precision survives rounding in the dashboard tables.
- Duplicate dispatches and worker restarts do not duplicate runs; revisions retain earlier snapshots.
- The deployed worker captures an eligible incoming release, advances readiness and produces exactly one run when the last required input arrives.
- Browser checks verify waiting, complete, revised and evaluated states, and the component detail view.

## Findings from the initial inspection

The dashboard has no live PCE forecast implementation. Research scripts read local revised-data files, with dates ending in October 2026, and cannot be called unchanged as a prospective release model. The main research component mapping contains old candidate source codes; the later audit contains additional source identity corrections and mixtures. These need a single production contract and parity checks before forecasts are published. The 30 new PPI series alone do not establish complete model readiness. Existing database rounding rules make separate full-precision capture necessary.

This design requires approval before product implementation under the brainstorming skill.
