import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseCitiYouGovRelease, fetchCitiYouGovLatest } from './citi-yougov';

const url = 'https://live.euronext.com/en/financial-news/test-citiyougov-inflation';
const article = (date = '2026-11-30T12:54:15Z', month = 'November') => `
<h1>UK inflation expectations, Citi/YouGov survey shows</h1>
<time datetime="${date}"></time><div class="field--name-body">
<p>LONDON (Reuters) - Citi and YouGov published their survey.</p>
<p>Expectations for inflation in five or more years' time rose to 4.2% in ${month} from 4.0% in October.</p>
<p>Year-ahead expectations increased to 4.3% in ${month} from October's 4.2%.</p></div>`;

test('November survey values and publisher timestamp do not become fetch date or prior readings', () => {
  const result = parseCitiYouGovRelease(article(), url);
  assert.equal(result.periodDate, '2026-11-01');
  assert.equal(result.releasedAt, '2026-11-30T12:54:15.000Z');
  assert.equal(result.oneYear, 4.3);
  assert.equal(result.longTerm, 4.2);
});

test('reference month handles December survey published in January', () => {
  assert.equal(parseCitiYouGovRelease(article('2027-01-12T15:16:00Z', 'December'), url).periodDate, '2026-12-01');
});

test('rejects missing publication time, unrelated polls, and missing horizon', () => {
  assert.throws(() => parseCitiYouGovRelease(article().replace(/<time.*?<\/time>/, ''), url));
  assert.throws(() => parseCitiYouGovRelease(article().replaceAll(/Citi|YouGov/gi, 'Other'), url));
  assert.throws(() => parseCitiYouGovRelease(article().replace('Year-ahead expectations', 'Other measure'), url));
});

test('discovers new releases and returns publication metadata for both horizons', async () => {
  const fetcher = async (input: string | URL | Request) => new Response(String(input).includes('/test-citiyougov')
    ? article('2099-11-27T11:05:00Z')
    : `<a href="${url}">Citi/YouGov inflation expectations</a>`, { status: 200 });
  const short = await fetchCitiYouGovLatest('uk-citi-yougov-inflation-exp-1y', fetcher as typeof fetch);
  const long = await fetchCitiYouGovLatest('uk-citi-yougov-inflation-exp-5-10y', fetcher as typeof fetch);
  assert.equal(short.value, 4.3);
  assert.equal(long.value, 4.2);
  assert.equal(short.periodDate, '2099-11-01');
  assert.equal(short.releasedAt, '2099-11-27T11:05:00.000Z');
  assert.equal(short.supportingDocUrl, url);
});

test('application source routing uses Citi/YouGov and retains publication metadata', async () => {
  const original = globalThis.fetch;
  globalThis.fetch = async input => {
    assert.ok(!String(input).includes('bankofengland'), 'a quarterly workbook cannot supply the latest survey');
    if (String(input) === 'https://live.euronext.com/en/financial-news') {
      return new Response(`<a href="${url}">Citi/YouGov inflation expectations</a>`, { status: 200 });
    }
    return new Response(String(input).includes('/financial-news/') ? article() : '', { status: 200 });
  };
  try {
    const { fetchMetricFromOfficialSource } = await import('./source-adapter');
    const { getSourceConfig, getActiveLiveSource } = await import('./source-registry');
    const { formatLiveSourceLabel } = await import('../lib/live-source-label');
    assert.equal(getSourceConfig('uk-citi-yougov-inflation-exp-1y')?.source, 'citi_yougov');
    assert.equal(getActiveLiveSource('uk-citi-yougov-inflation-exp-1y'), 'citi_yougov');
    assert.equal(formatLiveSourceLabel(getActiveLiveSource('uk-citi-yougov-inflation-exp-1y')), 'Citi/YouGov (Reuters)');
    const result = await fetchMetricFromOfficialSource('uk-citi-yougov-inflation-exp-1y');
    assert.equal(result?.value, 4.3);
    assert.equal(result?.periodDate, '2026-11-01');
    assert.equal(result?.releasedAt, '2026-11-30T12:54:15.000Z');
    assert.ok(result?.supportingDocUrl?.includes('euronext'));
  } finally { globalThis.fetch = original; }
});

test('news discovery recovers a future release after it has left the front page', async () => {
  const futureUrl = 'https://live.euronext.com/en/financial-news/uk-inflation-expectations-rise-december-citiyougov-survey-shows';
  const fetcher = async (input: string | URL | Request) => {
    if (String(input).includes('news.google.com')) return new Response(`<rss><channel><item>
      <title>UK inflation expectations rise in December, Citi/YouGov survey shows - Euronext Markets: Real-time Stock Market Data | live</title>
      </item></channel></rss>`);
    if (String(input) === futureUrl) return new Response(article('2099-12-30T12:00:00Z', 'December'));
    return new Response('', { status: 404 });
  };
  const result = await fetchCitiYouGovLatest('uk-citi-yougov-inflation-exp-1y', fetcher as typeof fetch);
  assert.equal(result.periodDate, '2099-12-01');
  assert.equal(result.supportingDocUrl, futureUrl);
});

test('live discovery fails closed instead of reusing the November archive', async () => {
  const requested: string[] = [];
  const fetcher = async (input: string | URL | Request) => {
    const requestUrl = String(input);
    requested.push(requestUrl);
    if (requestUrl === 'https://live.euronext.com/en/financial-news' || requestUrl.startsWith('https://news.google.com/')) {
      return new Response('', { status: 200 });
    }
    return new Response('', { status: 404 });
  };
  await assert.rejects(fetchCitiYouGovLatest('uk-citi-yougov-inflation-exp-1y', fetcher as typeof fetch), /release unavailable/);
  assert.ok(!requested.some(requestUrl => /rise-november-citiyougov/.test(requestUrl)));
});
