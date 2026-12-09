import assert from 'node:assert/strict';
import test from 'node:test';
import { fetchUmichSentimentRelease } from './us-expectations';

test('Michigan preliminary page yields its dated headline sentiment value', async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response(`
    <h1>Preliminary Results for December 2026</h1>
    <table><tr><td>Index of Consumer Sentiment</td><td>55.7</td><td>51.5</td></tr></table>`,
    { status: 200, headers: { 'Content-Type': 'text/html' } });
  try {
    assert.deepEqual(await fetchUmichSentimentRelease(), [{
      date: '2026-12-01', value: 55.7, releaseStage: 'flash',
    }]);
  } finally {
    globalThis.fetch = originalFetch;
  }
});
