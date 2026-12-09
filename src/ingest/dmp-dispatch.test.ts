import assert from 'node:assert/strict';
import test from 'node:test';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { createClient } from '@libsql/client';
import * as XLSX from 'xlsx';

test('DMP dispatch waits for the exact survey month despite changed old values or a later survey', async t => {
  const directory = await mkdtemp(path.join(tmpdir(), 'dmp-dispatch-'));
  const calendarPath = path.join(directory, 'calendar.db');
  process.env.DATABASE_URL = 'file::memory:';
  delete process.env.DATABASE_AUTH_TOKEN;
  process.env.CALENDAR_DB_PATH = calendarPath;
  const calendar = createClient({ url: pathToFileURL(calendarPath).href });
  const original = globalThis.fetch;
  let sourcePeriod = 'Oct-26';
  t.mock.timers.enable({ apis: ['Date'], now: Date.parse('2026-12-04T09:30:00Z') });
  globalThis.fetch = async input => {
    if (!String(input).endsWith('.xlsx')) return new Response('<a href="https://www.bankofengland.co.uk/monthly-dmp-data-november-2026.xlsx">Data</a>');
    const workbook = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(workbook, XLSX.utils.aoa_to_sheet([
      [null, 'Realised wage growth over the past year (%)', null, null, 'Expected wage growth over the next year (%)'],
      ['Survey date/reference period', 'Single month', '3 month average', null, 'Single month', '3 month average'],
      [sourcePeriod, 3.8, 3.9, null, 3.4, 3.396],
    ]), 'Wage growth');
    return new Response(XLSX.write(workbook, { type: 'buffer', bookType: 'xlsx' }));
  };
  const { ensureSchema, seedCatalog } = await import('./pipeline');
  const { getClient } = await import('../db');
  try {
    await calendar.execute('CREATE TABLE calendar(metric_id TEXT,metric TEXT,source TEXT,family TEXT,next_release_date TEXT,next_release_at TEXT,status TEXT,official_source TEXT,official_evidence TEXT,updated_at TEXT)');
    await calendar.execute("INSERT INTO calendar VALUES('uk-dmp-wage-exp-1y','DMP wages','BoE','DMP','2026-12-04','2026-12-04T09:30:00Z','success','https://www.bankofengland.co.uk/decision-maker-panel/2026/november-2026',NULL,NULL)");
    await ensureSchema();
    await seedCatalog({ metricIds: ['uk-dmp-wage-exp-1y'], cleanupOrphans: false });
    await getClient().execute("INSERT INTO observations(metric_id,date,value,raw_value,is_latest) VALUES('uk-dmp-wage-exp-1y','2026-10-01',3.4,3.4,1)");
    const { dispatchDueReleases } = await import('./release-dispatcher');
    const run = () => dispatchDueReleases({ metricIds: ['uk-dmp-wage-exp-1y'], retryForMs: 0 });
    for (const period of ['Oct-26', 'Dec-26']) {
      sourcePeriod = period;
      const result = await run();
      assert.equal(result.attempted, 1);
      const releases = await getClient().execute('SELECT COUNT(*) AS n FROM releases');
      assert.equal(releases.rows[0].n, 0, `${period} must not complete the November release`);
      t.mock.timers.setTime(Date.now() + 1000);
    }
    sourcePeriod = 'Nov-26';
    await run();
    const releases = await getClient().execute('SELECT period_date,value,prior_period_date FROM releases');
    assert.deepEqual(releases.rows, [{ period_date: '2026-11-01', value: 3.396, prior_period_date: '2026-10-01' }]);
    const state = await getClient().execute("SELECT status FROM release_poll_state WHERE metric_id='uk-dmp-wage-exp-1y'");
    assert.equal(state.rows[0].status, 'processed');
  } finally {
    globalThis.fetch = original;
    calendar.close();
    getClient().close();
    assert.equal(path.dirname(path.resolve(directory)), path.resolve(tmpdir()));
    await rm(directory, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  }
});
