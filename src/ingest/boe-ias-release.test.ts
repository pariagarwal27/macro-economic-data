import assert from 'node:assert/strict';
import test from 'node:test';
import { fetchBoeInflationExpectations } from './boe-inflation-attitudes';
import { withFreshReleaseFetch } from './release-fetch-context.js';

test('scheduled BoE survey checks request the current release directly without crawling old vintages', async () => {
  const original = globalThis.fetch;
  const requests: string[] = [];
  globalThis.fetch = async url => {
    requests.push(String(url));
    if (String(url).includes('sitemap')) return new Response('', { status: 403 });
    return new Response('<title>Inflation Attitudes Survey November 2026</title><p>Question 2a median answer 3.5%</p>');
  };
  try {
    assert.deepEqual(await withFreshReleaseFetch(() => fetchBoeInflationExpectations('1y'),
      { scheduledAt: '2026-12-11T09:30:00Z' }), [{ date: '2026-11-01', value: 3.5 }]);
    assert.deepEqual(requests, ['https://www.bankofengland.co.uk/inflation-attitudes-survey/2026/november-2026']);
  } finally { globalThis.fetch = original; }
});
