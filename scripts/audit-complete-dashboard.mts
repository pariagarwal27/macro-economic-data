import fs from 'node:fs';
import assert from 'node:assert/strict';
process.env.DATABASE_URL = 'file::memory:';
delete process.env.DATABASE_AUTH_TOKEN;
const { METRICS } = await import('../src/catalog/metrics.ts');
const { ensureSchema, seedCatalog } = await import('../src/ingest/pipeline.ts');
const { getClient } = await import('../src/db/index.ts');
const { persistRelease } = await import('../src/ingest/db-writer.ts');
const { processFetchedRelease } = await import('../src/ingest/release-processor.ts');
const { isWithinReleaseFetchWindow } = await import('../src/ingest/release-clock.ts');
const root = 'data/reports/dashboard-audit';
fs.mkdirSync(root, { recursive: true });
await ensureSchema();
await seedCatalog({ cleanupOrphans: false });
const db = getClient();
for (const table of ['observations', 'releases']) await db.execute(`CREATE TRIGGER one_decimal_${table}_insert AFTER INSERT ON ${table}
 BEGIN UPDATE ${table} SET value=round(NEW.value,1) WHERE id=NEW.id; END`);
const simulated = [];
for (const metric of METRICS) {
 const checks: Record<string, boolean> = {}; const errors = [];
 const check = async (name: string, fn: () => Promise<void>) => { try { await fn(); checks[name] = true; } catch(e) { checks[name] = false; errors.push(`${name}: ${e}`); } };
 const first = { metricId: metric.id, periodDate: '2090-01-01', value: 100.04, releasedAt: '2090-02-10T14:00:00Z' };
 await check('firstPublication', async () => { assert.equal((await persistRelease(first)).updated, true); });
 await check('roundedRepeat', async () => { assert.equal((await persistRelease({ ...first, releasedAt: '2090-02-11T14:00:00Z' })).updated, false); });
 await check('realRevision', async () => { assert.equal((await persistRelease({ ...first, value: 100.2, releasedAt: '2090-02-12T14:00:00Z' })).updated, true); });
 await check('unchangedNewPeriod', async () => { assert.equal((await persistRelease({ ...first, periodDate: '2090-02-01', value: 100.2, releasedAt: '2090-03-10T14:00:00Z' })).updated, true); });
 await check('staleScheduledRepeat', async () => { const r = await processFetchedRelease({ metricId: metric.id, scheduledAt: '2090-04-10T14:00:00Z', result: { periodDate: '2090-02-01', value: 100.2, releasedAt: '2090-04-10T14:01:00Z' } }); assert.equal(r.updated, false); assert.notEqual(r.reason, 'already-recorded'); });
 await check('oldPeriodRevision', async () => { const r = await processFetchedRelease({ metricId: metric.id, scheduledAt: '2090-04-10T14:00:00Z', result: { periodDate: '2090-01-01', value: 101.3 } }); assert.equal(r.updated, false); });
 await check('noEarlyFetch', async () => { assert.equal(isWithinReleaseFetchWindow('2090-04-10T14:00:00Z', Date.parse('2090-04-10T13:59:59Z'), 0, 'UTC'), false); });
 await check('releaseInstantEligible', async () => { assert.equal(isWithinReleaseFetchWindow('2090-04-10T14:00:00Z', Date.parse('2090-04-10T14:00:00Z'), 0, 'UTC'), true); });
 simulated.push({ metricId: metric.id, checks, errors });
}
db.close();
const live = [];
let cursor = 0;
await Promise.all(Array.from({ length: 4 }, async () => {
 while (cursor < METRICS.length) {
  const metric = METRICS[cursor++];
  try {
   const response = await fetch(`http://127.0.0.1:3000/api/metrics/${metric.id}`, { signal: AbortSignal.timeout(45000) });
   const data = await response.json();
   const history = Array.isArray(data.history) ? data.history : [];
   live.push({ metricId: metric.id, status: response.status, points: history.length,
     availability: data.dataAvailability ?? null,
     latest: history.at(-1) ?? null, error: data.error ?? null,
     invalidPoints: history.filter((p: any) => !p.date || p.value == null || !Number.isFinite(p.value)).length });
  } catch(e) { live.push({ metricId: metric.id, error: String(e) }); }
 }
}));
// A transient local connection error is rechecked once and retained as retry
// evidence, rather than silently counted as a healthy first response.
const apiRetries = [];
for (const initial of live.filter(row => row.status !== 200 || row.error)) {
 try {
  const response = await fetch(`http://127.0.0.1:3000/api/metrics/${initial.metricId}`, { signal: AbortSignal.timeout(45000) });
  const data = await response.json();
  const history = Array.isArray(data.history) ? data.history : [];
  const retry = { metricId: initial.metricId, status: response.status, points: history.length,
   availability: data.dataAvailability ?? null, latest: history.at(-1) ?? null, error: data.error ?? null,
   invalidPoints: history.filter((p: any) => !p.date || p.value == null || !Number.isFinite(p.value)).length };
  apiRetries.push({ initial, retry });
  Object.assign(initial, retry);
 } catch(e) { apiRetries.push({ metricId: initial.metricId, retryError: String(e) }); }
}
const calendarResponse = await fetch('http://127.0.0.1:3000/api/economic-calendar');
const calendar = await calendarResponse.json();
const report = { checkedAt: new Date().toISOString(), simulated, live, apiRetries,
 calendar: { status: calendarResponse.status, today: calendar.today,
 events: calendar.allEvents, nextReleaseEvents: calendar.nextReleaseEvents },
 summary: { metrics: METRICS.length, simulationChecks: simulated.length * 8,
 simulationFailures: simulated.filter(r => r.errors.length),
 apiErrors: live.filter(r => r.status !== 200 || r.error),
 emptyHistory: live.filter(r => r.points === 0), invalidHistory: live.filter(r => r.invalidPoints),
 missingSchedules: (calendar.nextReleaseEvents ?? []).filter((e: any) => !e.scheduledDate && !['daily','hourly'].includes(e.scheduleType)) } };
fs.writeFileSync(`${root}/complete-dashboard.json`, JSON.stringify(report, null, 2));
console.log(JSON.stringify(report.summary, null, 2));
