import assert from 'node:assert/strict';
import test from 'node:test';
process.env.DATABASE_URL = 'file::memory:';
delete process.env.DATABASE_AUTH_TOKEN;

test('empty unpublished counts and licensed quotes explain why values are unavailable', async () => {
  const { ensureSchema, seedCatalog } = await import('../../../ingest/pipeline.ts');
  const { GET } = await import('./[id]/route.ts');
  const { NextRequest } = await import('next/server');
  await ensureSchema();
  await seedCatalog({ metricIds: ['ea-vacant-posts', 'ea-inflation-comp-1y'], cleanupOrphans: false });
  for (const [id, expected] of [['ea-vacant-posts', 'not-published'], ['ea-inflation-comp-1y', 'requires-licensed-source']]) {
    const response = await GET(new NextRequest(`http://localhost/api/metrics/${id}`), { params: Promise.resolve({ id }) });
    assert.equal(response.status, 200);
    const data = await response.json();
    assert.equal(data.dataAvailability?.status, expected);
    assert.equal(data.history.length, 0, 'missing values must not be filled with zero or a different measure');
  }
});
