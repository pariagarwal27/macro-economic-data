import { executeRead } from '@/db';

/** Compare at the precision actually persisted by this database. Never compare
 * an unrounded provider value with a value rounded by a storage trigger. */
export async function releaseValueForStorage(value: number): Promise<number> {
  const result = await executeRead({
    sql: `SELECT CASE WHEN EXISTS (
      SELECT 1 FROM sqlite_master WHERE type='trigger' AND name='one_decimal_releases_insert'
    ) THEN round(?,1) ELSE ? END AS value`,
    args: [value, value],
  });
  return Number(result.rows[0].value);
}

export async function databaseRoundsObservationValues(): Promise<boolean> {
  const result = await executeRead({ sql: "SELECT 1 FROM sqlite_master WHERE type='trigger' AND name='one_decimal_observations_insert'" });
  return result.rows.length > 0;
}
