import assert from 'node:assert/strict';
import test from 'node:test';
import * as XLSX from 'xlsx';
import { fetchAtlantaStickyCpi } from './atlanta-sticky-cpi';
import { withFreshReleaseFetch } from './release-fetch-context.js';

test('Atlanta CPI discovers the publisher current sticky-price.xlsx download name', async () => {
  const original = globalThis.fetch;
  const book = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(book, XLSX.utils.aoa_to_sheet([
    ['Date', 'Sticky CPI 12-month', 'Core Sticky CPI 12-month', 'Flexible CPI 12-month'],
    ['2026-11-01', 3.2, 3.2, 5],
  ]), 'Data');
  globalThis.fetch = async url => String(url).includes('.xlsx')
    ? new Response(XLSX.write(book, { type: 'buffer', bookType: 'xlsx' }))
    : new Response('<a href="/-/media/Project/Atlanta/FRBA/Documents/research-and-data/data/sticky-price/sticky-price.xlsx">Download the data</a>');
  try {
    assert.deepEqual(await withFreshReleaseFetch(() => fetchAtlantaStickyCpi('us-sticky-cpi')),
      [{ date: '2026-11-01', value: 3.2 }]);
  } finally { globalThis.fetch = original; }
});
