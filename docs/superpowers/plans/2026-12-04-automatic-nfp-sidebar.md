Automatic sidebar forecast refresh

Keep the historical frozen model and its cutoff unchanged. Add an explicit updated-pre-release scoring mode that admits only observations published and captured by the actual run time. Use the shared classifier, correction stages and numeric companion. Do not generate or save a new call at or after the scheduled NFP release.

1. Add tests for a newly captured ADP/ISM input after the frozen cutoff, future-input exclusion and release closure. Extend existing pure scorers and capture readers with the explicit mode; defaults remain frozen.
2. Add an append-only updated-run writer with stable input hashes. Test that a changed input produces a new saved forecast and identical inputs do not, using an isolated database. The calendar API remains read-only.
3. Reuse existing collectors and source ledger in the live worker to refresh updated runs each minute. Start the worker with both local app launchers; retain frozen outputs separately. Prefer the configured Investing consensus when available rather than switching provider silently.
4. Run the sidebar and full-model checks, a real one-pass worker and repeat pass, TypeScript/build, and verify the live API/UI. Restart only the identified NFP worker. Document local-computer uptime requirements.
