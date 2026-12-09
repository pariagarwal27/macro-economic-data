# MacroHub — Global Macro Dashboard

MacroHub is a US / UK / Euro Area macroeconomic dashboard built around official statistical sources, a local SQLite/libSQL data layer, historical observations, release history and automatic release reconciliation.

## Product hierarchy

Home → Country → Key Indicators / Inflation / Growth / Jobs → Components → Detail

The home page intentionally contains only the three country choices. Each country page has the four requested tabs. Every displayed metric links to a full Detail page.

## Official source routing

- US: BLS for CPI, employment and labour statistics; BEA for PCE and GDP.
- UK: ONS.
- Euro Area: Eurostat.
- FRED is only retained as a tertiary fallback for mappings that are explicitly verified. US PCE uses BEA as its primary source.

## Fresh clone setup

An immutable SQLite seed is stored with Git LFS. Install Git LFS before cloning,
or run `git lfs pull` in an existing clone. On first use, the app copies that
seed to `data/macro-with-release-history.db`. That live database is ignored by
Git, so automatic updates do not create new LFS objects. Existing local data is
never overwritten. A seed file that begins with
`version https://git-lfs.github.com/spec/v1` is only an LFS pointer.

On Windows with Node.js, Python, Git LFS, and internet access:

```powershell
git lfs pull
npm ci
python -m pip install -r Economic_calendar/requirements.txt
Copy-Item .env.example .env
# Add your own API keys and secrets to .env.
npm run build
npm run start:all
```

`start:all` runs the dashboard, release worker, calendar worker, fetch audit,
and daily US/UK market-data refresh worker together.
The checked-in databases are a snapshot; subsequent fetches write to each
clone's local database. GitHub does not receive those database updates unless
they are committed and pushed. LSEG series additionally require a signed-in
LSEG Desktop session, entitlements, and the optional bridge. Official providers
may impose their own access limits.

## Automatic updates

The local release, calendar, and daily market-data workers fetch updates from official providers and persist observations and releases to the configured database. The main dashboard and release calendar poll the database-backed API every 10 seconds, so an open dashboard picks up newly persisted data automatically. Daily US FRED breakevens refresh on weekdays at 22:17 UTC; daily UK Bank of England yield-curve measures refresh on weekdays at 12:30 UTC. Failed jobs retry hourly, and a missed scheduled run is picked up when the worker starts again.

For production calendar, release-time, and daily market-data updates, run `npm run start:all` (or run the workers alongside `npm run start`). A serverless deployment must call the authenticated `/api/cron/releases` endpoint every minute with `Authorization: Bearer $CRON_SECRET`, `/api/cron/boe-daily-yield-curves` on weekdays after 12:30 UTC, and `/api/cron/fred-daily` on weekdays after 22:17 UTC. The release poll is aligned to official release times and retries during the release window. The calendar worker retries only failed source fetchers hourly after a partial or failed run, while keeping the normal full refresh weekly. Running `npm start` by itself serves the web app but does not run the workers.

The local `dev` and `start:all` supervisors also run a daily fetch audit. After 00:05 local time, it checks the previous local day's `data/fetch-logs.md` entries and Investing.com consensus logs, then retries metric fetches and consensus runs that ended in explicit failure. The Markdown fetch log retains seven days. This catches recorded failures; a fetch job that never ran and produced no log entry still needs an expected-job schedule to be detected.

For local continuous operation:

```bash
npm install
npm run dev
```

## Data model

- `metrics`: canonical metric catalog and source mapping
- `observations`: published observations with release/vintage metadata
- `releases`: release-level actual/consensus/prior/revision information
- `calendar_events`: scheduled/released calendar events and metric mappings
- `ingest_runs`: ingestion audit trail
- `source_handles`: optional source reference metadata

The dashboard's main `metric_period_values` table receives pre-release consensus, confirmed first releases, the first chronological revision, and the latest published value. `metric_consensus_history` and `metric_event_consensus_history` retain forecast snapshots; the latter can wait for an official release to identify an unknown reference period. Consensus freezes once a first release exists. `metric_release_vintages` retains subsequent publications, including unchanged scheduled revisions. First releases are never replaced by later revisions, and revision 1 stays empty until a revision is observed. Stale backfills cannot roll the latest value backward. Ambiguous reference periods are exposed in `unresolved_consensus_periods` rather than assigned guessed dates. Database triggers cover every collector writing the shared calendar, releases, and observation tables; `ensureSchema` reinstalls them atomically on startup. `scripts/install-main-release-lifecycle.ts` installs/reconciles the current database and writes an audit under `data/reports/main-release-lifecycle/`.

## Commands

```bash
npm run dev
npm run build
npm run lint
npm run db:push
npm run backfill
npm run refresh
npm run release:worker
```

The supplied SQLite database is included for local use.

## Official data ingestion

MacroHub uses the originating statistical agency as the primary source for official series:

- United States: BLS for labor/CPI/PPI/JOLTS and BEA for GDP/PCE.
- United Kingdom: ONS for official macroeconomic series, with Bank of England series for the explicitly catalogued BoE surveys.
- Euro Area: Eurostat for HICP, GDP, labor-market and activity series, with ECB series for the explicitly catalogued ECB surveys.

Create `.env` from `.env.example` and set `BEA_API_KEY`. A registered `BLS_API_KEY` is strongly recommended for the BLS API's higher limits. Official-source metrics do not silently fall back to FRED.

### Automatic release refresh requirements

- The calendar workflow lives at `.github/workflows/weekly_calendar_refresh.yml` and refreshes `Economic_calendar/economic_calendar.db` weekly. The local calendar worker also refreshes after known publication times, with a one-hour retry backoff. Optional FRED schedules use the GitHub Actions secret `FRED_API_KEY`; agency calendars are fetched independently.
- If LSEG-backed metrics are enabled, the LSEG Desktop bridge must be reachable at `LSEG_WORKER_URL`. On a local Windows machine, run `npm run release:lseg` or set `LSEG_WORKER_AUTOSTART=1` before `npm run dev`.

The five euro-area market-based inflation-compensation series retain their LSEG
swap RICs. Their bridge requests daily BID/ASK quotes (midpoint), with the
published last price as fallback, and preserves negative rates. Full history is
requested from 1990 in bounded windows and merged into existing observations.
Run `npm run backfill:ea-market` after the bridge is connected. The local release
worker checks these series every 15 minutes on Brussels weekdays, automatically
backfills empty series, fills missed trading days, and revisits a week of recent
quotes. This is an application polling interval; these market series have no
announced economic-release date or time. Cloud-only deployments still require a
separate authenticated LSEG connection and are not enabled by this local repair.

`npm run release:lseg` uses `LSEG_PYTHON` when supplied, otherwise the isolated
`tmp/lseg-venv` interpreter if present, then the system Python. To recreate the
local environment on Windows, run `py -3.11 -m venv tmp/lseg-venv`, then
`tmp/lseg-venv/Scripts/python.exe -m pip install lseg-data==2.1.1`. Workspace must
be running and signed in with the necessary market-data entitlements.
- Metrics without an announced official future release date are covered by a lower-frequency safety poll; the system does not invent an exact release time.

Useful commands:

```powershell
npm run db:push
npm run backfill -- US
npm run backfill -- UK
npm run backfill -- EA
npm run refresh -- US
npm run refresh -- UK
npm run refresh -- EA
```

A country filter (`US`, `UK`, or `EA`) is supported by the ingestion script. Individual metric filters such as `us-cpi` or `us-pce` are also supported.

The release worker started by `npm run dev` or `npm run start:all`, and the standalone `npm run nfp:worker`, check NFP inputs every minute during the forecast window. Database triggers copy every updated NFP predictor observation or release into `nfp_input_history`; ADP industry reports, CES sector changes and consensus vintages are archived in their source-specific capture tables. Each changed input snapshot is saved append-only in the direction or updated-forecast run table, while identical snapshots are deduplicated. The economic-calendar card is shown only on the scheduled NFP release date in New York time and uses the frozen forecast cutoff from the previous day. It stays visible past the scheduled release time until the official target-month NFP result is stored, then disappears; saved predictions remain available for later analysis. The sidebar refreshes every ten seconds. This local service requires the computer and workers to remain running.

Windows startup is installed with `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install-local-dashboard-task.ps1`. The current-user `MacroEconomyLocalDashboard` task launches hidden at Windows sign-in, using the production build recorded in `data/reports/nfp-local/startup-config.json`. Its supervisor starts the dashboard, release worker (including automatic NFP updates) and calendar worker, restarts failed workers, and keeps fetching on battery. A project-specific mutex prevents duplicate startup instances. If port 3000 is already occupied, workers still start. Task settings and live verification are recorded in `data/reports/nfp-local/startup-verification.json`; startup logs and health metadata are alongside it. After building a newer production directory, rerun the installer with `-BuildDirectory <directory>`. Startup requires signing in, and fetching requires the machine to be awake with network access.

After an NFP release, workers score the final saved pre-release update against the archived official BLS B-1 headline. `nfp_forecast_evaluations` retains the failed or successful call, actual first print, source hash, numeric error, consensus error and original features; `nfp_outcome_documents` retains the report. Evaluation never rewrites old forecasts or relabels a revised outcome as the first print. New publications qualify a weak classifier when multiple labor indicators conflict, and withhold the model's point estimate when its chronological numeric error has not beaten consensus. Raw scores remain saved for evaluation. The November 2026 audit and rejected candidate replays are in `data/reports/nfp-failure-2026-11`; no direction replacement has been promoted from that post-mortem.
