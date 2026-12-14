import { validateReferencePeriod } from "./reference-period";
import { getClient } from "@/db";
import type { TransformedPoint } from "./transforms";
import { databaseRoundsObservationValues } from './release-value';

/** Mirror a provider's historical snapshot without generating first releases. */
export async function persistPublishedRevisions(
  metricId: string,
  points: (Pick<TransformedPoint, "date" | "value"> & { rawValue?: number })[],
  fetchedAt: string,
  existingOnly = false,
) {
  if (!Number.isFinite(Date.parse(fetchedAt))) throw new Error("Invalid snapshot timestamp");
  for (const point of points) {
    validateReferencePeriod(metricId, point.date);
    if (!Number.isFinite(point.value) || (point.rawValue != null && !Number.isFinite(point.rawValue))) {
      throw new Error(`Invalid snapshot value for ${metricId} at ${point.date}`);
    }
  }
  const client = getClient();
  const rounded = await databaseRoundsObservationValues();
  const stored = (column: string) => rounded ? `round(${column},1)` : column;
  if (existingOnly) {
    const existing = await client.execute({
      sql: "SELECT date FROM observations WHERE metric_id=? AND is_latest=1",
      args: [metricId],
    });
    const existingDates = new Set(existing.rows.map(row => String(row.date)));
    points = points.filter(point => existingDates.has(point.date));
  }
  const vintage = `revision-${fetchedAt}`;
  let changed = 0;
  for (let offset = 0; offset < points.length; offset += 150) {
    const chunk = points.slice(offset, offset + 150);
    const result = await client.execute({
      sql: `INSERT INTO observations(metric_id,date,value,raw_value,released_at,vintage_date,is_latest)
        VALUES ${chunk.map(() => "(?,?,?,?,?,?,1)").join(",")}
        ON CONFLICT(metric_id,date) WHERE is_latest = 1 DO UPDATE SET
          value=excluded.value,raw_value=COALESCE(excluded.raw_value, observations.raw_value),
          released_at=excluded.released_at,vintage_date=excluded.vintage_date
        WHERE (observations.value IS NOT ${stored('excluded.value')}
               OR (excluded.raw_value IS NOT NULL AND observations.raw_value IS NOT ${stored('excluded.raw_value')}))
          AND (observations.released_at IS NULL OR julianday(observations.released_at) <= julianday(excluded.released_at))`,
      args: chunk.flatMap(point => [metricId, point.date, point.value, point.rawValue ?? null, fetchedAt, vintage]),
    });
    changed += result.rowsAffected;
  }
  return changed;
}
