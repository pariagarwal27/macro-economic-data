import type { Client } from "@libsql/client";

const CURRENT_OBSERVATION_INDEX = "obs_one_latest_per_metric_date_idx";

/** Keep the newest known vintage current and enforce a single current row per period. */
export async function normalizeLatestObservations(client: Client): Promise<void> {
  const index = await client.execute({
    sql: "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = ?",
    args: [CURRENT_OBSERVATION_INDEX],
  });
  if (index.rows.length > 0) return;

  await client.batch([
    {
      sql: `WITH ranked AS (
        SELECT id,
          ROW_NUMBER() OVER (
            PARTITION BY metric_id, date
            ORDER BY (released_at IS NOT NULL) DESC,
                     released_at DESC,
                     vintage_date DESC,
                     id DESC
          ) AS vintage_rank
        FROM observations
        WHERE is_latest = 1
      )
      UPDATE observations
      SET is_latest = 0
      WHERE id IN (SELECT id FROM ranked WHERE vintage_rank > 1)`,
    },
    {
      sql: `CREATE UNIQUE INDEX IF NOT EXISTS ${CURRENT_OBSERVATION_INDEX}
        ON observations(metric_id, date)
        WHERE is_latest = 1`,
    },
  ], "write");
}
