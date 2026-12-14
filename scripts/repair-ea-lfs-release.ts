import { loadEnvConfig } from '@next/env';
loadEnvConfig(process.cwd());

async function main() {
  const { fetchMetricFromOfficialSource } = await import('../src/ingest/source-adapter');
  const { processFetchedRelease } = await import('../src/ingest/release-processor');
  const { markReleaseProcessed } = await import('../src/ingest/release-state');
  const { getEconomicCalendarRows } = await import('../src/lib/economic-calendar-db');
  const { eurostatExpectedPublicationPeriod } = await import('../src/ingest/release-stages');
  const rows = await getEconomicCalendarRows();
  for (const row of rows.filter(row => row.family === 'LFS_MAIN_INDICATORS' && row.nextReleaseDate)) {
    const scheduledAt = row.nextReleaseAt ?? row.nextReleaseDate!.slice(0, 10);
    const expectedPeriodDate = eurostatExpectedPublicationPeriod(row.metricId, scheduledAt);
    const result = await fetchMetricFromOfficialSource(row.metricId, undefined, { expectedPeriod: expectedPeriodDate, flash: false, scheduledAt });
    if (!result || result.periodDate !== expectedPeriodDate) throw new Error(`Awaiting ${expectedPeriodDate}: ${row.metricId}`);
    const saved = await processFetchedRelease({ metricId: row.metricId, scheduledAt, expectedPeriodDate, result: { ...result, releaseStage: undefined } });
    if ('releaseId' in saved && saved.releaseId) await markReleaseProcessed(row.metricId, scheduledAt, saved.releaseId);
    console.log(JSON.stringify({ metricId: row.metricId, period: result.periodDate, value: result.value, saved }));
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
