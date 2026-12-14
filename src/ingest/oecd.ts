import { releaseHttp as fetch } from "./release-http";
import type { RawPoint } from './transforms';
import https from 'node:https';
import { getReleaseFetchContext, withFreshReleaseFetch } from './release-fetch-context.js';
import { raceFreshRelease } from './release-source-race';

export const OECD_FLOW = 'OECD.SDD.STES,DSD_STES@DF_CLI,4.1';
export const OECD_UK_SERIES = {
  'uk-cli': 'GBR.M.LI.IX._Z.AA.IX._Z.H',
  'uk-business-confidence': 'GBR.M.BCICP.IX._Z.AA.IX._Z.H',
} as const;
const DIMENSIONS = ['REF_AREA', 'FREQ', 'MEASURE', 'UNIT_MEASURE', 'ACTIVITY', 'ADJUSTMENT', 'TRANSFORMATION', 'TIME_HORIZ', 'METHODOLOGY'];

/** OECD harmonised, amplitude-adjusted indexes (long-term average 100).
 * These are monthly observation dates, never inferred publication dates.
 * Official definitions: https://www.oecd.org/en/data/indicators/composite-leading-indicator-cli.html
 * https://www.oecd.org/en/data/indicators/business-confidence-index-bci.html */
export function oecdSeriesUrl(seriesId: string, observationStart = '2000-01-01'): string {
  validateSeries(seriesId);
  if (!/^\d{4}-(?:0[1-9]|1[0-2])(?:-\d{2})?$/.test(observationStart)) throw new Error('Invalid OECD observation start');
  const params = new URLSearchParams({ startPeriod: observationStart.slice(0, 7), format: 'csvfile' });
  return `https://sdmx.oecd.org/public/rest/v1/data/${OECD_FLOW}/${seriesId}?${params}`;
}

function validateSeries(seriesId: string) {
  if (!(Object.values(OECD_UK_SERIES) as string[]).includes(seriesId)) throw new Error(`Unsupported OECD series: ${seriesId}`);
}

export async function fetchOecdSnapshot(seriesId: string, opts?: { observationStart?: string }) {
  const sourceUrl = oecdSeriesUrl(seriesId, opts?.observationStart);
  const context = getReleaseFetchContext();
  if (context?.expectedPeriodDate) {
    const snapshot = (csv: string) => ({ seriesId, sourceUrl, fetchedAt: new Date().toISOString(), csv, points: parseOecdCsv(csv, seriesId) });
    const result = await raceFreshRelease([
      signal => withFreshReleaseFetch(async () => {
        const response = await fetch(sourceUrl, { headers: { Accept: 'text/csv', 'User-Agent': 'macro-economy-tracker/1.0' } });
        if (!response.ok) throw new Error(`OECD SDMX ${response.status}`);
        return snapshot(await response.text());
      }, { ...context, signal: context.signal ? AbortSignal.any([context.signal, signal]) : signal }),
      async signal => snapshot(await nativeOecdCsv(sourceUrl, context.signal ? AbortSignal.any([context.signal, signal]) : signal)),
    ], result => result.points.some(point => point.date >= context.expectedPeriodDate!));
    if (!result) throw new Error(`OECD publication not yet available for ${seriesId}`);
    return result;
  }
  let response: Response | undefined;
  try {
    response = await fetch(sourceUrl, {
      headers: { Accept: 'text/csv', 'User-Agent': 'macro-economy-tracker/1.0' },
      cache: 'no-store', signal: AbortSignal.timeout(45_000),
    });
  } catch { /* Some OECD gateways reject the fetch transport; retry identical URL over HTTPS. */ }
  if (response && !response.ok && response.status < 500) throw new Error(`OECD SDMX ${response.status} for ${seriesId}`);
  const csv = response?.ok ? await response.text() : await nativeOecdCsv(sourceUrl);
  const points = parseOecdCsv(csv, seriesId);
  return { seriesId, sourceUrl, fetchedAt: new Date().toISOString(), csv, points };
}

// The OECD endpoint can return HTTP500 to Node fetch while accepting the same
// request from native HTTPS. This changes transport only, never source or series.
function nativeOecdCsv(url: string, signal?: AbortSignal): Promise<string> {
  return new Promise((resolve, reject) => {
    const context = getReleaseFetchContext();
    const signals = [signal, context?.signal, context ? AbortSignal.timeout(8_000) : undefined].filter((value): value is AbortSignal => Boolean(value));
    const request = https.get(url, { signal: signals.length ? AbortSignal.any(signals) : undefined, headers: { Accept: 'text/csv', 'Accept-Encoding': 'identity', 'User-Agent': 'macro-economy-tracker/1.0' } }, response => {
      if (response.statusCode !== 200) {
        response.resume();
        reject(new Error(`OECD SDMX ${response.statusCode} for ${url}`));
        return;
      }
      response.setEncoding('utf8');
      let text = '';
      response.on('data', chunk => { text += chunk; });
      response.on('end', () => resolve(text));
      response.on('error', reject);
    });
    request.on('error', reject);
    request.setTimeout(context ? 8_000 : 45_000, () => request.destroy(new Error('OECD SDMX request timed out')));
  });
}

export async function fetchOecdSeries(seriesId: string, opts?: { observationStart?: string }): Promise<RawPoint[]> {
  return (await fetchOecdSnapshot(seriesId, opts)).points;
}

/** Validate every series dimension so another confidence measure, area,
 * transformation or unit cannot silently replace the intended indicator. */
export function parseOecdCsv(csv: string, seriesId: string): RawPoint[] {
  validateSeries(seriesId);
  const rows = csvRows(csv.replace(/^\uFEFF/, ''));
  const header = rows.shift()?.map(column => column.trim()) ?? [];
  const required = ['DATAFLOW', ...DIMENSIONS, 'TIME_PERIOD', 'OBS_VALUE', 'UNIT_MULT'];
  if (required.some(column => !header.includes(column))) throw new Error('OECD CSV missing required columns');
  const key = seriesId.split('.');
  const values = new Map<string, number>();
  for (const row of rows) {
    const field = (name: string) => (row[header.indexOf(name)] ?? '').trim();
    if (field('DATAFLOW') !== 'OECD.SDD.STES:DSD_STES@DF_CLI(4.1)' ||
        DIMENSIONS.some((dimension, index) => field(dimension) !== key[index]) || field('UNIT_MULT') !== '0') continue;
    const period = field('TIME_PERIOD');
    const raw = field('OBS_VALUE');
    if (!/^\d{4}-(?:0[1-9]|1[0-2])$/.test(period) || !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(raw)) continue;
    const value = Number(raw);
    if (!Number.isFinite(value)) continue;
    const date = `${period}-01`;
    if (values.has(date) && values.get(date) !== value) throw new Error(`Conflicting OECD values for ${seriesId} ${period}`);
    values.set(date, value);
  }
  if (!values.size) throw new Error(`OECD returned no observations for ${seriesId}`);
  return [...values].sort(([a], [b]) => a.localeCompare(b)).map(([date, value]) => ({ date, value }));
}

// SDMX CSV can contain quoted labels and CRCRLF line endings.
function csvRows(csv: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = '';
  let quoted = false;
  for (let index = 0; index < csv.length; index++) {
    const char = csv[index];
    if (char === '"') {
      if (quoted && csv[index + 1] === '"') { field += '"'; index++; }
      else quoted = !quoted;
    } else if (!quoted && char === ',') { row.push(field); field = ''; }
    else if (!quoted && (char === '\r' || char === '\n')) {
      row.push(field);
      if (row.some(cell => cell.trim())) rows.push(row);
      row = []; field = '';
    } else field += char;
  }
  if (quoted) throw new Error('Malformed quoted OECD CSV');
  row.push(field);
  if (row.some(cell => cell.trim())) rows.push(row);
  return rows;
}
