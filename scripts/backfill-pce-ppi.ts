import dotenv from 'dotenv';
import fs from 'node:fs';
import path from 'node:path';
import { US_PCE_PPI_SERIES, US_PCE_PPI_METRIC_IDS } from '../src/catalog/us-ppi.mjs';

async function main() {
  dotenv.config({ path: ['.env.local','.env'], quiet:true });
  if (process.env.DATABASE_URL && !process.env.DATABASE_URL.startsWith('file:')) throw new Error('Detailed PPI backfill requires the local dashboard database.');
  const { fetchUsPpiHistory } = await import('../src/ingest/bls');
  const sourceCoverage = [];
  const histories = [];
  for (const series of US_PCE_PPI_SERIES) {
    const points = await fetchUsPpiHistory(series.seriesId);
    if (!points.length) throw new Error(`No official BLS history for ${series.seriesId}`);
    histories.push({seriesId:series.seriesId, indexMetricId:series.indexId, seasonalAdjustment:'NSA', points});
    sourceCoverage.push({seriesId:series.seriesId,observations:points.length,first:points[0].date,last:points.at(-1)!.date});
    console.log(`[PCE PPI] ${series.label}: ${points.length} indexes, ${points[0].date} through ${points.at(-1)!.date}`);
  }
  const { getClient } = await import('../src/db');
  fs.writeFileSync(path.join(process.cwd(),'data/pce-ppi-source-history.json'),JSON.stringify({fetchedAt:new Date().toISOString(),source:'BLS API',histories},null,2));
  const client=getClient();
  const dir=path.join(process.cwd(),'data','backups');fs.mkdirSync(dir,{recursive:true});
  const backup=path.join(dir,`macro-before-pce-ppi-${new Date().toISOString().replace(/[:.]/g,'-')}.db`);
  await client.execute({sql:'VACUUM INTO ?',args:[backup]});
  const { runIngest }=await import('../src/ingest/pipeline');
  const summary=await runIngest('backfill',{metricIds:US_PCE_PPI_METRIC_IDS});
  if (summary.failures.length || summary.metricsProcessed!==US_PCE_PPI_METRIC_IDS.length) throw new Error('Detailed PPI ingestion incomplete: '+JSON.stringify(summary.failures));
  const coverage=await client.execute({sql:`SELECT metric_id,COUNT(*) observations,MIN(date) first_period,MAX(date) latest_period FROM observations WHERE is_latest=1 AND metric_id IN (${US_PCE_PPI_METRIC_IDS.map(()=>'?').join(',')}) GROUP BY metric_id`,args:US_PCE_PPI_METRIC_IDS});
  if(coverage.rows.length!==US_PCE_PPI_METRIC_IDS.length) throw new Error('Some detailed PPI measures have no history');
  fs.writeFileSync(path.join(process.cwd(),'data/pce-ppi-backfill-report.json'),JSON.stringify({generatedAt:new Date().toISOString(),backup,summary,sourceCoverage,coverage:coverage.rows},null,2));
  console.log(`Completed ${US_PCE_PPI_SERIES.length} source series and ${coverage.rows.length} dashboard measures.`);
  client.close();
}
main().catch(error=>{console.error(error instanceof Error?error.message:'Detailed PPI backfill failed');process.exitCode=1;});
