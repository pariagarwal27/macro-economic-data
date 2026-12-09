import assert from 'node:assert/strict';
import test from 'node:test';
import * as XLSX from 'xlsx';
import { fetchBoeDmpSeries, fetchBoeDmpWages } from './boe-dmp';
import { withFreshReleaseFetch } from './release-fetch-context.js';

function officialLayoutWorkbook() {
  const workbook = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(workbook, XLSX.utils.aoa_to_sheet([
    [null, 'Realised wage growth over the past year (%)', null, null, 'Expected wage growth over the next year (%)'],
    ['Survey date/reference period', 'Single month', '3 month average', null, 'Single month', '3 month average'],
    ['Oct-26', 3.8, 3.9, null, 3.4, 3.396],
  ]), 'Wage growth');
  XLSX.utils.book_append_sheet(workbook, XLSX.utils.aoa_to_sheet([
    [null, 'CPI inflation perceptions and expectations (%)'], [],
    [null, 'Current CPI inflation', null, '1-year ahead expectations', null, '3-year ahead expectations'],
    ['Survey date', 'Single month', '3 month average', 'Single month', '3 month average', 'Single month', '3 month average'],
    ['Oct-26', 3.214, 3.066, 3.435, 3.276, 2.749, 2.803],
  ]), 'CPI expectations');
  XLSX.utils.book_append_sheet(workbook, XLSX.utils.aoa_to_sheet([
    [null, 'Realised price growth', ...Array(10).fill(null), 'Expected price growth'], [],
    [null, 'Mean realised price growth', ...Array(10).fill(null), 'Mean expected price growth'],
    ['Survey date/reference period', 'Single month', '3 month average', ...Array(9).fill(null), 'Single month', '3 month average'],
    ['Oct-26', 3.5, 3.6, ...Array(9).fill(null), 3.9, 3.812],
  ]), 'Price growth');
  return XLSX.write(workbook, { type: 'buffer', bookType: 'xlsx' }) as Buffer;
}

test('an older workbook linked by a December placeholder cannot hide the November workbook', async t => {
  t.mock.timers.enable({ apis: ['Date'], now: Date.parse('2026-12-04T09:30:00Z') });
  const original = globalThis.fetch;
  const payload = officialLayoutWorkbook();
  let downloaded = '';
  globalThis.fetch = async input => {
    const url = String(input);
    if (url.endsWith('.xlsx')) { downloaded = url; return new Response(Uint8Array.from(payload).buffer); }
    const month = url.endsWith('/november-2026') ? 'november' : 'october';
    return new Response(`<a href="https://www.bankofengland.co.uk/monthly-dmp-data-${month}-2026.xlsx">Data</a>`);
  };
  try {
    await withFreshReleaseFetch(() => fetchBoeDmpWages('DMP_WAGE_EXPECTED_3M'));
    assert.equal(downloaded, 'https://www.bankofengland.co.uk/-/media/boe/files/decision-maker-panel-survey/2026/monthly-dmp-data-november-2026.xlsx');
  } finally { globalThis.fetch = original; }
});

test('December release discovers the official workbook on the November survey page', async () => {
  const original = globalThis.fetch;
  const now = new Date();
  const previous = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 1, 1));
  const month = previous.toLocaleString('en-US', { month: 'long', timeZone: 'UTC' }).toLowerCase();
  const page = `https://www.bankofengland.co.uk/decision-maker-panel/${previous.getUTCFullYear()}/${month}-${previous.getUTCFullYear()}`;
  const workbookUrl = 'https://www.bankofengland.co.uk/monthly-dmp-data-october-2026.xlsx';
  const payload = officialLayoutWorkbook();
  globalThis.fetch = async input => {
    if (String(input).endsWith('.xlsx')) return new Response(Uint8Array.from(payload).buffer);
    return new Response(String(input) === page ? `<a href="${workbookUrl}">Data</a>` : 'No workbook');
  };
  try {
    const points = await withFreshReleaseFetch(() => fetchBoeDmpWages('DMP_WAGE_EXPECTED_3M'));
    assert.equal(points.at(-1)?.date, '2026-10-01');
    assert.ok(Math.abs(points.at(-1)!.value - 3.4) < 0.1);
  } finally { globalThis.fetch = original; }
});

test('release retries bypass the warm DMP workbook', async () => {
  const original = globalThis.fetch;
  let downloads = 0;
  globalThis.fetch = async (input) => {
    if (String(input).endsWith('.xlsx')) {
      downloads++;
      const workbook = XLSX.utils.book_new();
      XLSX.utils.book_append_sheet(workbook, XLSX.utils.aoa_to_sheet([
        ['Realised wage growth over the past year (%)', null, null, null, 'Expected wage growth over the next year (%)'],
        ['Survey date/reference period', 'Single month', '3 month average', null, 'Single month', '3 month average'],
        ['Oct-26', 3.8, 3.9, null, 3.4, downloads === 1 ? 3.4 : 3.5],
      ]), 'Wage growth');
      return new Response(XLSX.write(workbook, { type: 'buffer', bookType: 'xlsx' }));
    }
    return new Response('<a href="https://www.bankofengland.co.uk/monthly-dmp-data-september-2026.xlsx">old</a><a href="https://www.bankofengland.co.uk/monthly-dmp-data-october-2026.xlsx">current</a>');
  };
  try {
    assert.equal((await withFreshReleaseFetch(() => fetchBoeDmpWages('DMP_WAGE_EXPECTED_3M'))).at(-1)?.value, 3.4);
    assert.equal((await withFreshReleaseFetch(() => fetchBoeDmpWages('DMP_WAGE_EXPECTED_3M'))).at(-1)?.value, 3.5);
    assert.equal((await fetchBoeDmpWages('DMP_WAGE_REALISED_3M')).at(-1)?.value, 3.9);
    assert.equal((await fetchBoeDmpWages('DMP_WAGE_EXPECTED_1M')).at(-1)?.value, 3.4);
    assert.equal((await fetchBoeDmpWages('DMP_WAGE_REALISED_1M')).at(-1)?.value, 3.8);
  } finally { globalThis.fetch = original; }
});

test('business release polling reads the exact own-price three-month average from the workbook', async () => {
  const original = globalThis.fetch;
  const requests: string[] = [];
  const workbook = XLSX.utils.book_new();
  const priceRows: unknown[][] = [['Price growth workbook'], ['Expected price growth'], [...Array(12).fill(null), 'Expected price growth'], []];
  priceRows[3] = ['Survey date/reference period', ...Array(11).fill(null), 'Single month', '3 month average'];
  priceRows.push(['Oct-26', ...Array(11).fill(null), 3.9, 3.812]);
  XLSX.utils.book_append_sheet(workbook, XLSX.utils.aoa_to_sheet(priceRows), 'Price growth');
  const payload = XLSX.write(workbook, {type:'buffer',bookType:'xlsx'});
  globalThis.fetch = async input => {
    requests.push(String(input));
    if (String(input).endsWith('.xlsx')) return new Response(payload);
    return new Response('<a href="https://www.bankofengland.co.uk/monthly-dmp-data-october-2026.xlsx">October workbook</a>');
  };
  try {
    const points = await withFreshReleaseFetch(() => fetchBoeDmpSeries('DMP_OWN_PRICE_EXPECTED_1Y'));
    assert.deepEqual(points, [{date: '2026-10-01', value: 3.812}]);
    assert.ok(requests.some(url => url.endsWith('.xlsx')));
  } finally { globalThis.fetch = original; }
});

test('CPI expectations select the labeled single-month horizon columns', async () => {
  const original = globalThis.fetch;
  const workbook = XLSX.utils.book_new();
  const rows: unknown[][] = [
    ['CPI expectations workbook'], ['Survey measures'],
    [null, 'Current CPI inflation', null, '1-year ahead expectations', null, '3-year ahead expectations'],
    ['Survey date', 'Single month', '3 month average', 'Single month', '3 month average', 'Single month', '3 month average'],
    ['Oct-26', 3.214, 3.066, 3.435, 3.276, 2.749, 2.803],
  ];
  XLSX.utils.book_append_sheet(workbook, XLSX.utils.aoa_to_sheet(rows), 'CPI expectations');
  const payload = XLSX.write(workbook, {type:'buffer',bookType:'xlsx'});
  globalThis.fetch = async input => String(input).endsWith('.xlsx')
    ? new Response(payload)
    : new Response('<a href="https://www.bankofengland.co.uk/monthly-dmp-data-october-2026.xlsx">October workbook</a>');
  try {
    const one = await withFreshReleaseFetch(() => fetchBoeDmpSeries('DMP_CPI_EXPECTED_1Y'));
    const three = await withFreshReleaseFetch(() => fetchBoeDmpSeries('DMP_CPI_EXPECTED_3Y'));
    assert.deepEqual(one, [{date:'2026-10-01',value:3.435}]);
    assert.deepEqual(three, [{date:'2026-10-01',value:2.749}]);
  } finally { globalThis.fetch = original; }
});

test('concurrent DMP release metrics share one fresh official workbook download', async () => {
  const original = globalThis.fetch;
  let downloads = 0;
  let partnerRequests = 0;
  const payload = officialLayoutWorkbook();
  globalThis.fetch = async input => {
    if (String(input).includes('decisionmakerpanel.co.uk')) partnerRequests++;
    if (String(input).endsWith('.xlsx')) {
      downloads++;
      return new Response(Uint8Array.from(payload).buffer);
    }
    return new Response('<a href="https://www.bankofengland.co.uk/monthly-dmp-data-october-2026.xlsx">Data</a>');
  };
  try {
    const results = await Promise.all([
      withFreshReleaseFetch(() => fetchBoeDmpWages('DMP_WAGE_EXPECTED_3M')),
      withFreshReleaseFetch(() => fetchBoeDmpSeries('DMP_CPI_EXPECTED_1Y')),
      withFreshReleaseFetch(() => fetchBoeDmpSeries('DMP_OWN_PRICE_EXPECTED_1Y')),
    ]);
    assert.deepEqual(results.map(points => points.at(-1)?.value), [3.396, 3.435, 3.812]);
    assert.equal(downloads, 1);
    assert.equal(partnerRequests, 0, 'a ready official workbook must not wait for partner archives');
  } finally { globalThis.fetch = original; }
});

test('all six DMP metrics retry October, persist November, and deduplicate a repeated release', async () => {
  // Exercise the production adapter and persistence with an isolated database.
  process.env.DATABASE_URL = 'file::memory:';
  delete process.env.DATABASE_AUTH_TOKEN;
  const { ensureSchema, seedCatalog } = await import('./pipeline');
  const { getClient } = await import('../db');
  const { fetchMetricFromOfficialSource } = await import('./source-adapter');
  const { processFetchedRelease } = await import('./release-processor');
  const ids = ['uk-dmp-wage-growth-3m', 'uk-dmp-wage-exp-1y-3m', 'uk-dmp-wage-exp-1y',
    'uk-dmp-inflation-exp-1y', 'uk-dmp-inflation-exp-3y', 'uk-dmp-own-price-exp-1y'];
  const original = globalThis.fetch;
  const oldPayload = officialLayoutWorkbook();
  const workbook = XLSX.read(oldPayload, { type: 'buffer' });
  for (const name of ['Wage growth', 'CPI expectations', 'Price growth']) {
    const sheet = workbook.Sheets[name]!;
    const rows = XLSX.utils.sheet_to_json<unknown[]>(sheet, { header: 1, defval: null });
    const october = rows.find(row => row[0] === 'Oct-26');
    assert.ok(october, name);
    // Unchanged values in a new month must still count as a new publication.
    XLSX.utils.sheet_add_aoa(sheet, [['Nov-26', ...october.slice(1)]], { origin: -1 });
  }
  const newPayload = XLSX.write(workbook, { type: 'buffer', bookType: 'xlsx' });
  let published = false;
  globalThis.fetch = async input => String(input).endsWith('.xlsx')
    ? new Response(published ? newPayload : oldPayload)
    : new Response('<a href="https://www.bankofengland.co.uk/monthly-dmp-data-october-2026.xlsx">Data</a>');
  const scheduledAt = '2026-12-04T09:30:00Z';
  try {
    await ensureSchema();
    await seedCatalog({ metricIds: ids, cleanupOrphans: false });
    for (const metricId of ids) {
      const result = await fetchMetricFromOfficialSource(metricId);
      assert.ok(result);
      assert.equal(result.periodDate, '2026-10-01');
      const dmpResult = { ...result, releaseStage: undefined };
      await processFetchedRelease({ metricId, result: dmpResult });
      const stale = await processFetchedRelease({ metricId, scheduledAt, result: dmpResult });
      assert.equal(stale.updated, false, metricId);
      assert.ok(stale.reason === 'no-new-release' || stale.reason === 'already-recorded', metricId);
      const premature = await getClient().execute("SELECT COUNT(*) AS n FROM releases WHERE period_date='2026-11-01'");
      assert.equal(premature.rows[0].n, 0, 'stale October values cannot become a November release');
    }
    published = true;
    for (const metricId of ids) {
      const result = await fetchMetricFromOfficialSource(metricId);
      assert.ok(result);
      assert.equal(result.periodDate, '2026-11-01', metricId);
      result.releasedAt = '2026-12-04T09:30:01Z';
      const dmpResult = { ...result, releaseStage: undefined };
      const saved = await processFetchedRelease({ metricId, scheduledAt, result: dmpResult });
      assert.equal(saved.updated, true, metricId);
      const repeat = await processFetchedRelease({ metricId, scheduledAt, result: dmpResult });
      assert.equal(repeat.reason, 'already-recorded', metricId);
      const stored = await getClient().execute({
        sql: 'SELECT prior_period_date FROM releases WHERE id=?', args: [saved.releaseId!],
      });
      assert.equal(stored.rows[0].prior_period_date, '2026-10-01', metricId);
    }
    const count = await getClient().execute("SELECT COUNT(*) AS n FROM releases WHERE period_date='2026-11-01'");
    assert.equal(count.rows[0].n, 6);
  } finally { globalThis.fetch = original; getClient().close(); }
});
