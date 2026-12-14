import assert from 'node:assert/strict';
import test from 'node:test';

process.env.DATABASE_URL = 'file::memory:';
delete process.env.DATABASE_AUTH_TOKEN;

test('newer observations cannot borrow dates, consensus or prior values from older releases', async () => {
  const { ensureSchema, seedCatalog } = await import('../ingest/pipeline');
  const { getClient } = await import('../db');
  const { getSeriesHistory, getSeriesHistories, getDashboardData } = await import('./dashboard');
  await ensureSchema();
  await seedCatalog({ metricIds: ['uk-business-confidence'], cleanupOrphans: false });
  const db = getClient();
  await db.execute("INSERT INTO metric_period_values(metric_id,reference_period,final_revision_value) VALUES('uk-business-confidence','2026-11-01',102.4)");
  await db.execute("INSERT INTO releases(metric_id,period_date,released_at,value,expected_value,prior_period_value,prior_period_date,notes) VALUES('uk-business-confidence','2026-08-01','2026-09-17',-20,-21,-22.7,'2026-07-01','investing calendar: old release')");
  for (const result of [await getSeriesHistory('uk-business-confidence'), (await getSeriesHistories(['uk-business-confidence']))['uk-business-confidence']]) {
    assert.ok(result);
    assert.equal(result.history.at(-1)?.value, 102.4);
    assert.equal(result.displayReleasedAt, null);
    assert.equal(result.expectedValue, null);
    assert.equal(result.priorPeriodValue, null);
    assert.equal(result.priorPeriodDate, null);
    assert.equal(result.surprise, null);
    assert.equal(result.releases.length, 1, 'retain historical release list');
    assert.equal(result.releases[0].periodDate, '2026-08-01');
  }
  const card = (await getDashboardData()).cards.find(row => row.id === 'uk-business-confidence');
  assert.equal(card?.displayReleasedAt, null);
  assert.equal(card?.expectedValue, null);
  assert.equal(card?.priorPeriodValue, null);
  assert.equal(card?.periodLabel, '2026-11-01');
  await db.execute("INSERT INTO releases(metric_id,period_date,released_at,value,expected_value,prior_period_value,prior_period_date,notes) VALUES('uk-business-confidence','2026-11-01','2026-12-07',102.4,102,101.6,'2026-10-01','Official OECD')");
  const matched = await getSeriesHistory('uk-business-confidence');
  assert.equal(matched?.displayReleasedAt, '2026-12-07');
  assert.equal(matched?.expectedValue, 102);
  assert.equal(matched?.priorPeriodValue, 101.6);
  assert.equal(matched?.priorPeriodDate, '2026-10-01');
  assert.equal(matched?.releases.length, 2);
});
