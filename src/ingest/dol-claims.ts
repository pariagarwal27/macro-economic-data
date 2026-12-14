import { releaseHttp as fetch } from "./release-http";
import { fetchFredSeries } from "./fred";
import type { RawPoint } from "./transforms";
import { isFreshReleaseFetch } from "./release-fetch-context.js";

type DolClaims = {
  publishedAt?: string | null;
  initial: RawPoint[];
  continuing: RawPoint[];
  initialAverage: RawPoint[];
  continuingAverage: RawPoint[];
};

// The four claims metrics come from one document. Share unfinished work, but
// never reuse a completed snapshot on a later retry. Keep routine/pre-release
// downloads separate so a release request cannot inherit an older response.
const inFlight = new Map<boolean, Promise<DolClaims>>();

/** Load the PDF engine during T-5s arming, without fetching publication data. */
export async function prepareDolClaimsParser() {
  const packageName = process.env.LOCAL_PDF_MODULE ?? "pdf-parse";
  const [parser, { getPath }] = await Promise.all([
    import(/* webpackIgnore: true */ packageName) as Promise<typeof import("pdf-parse")>,
    import(/* webpackIgnore: true */ `${packageName}/worker`) as Promise<typeof import("pdf-parse/worker")>,
  ]);
  parser.PDFParse.setWorker(getPath());
  return parser;
}

export async function fetchDolClaims(): Promise<DolClaims> {
  const release = isFreshReleaseFetch();
  let pending = inFlight.get(release);
  if (!pending) {
    pending = fetchDolClaimsUnshared().finally(() => { inFlight.delete(release); });
    inFlight.set(release, pending);
  }
  return pending;
}

/**
 * DOL ETA Unemployment Insurance Weekly Claims.
 *
 * Uses the official DOL PDF first, matching FRED series next, then DOL HTML.
 */
async function fetchDolClaimsUnshared(): Promise<DolClaims> {
  try {
    return await fromPdf();
  } catch (pdfErr) {
    console.warn("[dol] PDF parse failed:", pdfErr);
  }

  // The DOL HTML landing page contains a form, not the released observations.
  // Use the matching FRED weekly series as a live fallback when PDF parsing
  // is unavailable.
  try {
    return await fromFred();
  } catch (fredErr) {
    console.warn("[dol] FRED fallback failed:", fredErr);
  }

  // Keep the legacy parser as a last resort for environments where DOL adds
  // the current print to the landing page itself.
  return fromHtml();
}

async function fromFred(): Promise<{
  initial: RawPoint[];
  continuing: RawPoint[];
  initialAverage: RawPoint[];
  continuingAverage: RawPoint[];
}> {
  const [initial, continuing, initialAverage, continuingAverage] = await Promise.all([
    fetchFredSeries("ICSA"),
    fetchFredSeries("CCSA"),
    fetchFredSeries("IC4WSA"),
    fetchFredSeries("CCSA4WK"),
  ]);
  const latest = (points: RawPoint[]) => points.at(-1);
  if (!latest(initial.points) || !latest(continuing.points)) {
    throw new Error("FRED claims series are missing their latest observations");
  }
  return {
    initial: initial.points,
    continuing: continuing.points,
    initialAverage: initialAverage.points,
    continuingAverage: continuingAverage.points,
  };
}

async function fromPdf(): Promise<DolClaims> {
  // Start the download immediately, while the cold PDF modules load.
  const download = fetch("https://www.dol.gov/ui/data.pdf", {
    cache: "no-store",
    headers: {
      "User-Agent": "Mozilla/5.0 (compatible; macro-economy-tracker/1.0)",
      Accept: "application/pdf",
      ...(isFreshReleaseFetch() ? { "Cache-Control": "no-cache", Pragma: "no-cache" } : {}),
    },
  }).then(async res => {
    if (!res.ok) throw new Error(`DOL PDF ${res.status}`);
    return Buffer.from(await res.arrayBuffer());
  });
  const [{ PDFParse }, buf] = await Promise.all([
    prepareDolClaimsParser(),
    download,
  ]);

  const parser = new PDFParse({
    data: buf,
  });

  let text: string;
  try {
    const result = await parser.getText();
    text = result.text.replace(/\s+/g, " ").trim();
  } finally {
    await parser.destroy();
  }

  if (!text) {
    throw new Error("DOL PDF: extracted text is empty");
  }

  /*
   * Initial claims and continuing claims refer to different
   * week-ending dates in the DOL release.
   */
  const initial = extractInitialClaimsRelease(text);
  const continuing = extractContinuingClaimsRelease(text);
  const table = extractClaimsTable(text);
  const averages = extractFourWeekAverages(text, table, initial?.date, continuing?.date);

  if (!initial) {
    throw new Error("DOL PDF: no initial claims figure");
  }
  if (averages.initial.length < 10 || averages.continuing.length < 10) {
    throw new Error("DOL PDF: historical four-week averages table could not be parsed");
  }

  const [initialSection, continuingSection = ""] = text.split(
    /advance\s+seasonally\s+adjusted\s+insured\s+unemployment\s+rate/i
  );
  return {
    publishedAt: bulletinPublishedAt(text),
    initial: mergeOfficialPoints(table.initial.filter(point => point.date <= initial.date), claimsWithPreviousRevision(initialSection, initial)),
    continuing: continuing ? mergeOfficialPoints(table.continuing.filter(point => point.date <= continuing.date),
      claimsWithPreviousRevision(continuingSection.split(/UNADJUSTED\s+DATA/i)[0], continuing)) : [],
    initialAverage: averages.initial,
    continuingAverage: averages.continuing,
  };
}

function bulletinPublishedAt(text: string): string | null {
  const header = text.match(/(\d{1,2}):(\d{2})\s*(a\.?m\.?|p\.?m\.?)\s*\((?:Eastern|ET)\)\s*[A-Za-z]+,?\s+([A-Za-z]+\s+\d{1,2},\s*20\d{2})/i);
  if (!header) return null;
  const date = parseDolDate(header[4]);
  if (!date) return null;
  const easternHourAtNoonUtc = Number(new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", hourCycle: "h23", hour: "numeric",
  }).format(new Date(`${date}T12:00:00Z`)));
  const hour = Number(header[1]) % 12 + (header[3].toLowerCase().startsWith("p") ? 12 : 0);
  const utc = new Date(`${date}T00:00:00Z`);
  utc.setUTCHours(hour + 12 - easternHourAtNoonUtc, Number(header[2]));
  return utc.toISOString();
}

function claimsWithPreviousRevision(section: string, current: RawPoint): RawPoint[] {
  const previous = section.match(/previous\s+week(?:'s|’s)\s+level\s+was\s+revised\b[^.;]{0,140}?\bto\s+([0-9,]+)/i);
  if (!previous) return [current];
  const value = Number(previous[1].replace(/,/g, ""));
  if (!Number.isFinite(value) || value < 1000) return [current];
  const date = new Date(`${current.date}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() - 7);
  return [{ date: date.toISOString().slice(0, 10), value }, current];
}

function extractFourWeekAverages(
  text: string,
  table: ReturnType<typeof extractClaimsTable>,
  initialDate?: string,
  continuingDate?: string
): { initial: RawPoint[]; continuing: RawPoint[] } {
  const insuredSectionStart = text.search(/advance\s+seasonally\s+adjusted\s+insured\s+unemployment\s+rate/i);
  const unadjustedSectionStart = text.search(/UNADJUSTED\s+DATA/i);
  const initialSection = insuredSectionStart >= 0 ? text.slice(0, insuredSectionStart) : text;
  const continuingSection = insuredSectionStart >= 0
    ? text.slice(insuredSectionStart, unadjustedSectionStart > insuredSectionStart ? unadjustedSectionStart : undefined)
    : "";

  return {
    initial: mergeOfficialPoints(table.initialAverage.filter(point => !initialDate || point.date <= initialDate),
      extractAveragePoints(initialSection, initialDate)),
    continuing: mergeOfficialPoints(table.continuingAverage.filter(point => !continuingDate || point.date <= continuingDate),
      extractAveragePoints(continuingSection, continuingDate)),
  };
}

/** DOL's release table contains dated counts and averages in thousands. */
function extractClaimsTable(text: string) {
  const result = { initial: [] as RawPoint[], continuing: [] as RawPoint[],
    initialAverage: [] as RawPoint[], continuingAverage: [] as RawPoint[] };
  const tableStart = text.search(/Seasonally\s+Adjusted\s+US\s+Weekly\s+UI\s+Claims\s*\(in\s+thousands\)/i);
  if (tableStart < 0) return result;

  const rowsText = text.slice(tableStart);
  const rowPattern = /([A-Z][a-z]+\s+\d{1,2},?\s+20\d{2})\s+([0-9,]+)\s+([+-]?[0-9,]+)\s+([0-9,]+\.\d{2})\s+([0-9,]+)\s+([+-]?[0-9,]+)\s+([0-9,]+\.\d{2})\s+[0-9.]+/g;
  for (const match of rowsText.matchAll(rowPattern)) {
    const date = parseDolDate(match[1]);
    if (!date) continue;
    for (const [key, index] of [["initial", 2], ["initialAverage", 4], ["continuing", 5], ["continuingAverage", 7]] as const) {
      const value = Number(match[index].replace(/,/g, ""));
      if (Number.isFinite(value)) result[key].push({ date, value: Math.round(value * 1000) });
    }
  }

  return result;
}

function mergeOfficialPoints(tablePoints: RawPoint[], releasePoints: RawPoint[]): RawPoint[] {
  const byDate = new Map(tablePoints.map((point) => [point.date, point]));
  for (const point of releasePoints) byDate.set(point.date, point);
  return [...byDate.values()].sort((a, b) => a.date.localeCompare(b.date));
}

function extractAveragePoints(section: string, currentDate?: string): RawPoint[] {
  if (!currentDate) return [];

  const current = section.match(/4-week\s+moving\s+average\s+was\s+([0-9,]+)/i);
  if (!current?.[1]) return [];

  const points: RawPoint[] = [{ date: currentDate, value: Number(current[1].replace(/,/g, "")) }];
  const previous = section.match(/previous\s+week(?:'s|’s)\s+average\s+was\s+revised\b[^.;]{0,140}?\bto\s+([0-9,]+)/i);
  const previousDate = new Date(`${currentDate}T00:00:00Z`);

  if (previous?.[1] && Number.isFinite(previousDate.getTime())) {
    previousDate.setUTCDate(previousDate.getUTCDate() - 7);
    points.push({ date: previousDate.toISOString().slice(0, 10), value: Number(previous[1].replace(/,/g, "")) });
  }

  return points.filter((point) => Number.isFinite(point.value) && point.value >= 1000);
}

function extractInitialClaimsRelease(
  text: string
): { date: string; value: number } | null {
  /*
   * DOL release wording:
   *
   * "In the week ending September 26, the advance figure for
   * seasonally adjusted initial claims was 197,000..."
   *
   * Keep the date tied specifically to the initial-claims sentence.
   */
  const patterns = [
    /in\s+the\s+week\s+ending\s+([A-Za-z]+\s+\d{1,2}(?:,\s*20\d{2})?),\s*the\s+advance\s+figure\s+for\s+seasonally\s+adjusted\s+initial\s+claims\s+was\s+([0-9,]+)/i,

    /week\s+ending\s+([A-Za-z]+\s+\d{1,2}(?:,\s*20\d{2})?)[^.!?]{0,180}?advance\s+(?:figure\s+for\s+)?seasonally\s+adjusted\s+initial\s+claims\s+(?:was\s+)?([0-9,]+)/i,

    /week\s+ending\s+([A-Za-z]+\s+\d{1,2}(?:,\s*20\d{2})?)[^.!?]{0,180}?initial\s+claims\s+(?:was|were)\s+([0-9,]+)/i,
  ];

  for (const pattern of patterns) {
    const match = text.match(pattern);

    if (!match?.[1] || !match?.[2]) {
      continue;
    }

    const date = parseDolDate(match[1]);
    const value = Number(match[2].replace(/,/g, ""));

    if (date && Number.isFinite(value) && value >= 1000) {
      return { date, value };
    }
  }

  return null;
}

function extractContinuingClaimsRelease(
  text: string
): { date: string; value: number } | null {
  /*
   * DOL release wording:
   *
   * "The advance seasonally adjusted insured unemployment rate was
   * ... for the week ending September 19..."
   *
   * followed by:
   *
   * "the advance number for seasonally adjusted insured unemployment
   * during the week ending September 19 was 1,701,000..."
   */
  const patterns = [
    /advance\s+number\s+for\s+seasonally\s+adjusted\s+insured\s+unemployment\s+during\s+the\s+week\s+ending\s+([A-Za-z]+\s+\d{1,2}(?:,\s*20\d{2})?)\s+was\s+([0-9,]+)/i,

    /seasonally\s+adjusted\s+insured\s+unemployment\s+during\s+the\s+week\s+ending\s+([A-Za-z]+\s+\d{1,2}(?:,\s*20\d{2})?)[^.!?]{0,120}?([0-9,]{3,})/i,

    /insured\s+unemployment\s+(?:during\s+)?the\s+week\s+ending\s+([A-Za-z]+\s+\d{1,2}(?:,\s*20\d{2})?)[^.!?]{0,120}?([0-9,]{3,})/i,
  ];

  for (const pattern of patterns) {
    const match = text.match(pattern);

    if (!match?.[1] || !match?.[2]) {
      continue;
    }

    const date = parseDolDate(match[1]);
    const value = Number(match[2].replace(/,/g, ""));

    if (date && Number.isFinite(value) && value >= 1000) {
      return { date, value };
    }
  }

  return null;
}

function parseDolDate(value: string): string | null {
  /*
   * The DOL text sometimes omits the year because the surrounding
   * release already establishes the current year.
   */
  const normalized = value.includes(",")
    ? value
    : `${value}, ${new Date().getUTCFullYear()}`;

  const date = new Date(normalized);

  if (Number.isNaN(date.getTime())) {
    return null;
  }

  return date.toISOString().slice(0, 10);
}

async function fromHtml(): Promise<{
  initial: RawPoint[];
  continuing: RawPoint[];
  initialAverage: RawPoint[];
  continuingAverage: RawPoint[];
}> {
  const claims = await fetch(
    "https://oui.doleta.gov/unemploy/claims.asp",
    {
      headers: {
        "User-Agent":
          "Mozilla/5.0 (compatible; macro-economy-tracker/1.0)",
        Accept: "text/html",
      },
    }
  );

  if (!claims.ok) {
    throw new Error(`DOL claims HTML ${claims.status}`);
  }

  const text = (await claims.text())
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/\s+/g, " ")
    .trim();

  const match = text.match(
    /week(?:\s+ending|\s+ended)?\s+([A-Za-z]+\s+\d{1,2}(?:,\s*20\d{2})?)[^.!?]{0,160}?Initial Claims[^0-9]{0,80}([0-9,]{3,})/i
  );

  if (!match) {
    throw new Error(
      "DOL claims HTML has no latest initial claims print"
    );
  }

  const date = parseDolDate(match[1]);
  const value = Number(match[2].replace(/,/g, ""));

  if (!date) {
    throw new Error("DOL claims HTML has invalid week ending date");
  }

  if (!Number.isFinite(value) || value < 1000) {
    throw new Error("DOL claims HTML has invalid initial claims value");
  }

  return {
    initial: [
      {
        date,
        value,
      },
    ],
    continuing: [],
    initialAverage: [],
    continuingAverage: [],
  };
}
