# Release History Integration Implementation Plan

**Goal:** Store consensus, first release and latest revised values in the dashboard database across all regions.

**Architecture:** Migrate period values and source release records into macro.db. SQLite triggers keep the revised column synchronized with the current dashboard observation and preserve recorded first releases. Scheduled ingestion saves revisions returned by the provider, with a recurring refresh for revisions that arrive outside the release schedule.

**Tech Stack:** SQLite, Python, TypeScript, libSQL.

- [ ] Install the shared schema and copy historical data into a staging copy of macro.db.
- [ ] Wire live releases, prior-period revisions, and dashboard observation reads.
- [ ] Verify migration counts and a release followed by a revision. Apply the verified integration to the local dashboard database.
