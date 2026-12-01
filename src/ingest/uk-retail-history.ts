import { executeRead, getClient } from '@/db';
import { UK_RETAIL_RELEASE_IDS } from '@/lib/uk-retail';

type Statement = { sql: string; args: (string | number | null)[] };
type Point = { date: string; value: number; rawValue?: number };
type Store = {
  execute: (statement: Statement) => Promise<{ rows: { [key: string]: unknown }[] }>;
  batch: (statements: Statement[]) => Promise<unknown>;
};

/** Save the entire ONS vintage atomically, including revisions to prior months. */
export async function persistUkRetailHistory(metricId: string, history: Point[], releasedAt: string, store?: Store) {
  if (!UK_RETAIL_RELEASE_IDS.includes(metricId)) throw new Error('Not a UK retail release series');
  const points = [...history].sort((a,b) => a.date.localeCompare(b.date));
  if (!points.length || new Set(points.map(p => p.date)).size !== points.length ||
      points.some(p => !/^\d{4}-\d{2}-01$/.test(p.date) ||
        new Date(`${p.date}T00:00:00Z`).toISOString().slice(0, 10) !== p.date ||
        !Number.isFinite(p.value) || (p.rawValue != null && !Number.isFinite(p.rawValue)))) {
    throw new Error('Invalid ONS monthly history');
  }
  const target = store ?? {
    execute: executeRead,
    batch: (statements: Statement[]) => getClient().batch(statements, 'write'),
  };
  const previous = await target.execute({ sql: 'SELECT date,released_at FROM observations WHERE metric_id=?', args: [metricId] });
  const priorMonths = new Set(previous.rows.map(row => String(row.date)));
  const newDates = new Set(points.map(point => point.date));
  if ([...priorMonths].some(date => date < points[0].date)) throw new Error('ONS retail history unexpectedly lost earlier months');
  if ([...priorMonths].some(date => date > points.at(-1)!.date)) throw new Error('ONS retail history is older than the database');
  if ([...priorMonths].some(date => date >= points[0].date && date <= points.at(-1)!.date && !newDates.has(date))) {
    throw new Error('Incomplete ONS retail history omitted a previously observed month');
  }
  const releaseDates = new Map(previous.rows.map(row => [String(row.date), row.released_at == null ? null : String(row.released_at)]));
  const statements: Statement[] = [{ sql: 'DELETE FROM observations WHERE metric_id=?', args: [metricId] }];
  // Keep each local batch statement to a manageable number of bound values.
  for (let start=0; start<points.length; start+=15) {
    const chunk = points.slice(start,start+15);
    statements.push({ sql: `INSERT INTO observations (metric_id,date,value,raw_value,released_at,vintage_date,is_latest) VALUES ${chunk.map(() => '(?,?,?,?,?,?,1)').join(',')}`,
      args: chunk.flatMap(point => [metricId,point.date,point.value,point.rawValue ?? point.value,
        point.date === points.at(-1)!.date ? releasedAt : releaseDates.get(point.date) ?? null,
        `ons-${releasedAt.slice(0,10)}`]) });
  }
  statements.push({ sql: 'UPDATE metrics SET earliest_available=?,observation_count=?,last_ingested_at=? WHERE id=?', args: [points[0].date,points.length,new Date().toISOString(),metricId] });
  await target.batch(statements);
  return points.length;
}
