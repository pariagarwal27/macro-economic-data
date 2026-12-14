import assert from 'node:assert/strict';
import test from 'node:test';
import { fetchMetricFromOfficialSource } from './source-adapter';

test('vacancy release accepts the official dimension and quarterly reference period', async () => {
  const original = globalThis.fetch;
  globalThis.fetch = async input => {
    const url = new URL(String(input));
    assert.equal(url.searchParams.get('nace_r2_1'), 'B-T');
    assert.equal(url.searchParams.has('nace_r21'), false);
    return new Response(JSON.stringify({ id:['time'],size:[1],dimension:{time:{category:{index:{'2026-Q3':0}}}},value:{'0':2.1} }));
  };
  try {
    const result = await fetchMetricFromOfficialSource('ea-job-vacancies');
    assert.equal(result?.periodDate,'2026-07-01');
    assert.equal(result?.value,2.1);
  } finally { globalThis.fetch = original; }
});

test('ECB monthly publication dates survive the common transform and blank cells are excluded', async () => {
  const original = globalThis.fetch;
  globalThis.fetch = async () => new Response('TIME_PERIOD,OBS_VALUE\n2026-10,3.1\n2026-11,3.2\n2026-12,\n');
  try {
    const result = await fetchMetricFromOfficialSource('ea-wage-tracker');
    assert.equal(result?.periodDate,'2026-11-01');
    assert.equal(result?.value,3.2);
  } finally { globalThis.fetch = original; }
});

test('SPF release fetch reads the newest round without fetching older archive pages', async () => {
  const original = globalThis.fetch;
  const urls: string[] = [];
  globalThis.fetch = async input => {
    const url = String(input); urls.push(url);
    if (url.endsWith('.xlsx')) return new Response('', {status:404});
    return new Response(url.includes('all_data')
      ? '<a href="table_3_2026q3.en.html">Old</a><a href="table_3_2026q4.en.html">Latest</a>'
      : '<table><tr><th>Survey horizon</th><th>2026</th><th>Longer term</th></tr><tr><td>HICP inflation</td></tr><tr><td>SPF Q4 2026</td><td>2.7</td><td>2.0</td></tr></table>');
  };
  try {
    const result = await fetchMetricFromOfficialSource('ea-spf-hicp-target-2026');
    assert.equal(result?.periodDate,'2026-10-01');
    assert.equal(result?.value,2.7);
    assert.equal(urls.length,4);
    assert.equal(urls.some(url=>url.includes('2026q3')),false);
  } finally { globalThis.fetch = original; }
});
