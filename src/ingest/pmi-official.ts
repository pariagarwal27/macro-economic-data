import { releaseHttp as fetch } from "./release-http";
import { load } from "cheerio";
import type { PmiMetricKey } from "./pmi-scraper";

export const PMI_METRIC_IDS: PmiMetricKey[] = [
  "us-ism-manufacturing-pmi", "us-ism-services-pmi",
  "us-sp-global-manufacturing-pmi", "us-sp-global-services-pmi",
  "uk-sp-global-manufacturing-pmi", "uk-sp-global-services-pmi", "uk-sp-global-composite-pmi",
  "ea-sp-global-manufacturing-pmi", "ea-sp-global-services-pmi", "ea-sp-global-composite-pmi",
];

const MONTHS = "January February March April May June July August September October November December".split(" ");
const MONTH_PATTERN = MONTHS.join("|");
const SP_RELEASES = "https://pmi.spglobal.com/Public/Release/PressReleases?language=en";
const ISM_RELEASES = "https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/";
const ISM_PRNEWSWIRE_RELEASES = "https://www.prnewswire.com/news/institute-for-supply-management/";
const SP_PMI_ARCHIVE: Record<string, string> = {
  "us-sp-global-manufacturing-pmi": "https://www.mql5.com/en/economic-calendar/united-states/markit-manufacturing-pmi",
  "us-sp-global-services-pmi": "https://www.mql5.com/en/economic-calendar/united-states/markit-services-pmi",
  "uk-sp-global-manufacturing-pmi": "https://www.mql5.com/en/economic-calendar/united-kingdom/markit-manufacturing-pmi",
  "uk-sp-global-services-pmi": "https://www.mql5.com/en/economic-calendar/united-kingdom/markit-services-pmi",
  "uk-sp-global-composite-pmi": "https://www.mql5.com/en/economic-calendar/united-kingdom/markit-composite-pmi",
  "ea-sp-global-manufacturing-pmi": "https://www.mql5.com/en/economic-calendar/european-union/markit-manufacturing-pmi",
  "ea-sp-global-services-pmi": "https://www.mql5.com/en/economic-calendar/european-union/markit-services-pmi",
  "ea-sp-global-composite-pmi": "https://www.mql5.com/en/economic-calendar/european-union/markit-composite-pmi",
};
type PmiReleaseResult = {
  periodDate: string;
  value: number;
  rawValue: number;
  releasedAt?: string;
  releaseStage: string;
  note: string;
};

export function expectedPmiPeriod(scheduledAt: string, flash = false) {
  const date = new Date(scheduledAt);
  if (!Number.isFinite(date.getTime())) return undefined;
  // Store monthly observations on the first of the reference month, matching
  // the catalog history convention used by the dashboard.
  const first = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + (flash ? 0 : -1), 1));
  return first.toISOString().slice(0, 10);
}

export function pmiReleaseMatches(metricId: string, title: string) {
  const region = metricId.startsWith("uk-") ? /\bUK\b/i
    : metricId.startsWith("ea-") ? /\b(?:Eurozone|Euro Area)\b/i : /\bUS\b/i;
  const sector = metricId.includes("manufacturing") ? /Manufacturing/i : /Services|Composite/i;
  if (metricId.includes("-ism-")) return /ISM/i.test(title) && sector.test(title) && /PMI/i.test(title);
  const regionalTitle = metricId.startsWith("ea-") ? /\b(?:HCOB|S&P Global)(?:\s+Flash)?\s+(?:Eurozone|Euro Area)\b/i
    : /\bS&P Global\b/i;
  return regionalTitle.test(title) && region.test(title) && /PMI/i.test(title)
    && (sector.test(title) || /Flash/i.test(title));
}

export function parsePmiReport(metricId: string, text: string) {
  const sector = metricId.includes("manufacturing") ? "Manufacturing"
    : metricId.includes("composite") ? "Composite" : "Services";
  const normalized = text.replace(/\u00a0/g, " ").replace(/\s+/g, " ");
  if (!metricId.includes("-ism-")) {
    // The embargo date is publication day, not the survey month. Final
    // reports identify their reference period in the collection-date line.
    const collected = normalized.match(new RegExp(`Data were collected[^.]{0,70}?(${MONTH_PATTERN})\\s+(20\\d{2})`, "i"));
    const headline = normalized.match(new RegExp(`(?:The seasonally adjusted|The headline)[^.]{0,160}?${sector}[\\s\\S]{0,900}`, "i"))?.[0];
    const number = normalized.match(new RegExp(`${sector}\\s+PMI(?:®)?(?:\\s+Business Activity Index)?(?:\\s*\\(\\d+\\))?\\s+at\\s+(\\d{2}\\.\\d)`, "i"))
      ?? headline?.match(/\bto\s+(\d{2}\.\d)\s+in\b/i)
      ?? headline?.match(/\bat\s+(\d{2}\.\d)\b/i)
      ?? headline?.match(/\bregistered\s+(\d{2}\.\d)\b/i);
    if (collected && number) {
      const value = Number(number[1]);
      const month = MONTHS.findIndex(name => name.toLowerCase() === collected[1].toLowerCase());
      if (value >= 0 && value <= 100) return { periodDate: `${collected[2]}-${String(month + 1).padStart(2, "0")}-01`, value, rawValue: value };
    }
  }
  // Use the report title's month before any publication-date or historical table.
  const month = normalized.match(new RegExp(`(${MONTH_PATTERN})\\s+(20\\d{2})\\s+ISM`, "i"))
    ?? normalized.match(new RegExp(`(?:PMI[^.]{0,100}?|data (?:for|were collected)[^.]{0,40}?)\\b(${MONTH_PATTERN})\\s+(20\\d{2})`, "i"))
    ?? normalized.match(new RegExp(`\\b(${MONTH_PATTERN})\\s+(20\\d{2})\\b`, "i"));
  const value = normalized.match(new RegExp(`${sector}\\s+(?:PMI(?:®)?|(?:PMI\\s+)?(?:Business Activity|Output) Index)(?:®)?\\s*(?:at|registered|:)?\\s*(\\d{1,2}(?:\\.\\d+)?)`, "i"))
    ?? normalized.match(new RegExp(`${sector}[^.]{0,120}?(?:rose|fell|increased|decreased|edged|dropped|climbed|posted|stood|came in)[^.]{0,80}?(?:\\bto\\s+|\\bat\\s+)?(\\d{1,2}(?:\\.\\d+)?)`, "i"));
  if (!month || !value) return null;
  const number = Number(value[1]);
  if (!Number.isFinite(number) || number < 0 || number > 100) return null;
  const monthNumber = MONTHS.findIndex(name => name.toLowerCase() === month[1].toLowerCase());
  const periodDate = new Date(Date.UTC(Number(month[2]), monthNumber, 1)).toISOString().slice(0, 10);
  return { periodDate, value: number, rawValue: number };
}

async function releaseText(url: string, signal?: AbortSignal) {
  const response = await fetch(url, {
    cache: "no-store", signal,
    headers: { "User-Agent": "Mozilla/5.0 (compatible; MacroHub calendar refresh)", Accept: "text/html,application/xhtml+xml", "Accept-Language": "en-US,en;q=0.9" },
  });
  if (response.status === 202) throw new Error("PMI source returned a challenge page; retry required");
  if (!response.ok) throw new Error(`PMI release returned HTTP ${response.status}`);
  if (response.headers.get("content-type")?.includes("application/pdf")) {
    const { PDFParse } = await import("pdf-parse");
    const parser = new PDFParse({ data: new Uint8Array(await response.arrayBuffer()) });
    try { return { text: (await parser.getText()).text, html: null }; }
    finally { await parser.destroy(); }
  }
  const html = await response.text();
  const $ = load(html);
  $("script,style,nav,footer,header").remove();
  return { text: $("body").text(), html };
}

async function fetchPrimaryPmi(
  metricId: string,
  signal?: AbortSignal,
  expectedPeriod?: string,
  flash = false,
): Promise<PmiReleaseResult | null> {
  const ism = metricId.includes("-ism-");
  const listingUrls = ism ? [ISM_RELEASES, ISM_PRNEWSWIRE_RELEASES] : [SP_RELEASES];
  const links: Array<{ title: string; url: string }> = [];
  for (const listingUrl of listingUrls) {
    let listing: Awaited<ReturnType<typeof releaseText>>;
    try {
      listing = await releaseText(listingUrl, signal);
    } catch (error) {
      if (!ism || listingUrl === listingUrls.at(-1)) throw error;
      continue;
    }
    const $ = load(listing.html ?? "");
    const candidates = $("a[href]").toArray().map(element => ({
      title: ($(element).closest(".listItem").find(".releaseTitle").text() || $(element).text()).replace(/\s+/g, " ").trim(),
      url: new URL($(element).attr("href")!, listingUrl).href,
    })).filter(link => {
      if (ism) {
        const url = new URL(link.url);
        const officialIsmPage = url.hostname.endsWith("ismworld.org") && (
          metricId.includes("services") ? /\/services\/[^/]+\/?$/i.test(url.pathname)
            : /\/pmi\/[^/]+\/?$/i.test(url.pathname)
        );
        const prNewswirePage = url.hostname === "www.prnewswire.com" &&
          url.pathname.startsWith("/news-releases/") && pmiReleaseMatches(metricId, link.title);
        return officialIsmPage || prNewswirePage;
      }
      return pmiReleaseMatches(metricId, link.title) &&
        new URL(link.url).hostname.endsWith("pmi.spglobal.com") &&
        /PressRelease|\/Home\/PDF\//i.test(link.url) &&
        /Flash/i.test(link.title) === flash;
    });
    links.push(...candidates);
    if (candidates.length) break;
  }

  for (const link of links.slice(0, 6)) {
    let report = await releaseText(link.url, signal);
    // Some release detail pages wrap the press-release PDF.
    if (report.html && !ism) {
      const detail = load(report.html);
      const pdf = detail('a[href*="/PDF/"],iframe[src*="/PDF/"],object[data*="/PDF/"]').first();
      const href = pdf.attr("href") ?? pdf.attr("src") ?? pdf.attr("data");
      if (href) report = await releaseText(new URL(href, link.url).href, signal);
    }
    const parsed = parsePmiReport(metricId, `${link.title} ${report.text}`);
    if (!parsed || (expectedPeriod && parsed.periodDate !== expectedPeriod)) continue;
    return { ...parsed, releaseStage: flash ? "flash" : "final", note: `Official PMI report: ${link.url}` };
  }
  return null;
}

async function fetchSpPmiArchive(
  metricId: string,
  signal?: AbortSignal,
  expectedPeriod?: string,
  flash = false,
): Promise<PmiReleaseResult | null> {
  const url = SP_PMI_ARCHIVE[metricId];
  if (!url) return null;
  const response = await fetch(url, {
    cache: "no-store",
    signal: signal ?? AbortSignal.timeout(30_000),
    headers: {
      "User-Agent": "Mozilla/5.0 (compatible; MacroHub PMI release monitor)",
      Accept: "text/html,application/xhtml+xml",
      "Accept-Language": "en-US,en;q=0.9",
    },
  });
  if (!response.ok) throw new Error(`PMI historical mirror returned HTTP ${response.status}`);

  const $ = load(await response.text());
  const monthNumbers = new Map(MONTHS.map((month, index) => [month.slice(0, 3).toLowerCase(), index + 1]));
  for (const element of $(".event-table-history__item").toArray()) {
    const row = $(element);
    const label = row.find(".event-table-history__period").first().text().replace(/\s+/g, " ").trim();
    const match = label.match(/^([A-Za-z]{3,9})\s+(20\d{2})(?:\s+(prelim\.))?$/i);
    if (!match) continue;
    const month = monthNumbers.get(match[1].slice(0, 3).toLowerCase());
    if (!month) continue;
    const periodDate = `${match[2]}-${String(month).padStart(2, "0")}-01`;
    const rowIsFlash = Boolean(match[3]);
    if (rowIsFlash !== flash || (expectedPeriod && periodDate !== expectedPeriod)) continue;

    const valueText = row.find(".event-table-history__actual").first().text().trim().replace(/,/g, "");
    const value = Number(valueText);
    const releasedAtMs = Number(row.find(".event-table-history__date").first().attr("data-date"));
    if (!valueText || !Number.isFinite(value) || value < 0 || value > 100 ||
        !Number.isFinite(releasedAtMs) || releasedAtMs <= 0 || releasedAtMs > Date.now()) continue;
    return {
      periodDate,
      value,
      rawValue: value,
      releasedAt: new Date(releasedAtMs).toISOString(),
      releaseStage: flash ? "flash" : "final",
      note: `S&P Global PMI value from the MQL5 public release archive: ${url}`,
    };
  }
  return null;
}

/**
 * Prefer the publisher's release pages. Regional pages can reject
 * unattended requests, so use the public MQL5 S&P Global archive only as a
 * checked fallback. Its reference month, flash/final label, value and release
 * timestamp must all match the scheduled observation before it is accepted.
 */
export async function fetchOfficialPmi(
  metricId: string,
  signal?: AbortSignal,
  expectedPeriod?: string,
  flash = false,
  scheduledAt?: string,
) {
  const publisher = fetchPrimaryPmi(metricId, signal, expectedPeriod, flash).then(result => {
    if (result && !result.releasedAt && scheduledAt) result.releasedAt = scheduledAt;
    return result;
  });
  if (!SP_PMI_ARCHIVE[metricId]) return publisher;

  // At a shared release instant, check the publisher and public archive at
  // once. A slow or blocked publisher must not hold up a verified mirror row.
  const archive = fetchSpPmiArchive(metricId, signal, expectedPeriod, flash);
  try {
    return await Promise.any([publisher, archive].map(async attempt => {
      const result = await attempt;
      if (!result) throw null;
      return result;
    }));
  } catch (aggregate) {
    if (!(aggregate instanceof AggregateError)) throw aggregate;
    const error = aggregate.errors.find((item: unknown) => item != null);
    if (error) throw error;
    return null;
  }
}
