import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import nextEnv from '@next/env';
nextEnv.loadEnvConfig(process.cwd());
process.env.DATABASE_URL=pathToFileURL(path.resolve('data/reports/release-simulation/isolated.db')).href;
delete process.env.DATABASE_AUTH_TOKEN;
const { fetchMetricFromOfficialSource }=await import('../src/ingest/source-adapter.ts');
const { getClient }=await import('../src/db/index.ts');
const { persistPublishedRevisions }=await import('../src/ingest/published-revisions.ts');
const { getSeriesHistory }=await import('../src/data/dashboard.ts');
const rows=[];
for(const metricId of ['us-initial-claims','uk-unemployment','ea-gdp-qoq']) {
  const started=Date.now();
  try {
    const result=await fetchMetricFromOfficialSource(metricId,AbortSignal.timeout(45000));
    if(!result || !Number.isFinite(result.value) || !/^\d{4}-\d{2}-\d{2}$/.test(result.periodDate)) throw Error('Invalid or absent official result');
    await persistPublishedRevisions(metricId,[{date:result.periodDate,value:result.value}],new Date().toISOString());
    const stored=await getClient().execute({sql:'SELECT final_revision_value FROM metric_period_values WHERE metric_id=? AND reference_period=?',args:[metricId,result.periodDate]});
    const history=await getSeriesHistory(metricId,5000);
    const display=history?.history.find(point=>point.date===result.periodDate)?.value;
    if(stored.rows[0]?.final_revision_value !== display || display !== Math.round(result.value*10)/10) throw Error('Live fetched value did not round, save and display correctly');
    rows.push({metricId,ok:true,milliseconds:Date.now()-started,period:result.periodDate,value:result.value,savedFinal:display,historyPeriods:result.history?.length??0});
  } catch(error) { rows.push({metricId,ok:false,milliseconds:Date.now()-started,error:String(error)}); }
  console.log(JSON.stringify(rows.at(-1)));
}
fs.writeFileSync('data/reports/release-simulation/live-fetch.json',JSON.stringify(rows,null,2));
getClient().close();
process.exitCode=rows.some(r=>!r.ok)?1:0;
