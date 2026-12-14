import assert from 'node:assert/strict';
import test from 'node:test';

process.env.DATABASE_URL = 'file::memory:';
delete process.env.DATABASE_AUTH_TOKEN;

test('repeat fetches respect database precision without creating publications', async () => {
  const { ensureSchema, seedCatalog } = await import('./pipeline.ts');
  const { getClient } = await import('../db/index.ts');
  const { persistRelease } = await import('./db-writer.ts');
  const { processFetchedRelease } = await import('./release-processor.ts');
  await ensureSchema();
  const metricId = 'us-sticky-cpi';
  await seedCatalog({ metricIds: [metricId], cleanupOrphans: false });
  const db = getClient();
  // Reproduce the installed production rounding policy, not a mocked writer.
  for (const table of ['observations', 'releases']) {
    await db.execute(`CREATE TRIGGER one_decimal_${table}_insert AFTER INSERT ON ${table}
      BEGIN UPDATE ${table} SET value=round(NEW.value,1) WHERE id=NEW.id; END`);
  }
  const input = { metricId, periodDate: '2026-10-01', value: 3.0944, releasedAt: '2026-11-10T16:00:00Z' };
  const initial = await persistRelease(input);
  assert.equal(initial.updated, true);
  const repeated = await persistRelease({ ...input, releasedAt: '2026-12-09T20:00:00Z' });
  assert.equal(repeated.updated, false, 'rounding must not turn identical source data into a revision');
  assert.equal(repeated.releaseId, initial.releaseId);
  const processed = await processFetchedRelease({ metricId, result: { ...input, releasedAt: '2026-12-09T21:00:00Z' } });
  assert.equal(processed.updated, false);
  assert.equal(processed.reason, 'no-new-release');
  assert.equal((await db.execute('SELECT count(*) AS n FROM releases WHERE metric_id=?', [metricId])).rows[0].n, 1);
  // A genuine revision and an unchanged reading for a NEW month are publications.
  assert.equal((await persistRelease({ ...input, value: 3.2, releasedAt: '2026-11-11T16:00:00Z' })).updated, true);
  assert.equal((await persistRelease({ ...input, periodDate: '2026-11-01', value: 3.2, releasedAt: '2026-12-10T16:00:00Z' })).updated, true);
});

test('scheduled Fed releases reject old periods even with changed values or no stored history', async () => {
  const { seedCatalog } = await import('./pipeline.ts');
  const { getClient } = await import('../db/index.ts');
  const { processFetchedRelease } = await import('./release-processor.ts');
  const ids = ['us-cleveland-median-cpi', 'us-cleveland-trimmed-cpi', 'us-cleveland-exp-inf-1y'];
  await seedCatalog({ metricIds: ids, cleanupOrphans: false });
  for (const metricId of ids) {
    const result = await processFetchedRelease({ metricId, scheduledAt: '2026-12-10',
      result: { periodDate: metricId.includes('exp-inf') ? '2026-11-01' : '2026-10-01', value: 2.876,
        releasedAt: '2026-12-10T05:00:00Z' } });
    assert.equal(result.updated, false, `${metricId}: old periods cannot confirm a scheduled publication`);
    assert.equal(result.reason, 'unexpected-release-period');
  }
  assert.equal((await getClient().execute("SELECT count(*) AS n FROM releases WHERE metric_id LIKE 'us-cleveland%'")).rows[0].n, 0);
});

test('historical snapshot refreshes preserve timestamps for unchanged rounded observations', async () => {
  const { persistPublishedRevisions } = await import('./published-revisions.ts');
  const { getClient } = await import('../db/index.ts');
  const db = getClient();
  const before = (await db.execute("SELECT released_at FROM observations WHERE metric_id='us-sticky-cpi' AND date='2026-11-01' AND is_latest=1")).rows[0].released_at;
  await persistPublishedRevisions('us-sticky-cpi', [{ date: '2026-11-01', value: 3.1944 }], '2026-12-11T16:00:00Z');
  const after = (await db.execute("SELECT released_at FROM observations WHERE metric_id='us-sticky-cpi' AND date='2026-11-01' AND is_latest=1")).rows[0].released_at;
  assert.equal(after, before, 're-fetching the same rounded observation must not refresh its publication timestamp');
});

test('routine refresh preserves prior publications and revisions rather than rewriting history', async () => {
  const { writeReleaseRow } = await import('./pipeline.ts');
  const { METRICS } = await import('../catalog/metrics.ts');
  const { getClient } = await import('../db/index.ts');
  const db = getClient();
  const metric = METRICS.find(metric => metric.id === 'us-sticky-cpi');
  const before = (await db.execute("SELECT id,value,released_at FROM releases WHERE metric_id='us-sticky-cpi' ORDER BY id")).rows;
  await writeReleaseRow(metric, [{ date: '2026-10-01', value: 3.1944, rawValue: 3.1944 }], 'Live Atlanta Fed Sticky-Price CPI official workbook');
  assert.deepEqual((await db.execute("SELECT id,value,released_at FROM releases WHERE metric_id='us-sticky-cpi' ORDER BY id")).rows,
    before, 'a repeat refresh must neither rewrite the first publication nor delete revisions');
});

test('a first fetch of a stale DMP month cannot complete a later scheduled release', async () => {
  const { seedCatalog } = await import('./pipeline.ts');
  const { processFetchedRelease } = await import('./release-processor.ts');
  const metricId = 'uk-dmp-wage-growth-3m';
  await seedCatalog({ metricIds: [metricId], cleanupOrphans: false });
  const input = { metricId, result: { periodDate: '2026-10-01', value: 3, releasedAt: '2026-12-09T20:00:00Z' } };
  await processFetchedRelease(input);
  const stale = await processFetchedRelease({ ...input, scheduledAt: '2026-12-04T09:30:00Z' });
  assert.equal(stale.reason, 'unexpected-release-period');
  assert.equal(stale.updated, false);
});

test('an observation-only baseline suppresses repeat downloads but preserves a real revision', async () => {
  const { seedCatalog, writeReleaseRow } = await import('./pipeline.ts');
  const { METRICS } = await import('../catalog/metrics.ts');
  const { getClient } = await import('../db/index.ts');
  const metricId = 'us-flexible-cpi';
  await seedCatalog({ metricIds: [metricId], cleanupOrphans: false });
  const db = getClient();
  const metric = METRICS.find(metric => metric.id === metricId);
  await db.execute({ sql: 'INSERT INTO observations(metric_id,date,value,is_latest) VALUES(?,?,?,1)', args: [metricId, '2026-10-01', 3.1] });
  await writeReleaseRow(metric, [{ date: '2026-10-01', value: 3.0944, rawValue: 3.0944 }], 'Live official workbook');
  assert.equal((await db.execute('SELECT count(*) AS n FROM releases WHERE metric_id=?', [metricId])).rows[0].n, 0);
  await writeReleaseRow(metric, [{ date: '2026-10-01', value: 3.2, rawValue: 3.2 }], 'Live official workbook');
  const saved = (await db.execute('SELECT value,notes FROM releases WHERE metric_id=?', [metricId])).rows;
  assert.equal(saved.length, 1, 'a revised historical baseline is a real revision');
  assert.equal(saved[0].value, 3.2);
  assert.ok(!saved[0].notes.includes('[first-publication]'));
});
