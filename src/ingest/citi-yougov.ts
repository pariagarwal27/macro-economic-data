import * as cheerio from 'cheerio';
import { releaseHttp } from './release-http';

export const CITI_YOUGOV_IDS = ['uk-citi-yougov-inflation-exp-1y', 'uk-citi-yougov-inflation-exp-5-10y'];
const ROOT = 'https://live.euronext.com';
const LISTING = `${ROOT}/en/financial-news`;
const DISCOVERY = 'https://news.google.com/rss/search?q=site%3Alive.euronext.com%2Fen%2Ffinancial-news%20Citi%20YouGov%20inflation&hl=en-GB&gl=GB&ceid=GB:en';
const MONTHS = ['january','february','march','april','may','june','july','august','september','october','november','december'];
const clean = (text: string) => text.replace(/[\u200b-\u200f\u2060\ufeff]/g, '').replace(/[’‘]/g, "'").replace(/[–—]/g, '-').replace(/\s+/g, ' ').trim();

export function parseCitiYouGovRelease(html: string, sourceUrl: string) {
  const $ = cheerio.load(html);
  const title = clean($('h1').text());
  const body = clean($('.field--name-body').first().text());
  if (!/inflation/i.test(title) || !/citi\s*\/\s*yougov/i.test(title) || !/\(Reuters\)/.test(body)) {
    throw new Error('Not a Reuters Citi/YouGov inflation survey release');
  }
  const stamp = $('time[datetime]').first().attr('datetime');
  if (!stamp || !/(?:Z|[+-]\d{2}:\d{2})$/.test(stamp) || !Number.isFinite(Date.parse(stamp))) {
    throw new Error('Citi/YouGov publication timestamp is missing or ambiguous');
  }
  const releasedAt = new Date(stamp).toISOString();
  const sentences = body.split(/(?<=[.!?])\s+(?=[A-Z])/);
  const short = sentences.find(s => /year-ahead|short[- ]term|12 months ahead|coming year/i.test(s) && /\d+(?:\.\d+)?%/.test(s));
  const long = sentences.find(s => /five or more years|five to ten|5[- ]10|longer?[- ]term|medium[- ]term/i.test(s) && /\d+(?:\.\d+)?%/.test(s));
  const value = (sentence?: string) => {
    // Read the new level after 'to/at', never the 'from' comparison or CPI rate.
    const match = sentence?.match(/\b(?:to|at|unchanged at|remained at)\s+(-?\d+(?:\.\d+)?)\s*%/i);
    if (!match || Number(match[1]) < -5 || Number(match[1]) > 20) throw new Error('Missing Citi/YouGov horizon value');
    return Number(match[1]);
  };
  const oneYear = value(short);
  const longTerm = value(long);
  // Reference month comes from the new reading, not the article's publication month.
  const monthPattern = MONTHS.join('|');
  const reference = short?.match(new RegExp(`\\b(?:in|for) (${monthPattern})\\b`, 'i'))
    ?? body.match(new RegExp(`(?:rose|fell|edged|increased|decreased|weakened)[^.]*?\\bin (${monthPattern})\\b`, 'i'));
  if (!reference) throw new Error('Missing Citi/YouGov survey reference month');
  const month = MONTHS.indexOf(reference[1].toLowerCase()) + 1;
  const published = new Date(releasedAt);
  const year = published.getUTCFullYear() - (month > published.getUTCMonth() + 1 ? 1 : 0);
  const periodDate = `${year}-${String(month).padStart(2, '0')}-01`;
  return { periodDate, releasedAt, oneYear, longTerm, supportingDocUrl: sourceUrl };
}

async function discover(fetcher: typeof fetch) {
  const candidates = new Set<string>();
  const errors: string[] = [];
  await Promise.all([LISTING, DISCOVERY].map(async endpoint => {
    try {
      const response = await fetcher(endpoint, { cache: 'no-store', signal: AbortSignal.timeout(15_000) });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const html = await response.text();
      const $ = cheerio.load(html, { xml: endpoint === DISCOVERY });
      if (endpoint === LISTING) {
        $('a[href]').each((_, element) => {
          const href = $(element).attr('href')!;
          const candidate = new URL(href, ROOT);
          if (candidate.origin === ROOT && /\/en\/financial-news\//.test(candidate.pathname) && /citi.*yougov.*inflation|inflation.*citi.*yougov/i.test(candidate.pathname)) candidates.add(candidate.href);
        });
      } else {
        $('item').slice(0, 8).each((_, element) => {
          const item = $(element);
          const headline = clean(item.find('title').text().split(' - ')[0]);
          if (!/citi\s*\/\s*yougov/i.test(headline) || !/inflation/i.test(headline)) return;
          // Euronext Drupal aliases follow the headline. These are only
          // candidates; the article, publisher, values and timestamp are verified below.
          const slug = headline.toLowerCase().replace(/['/]/g, '').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
          candidates.add(`${LISTING}/${slug}`);
          // Drupal's published aliases omit common stop words (for example
          // 'rise in November' becomes 'rise-november'). Validate both forms.
          const compact = slug.split('-').filter(word => !['a','an','the','in','of','for','to','and','with','on','at','by','from'].includes(word)).join('-');
          candidates.add(`${LISTING}/${compact}`);
        });
      }
    } catch (error) { errors.push(`${endpoint}: ${String(error)}`); }
  }));
  const releases = await Promise.all([...candidates].map(async url => {
    try {
      const response = await fetcher(url, { cache: 'no-store', signal: AbortSignal.timeout(15_000) });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return parseCitiYouGovRelease(await response.text(), url);
    } catch (error) { errors.push(`${url}: ${String(error)}`); return null; }
  }));
  const latest = releases.filter(r => r !== null).sort((a,b) => b.periodDate.localeCompare(a.periodDate) || b.releasedAt.localeCompare(a.releasedAt))[0];
  if (!latest) throw new Error(`Citi/YouGov release unavailable: ${errors.join('; ')}`);
  return latest;
}

// Coalesce the two horizons in the same polling cycle; never retain a stale
// publication across minute checks, and never cache failures.
let cached: { until: number; promise: ReturnType<typeof discover> } | undefined;
export async function fetchCitiYouGovLatest(metricId: string, fetcher: typeof fetch = releaseHttp) {
  if (!CITI_YOUGOV_IDS.includes(metricId)) throw new Error(`Unknown Citi/YouGov metric ${metricId}`);
  let promise: ReturnType<typeof discover>;
  if (fetcher !== releaseHttp) promise = discover(fetcher);
  else {
    if (!cached || Date.now() >= cached.until) {
      cached = { until: Date.now() + 30_000, promise: discover(fetcher) };
      cached.promise.catch(() => { cached = undefined; });
    }
    promise = cached.promise;
  }
  const release = await promise;
  return { periodDate: release.periodDate, releasedAt: release.releasedAt,
    value: metricId.endsWith('-1y') ? release.oneYear : release.longTerm,
    supportingDocUrl: release.supportingDocUrl,
    note: `Citi/YouGov survey via Reuters/Euronext; timestamp is Reuters publication time (survey distribution time unavailable). ${release.supportingDocUrl}` };
}
