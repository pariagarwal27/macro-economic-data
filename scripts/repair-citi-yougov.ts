/** Repair the misdated October import, then load the independently verified
 * October/November Reuters releases. Retain an audit snapshot before mutation.
 * Usage: node --import tsx scripts/repair-citi-yougov.ts [database-path]
 */
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { parseCitiYouGovRelease, CITI_YOUGOV_IDS } from '../src/ingest/citi-yougov';
import { releaseHttp } from '../src/ingest/release-http';

async function main() {
  if (process.argv[2]) process.env.DATABASE_URL = pathToFileURL(path.resolve(process.argv[2])).href;
  const releases = await Promise.all([
    'https://live.euronext.com/en/financial-news/uk-inflation-expectations-fall-october-citiyougov-survey-shows',
    'https://live.euronext.com/en/financial-news/uk-publics-inflation-expectations-rise-november-citiyougov-survey-shows',
  ].map(async url => {
    const response = await releaseHttp(url, { cache: 'no-store', signal: AbortSignal.timeout(30_000) });
    if (!response.ok) throw new Error(`Reuters/Euronext returned HTTP ${response.status} for ${url}`);
    return parseCitiYouGovRelease(await response.text(), url);
  }));
  const { getClient } = await import('../src/db');
  const { seedCatalog } = await import('../src/ingest/pipeline');
  const { persistRelease } = await import('../src/ingest/db-writer');
  const client = getClient();
  const clauses: Record<string,string> = {
    observations: "date='2026-10-01'",
    releases: "period_date='2026-10-01'",
    source_release_records: "reference_period='2026-10-01'",
    metric_release_vintages: "reference_period='2026-10-01'",
    metric_period_values: "reference_period='2026-10-01'",
  };
  const needsRepair = await client.execute(`SELECT id FROM releases WHERE metric_id IN ('${CITI_YOUGOV_IDS.join("','")}')
    AND period_date='2026-10-01' AND (supporting_doc_url LIKE '%bankofengland%' OR released_at LIKE '2026-12-11%')`);
  if (needsRepair.rows.length) {
    const archive: Record<string,unknown> = {};
    for (const [table,clause] of Object.entries(clauses)) {
      archive[table] = (await client.execute({ sql: `SELECT * FROM ${table} WHERE metric_id IN (?,?) AND ${clause}`, args: CITI_YOUGOV_IDS })).rows;
    }
    const file = `data/citi-yougov-repair-audit-${path.basename(process.argv[2] ?? 'live.db')}-${Date.now()}.json`;
    fs.writeFileSync(file, JSON.stringify({ capturedAt: new Date().toISOString(), records: archive }, null, 2));
    await client.batch(Object.entries(clauses).map(([table,clause]) => ({
      sql: `DELETE FROM ${table} WHERE metric_id IN (?,?) AND ${clause}`, args: CITI_YOUGOV_IDS,
    })), 'write');
    console.log(`Archived misdated import to ${file}`);
  }
  await seedCatalog({ metricIds: CITI_YOUGOV_IDS, cleanupOrphans: false });
  for (const release of releases) {
    for (const metricId of CITI_YOUGOV_IDS) {
      const previous = await client.execute({ sql: `SELECT date,value FROM observations WHERE metric_id=? AND is_latest=1 AND date<? ORDER BY date DESC LIMIT 1`, args: [metricId, release.periodDate] });
      console.log(metricId, release.periodDate, await persistRelease({
        metricId, periodDate: release.periodDate,
        value: metricId.endsWith('-1y') ? release.oneYear : release.longTerm,
        releasedAt: release.releasedAt, supportingDocUrl: release.supportingDocUrl,
        priorPeriodDate: previous.rows[0]?.date as string | undefined,
        priorPeriodValue: previous.rows[0]?.value as number | undefined,
        notes: 'Citi/YouGov survey via Reuters/Euronext; timestamp is Reuters publication time, not fetch time. Corrected delayed BoE import.',
      }));
    }
  }
  console.log((await client.execute(`SELECT metric_id,period_date,value,released_at FROM releases WHERE metric_id IN ('${CITI_YOUGOV_IDS.join("','")}') AND period_date>='2026-10-01' ORDER BY period_date,metric_id`)).rows);
  client.close();
}
main().catch(error => { console.error(error); process.exitCode = 1; });
