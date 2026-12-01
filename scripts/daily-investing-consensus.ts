/**
 * Unified daily Investing.com consensus collector.
 *
 * Fully autonomous — no interactive prompts, no TTY required.
 * Launches a stealth Playwright browser, navigates to investing.com/economic-calendar/,
 * fetches consensus (forecast), actual, and previous values for all tracked metrics,
 * then persists to both JSON files and the database.
 *
 * Usage:
 *   npx tsx scripts/daily-investing-consensus.ts                 # today (London time)
 *   npx tsx scripts/daily-investing-consensus.ts 2026-11-23      # specific date
 *   npx tsx scripts/daily-investing-consensus.ts --mode=forecast  # pre-release run (AM)
 *   npx tsx scripts/daily-investing-consensus.ts --mode=actuals   # post-release run (PM)
 *
 * Environment:
 *   INVESTING_CDP_URL   — connect to an existing Chrome via CDP (most reliable)
 *   INVESTING_HEADLESS  — set to "1" to attempt headless (less reliable)
 *
 * Schedule (Windows Task Scheduler):
 *   schtasks /create /tn "InvestingConsensus-AM" /tr "cmd /c cd /d C:\path\to\project && npx tsx scripts/daily-investing-consensus.ts --mode=forecast" /sc daily /st 06:00
 *   schtasks /create /tn "InvestingConsensus-PM" /tr "cmd /c cd /d C:\path\to\project && npx tsx scripts/daily-investing-consensus.ts --mode=actuals"   /sc daily /st 22:00
 */
import fs from "node:fs";
import path from "node:path";
import { load } from "cheerio";
import { chromium, type BrowserContext, type Page } from "playwright";
import { isoToPickerDate } from "./investing-date-format";
import { importInvestingCalendar } from "../src/ingest/investing-calendar";
import {
  normalizeInvestingConsensus,
  persistInvestingConsensus,
} from "../src/ingest/investing-consensus";
import { ensureSchema } from "../src/ingest/pipeline";

// ─── Configuration ───────────────────────────────────────────────────────────

const API_URL =
  "https://www.investing.com/economic-calendar/Service/getCalendarFilteredData";

/** Investing.com internal country IDs */
const COUNTRY_IDS = ["5", "4", "72", "17", "22", "10", "26", "25"];

/** Two-letter codes we keep from scraped data */
const KEEP = new Set(["US", "UK", "EA", "DE", "FR", "IT", "ES", "AU"]);

const CODE_MAP: Record<string, [string, string | null]> = {
  US: ["US", "USD"],
  USD: ["US", "USD"],
  UK: ["UK", "GBP"],
  GB: ["UK", "GBP"],
  GBP: ["UK", "GBP"],
  EU: ["EA", "EUR"],
  EZ: ["EA", "EUR"],
  EA: ["EA", "EUR"],
  EUR: ["EA", "EUR"],
  DE: ["DE", "EUR"],
  FR: ["FR", "EUR"],
  IT: ["IT", "EUR"],
  ES: ["ES", "EUR"],
  AU: ["AU", "AUD"],
  AUD: ["AU", "AUD"],
};

const MONTHS: Record<string, number> = {
  january: 1, february: 2, march: 3, april: 4, may: 5, june: 6,
  july: 7, august: 8, september: 9, october: 10, november: 11, december: 12,
};

const PROFILE_DIR = path.join(process.cwd(), ".playwright-investing-daily-profile");
const DATA_DIR = path.join(process.cwd(), "data", "investing");
const LOG_DIR = path.join(process.cwd(), "data", "investing", "logs");

// ─── Types ───────────────────────────────────────────────────────────────────

interface CalendarRow {
  date: string;
  time: string;
  currency: string | null;
  country: string;
  event: string;
  importance: number | null;
  actual: string | null;
  forecast: string | null;
  previous: string | null;
}

interface CollectorResult {
  date: string;
  mode: string;
  rows: CalendarRow[];
  meta: {
    apiStatus: number;
    pagesScanned: number;
    duplicatesSkipped: number;
    fetchTimeMs: number;
  };
}

// ─── Stealth init script (injected before each page) ─────────────────────────

const STEALTH_INIT = `
  Object.defineProperty(navigator, "webdriver", { get: () => undefined });
  Object.defineProperty(navigator, "languages", { get: () => ["en-US", "en"] });
  Object.defineProperty(navigator, "plugins", {
    get: () => [{ name: "Chrome PDF Plugin" }, { name: "Chrome PDF Viewer" }],
  });
  window.chrome = { runtime: {} };
`;

// ─── Parsing ─────────────────────────────────────────────────────────────────

function clean(t: string | undefined | null): string {
  return (t || "").replace(/\u00a0/g, " ").replace(/\s+/g, " ").trim();
}

function parseHeaderDate(h: string): string | null {
  // Matches e.g. "Monday, November 23, 2026" or "November 23, 2026"
  const m = h.match(/(?:[A-Za-z]+,?\s+)?([A-Za-z]+)\s+(\d{1,2}),\s*(\d{4})/);
  if (!m) return null;
  const mo = MONTHS[m[1].toLowerCase()];
  if (!mo) return null;
  return `${m[3]}-${String(mo).padStart(2, "0")}-${String(+m[2]).padStart(2, "0")}`;
}

function parseImportance(volTitle: string | undefined): number | null {
  if (!volTitle) return null;
  if (/High/i.test(volTitle)) return 3;
  if (/Moderate/i.test(volTitle)) return 2;
  if (/Low/i.test(volTitle)) return 1;
  return null;
}

export function parseCalendarHtml(html: string, fallbackDate?: string): CalendarRow[] {
  const $ = load(html);
  const rows: CalendarRow[] = [];
  let currentDate: string | null = fallbackDate || null;

  $("tr").each((_, tr) => {
    const tds = $(tr).find("td");
    if (!tds.length) return;

    const dayText = clean($(tds[0]).text());
    if (/^(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)/i.test(dayText) && tds.length <= 2) {
      currentDate = parseHeaderDate(dayText) || currentDate;
      return;
    }
    if (tds.length < 6) return;

    const time = clean($(tds[1]).text());
    if (!/^\d{1,2}:\d{2}$/.test(time) && time !== "All Day") return;

    const code = clean($(tds[2]).text()).toUpperCase();
    const mapped = CODE_MAP[code] || [code, null];
    if (!KEEP.has(mapped[0])) return;

    const eventCell = $(tds[3]);
    const event = clean(eventCell.find("a").first().text());
    if (!event) return;

    // Try dedicated columns first, fall back to inline text
    const blob = clean(eventCell.text());
    const actM = blob.match(/Act:([^C]*?)(?:Cons:|$)/);
    const consM = blob.match(/Cons:([^P]*?)(?:Prev\.|$)/);
    const prevM = blob.match(/Prev\.?:?(.*)$/);

    let actual = clean($(tds[5]).text()) || null;
    let forecast = clean($(tds[6]).text()) || null;
    let previous = clean($(tds[7]).text()) || null;
    if (!actual && actM) actual = clean(actM[1]);
    if (!forecast && consM) forecast = clean(consM[1]);
    if (!previous && prevM) previous = clean(prevM[1]);
    if (actual === "-" || actual === "") actual = null;
    if (forecast === "-" || forecast === "") forecast = null;
    if (previous === "-" || previous === "") previous = null;

    rows.push({
      date: currentDate || fallbackDate || "",
      time: time === "All Day" ? "00:00" : time,
      currency: mapped[1],
      country: mapped[0],
      event,
      importance: parseImportance($(tr).find('[title*="Volatility"]').attr("title")),
      actual,
      forecast,
      previous,
    });
  });

  return rows.filter((r) => r.date && r.event);
}

// ─── Browser management ──────────────────────────────────────────────────────

function log(msg: string) {
  const ts = new Date().toISOString();
  const line = `[${ts}] ${msg}`;
  console.log(line);
  // Also append to daily log file
  try {
    fs.mkdirSync(LOG_DIR, { recursive: true });
    fs.appendFileSync(
      path.join(LOG_DIR, `${ts.slice(0, 10)}.log`),
      line + "\n"
    );
  } catch { /* logging should never crash the collector */ }
}

async function humanPause(page: Page, minMs = 2000, maxMs = 4000) {
  await page.waitForTimeout(minMs + Math.floor(Math.random() * (maxMs - minMs)));
}

async function humanMouseJitter(page: Page) {
  const vp = page.viewportSize() ?? { width: 1400, height: 900 };
  for (let i = 0; i < 2 + Math.floor(Math.random() * 2); i++) {
    const x = 120 + Math.floor(Math.random() * (vp.width - 240));
    const y = 120 + Math.floor(Math.random() * (vp.height - 240));
    await page.mouse.move(x, y, { steps: 8 + Math.floor(Math.random() * 14) });
    await page.waitForTimeout(200 + Math.floor(Math.random() * 400));
  }
}

async function humanScroll(page: Page) {
  const delta = 80 + Math.floor(Math.random() * 220);
  await page.mouse.wheel(0, delta);
  await page.waitForTimeout(800 + Math.floor(Math.random() * 1200));
}

async function isCloudflareChallenge(page: Page): Promise<boolean> {
  const title = (await page.title()).toLowerCase();
  if (/just a moment|verify you are human|checking your browser|attention required/.test(title)) {
    return true;
  }
  const cfFrame = page.locator('iframe[src*="challenges.cloudflare"], iframe[title*="Cloudflare"]');
  if (await cfFrame.count()) return true;
  const body = (await page.locator("body").innerText().catch(() => "")).toLowerCase();
  return /verify you are human|checking if the site connection is secure/.test(body);
}

async function tryClickTurnstile(page: Page): Promise<boolean> {
  try {
    const cfFrame = page.frameLocator('iframe[src*="challenges.cloudflare.com"]');
    const checkbox = cfFrame.locator('input[type="checkbox"], .cb-i, #challenge-stage');
    if ((await checkbox.count()) > 0) {
      log("Cloudflare Turnstile checkbox located — attempting human-like click…");
      await page.waitForTimeout(1000 + Math.floor(Math.random() * 1000));
      const box = await checkbox.first().boundingBox();
      if (box) {
        await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps: 12 });
        await page.waitForTimeout(200);
        await page.mouse.down();
        await page.waitForTimeout(100);
        await page.mouse.up();
        log("Clicked Turnstile checkbox via mouse coordinates");
        return true;
      }
      await checkbox.first().click({ timeout: 5000 });
      log("Clicked Turnstile checkbox via locator");
      return true;
    }
  } catch {
    // Turnstile click failed or not in frame
  }
  return false;
}

async function waitForCalendarReady(page: Page, maxMs = 300_000): Promise<boolean> {
  const start = Date.now();
  let warned = false;
  let lastTurnstileAttempt = 0;

  while (Date.now() - start < maxMs) {
    if (page.isClosed()) return false;
    if ((await page.locator("table[class*=datatable]").count()) > 0) {
      await humanPause(page, 2000, 4000);
      return true;
    }

    const onChallenge = await isCloudflareChallenge(page);
    if (onChallenge) {
      if (!warned) {
        log("Cloudflare challenge detected — attempting auto-click or waiting for clearance…");
        warned = true;
      }
      // Attempt click every 6-10 seconds
      if (Date.now() - lastTurnstileAttempt > 7000) {
        lastTurnstileAttempt = Date.now();
        await tryClickTurnstile(page);
      }
    } else {
      await humanMouseJitter(page).catch(() => {});
      if (Math.random() > 0.6) await humanScroll(page).catch(() => {});
    }

    await page.waitForTimeout(3000 + Math.floor(Math.random() * 2000));
  }

  return (await page.locator("table[class*=datatable]").count()) > 0;
}

async function dismissOverlays(page: Page) {
  // Remove regwall and popup overlays directly via DOM
  await page.evaluate(() => {
    for (const sel of [
      "#regwall-container",
      '[class*="auth_popup"]',
      '[class*="modal"]',
      '[data-test="modal"]',
      ".popupContainer",
      '[id*="overlay"]',
    ]) {
      for (const el of document.querySelectorAll(sel)) {
        (el as HTMLElement).style.display = "none";
        el.remove();
      }
    }
  }).catch(() => {});

  await page.keyboard.press("Escape").catch(() => {});
  await humanPause(page, 500, 1000);

  // Click close buttons if any remain
  for (const label of ["Close", "Accept All", "I Agree", "Accept", "Not now", "Maybe later"]) {
    const btn = page.getByRole("button", { name: new RegExp(label, "i") });
    if (await btn.count()) {
      await btn.first().click({ timeout: 2000 }).catch(() => {});
      await humanPause(page, 500, 1000);
      break;
    }
  }
}

async function launchBrowser(): Promise<{ context: BrowserContext; page: Page; usedCdp: boolean }> {
  // Method 1: CDP to existing Chrome (most reliable)
  const cdpUrl = process.env.INVESTING_CDP_URL;
  if (cdpUrl) {
    log(`Connecting via CDP: ${cdpUrl}`);
    const browser = await chromium.connectOverCDP(cdpUrl);
    const context = browser.contexts()[0] ?? (await browser.newContext());
    const page = context.pages()[0] ?? (await context.newPage());
    return { context, page, usedCdp: true };
  }

  // Method 2: Stealth persistent-profile Playwright
  const headless = process.env.INVESTING_HEADLESS === "1";
  log(`Launching Playwright (headless=${headless}, profile=${PROFILE_DIR})`);

  // Heal stale singleton locks on Windows
  for (const name of ["SingletonLock", "SingletonCookie", "SingletonSocket"]) {
    const p = path.join(PROFILE_DIR, name);
    try { if (fs.existsSync(p)) fs.rmSync(p, { force: true }); } catch { /* ignore */ }
  }

  fs.mkdirSync(PROFILE_DIR, { recursive: true });

  const context = await chromium.launchPersistentContext(PROFILE_DIR, {
    headless,
    channel: "chrome",
    slowMo: 80,
    locale: "en-US",
    timezoneId: "Europe/London",
    viewport: { width: 1400, height: 900 },
    ignoreDefaultArgs: ["--enable-automation"],
    args: [
      "--disable-blink-features=AutomationControlled",
      "--disable-infobars",
      "--no-first-run",
      "--no-default-browser-check",
    ],
  });

  await context.addInitScript(STEALTH_INIT);
  const page = context.pages()[0] ?? (await context.newPage());

  // Let browser settle before navigating
  await page.waitForTimeout(2000 + Math.floor(Math.random() * 3000));

  return { context, page, usedCdp: false };
}

// ─── Calendar navigation ─────────────────────────────────────────────────────

async function navigateToCalendar(page: Page): Promise<void> {
  // Warm up: visit homepage first (reduces Cloudflare suspicion)
  log("Warming up: homepage → calendar…");
  await page.goto("https://www.investing.com/", {
    waitUntil: "domcontentloaded",
    timeout: 120_000,
  });
  await humanPause(page, 4000, 7000);
  await humanMouseJitter(page);
  await humanScroll(page);
  await humanPause(page, 2000, 4000);

  // Navigate to calendar
  await page.goto("https://www.investing.com/economic-calendar/", {
    waitUntil: "domcontentloaded",
    timeout: 120_000,
  });
  await humanPause(page, 4000, 8000);
  await humanScroll(page);

  const ready = await waitForCalendarReady(page);
  if (!ready) {
    throw new Error("Calendar did not load after warm-up — Cloudflare may require manual intervention");
  }

  await dismissOverlays(page);
  await humanPause(page, 1500, 3000);
  log("Calendar page loaded successfully");
}

async function setTimezoneToLondon(page: Page): Promise<void> {
  try {
    // Click "Current Time:" to open timezone dropdown
    const currentTimeLabel = page.getByText("Current Time:", { exact: true });
    if (await currentTimeLabel.count()) {
      await currentTimeLabel.click();
      const londonOption = page.getByText(/Dublin, Edinburgh, Lisbon, London/).last();
      await londonOption.waitFor({ state: "visible", timeout: 10000 });
      await londonOption.evaluate(el => (el as HTMLElement).click());
      await humanPause(page, 1000, 2000);
      log("Timezone set to London");
    }

    // Set display mode to "time only"
    const displayTimeLabel = page.getByText("Display Time:", { exact: true });
    if (await displayTimeLabel.count()) {
      await displayTimeLabel.click();
      await page.getByRole("radio", { name: "Display time only" }).check();
      await humanPause(page, 500, 1000);
    }
  } catch (err) {
    log(`Warning: Could not set timezone programmatically (${err}). Proceeding with current setting.`);
  }
}

// ─── Data fetching via browser-side API call ─────────────────────────────────

async function fetchCalendarApiPage(
  page: Page,
  dateFrom: string,
  dateTo: string,
  limitFrom: number
): Promise<{ html: string; status: number; events: number }> {
  return page.evaluate(
    async ({ apiUrl, dateFrom, dateTo, limitFrom, countryIds }) => {
      const body = new URLSearchParams();
      for (const id of countryIds) body.append("country[]", id);
      body.append("importance[]", "1");
      body.append("importance[]", "2");
      body.append("importance[]", "3");
      body.set("dateFrom", dateFrom);
      body.set("dateTo", dateTo);
      body.set("timeZone", "55"); // Europe/London
      body.set("timeFilter", "timeRemain");
      body.set("currentTab", "custom");
      body.set("limit_from", String(limitFrom));

      const resp = await fetch(apiUrl, {
        method: "POST",
        credentials: "include",
        headers: {
          "X-Requested-With": "XMLHttpRequest",
          Accept: "application/json, text/javascript, */*; q=0.01",
          "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        },
        body: body.toString(),
      });

      const text = await resp.text();
      if (!resp.ok) return { html: "", status: resp.status, events: 0 };

      let data = "";
      try {
        data = JSON.parse(text).data ?? "";
      } catch {
        data = text;
      }

      return {
        html: data,
        status: resp.status,
        events: (data.match(/js-event-item/g) || []).length,
      };
    },
    { apiUrl: API_URL, dateFrom, dateTo, limitFrom, countryIds: COUNTRY_IDS }
  );
}

async function fetchAllCalendarRows(
  page: Page,
  date: string
): Promise<{ rows: CalendarRow[]; pagesScanned: number; apiStatus: number }> {
  // Strategy 1: Extract directly from the rendered page DOM (fastest & most reliable)
  log("Extracting calendar data directly from page DOM…");
  await dismissOverlays(page);

  // If "Today" button exists, ensure it is selected
  const todayBtn = page.getByRole("button", { name: "Today", exact: true });
  if (await todayBtn.count()) {
    await todayBtn.first().click().catch(() => {});
    await humanPause(page, 1500, 2500);
    await dismissOverlays(page);
  }

  // Click "Load more" to paginate the visible DOM table
  let loadMoreClicks = 0;
  for (let i = 0; i < 20; i++) {
    const more = page.getByRole("button", { name: /Load more/i });
    if (!(await more.isVisible().catch(() => false))) break;

    const before = await page.locator("table tr").count();
    await more.click({ timeout: 4000 }).catch(() => {});
    loadMoreClicks++;
    await humanPause(page, 1500, 2500);
    const after = await page.locator("table tr").count();
    if (after <= before) break;
  }
  if (loadMoreClicks > 0) {
    log(`Expanded DOM table via "Load more" (${loadMoreClicks} clicks)`);
  }

  const html = await page.content();
  const domRows = parseCalendarHtml(html, date);

  if (domRows.length > 0) {
    log(`Successfully extracted ${domRows.length} events directly from page DOM`);
    domRows.sort((a, b) => `${a.date} ${a.time}`.localeCompare(`${b.date} ${b.time}`));
    return { rows: domRows, pagesScanned: 1 + loadMoreClicks, apiStatus: 200 };
  }

  // Strategy 2: Fallback to internal API call
  log("DOM extraction yielded 0 rows — falling back to internal API…");
  const pickerDate = isoToPickerDate(date);
  const all: CalendarRow[] = [];
  const seen = new Set<string>();
  let apiStatus = 0;
  let pagesScanned = 0;

  for (let pageNum = 0; pageNum < 50; pageNum++) {
    const batch = await fetchCalendarApiPage(page, pickerDate, pickerDate, pageNum);
    pagesScanned++;
    apiStatus = batch.status;

    if (batch.status !== 200 || !batch.html) {
      if (pageNum === 0) {
        log(`Warning: Internal API returned HTTP ${batch.status}`);
      }
      break;
    }

    let added = 0;
    for (const row of parseCalendarHtml(batch.html, date)) {
      const key = `${row.date}|${row.time}|${row.country}|${row.event}`;
      if (seen.has(key)) continue;
      seen.add(key);
      all.push(row);
      added++;
    }

    if (!added || batch.events < 180) break;
    await humanPause(page, 1000, 2000);
  }

  all.sort((a, b) => `${a.date} ${a.time}`.localeCompare(`${b.date} ${b.time}`));
  return { rows: all, pagesScanned, apiStatus };
}

// ─── Persistence ─────────────────────────────────────────────────────────────

function writeJsonDump(date: string, mode: string, result: CollectorResult): string {
  fs.mkdirSync(DATA_DIR, { recursive: true });
  const outFile = path.join(DATA_DIR, `consensus-${date}-${mode}.json`);

  const dump = {
    source: "investing",
    timezone: "Europe/London",
    collector: "daily-investing-consensus",
    capturedAt: new Date().toISOString(),
    mode,
    date,
    note: "Automated daily consensus capture via getCalendarFilteredData; Europe/London wall times",
    meta: result.meta,
    rows: result.rows,
  };

  // Merge with existing file if it exists (upsert rows)
  if (fs.existsSync(outFile)) {
    try {
      const existing = JSON.parse(fs.readFileSync(outFile, "utf8")) as typeof dump;
      const existingSeen = new Map(
        existing.rows.map((r: CalendarRow, i: number) => [`${r.date}|${r.time}|${r.country}|${r.event}`, i])
      );
      for (const row of result.rows) {
        const key = `${row.date}|${row.time}|${row.country}|${row.event}`;
        const idx = existingSeen.get(key);
        if (idx !== undefined) {
          existing.rows[idx] = row; // Update with newer data (may have actuals now)
        } else {
          existing.rows.push(row);
        }
      }
      dump.rows = existing.rows;
    } catch {
      log("Warning: Could not merge with existing file — overwriting");
    }
  }

  fs.writeFileSync(outFile, JSON.stringify(dump, null, 2));
  return outFile;
}

async function persistToDb(date: string, rows: CalendarRow[]): Promise<{
  calendarImported: number;
  consensusPersisted: number;
}> {
  await ensureSchema();

  // 1. Import all rows into calendar_events table
  const dumpFile = `daily-consensus-${date}`;
  const importResult = await importInvestingCalendar(
    rows.map(row => ({ ...row })),
    dumpFile
  );
  log(`Calendar DB: imported ${importResult.rows} rows (${importResult.mapped} mapped to metrics)`);

  // 2. Persist consensus forecasts to archive
  let consensusPersisted = 0;
  try {
    const normalized = normalizeInvestingConsensus(
      { complete: true, date, rows },
      date
    );
    if (normalized.events.length > 0) {
      const result = await persistInvestingConsensus([normalized], date);
      consensusPersisted = result.forecasts;
      log(`Consensus DB: archived ${result.forecasts} forecasts`);
    }
  } catch (err) {
    // normalizeInvestingConsensus may throw if date filter doesn't match —
    // this happens when the API returns events from adjacent days too
    log(`Warning: Consensus normalization skipped (${err})`);

    // Try date-by-date normalization as fallback
    const dateGroups = new Map<string, CalendarRow[]>();
    for (const row of rows) {
      const list = dateGroups.get(row.date) ?? [];
      list.push(row);
      dateGroups.set(row.date, list);
    }

    const batches = [];
    for (const [d, group] of dateGroups) {
      try {
        batches.push(normalizeInvestingConsensus(
          { complete: true, date: d, rows: group },
          d
        ));
      } catch { /* skip dates that fail normalization */ }
    }

    if (batches.length) {
      const result = await persistInvestingConsensus(batches, date);
      consensusPersisted = result.forecasts;
      log(`Consensus DB (date-split fallback): archived ${result.forecasts} forecasts`);
    }
  }

  return { calendarImported: importResult.rows, consensusPersisted };
}

// ─── Screenshot on failure ───────────────────────────────────────────────────

async function saveFailureScreenshot(page: Page, date: string, reason: string) {
  try {
    fs.mkdirSync(LOG_DIR, { recursive: true });
    const name = `failure-${date}-${Date.now()}.png`;
    await page.screenshot({ path: path.join(LOG_DIR, name), fullPage: true });
    log(`Failure screenshot saved: ${name} (reason: ${reason})`);
  } catch (err) {
    log(`Could not save failure screenshot: ${err}`);
  }
}

// ─── Main ────────────────────────────────────────────────────────────────────

function parseCliArgs() {
  const args = process.argv.slice(2);
  let date: string | null = null;
  let mode = "both"; // "forecast" | "actuals" | "both"
  let maxRetries = 2;

  for (const arg of args) {
    if (arg.startsWith("--mode=")) {
      mode = arg.slice(7);
    } else if (arg.startsWith("--retries=")) {
      maxRetries = parseInt(arg.slice(10), 10);
    } else if (/^\d{4}-\d{2}-\d{2}$/.test(arg)) {
      date = arg;
    }
  }

  // Default to today in London timezone
  if (!date) {
    date = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Europe/London",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).format(new Date());
  }

  return { date, mode, maxRetries };
}

async function runCollector(date: string, mode: string): Promise<CollectorResult> {
  const { context, page, usedCdp } = await launchBrowser();

  try {
    // If not CDP (which is an already-open browser), do the warm-up navigation
    if (!usedCdp) {
      await navigateToCalendar(page);
    } else {
      // For CDP, just go directly to the calendar
      log("CDP: navigating to calendar…");
      await page.goto("https://www.investing.com/economic-calendar/", {
        waitUntil: "domcontentloaded",
        timeout: 60_000,
      });
      await humanPause(page, 3000, 5000);
      await dismissOverlays(page);

      const ready = await waitForCalendarReady(page, 60_000);
      if (!ready) {
        throw new Error("Calendar did not load via CDP");
      }
    }

    // Set timezone to London programmatically
    await setTimezoneToLondon(page);

    // Fetch all calendar data via the internal API
    log(`Fetching calendar data for ${date} (mode: ${mode})…`);
    const fetchStart = Date.now();
    const { rows, pagesScanned, apiStatus } = await fetchAllCalendarRows(page, date);
    const fetchTimeMs = Date.now() - fetchStart;

    if (rows.length === 0) {
      await saveFailureScreenshot(page, date, "no-rows-returned");
      throw new Error(`No calendar rows returned for ${date} (API status: ${apiStatus})`);
    }

    const withForecast = rows.filter((r) => r.forecast);
    const withActual = rows.filter((r) => r.actual);

    log(
      `Fetched ${rows.length} events: ${withForecast.length} with forecast, ` +
      `${withActual.length} with actual (${pagesScanned} pages, ${fetchTimeMs}ms)`
    );

    return {
      date,
      mode,
      rows,
      meta: {
        apiStatus,
        pagesScanned,
        duplicatesSkipped: 0,
        fetchTimeMs,
      },
    };
  } catch (err) {
    await saveFailureScreenshot(page, date, String(err)).catch(() => {});
    throw err;
  } finally {
    if (!usedCdp) {
      await context.close().catch(() => {});
    }
  }
}

async function main() {
  const { date, mode, maxRetries } = parseCliArgs();

  log("═══════════════════════════════════════════════════════════════");
  log(`Daily Investing.com Consensus Collector`);
  log(`Date: ${date} | Mode: ${mode} | Max retries: ${maxRetries}`);
  log("═══════════════════════════════════════════════════════════════");

  let lastError: Error | null = null;

  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    if (attempt > 0) {
      const delayMs = 30_000 * attempt; // 30s, 60s, 90s…
      log(`Retry ${attempt}/${maxRetries} in ${delayMs / 1000}s…`);
      await new Promise((r) => setTimeout(r, delayMs));
    }

    try {
      const result = await runCollector(date, mode);

      // Write JSON dump
      const outFile = writeJsonDump(date, mode, result);
      log(`JSON dump: ${outFile}`);

      // Persist to database
      const dbResult = await persistToDb(date, result.rows);

      // Summary
      const summary = {
        date,
        mode,
        status: "success",
        attempt: attempt + 1,
        totalEvents: result.rows.length,
        withForecast: result.rows.filter((r) => r.forecast).length,
        withActual: result.rows.filter((r) => r.actual).length,
        byCountry: {
          US: result.rows.filter((r) => r.country === "US").length,
          UK: result.rows.filter((r) => r.country === "UK").length,
          EA: result.rows.filter((r) => r.country === "EA").length,
          DE: result.rows.filter((r) => r.country === "DE").length,
          FR: result.rows.filter((r) => r.country === "FR").length,
          IT: result.rows.filter((r) => r.country === "IT").length,
          ES: result.rows.filter((r) => r.country === "ES").length,
          AU: result.rows.filter((r) => r.country === "AU").length,
        },
        calendarImported: dbResult.calendarImported,
        consensusArchived: dbResult.consensusPersisted,
        pagesScanned: result.meta.pagesScanned,
        fetchTimeMs: result.meta.fetchTimeMs,
        outFile,
      };

      log("═══════════════════════════════════════════════════════════════");
      log("Collection complete!");
      log(JSON.stringify(summary, null, 2));
      log("═══════════════════════════════════════════════════════════════");

      return; // Success — exit
    } catch (err) {
      lastError = err instanceof Error ? err : new Error(String(err));
      log(`Attempt ${attempt + 1} failed: ${lastError.message}`);
    }
  }

  // All retries exhausted
  log(`FAILED after ${maxRetries + 1} attempts: ${lastError?.message}`);
  process.exitCode = 1;
}

if (
  process.argv[1]?.includes("daily-investing-consensus") &&
  !process.argv[1]?.includes(".test.")
) {
  main().catch((err) => {
    log(`Fatal: ${err}`);
    console.error(err);
    process.exitCode = 1;
  });
}
