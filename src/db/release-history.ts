import type { Client } from "@libsql/client";
import { ensureReleaseVintages, metricPeriodValuesSql } from "./release-vintages";
import { ensureReleaseLifecycle } from './release-lifecycle';

export const revisedDashboardValuesSql = `CREATE VIEW IF NOT EXISTS revised_dashboard_values AS
  SELECT rowid AS id, metric_id, reference_period AS date, final_revision_value AS value,
         source_raw_value AS raw_value, revised_released_at AS released_at,
         revised_vintage_date AS vintage_date, 1 AS is_latest
  FROM metric_period_values WHERE final_revision_value IS NOT NULL`;

export const releaseHistoryStatements = [
  metricPeriodValuesSql,
  revisedDashboardValuesSql,
  `CREATE TABLE IF NOT EXISTS source_release_records (
    source_release_id INTEGER PRIMARY KEY, metric_id TEXT NOT NULL REFERENCES metrics(id),
    reference_period TEXT NOT NULL, released_at TEXT NOT NULL, value REAL NOT NULL,
    expected_value REAL, prior_period_value REAL, prior_period_date TEXT,
    prior_release_value REAL, change_vs_prior_period REAL, change_vs_prior_release REAL,
    supporting_doc_url TEXT, notes TEXT
  )`,
  `CREATE INDEX IF NOT EXISTS source_release_metric_period_idx
    ON source_release_records(metric_id, reference_period, released_at)`,
  `CREATE TABLE IF NOT EXISTS imported_release_history_metrics (metric_id TEXT PRIMARY KEY)`,
  `DROP TRIGGER IF EXISTS mirror_current_observation_0`,
  `DROP TRIGGER IF EXISTS mirror_current_observation_1`,
  ...["INSERT", "UPDATE OF value, raw_value, released_at, vintage_date, is_latest"].map((event, index) => `
    CREATE TRIGGER IF NOT EXISTS mirror_current_observation_${index}
    AFTER ${event} ON observations WHEN NEW.is_latest = 1
    BEGIN
      INSERT INTO metric_period_values (
        metric_id, reference_period, final_revision_value, revised_released_at,
        revised_vintage_date, source_raw_value, source_observation_id
      ) VALUES (NEW.metric_id, NEW.date, NEW.value, NEW.released_at,
        NEW.vintage_date, NEW.raw_value, NEW.id)
      ON CONFLICT(metric_id, reference_period) DO UPDATE SET
        final_revision_value = excluded.final_revision_value,
        revised_released_at = excluded.revised_released_at,
        revised_vintage_date = excluded.revised_vintage_date,
        source_raw_value = excluded.source_raw_value,
        source_observation_id = excluded.source_observation_id
      WHERE metric_period_values.revised_released_at IS NULL
        OR julianday(excluded.revised_released_at)>=julianday(metric_period_values.revised_released_at);
    END`),
  ...["INSERT", "UPDATE OF expected_value, value"].map((event, index) => `
    CREATE TRIGGER IF NOT EXISTS capture_release_history_${index}
    AFTER ${event} ON releases
    BEGIN
      INSERT INTO source_release_records (
        metric_id, reference_period, released_at, value, expected_value,
        prior_period_value, prior_period_date, prior_release_value,
        change_vs_prior_period, change_vs_prior_release, supporting_doc_url, notes
      )
      SELECT NEW.metric_id, NEW.period_date, NEW.released_at, NEW.value, NEW.expected_value,
        NEW.prior_period_value, NEW.prior_period_date, NEW.prior_release_value,
        NEW.change_vs_prior_period, NEW.change_vs_prior_release, NEW.supporting_doc_url, NEW.notes
      WHERE NOT EXISTS (SELECT 1 FROM source_release_records
        WHERE metric_id = NEW.metric_id AND reference_period = NEW.period_date
          AND released_at = NEW.released_at AND value = NEW.value AND expected_value IS NEW.expected_value);

      INSERT INTO metric_period_values (
        metric_id, reference_period, consensus_value, consensus_source,
        first_release_value, first_release_at
      )
      SELECT NEW.metric_id, NEW.period_date, NEW.expected_value,
        CASE WHEN NEW.expected_value IS NOT NULL THEN COALESCE(NEW.notes, 'release') END,
        CASE WHEN ${index} = 0 AND (
          COALESCE(NEW.notes, '') LIKE '%[first-publication]%'
          OR COALESCE(NEW.notes, '') LIKE '[release-stage:flash]%'
        ) THEN NEW.value END,
        CASE WHEN ${index} = 0 AND (
          COALESCE(NEW.notes, '') LIKE '%[first-publication]%'
          OR COALESCE(NEW.notes, '') LIKE '[release-stage:flash]%'
        ) THEN NEW.released_at END
      WHERE COALESCE(NEW.notes, '') NOT LIKE '[release-stage:revised]%'
        AND COALESCE(NEW.notes, '') NOT LIKE '[release-stage:final]%'
      ON CONFLICT(metric_id, reference_period) DO UPDATE SET
        consensus_value = COALESCE(metric_period_values.consensus_value, excluded.consensus_value),
        consensus_source = COALESCE(metric_period_values.consensus_source, excluded.consensus_source),
        first_release_value = COALESCE(metric_period_values.first_release_value, excluded.first_release_value),
        first_release_at = CASE WHEN metric_period_values.first_release_value IS NULL
          THEN excluded.first_release_at ELSE metric_period_values.first_release_at END;
    END`),
];

export async function ensureReleaseHistory(client: Client) {
  const existing = await client.execute("PRAGMA table_info(metric_period_values)");
  if (existing.rows.some((row) => row.name === "revised_value")) {
    throw new Error("Run python scripts/migrate-final-revision.py to upgrade the release history table");
  }
  await client.batch(releaseHistoryStatements,'write');
  await ensureReleaseVintages(client);
  await ensureReleaseLifecycle(client);
}
