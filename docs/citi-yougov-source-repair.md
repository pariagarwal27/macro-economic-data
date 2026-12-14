# UK Citi/YouGov release correction

The monthly Citi/YouGov survey was incorrectly routed to the Bank of England
Monetary Policy Report chart workbook. The November MPR contained October's
survey readings, not the survey subsequently released on 30 November. The
generic pipeline assigned the download time to `releasedAt`. Separately, the
calendar sidebar inserted the latest survey under today's date regardless of
publication date.

Verified Reuters reports, publicly syndicated by Euronext:

| Survey month | 1 year | 5–10 years | Euronext article timestamp (UTC) |
|---|---:|---:|---|
| October 2026 | 4.2% | 4.0% | 29 October 2026 17:06:02 |
| November 2026 | 4.3% | 4.2% | 30 November 2026 12:54:15 |

- [October report](https://live.euronext.com/en/financial-news/uk-inflation-expectations-fall-october-citiyougov-survey-shows)
- [November report](https://live.euronext.com/en/financial-news/uk-publics-inflation-expectations-rise-november-citiyougov-survey-shows)

These timestamps identify the Reuters article on this publisher, not a confirmed
Citi subscriber distribution time. No public advance date/time was verified;
the application must not substitute a BoE release schedule or invent one.

The `citi_yougov` source now discovers current releases from Euronext's live news
listing and a news index, validates the full Reuters article, extracts each
horizon independently, and preserves the survey month and publisher timestamp.
It never uses the BoE MPR workbook for current releases. An independently
verified archive URL is used only by the one-time historical repair script.
The live fetcher never treats a fixed historical article as current: if live
discovery fails, it returns an error for the scheduled retry instead of reusing
November's values.

Both horizons now use the normal calendar-driven release dispatcher. They are
not included in unscheduled publication discovery and therefore generate no
minute-by-minute source requests. Fetching starts only when the calendar has a
confirmed release date/time; the dispatcher then follows the same release-time
polling and retry policy as other scheduled metrics. The public publisher
calendar check on 11 December 2026 had no confirmed next Citi/YouGov date/time,
so no future fetch is armed until one is announced. We do not infer a monthly
date or time.

The diary now places Citi/YouGov releases on their publication date, showing
London time. Past releases follow the diary's normal seven-day history window;
they are not inserted into today's Upcoming section. Latest published readings
remain available in the UK expectations panel and metric detail.

`scripts/repair-citi-yougov.ts` repaired the October ledger and added November
to the working and seed databases. The removed working-database records are
preserved in `data/citi-yougov-repair-audit-live.db-1796992809992.json`.

Verification covers source routing, values, prior values, publication timestamps,
year boundaries, discovery after a release leaves the news front page,
rejection of incomplete articles, and diary date/time placement.
