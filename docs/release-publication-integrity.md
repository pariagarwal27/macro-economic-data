# Release publication integrity

A download is not a new publication. `metrics.last_ingested_at` records refresh
activity; an existing publication's `releases.released_at` must not move when
its observation is fetched again.

- The shared release writer compares incoming values at the precision enforced
  by the active database. This prevents rounding triggers from manufacturing
  revisions (for example, source 3.0944 versus stored 3.1).
- An unchanged value for a new reference period is still a new publication.
  Changed values and explicitly confirmed flash/final stages remain revisions
  or separate publications.
- Scheduled Fed CPI/model and DMP releases must match their expected reference
  month. The calendar independently checks that month, including when a dispatch
  completion points to a stale row. Other publisher-specific checks remain in
  the dispatcher; never assume every monthly release has the same lag.
- Historical imports create observations without claiming a publication today.
  Routine refreshes preserve unchanged observation timestamps and publication
  history. Genuine changes to an observation-only baseline are revisions.
- The CLI imports the application's pipeline, so persistence fixes apply to
  both paths.

Run `npm test` for the project suite, or `npm test --
src/ingest/repeated-fetch.test.mjs src/lib/economic-calendar-view.test.ts` for
the core regressions. `npx tsc --noEmit` checks types.

`python scripts/repair-repeated-fetches.py` previews consecutive identical,
un-staged monthly/weekly release records from routine live fetches. `--apply`
backs up the database, archives every removed record and related state in
`repeat_fetch_repair_audit`, repairs publication timestamps and summaries, and
resets linked dispatch completions. Explicit stages and quarterly publications
are retained. `--database` selects a seed or another database explicitly.

Release requests use `release-http.ts` across the dashboard's source adapters.
Ordinary HTTP requests have an eight-second deadline, including response-body
downloads; workbooks, PDFs and ZIP files get thirty seconds. Caller cancellation
is combined with the deadline and release-context cancellation. Background
history imports retain their provider settings. ONS publication checks retain
their independent endpoint polling and in-flight request sharing.

FRED API/CSV and OECD fetch/native HTTPS transports race when an expected
reference period is known. Only a matching or newer observed period can win;
the remaining requests are cancelled. Eurostat GDP flash documents and its
dataset API also run independently. A stale fast response cannot suppress a
current publication from another endpoint. BEA, BLS, Census and Eurostat return
ordinary release-time failures to the central retry worker promptly, retaining
provider rate-limit handling. Publisher availability and licensed-source
access still determine the earliest possible successful response.

Repair verification: `python -m unittest discover -s scripts -p
test_repair_repeated_fetches.py`. Re-running the repair preview should find zero
repeat fetches after a successful repair.
