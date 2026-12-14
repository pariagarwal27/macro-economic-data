import test from 'node:test';
import assert from 'node:assert/strict';
import { createClient } from '@libsql/client';
import { capturePceBlsPoints } from './pce-input-capture';

test('dashboard release fetch captures original index precision before rounding and deduplicates repeats', async () => {
  const client = createClient({ url: ':memory:' });
  try {
    const points = [{ date: '2026-11-01', value: 123.456789123 }];
    await capturePceBlsPoints('PCU621111621111', points, client);
    await capturePceBlsPoints('PCU621111621111', points, client);
    const result = await client.execute('SELECT * FROM pce_input_snapshots');
    assert.equal(result.rows.length, 1);
    assert.equal(result.rows[0].value, 123.456789123);
    assert.equal(result.rows[0].seasonal, 'NSA');
    assert.equal(result.rows[0].series_id, 'BLS:PCU621111621111');
    assert.equal(result.rows[0].capture_kind, 'dashboard-release-fetch');
    assert.equal(result.rows[0].published_at, null);
  } finally { client.close(); }
});
