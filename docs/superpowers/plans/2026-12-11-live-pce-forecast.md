# Live PCE implementation plan

Approved design: ../specs/2026-12-11-live-pce-forecast-design.md.

1. Create a versioned production contract from the audited 214-component partition and frozen component method choices. Keep dated, separate legacy replay rules. Test unique components, source identity/seasonal status, subtraction signs and explicit composite/history methods.
2. Implement append-only SQLite full-precision input capture, source registry, immutable forecast snapshots, readiness and idempotent runs. Test wrong months, missing inputs, cutoff timestamps, revision preservation and decimal precision.
3. Implement a pure snapshot forecast adapter reusing existing design, ridge bridge, microforecast and signed Fisher functions. Reproduce historical component/aggregate predictions with legacy rules; use explicitly versioned current audited sources for live months. Test target-month exclusion and exact rounding.
4. Add official BLS/BEA ingestion and periodic release worker checks with persistent retry state. Seed historical training snapshots as historical downloads, fetch current official inputs, and calculate only before official publication when the contract is ready. Reuse successful batches and keep credentials out of logs.
5. Add a read-only PCE forecast API, a single forecast row and a detail panel showing completion, snapshots, component methods/weights and estimates. Test waiting and forecast UI states with the browser and run build/type checks.
6. Reload the verified local services. Verify actual database coverage and readiness, record any remaining unavailable inputs accurately, and report observed status.

## Execution ledger

- Ruling: modify this existing live checkout in place. The user explicitly requests changes to the running dashboard and it contains substantial existing uncommitted work; preserve it rather than creating a divergent dashboard checkout.
- Ruling: current-regime source corrections need their own model hash. Historical parity uses the retained historical regime; current live corrections are disclosed as a new source regime and are never assigned the old backtest accuracy.
- Ruling: unsupported composite construction is an explicit historical method, as specified by the audited mapping. No undocumented composite weights are filled in.
- Completed: audited live source contract, explicit seven-category public-source-gap history treatments, locked BEA SeriesCode/unit contract and shared TypeScript capture registry.
- Completed: append-only full-precision capture, timestamp cutoffs, persistent polling state/lease, immutable run snapshots, revision preservation, prospective publication gate and first-captured outcome evaluation.
- Completed: retained-model numerical replay, forecast row, 214-category explanation, source observations, formula/weight basis and historical run retrieval.
- Review: independent reviewer identified post-publication run retrieval and a missing model-hash dependency. Both were corrected and covered by regressions.
- Validation: nine Python live lifecycle/contract tests; three focused TypeScript capture/archive/freshness tests; existing trend and PPI registration checks; type check and production build passed. Historical adapter replay passed 648 component/aggregate comparisons with maximum absolute error 3.197442310920451e-14.
- Deployment: production dashboard rebuilt/restarted; owning release worker reloaded and observed emitting a live PCE cycle. Production browser checks passed waiting, forecast rendering, category search, revision history and evaluated outcomes. Render-only fixtures were never stored as forecasts.
- Actual state at verification: November 2026, 196/214 categories ready, zero numeric forecast runs. Remaining 18 category waits: 16 PPI-dependent and two sharing the medical CPI source. Official-source capture states report no errors. Details are recorded in data/live-pce-verification.json.
