# Per-component historical method selection

Preserve the source-corrected experiment and all benchmarks. Select methods separately for the nine previously replaced high-error components plus air transportation (207), an observed-source high-error component identified in the earlier audit.

Candidates: the published 12-month individual, pooled and inverse-error-weighted forecasts, each in intercept-only and AR(1) form (Giacomini/Levin 2023 equations 1–4). Retaining the existing source-corrected statistical bridge is an incumbent option, explicitly not a paper replication. No new tuned formulas, residual adjustments or output calibration.

Select each component by the lowest mean squared one-month forecast error over January 2013–December 2018 (72 genuinely rolling forecasts). Require identical complete validation months for all candidates; ties retain incumbent, then use stable method ordering. Freeze selections before computing January 2019–October 2026 exact aggregate accuracy. No per-target selection or coordinate search on aggregate results. All components outside these ten retain source-corrected predictions; use unchanged signed lag-share Fisher aggregation and identical targets.

Implementation: expose optional individual/pooled arrays from existing micro_panel without changing default behavior. Add component_select.py to select, replay, score and export ledgers/report/hashes under component_selection_results. Add tests proving selection ignores post-2018 outcomes, uses squared errors, retains incumbent on ties, and published arrays combine correctly. Run all PCE tests and independent matched-target/rounding/unchanged-component checks. Request a review of selection and leakage logic.

This is an exploratory reused historical benchmark with revised snapshots, not first-release accuracy or exact author replication. Selection protocol and incumbent eligibility are implementation choices, not published paper rules. Existing source corrections and vintage limitations remain.
