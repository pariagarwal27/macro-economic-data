import assert from 'node:assert/strict';
import test from 'node:test';
import { createClient } from '@libsql/client';
import { readPceForecast } from './pce-forecast';

test('completed forecasts remain retrievable after the active reference month advances', async () => {
  const client = createClient({ url: ':memory:' });
  try {
    await client.executeMultiple(`
      CREATE TABLE pce_forecast_status(id INTEGER,status_json TEXT);
      CREATE TABLE pce_forecast_runs(id INTEGER,target_month TEXT,model_id TEXT,model_hash TEXT,input_hash TEXT,created_at TEXT,release_at TEXT,result_json TEXT,inputs_json TEXT);
      CREATE TABLE pce_forecast_outcomes(run_id INTEGER,outcome_json TEXT);
    `);
    await client.execute({ sql: 'INSERT INTO pce_forecast_status VALUES(1,?)', args: [JSON.stringify({ targetMonth: '2026-12-01', state: 'waiting' })] });
    await client.execute({ sql: 'INSERT INTO pce_forecast_runs VALUES(1,?,?,?,?,?,?,?,?)', args: ['2026-11-01','model','code','inputs','2026-12-15T14:00:00Z','2026-12-23T13:30:00Z',JSON.stringify({ readiness: { complete: 214, total: 214 }, forecasts: { headline: { printedMom: 0.2 } } }), '[]'] });
    await client.execute({ sql: 'INSERT INTO pce_forecast_outcomes VALUES(1,?)', args: [JSON.stringify({ headline: { printedMom: 0.2, exactMatch: true } })] });
    const current = await readPceForecast(undefined, client);
    assert.equal(current.run, null);
    const archived = await readPceForecast(1, client);
    assert.equal(archived.run?.id, 1);
    assert.equal(archived.status.targetMonth, '2026-11-01');
    assert.equal(archived.status.state, 'evaluated');
    assert.equal(archived.run?.outcome.headline.exactMatch, true);
    await client.execute({ sql: 'UPDATE pce_forecast_status SET status_json=?', args: [JSON.stringify({ targetMonth: null, state: 'waiting-for-next-release' })] });
    assert.equal((await readPceForecast(undefined, client)).run?.id, 1);
  } finally { client.close(); }
});
