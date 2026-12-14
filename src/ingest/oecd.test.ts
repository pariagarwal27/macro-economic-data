import assert from 'node:assert/strict';
import test from 'node:test';
import https from 'node:https';
import { EventEmitter } from 'node:events';
import { Readable } from 'node:stream';
import { fetchOecdSeries, OECD_UK_SERIES, parseOecdCsv } from './oecd';
import { withFreshReleaseFetch } from './release-fetch-context.js';

const header = 'DATAFLOW,REF_AREA,FREQ,MEASURE,UNIT_MEASURE,ACTIVITY,ADJUSTMENT,TRANSFORMATION,TIME_HORIZ,METHODOLOGY,TIME_PERIOD,OBS_VALUE,OBS_STATUS,UNIT_MULT,DECIMALS,BASE_PER';
const row = (measure: string, period: string, value: string, extra: Partial<Record<string, string>> = {}) => {
  const fields = ['OECD.SDD.STES:DSD_STES@DF_CLI(4.1)', 'GBR', 'M', measure, 'IX', '_Z', 'AA', 'IX', '_Z', 'H', period, value, 'A', '0', '2', ''];
  for (const [key, val] of Object.entries(extra)) if (val !== undefined) fields[header.split(',').indexOf(key)] = val;
  return fields.map(field => `"${field.replaceAll('"', '""')}"`).join(',');
};

test('OECD CSV selects the exact UK amplitude-adjusted monthly index and preserves precision', () => {
  const csv = '\uFEFF' + [header,
    row('LI', '2026-11', '101.2677'), row('LI', '2026-10', '101.2477'),
    row('BCICP', '2026-11', '101.8'), row('LI', '2026-09', '999', { REF_AREA: 'USA' }),
    row('LI', '2026-09', '999', { ADJUSTMENT: 'SA' }), row('LI', '2026-09', '999', { TRANSFORMATION: 'GY' }),
    row('LI', '2026-09', '999', { METHODOLOGY: 'N' }), row('LI', '2026-09', '999', { UNIT_MULT: '3' }),
    row('LI', '2026-09', '..', { OBS_STATUS: 'M' }), row('LI', '2026-13', '999'),
  ].join('\r\r\n');
  assert.deepEqual(parseOecdCsv(csv, OECD_UK_SERIES['uk-cli']), [
    { date: '2026-10-01', value: 101.2477 }, { date: '2026-11-01', value: 101.2677 },
  ]);
  assert.deepEqual(parseOecdCsv(csv, OECD_UK_SERIES['uk-business-confidence']), [{ date: '2026-11-01', value: 101.8 }]);
});

test('OECD parser rejects ambiguous duplicate values, wrong schemas and unrelated data', () => {
  assert.throws(() => parseOecdCsv([header, row('LI', '2026-11', '100'), row('LI', '2026-11', '101')].join('\n'), OECD_UK_SERIES['uk-cli']), /conflicting/i);
  assert.throws(() => parseOecdCsv('<html>blocked</html>', OECD_UK_SERIES['uk-cli']), /columns|schema/i);
  assert.throws(() => parseOecdCsv([header, row('BCICP', '2026-11', '101')].join('\n'), OECD_UK_SERIES['uk-cli']), /no observations/i);
});

test('OECD fetch requests the official current SDMX flow and returns observed months only', async t => {
  const original = globalThis.fetch;
  let requested = '';
  globalThis.fetch = async (input, init) => {
    requested = String(input);
    assert.equal(new Headers(init?.headers).get('Accept'), 'text/csv');
    return new Response([header, row('BCICP', '2026-11', '101.6131')].join('\n'));
  };
  try {
    assert.deepEqual(await fetchOecdSeries(OECD_UK_SERIES['uk-business-confidence'], { observationStart: '2000-01-01' }), [{ date: '2026-11-01', value: 101.6131 }]);
    const url = new URL(requested);
    assert.equal(url.origin, 'https://sdmx.oecd.org');
    assert.equal(url.pathname, '/public/rest/v1/data/OECD.SDD.STES,DSD_STES@DF_CLI,4.1/GBR.M.BCICP.IX._Z.AA.IX._Z.H');
    assert.equal(url.searchParams.get('startPeriod'), '2000-01');
    assert.equal(url.searchParams.get('format'), 'csvfile');
    globalThis.fetch = async () => new Response('', { status: 503 });
    t.mock.method(https, 'get', (_url: unknown, _opts: unknown, callback: (response: unknown) => void) => {
      const response = Object.assign(Readable.from(['Unavailable']), { statusCode: 503 });
      queueMicrotask(() => callback(response));
      return Object.assign(new EventEmitter(), { setTimeout() {}, destroy() {} });
    });
    await assert.rejects(fetchOecdSeries(OECD_UK_SERIES['uk-cli']), /503/);
  } finally { globalThis.fetch = original; }
});

test('OECD falls back to native HTTPS when fetch transport receives server errors', async t => {
  const original = globalThis.fetch;
  globalThis.fetch = async () => new Response('Internal server error', { status: 500 });
  t.mock.method(https, 'get', (url: string, _opts: unknown, callback: (response: unknown) => void) => {
    assert.match(url, /^https:\/\/sdmx\.oecd\.org\/public\/rest\/v1\/data\//);
    const response = Object.assign(Readable.from([[header, row('LI', '2026-11', '101.1859')].join('\n')]), { statusCode: 200 });
    queueMicrotask(() => callback(response));
    return Object.assign(new EventEmitter(), { setTimeout() {}, destroy() {} });
  });
  try {
    assert.deepEqual(await fetchOecdSeries(OECD_UK_SERIES['uk-cli']), [{ date: '2026-11-01', value: 101.1859 }]);
  } finally { globalThis.fetch = original; }
});

test('OECD release accepts current native HTTPS data without waiting for a stalled fetch transport', async t => {
  const original = globalThis.fetch;
  let cancelled = false;
  globalThis.fetch = async (_url, init) => new Promise<Response>((_, reject) => {
    init?.signal?.addEventListener('abort', () => { cancelled = true; reject(Error('cancelled')); });
  });
  t.mock.method(https, 'get', (_url: string, options: { signal: AbortSignal }, callback: (response: unknown) => void) => {
    assert.ok(options.signal);
    const response = Object.assign(Readable.from([[header, row('LI', '2026-11', '101.1859')].join('\n')]), { statusCode: 200 });
    queueMicrotask(() => callback(response));
    return Object.assign(new EventEmitter(), { setTimeout() {}, destroy() {} });
  });
  try {
    assert.deepEqual(await withFreshReleaseFetch(() => fetchOecdSeries(OECD_UK_SERIES['uk-cli']),
      { expectedPeriodDate: '2026-11-01' }), [{ date: '2026-11-01', value: 101.1859 }]);
    assert.equal(cancelled, true);
  } finally { globalThis.fetch = original; }
});
