# NFP calendar prediction implementation plan

> Execute inline using executing-plans, following the user's approval to implement both outputs.

**Goal:** Show the selected hybrid direction and a separately labelled experimental jobs estimate in the calendar, refreshed after new official inputs.

**Architecture:** Export the fitted numeric LightGBM to a frozen JSON runtime. Score it in the existing forecast worker and save it alongside the exact direction input snapshot. A read-only calendar accessor exposes the matching saved record. The existing 10-second calendar poll refreshes the sidebar.

**Tech Stack:** Python LightGBM export, TypeScript, SQLite/libSQL, React/Next.js.

**Spec:** docs/superpowers/specs/2026-12-03-nfp-calendar-prediction-design.md (approved by user).

## Global constraints

Preserve hybrid weights, hash, direction corrections, production flags, cutoff, missing dispersion inputs, official actuals and consensus sources. The numeric result is experimental and does not inherit 74.1% accuracy. Never force the number to match the direction. Do not generate predictions in calendar GET.

## Review focus

Wrong target/release/hash and late snapshots are excluded; missing estimates do not hide the calendar; NaN branches match Python; source readiness requires reference periods; source failures must remain pending.

## Tasks

- [x] Export numeric trees, feature schema, error radius, backtest and probes to a runtime JSON artifact; record identity.
- [x] Write failing tests for numeric parity and calendar snapshot matching/readiness, implement scorer and pure payload builder, run targeted tests.
- [x] Save numeric predictions with direction snapshots and include numeric identity in deduplication. Add a read-only accessor and calendar API payload.
- [x] Add NFP prediction component, experimental jobs estimate, pending claims/ISM state, disagreement notice, backtest details and style. Respect US/All and Upcoming filter.
- [x] Diagnose ISM source failure, support an official working current report source with reference-month validation; refresh available inputs and verify saved predictions.
- [x] Run targeted tests, original model parity, TypeScript checks and inspect rendered sidebar. Review the complete change and report any external-source limitation.

## Execution ledger

Work in the user's active checkout so the running local dashboard uses the same database and changes. No branch integration or source artifact replacement is required.

## Completion evidence

- 15 targeted tests passed, including numeric Python parity, cutoffs, reference periods, legacy-writer compatibility, sidebar output and official-document parsing.
- Original 21 model checks passed; archived hybrid parity remains 43/58.
- TypeScript no-emit checks passed. Live Chrome showed Beat consensus and +112k with no page errors.
- Active NFP worker reports its heartbeat and structured source-capture outcomes. Source fetches retry every five minutes; forecast scoring polls every minute; calendar refreshes every ten seconds.
- Ruling: Keep the existing checkout on a new codex/nfp-calendar-prediction branch to use the running dashboard and its local database. Existing unrelated working changes are preserved; no commit or merge was performed.
- Ruling: Retain frozen numeric runtime alongside direction snapshots; reuse a previously saved number only for identical feature values, consensus and direction, preserving the numeric timestamp. This prevents concurrent old workers from hiding the number without mixing input vintages.
- Source limitation: November ISM Services is not yet published at the completion check. The row remains provisional until a validated target-month report is captured.

- Additional live issue resolved: Turbopack reprinted some model JSON floats differently, failing artifact identity. Exact JSON-text envelopes now preserve all original values; deep-equality checks, Python parity, original model checks and live dashboard identity all pass. Regenerate envelopes with `node scripts/export-nfp-runtime-json.cjs` after intentional artifact changes.
