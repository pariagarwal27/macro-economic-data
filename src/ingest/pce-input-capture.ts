import { createHash } from 'node:crypto';
import registry from '../catalog/pce-live-inputs.json';
import type { RawPoint } from './transforms';
import type { Client } from '@libsql/client';

const required = new Set(registry.seriesIds);

/** Capture official index precision before dashboard transforms/rounding. */
export async function capturePceBlsPoints(seriesId: string, points: RawPoint[], suppliedClient?: Client) {
  if (!required.has(seriesId) || !points.length || (process.env.NODE_TEST_CONTEXT && !suppliedClient)) return;
  const client = suppliedClient ?? (await import('../db')).getClient();
  await client.execute(`CREATE TABLE IF NOT EXISTS pce_input_snapshots (
    id INTEGER PRIMARY KEY, series_id TEXT NOT NULL, period TEXT NOT NULL,
    value REAL NOT NULL, seasonal TEXT NOT NULL, unit TEXT NOT NULL,
    provider TEXT NOT NULL, source_url TEXT NOT NULL, published_at TEXT,
    captured_at TEXT NOT NULL, capture_kind TEXT NOT NULL, payload_hash TEXT NOT NULL,
    UNIQUE(series_id,period,captured_at,payload_hash))`);
  await client.execute('CREATE INDEX IF NOT EXISTS pce_inputs_lookup ON pce_input_snapshots(series_id,period,id DESC)');
  const sid = `BLS:${seriesId}`;
  const seasonal = /^(CUSR|WPS)/.test(seriesId) ? 'SA' : 'NSA';
  const source = `https://data.bls.gov/timeseries/${seriesId}`;
  const now = new Date().toISOString();
  const statements = points.filter(p => Number.isFinite(p.value) && /^\d{4}-\d{2}-01$/.test(p.date)).map(point => ({
    sql: `INSERT INTO pce_input_snapshots(series_id,period,value,seasonal,unit,provider,source_url,published_at,captured_at,capture_kind,payload_hash)
      SELECT ?,?,?,?,'index','BLS',?,NULL,?,'dashboard-release-fetch',?
      WHERE NOT EXISTS (SELECT 1 FROM pce_input_snapshots WHERE id=(
        SELECT id FROM pce_input_snapshots WHERE series_id=? AND period=? ORDER BY id DESC LIMIT 1)
        AND value=? AND seasonal=? AND unit='index' AND provider='BLS' AND source_url=?)`,
    args: [sid, point.date, point.value, seasonal, source, now,
      createHash('sha256').update(JSON.stringify([sid, point.date, point.value, seasonal, source])).digest('hex'),
      sid, point.date, point.value, seasonal, source],
  }));
  for (let offset = 0; offset < statements.length; offset += 150) await client.batch(statements.slice(offset, offset + 150), 'write');
}
