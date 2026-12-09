import type { Client } from "@libsql/client";

export const metricPeriodValuesSql = `CREATE TABLE IF NOT EXISTS metric_period_values (
    metric_id TEXT NOT NULL REFERENCES metrics(id), reference_period TEXT NOT NULL,
    consensus_value REAL, consensus_source TEXT, consensus_captured_at TEXT,
    first_release_value REAL, first_release_at TEXT,
    revision_1_value REAL, revision_1_at TEXT,
    final_revision_value REAL, revised_released_at TEXT, revised_vintage_date TEXT,
    source_raw_value REAL, source_observation_id INTEGER,
    PRIMARY KEY (metric_id, reference_period)
  )`;

export const releaseVintageColumns = {
  revision_1_value: "REAL",
  revision_1_at: "TEXT",
} as const;

export const releaseVintageStatements = [
  `DROP TRIGGER IF EXISTS one_decimal_revision_1_insert`,
  `DROP TRIGGER IF EXISTS one_decimal_revision_1_update`,
  `CREATE TRIGGER one_decimal_revision_1_insert
    AFTER INSERT ON metric_period_values
    WHEN typeof(NEW.revision_1_value)='real' AND NEW.revision_1_value<>round(NEW.revision_1_value,1)
    BEGIN
      UPDATE metric_period_values SET revision_1_value=round(NEW.revision_1_value,1)
      WHERE metric_id=NEW.metric_id AND reference_period=NEW.reference_period;
    END`,
  `CREATE TRIGGER one_decimal_revision_1_update
    AFTER UPDATE OF revision_1_value ON metric_period_values
    WHEN typeof(NEW.revision_1_value)='real' AND NEW.revision_1_value<>round(NEW.revision_1_value,1)
    BEGIN
      UPDATE metric_period_values SET revision_1_value=round(NEW.revision_1_value,1)
      WHERE metric_id=NEW.metric_id AND reference_period=NEW.reference_period;
    END`,
  `CREATE TABLE IF NOT EXISTS incoming_observation_precision (
    observation_id INTEGER PRIMARY KEY, metric_id TEXT NOT NULL, period TEXT NOT NULL,
    released_at TEXT, vintage_date TEXT, original_value TEXT NOT NULL,
    original_raw_value TEXT, basis TEXT NOT NULL
  )`,
  `CREATE TABLE IF NOT EXISTS metric_release_vintages (
    metric_id TEXT NOT NULL REFERENCES metrics(id),
    reference_period TEXT NOT NULL CHECK(reference_period >= '2001-01-01'),
    vintage_at TEXT NOT NULL, source TEXT NOT NULL, source_url TEXT,
    value REAL NOT NULL, original_value TEXT NOT NULL,
    is_first_release INTEGER NOT NULL DEFAULT 0 CHECK(is_first_release IN (0, 1)),
    PRIMARY KEY(metric_id, reference_period, vintage_at, source)
  ) WITHOUT ROWID`,
  `DROP TRIGGER IF EXISTS record_first_metric_vintage_0`,
  `DROP TRIGGER IF EXISTS record_first_metric_vintage_1`,
  `DROP TRIGGER IF EXISTS record_first_metric_vintage_v2_0`,
  `DROP TRIGGER IF EXISTS record_first_metric_vintage_v2_1`,
  `DROP TRIGGER IF EXISTS record_first_metric_vintage_v3_0`,
  `DROP TRIGGER IF EXISTS record_first_metric_vintage_v3_1`,
  `DROP TRIGGER IF EXISTS record_first_metric_vintage_v4_0`,
  `DROP TRIGGER IF EXISTS record_first_metric_vintage_v4_1`,
  ...["INSERT", "UPDATE OF first_release_value, first_release_at"].map((event, index) => `
    CREATE TRIGGER IF NOT EXISTS record_first_metric_vintage_v3_${index}
    AFTER ${event} ON metric_period_values
    WHEN NEW.first_release_value IS NOT NULL AND NEW.reference_period >= '2001-01-01'
      ${index === 1 ? "AND OLD.first_release_value IS NULL" : ""}
    BEGIN
      UPDATE metric_period_values
      SET final_revision_value = COALESCE(final_revision_value, round(NEW.first_release_value, 1)),
          revised_released_at = COALESCE(revised_released_at, NEW.first_release_at)
      WHERE metric_id = NEW.metric_id AND reference_period = NEW.reference_period;
      INSERT INTO metric_release_vintages
        (metric_id, reference_period, vintage_at, source, value, original_value, is_first_release)
      SELECT NEW.metric_id, NEW.reference_period, NEW.first_release_at, 'first-release',
        round(NEW.first_release_value, 1), COALESCE((
          SELECT original_value FROM incoming_observation_precision
          WHERE observation_id = NEW.source_observation_id AND released_at = NEW.first_release_at
            AND round(CAST(original_value AS REAL), 1) = round(NEW.first_release_value, 1)
        ), CAST(NEW.first_release_value AS TEXT)), 1
      WHERE date(NEW.first_release_at) IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM metric_release_vintages v WHERE v.metric_id = NEW.metric_id
          AND v.reference_period = NEW.reference_period AND v.is_first_release = 1
      ) ON CONFLICT DO NOTHING;
    END`),
  `DROP TRIGGER IF EXISTS record_changed_metric_vintage`,
  `DROP TRIGGER IF EXISTS record_changed_metric_vintage_v2`,
  `CREATE TRIGGER IF NOT EXISTS record_changed_metric_vintage_v3
    AFTER UPDATE OF final_revision_value ON metric_period_values
    WHEN NEW.final_revision_value IS NOT NULL AND OLD.final_revision_value IS NOT NULL
      AND NEW.reference_period >= '2001-01-01'
      AND round(OLD.final_revision_value, 1) <> round(NEW.final_revision_value, 1)
      AND NEW.source_observation_id IS NOT NULL
      AND (NEW.source_observation_id IS NOT OLD.source_observation_id
        OR NEW.revised_released_at IS NOT OLD.revised_released_at
        OR NEW.revised_vintage_date IS NOT OLD.revised_vintage_date)
      AND date(NEW.revised_released_at) IS NOT NULL
      AND (NEW.revised_vintage_date IS NOT NEW.revised_released_at
        OR length(NEW.revised_released_at) <> 10)
    BEGIN
      INSERT INTO metric_release_vintages
        (metric_id, reference_period, vintage_at, source, value, original_value)
      VALUES (NEW.metric_id, NEW.reference_period, NEW.revised_released_at,
        'live-observation', round(NEW.final_revision_value, 1), COALESCE((
          SELECT original_value FROM incoming_observation_precision
          WHERE observation_id = NEW.source_observation_id AND released_at = NEW.revised_released_at
        ), CAST(NEW.final_revision_value AS TEXT))) ON CONFLICT DO NOTHING;
      UPDATE metric_period_values
      SET revision_1_value = round(NEW.final_revision_value, 1), revision_1_at = NEW.revised_released_at
      WHERE metric_id = NEW.metric_id AND reference_period = NEW.reference_period
        AND first_release_value IS NOT NULL AND revision_1_at IS NULL;
    END`,
  `CREATE TRIGGER IF NOT EXISTS record_subdecimal_observation_revision
    AFTER UPDATE OF original_value ON incoming_observation_precision
    WHEN NEW.metric_id = OLD.metric_id AND NEW.period = OLD.period
      AND NEW.period >= '2001-01-01' AND julianday(NEW.released_at) > julianday(OLD.released_at)
      AND CAST(NEW.original_value AS REAL) <> CAST(OLD.original_value AS REAL)
      AND round(CAST(NEW.original_value AS REAL), 1) = round(CAST(OLD.original_value AS REAL), 1)
    BEGIN
      INSERT INTO metric_release_vintages
        (metric_id, reference_period, vintage_at, source, value, original_value)
      VALUES (NEW.metric_id, NEW.period, NEW.released_at, 'live-observation',
              round(CAST(NEW.original_value AS REAL), 1), NEW.original_value) ON CONFLICT DO NOTHING;
      UPDATE metric_period_values
      SET revision_1_value = round(CAST(NEW.original_value AS REAL), 1), revision_1_at = NEW.released_at
      WHERE metric_id = NEW.metric_id AND reference_period = NEW.period
        AND first_release_value IS NOT NULL AND revision_1_at IS NULL;
    END`,
];

export async function ensureReleaseVintages(client: Client) {
  const columns = await client.execute("PRAGMA table_xinfo(metric_period_values)");
  for (const [name, type] of Object.entries(releaseVintageColumns)) {
    if (columns.rows.some((row) => row.name === name)) continue;
    try {
      await client.execute(`ALTER TABLE metric_period_values ADD COLUMN ${name} ${type}`);
    } catch (error) {
      const updated = await client.execute("PRAGMA table_xinfo(metric_period_values)");
      if (!updated.rows.some((row) => row.name === name)) throw error;
    }
  }
  await client.batch(releaseVintageStatements,'write');
}
