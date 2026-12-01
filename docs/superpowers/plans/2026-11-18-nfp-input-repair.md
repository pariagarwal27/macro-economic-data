# NFP Input Repair Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement task-by-task.

**Goal:** Repair NFP evidence handling and evaluate a compact replacement without future-outcome leakage.
**Architecture:** A shared JSON contract defines units/features; Python builds validated snapshots and chronological experiments; TypeScript validates and runs exported shadow artifacts. Existing registered model is retained unless the screening criteria pass.
**Tech Stack:** Python, pandas, scikit-learn, LightGBM, TypeScript, node:test.
**Spec:** ../specs/2026-11-18-nfp-input-repair-design.md

## Global Constraints

- Beat is strictly above first-release consensus; equality is Miss and reported separately.
- Final cutoff: 20:00 America/New_York the day before release; explicit target month required.
- All training, validation and calibration outcomes must precede cutoff.
- Production disabled; no backdated evidence or promotion from reused history alone.
- Preserve unrelated dirty workspace files. Work in the user-approved checkout; do not move their existing uncommitted model artifacts or alter Git state.

## Review Focus

- A source correction invalidates dependent rolling features (Task 1).
- Simultaneous delayed releases cannot train on each other (Task 2).
- A revised schedule cannot rewrite a frozen snapshot (Task 1).
- Missing capture evidence cannot become verified live data (Tasks 1 and 3).
- Future perturbations cannot alter earlier selections (Task 2).

### Task 1: Versioned compact evidence contract
Files: `nfp_model/contracts/compact-v1.json`, `nfp_model/scripts/nfp_input_contract.py`, `nfp_model/tests/test_nfp_input_contract.py`.
Interfaces: `cutoff_for_release(release_at, as_of)`, `build_snapshot(origin, observations, mode)` returns values, exclusions, ages, readiness and immutable identity. Source observations retain verification details and normalized units.
- [ ] Write tests for timezones, cutoff equality, late capture, units, wrong target, stale ISM, dependent masks and schedule identities; run unittest to observe failure.
- [ ] Implement contract and snapshot builder; require source/extraction attestations for verified inputs, allow explicitly conditional research.
- [ ] Run tests; serialize cross-language fixtures.

### Task 2: Chronological reconstruction, selection and export
Files: `nfp_model/scripts/rebuild_nfp_direction.py`, `nfp_model/tests/test_rebuild_nfp_direction.py`.
Interfaces: `prepare_history(database)`, `replay(data, candidates)`, `export_candidate(model, path)`; output hashes, per-origin ledger, metrics, uncertainty, missingness and all attempts.
- [ ] Test prior-only outcomes/OOF selection and future-perturbation invariance; run failing tests.
- [ ] Mask dependent features when underlying inputs fail provider checks. Add compact features using earlier published rows. Register logistic, shallow trees, recency and Ridge candidates before replay.
- [ ] Replay 120 prior outcomes (minimum 60); select using 48 prior OOF rows (minimum 24) and accuracy constraint; default fixed benchmark on no qualification. Export final candidate with frozen training cutoff and parity probes.
- [ ] Run complete replay and record matched-58, yearly, broad and candidate/frozen comparisons. No automatic production promotion.

### Task 3: TypeScript contract and shadow readiness
Files: `src/lib/nfp-input-contract.ts`, tests, `src/lib/nfp-direction-live-model.ts`, `src/lib/nfp-live-model.ts`, `src/ingest/nfp-direction.ts`, NFP dashboard diagnostics.
Interfaces: validator matches Python fixtures; compact artifact evaluator supports logistic/trees/Ridge with identical preprocessing. Existing forecast path rejects post-release generation and late/unverified evidence; diagnostics explain missing integration without claiming availability.
- [ ] Test cross-language unit/cutoff/features and exported probability probes; observe failures.
- [ ] Implement validator and conditional candidate shadow entry point; preserve the registered model if screening fails. Expose evidence readiness separately from classifier compatibility.
- [ ] Run affected TS/Python suites and scoped lint/type checks; report preexisting failures separately.

### Task 4: Review and delivery
Files: updated `nfp_model/README.md`, dated results/report and this plan ledger.
- [ ] Update documentation and explain measured results, failures, source gaps and remaining prospective requirements.
- [ ] Obtain a fresh reviewer for the changed files; fix consequential findings and rerun tests.
- [ ] Deliver verified artifacts and exact promotion status. Do not commit unrelated existing changes.

## Execution ledger

Ruling: User approved the concrete design and implementation; execute inline without another approval round. Work in place because the model/data being repaired are extensive uncommitted user changes and .git is read-only. No branch, commit, push or deployment is part of this implementation.

Task 1: complete — shared input contract and aligned TypeScript/Python validation. Historical rows retain conditional status.
Task 2: complete — six chronological candidates, prior-only selection, 201-origin broad replay, 58-origin matched comparison, coverage ledger, report and candidate artifact. Selector accuracy is 55.2% (32/58) and detects 1/19 misses; frozen model is 65.5% (38/58), detecting 4/19. Replacement screen failed; registry not promoted.
Task 3: complete — parity helpers, release cutoff, post-release generation guard, verified-evidence gate, and explicit target-month schedule mapping. Existing calendar feed lacks an explicit upcoming NFP reference month; verified forecasts remain unavailable until a mapped event and verified observations exist.
Task 4: documentation complete. Independent reviewer found and prompted repairs for unverifiable attestations, schedule evidence, invented claims age, NaN snapshot failures, wrong vintage ranking, and unverified artifact hashes. Fresh tests/build were not run after these final review fixes; earlier Python input/rebuild tests, TypeScript model/input tests, estimator parity probes and a TypeScript compiler run passed before that last review round. Existing live feature plumbing does not yet emit a verified source-evidence manifest; the gate deliberately keeps the live model disabled.
