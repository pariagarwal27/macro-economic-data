import nextEnv from '@next/env';
import fs from 'node:fs';

nextEnv.loadEnvConfig(process.cwd());
const { fetchMetricFromOfficialSource } = await import('../src/ingest/source-adapter.ts');
// Read-only probes: no observations, release state or publication timestamps
// are written. Periods are explicit so endpoint races validate freshness.
const probes = [
  ['us-industrial-production', '2026-10-01'],
  ['us-personal-spending', '2026-10-01'],
  ['uk-gdp-mom', '2026-10-01'],
  ['uk-cli', '2026-11-01'],
  ['ea-industrial-production', '2026-09-01'],
];
const results = await Promise.all(probes.map(async ([metricId, expectedPeriod]) => {
  const start = performance.now();
  try {
    const result = await fetchMetricFromOfficialSource(metricId, undefined, { expectedPeriod, flash: false });
    return { metricId, expectedPeriod, elapsedMs: Math.round(performance.now() - start),
      returned: Boolean(result), fresh: Boolean(result && result.periodDate >= expectedPeriod),
      period: result?.periodDate, value: result?.value };
  } catch (error) {
    return { metricId, elapsedMs: Math.round(performance.now() - start), error: error instanceof Error ? error.message : String(error) };
  }
}));
const directory = 'data/reports/dashboard-audit';
fs.mkdirSync(directory, { recursive: true });
fs.writeFileSync(`${directory}/release-latency-probes.json`, JSON.stringify({ checkedAt: new Date().toISOString(), results }, null, 2));
console.log(JSON.stringify(results, null, 2));
if (results.some(result => !('fresh' in result) || !result.fresh)) process.exitCode = 1;
