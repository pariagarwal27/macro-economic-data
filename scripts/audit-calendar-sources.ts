import { loadEnvConfig } from '@next/env';
import { writeFileSync } from 'node:fs';
loadEnvConfig(process.cwd());
async function main() {
  const { getDashboardCalendarMetrics } = await import('../src/lib/dashboard-calendar-metrics');
  const { getSourceConfig } = await import('../src/ingest/source-registry');
  const { fetchMetricFromOfficialSource } = await import('../src/ingest/source-adapter');
  const metrics = getDashboardCalendarMetrics().filter(m => !['daily','hourly'].includes(m.frequency));
  const results: unknown[] = [];
  const queue = [...metrics];
  await Promise.all(Array.from({length: 4}, async () => {
    for (let metric = queue.shift(); metric; metric = queue.shift()) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 25000);
      const started = Date.now();
      try {
        const route = getSourceConfig(metric.id);
        if (!route) { results.push({id:metric.id,status:'unrouted'}); continue; }
        const value = await fetchMetricFromOfficialSource(metric.id, controller.signal);
        const row = {id:metric.id, source:route.source, status:value ? 'ok':'empty', period:value?.periodDate, value:value?.value, elapsedMs:Date.now()-started};
        results.push(row); console.log(JSON.stringify(row));
      } catch(error) { const row={id:metric.id,status:'error',error:String(error),elapsedMs:Date.now()-started}; results.push(row); console.log(JSON.stringify(row)); }
      finally { clearTimeout(timer); }
    }
  }));
  writeFileSync('data/calendar-source-audit.json', JSON.stringify({checkedAt:new Date().toISOString(),results},null,2));
  console.log(JSON.stringify({total:results.length}));
}
main().catch(e=>{console.error(e);process.exitCode=1;});
