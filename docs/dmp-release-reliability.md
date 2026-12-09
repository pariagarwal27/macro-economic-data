# DMP release operation

The existing calendar and release workers handle all six UK DMP metric IDs.
Start them with the application using `npm run dev` or `npm run start:all`.
The production supervisor restarts a failed release or calendar worker.

## Official schedules

`Economic_calendar/refresh_dmp_calendar.py` refreshes DMP alone hourly from
`scripts/calendar-worker.mjs`, increasing to every minute from thirty minutes
before publication through five minutes after. It reads the survey month's official BoE page
and the dated entry on the BoE weekly events page, with the publication RSS
as additional timing evidence. Survey titles identify the period when the
events page accidentally links the previous survey. London daylight saving
is calculated for the publication date.

An explicitly announced time is marked exact. When only historical RSS timing
is available, the time remains marked expected. No future publication date is
invented. A missing source preserves the last confirmed schedule; an estimate
cannot replace an exact time for the same survey. The full calendar loader uses
the same precedence and preserves DMP during unrelated retry-only refreshes.
Schedule corrections replace superseded history keys for the same survey while
retaining different survey months.

## Release capture and display

The release worker discovers schedules every second and prepares exact releases
ahead of their publication instant. Requests wait until that instant. Concurrent
DMP metrics share a fresh official workbook download. The current and previous
survey pages are checked; a matching official workbook avoids waiting for partner
archives. HTML requests have a five-second timeout and downloads ten seconds.

The survey month in the official schedule URL must match the workbook's newest
observation. Changed values from an older survey and premature later surveys
cannot complete the scheduled release. Fresh retries bypass the ten-minute normal
workbook cache. Persistence records the prior period and avoids duplicate releases.

Committed releases enter the dashboard event stream, which checks for changes
every 500 milliseconds. The visible dashboard merges those updates immediately
and also refreshes its API payload every ten seconds. HTTP and rendering time
come after the scheduled request time; a publisher delay also delays capture.

These services require the application workers and computer/network to remain
running. This setup does not install an operating-system startup service.

## Verification

```powershell
python -X utf8 -m unittest discover -s Economic_calendar -p test_boe_dmp_timing.py
python -X utf8 -m unittest discover -s Economic_calendar -p test_dmp_schedule_refresh.py
node --import tsx --test src/ingest/boe-dmp-release.test.ts src/ingest/dmp-dispatch.test.ts src/ingest/release-preparation.test.ts
node node_modules/typescript/bin/tsc --noEmit --pretty false
```

Inspect `data/fetch-logs.md` for `release_armed`, `attempt_started`,
`source_response`, and `attempt_updated`. The records include the scheduled
instant, scheduling delay, source fetch duration, commit delay and release ID.
The hourly schedule health is in `data/dmp-calendar-refresh-state.json`.
