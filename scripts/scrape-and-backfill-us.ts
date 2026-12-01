/**
 * Scrapes US economic calendar history from Investing.com from 2010 to current date.
 * Simulates human browsing with pauses, jitter, and scrolling.
 * Handles rate limits (429) gracefully with backoff and retry.
 * Backfills data/dashboard-release-history.db with consensus, first release, and revised values.
 */
import fs from "fs";
import path from "path";
import { chromium, type Page } from "playwright";
import * as cheerio from "cheerio";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { createClient } from "@libsql/client";
import {
  detectTransformHint,
  investingToCatalogScale,
  mapInvestingEvent,
} from "../src/catalog/investing-map";

const PROFILE_DIR = path.resolve(".playwright-investing-test-profile");
const DATA_DIR = path.resolve("data/investing");

const MONTHS: Record<string, number> = {
  january: 1, february: 2, march: 3, april: 4, may: 5, june: 6,
  july: 7, august: 8, september: 9, october: 10, november: 11, december: 12,
  jan: 1, feb: 2, mar: 3, apr: 4, jun: 6, jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12,
};

const LOG_FILE = path.resolve("data/investing/us-scrape.log");

function log(msg: string) {
  const line = `[${new Date().toISOString()}] ${msg}`;
  console.log(line);
  try {
    fs.mkdirSync(DATA_DIR, { recursive: true });
    fs.appendFileSync(LOG_FILE, line + "\n", "utf8");
  } catch {}
}

function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms));
}

async function humanPause(minMs = 3500, maxMs = 5500) {
  const ms = minMs + Math.floor(Math.random() * (maxMs - minMs));
  await sleep(ms);
}

function parseHeaderDate(text: string): string | null {
  const m = text.match(/(?:[A-Za-z]+,?\s+)?([A-Za-z]+)\s+(\d{1,2}),\s*(\d{4})/);
  if (!m) return null;
  const monthNum = MONTHS[m[1].toLowerCase()];
  if (!monthNum) return null;
  return `${m[3]}-${String(monthNum).padStart(2, "0")}-${String(+m[2]).padStart(2, "0")}`;
}

function clean(t: string | undefined | null): string {
  return (t || "").replace(/\u00a0/g, " ").replace(/\s+/g, " ").trim();
}

interface USEventRow {
  date: string;
  time: string;
  country: string;
  currency: string;
  event: string;
  importance: number | null;
  actual: string | null;
  forecast: string | null;
  previous: string | null;
  source_event_id: string;
}

function parseUSCalendarHtml(html: string): { rows: USEventRow[]; datesFound: string[] } {
  const $ = cheerio.load(`<table><tbody>${html}</tbody></table>`);
  const rows: USEventRow[] = [];
  const datesFound: string[] = [];
  let currentDate = "";

  $("tr").each((_, tr) => {
    const text = clean($(tr).text());
    const tds = $(tr).find("td");

    if (tds.length <= 2) {
      const headerDate = parseHeaderDate(text);
      if (headerDate) {
        currentDate = headerDate;
        datesFound.push(currentDate);
      }
      return;
    }

    if (tds.length < 5) return;

    const time = clean($(tds[0]).text());
    const currency = clean($(tds[1]).text()).toUpperCase();
    const impTitle = $(tds[2]).attr("title") || "";
    let importance: number | null = null;
    if (/High/i.test(impTitle)) importance = 3;
    else if (/Moderate/i.test(impTitle)) importance = 2;
    else if (/Low/i.test(impTitle)) importance = 1;

    const eventAnchor = $(tds[3]).find("a").first();
    const event = clean(eventAnchor.text() || $(tds[3]).text());
    if (!event) return;

    let actual = clean($(tds[4]).text()) || null;
    let forecast = clean($(tds[5]).text()) || null;
    let previous = clean($(tds[6]).text()) || null;

    if (actual === "-" || actual === "") actual = null;
    if (forecast === "-" || forecast === "") forecast = null;
    if (previous === "-" || previous === "") previous = null;

    const trId = $(tr).attr("id") || "";
    const eventAttrId = $(tr).attr("event_attr_id") || "";
    const source_event_id = eventAttrId || trId.replace("eventRowId_", "") || `${currentDate}-${time}-${event}`;

    rows.push({
      date: currentDate,
      time: time === "All Day" ? "00:00" : time,
      country: "US",
      currency: currency || "USD",
      event,
      importance,
      actual,
      forecast,
      previous,
      source_event_id,
    });
  });

  return { rows, datesFound };
}

async function scrapeUSYear(page: Page, year: number, maxYear: number): Promise<{ file: string; wasFetched: boolean }> {
  const isCurrentYear = year === maxYear;
  const dateFrom = `${year}-01-01`;
  const dateTo = isCurrentYear
    ? new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/London" }).format(new Date())
    : `${year}-12-31`;

  const outFile = path.join(DATA_DIR, `${year}-US-history.json`);

  // Check if year was already fully scraped (>= 800 events)
  if (fs.existsSync(outFile)) {
    try {
      const existing = JSON.parse(fs.readFileSync(outFile, "utf8"));
      if (existing.rows && existing.rows.length >= 800 && !isCurrentYear) {
        log(`[${year}] Already scraped with ${existing.rows.length} events. Skipping fetch.`);
        return { file: outFile, wasFetched: false };
      }
    } catch {
      // re-scrape if corrupt
    }
  }

  log(`--- Scraping US calendar for ${year} (${dateFrom} → ${dateTo}) ---`);

  const allRows: USEventRow[] = [];
  const seenKeys = new Set<string>();
  let limitFrom = 0;
  let keepLoading = true;
  let retryCount = 0;

  while (keepLoading) {
    log(`[${year}] Loading page limit_from=${limitFrom}...`);

    // Simulate human mouse interaction
    await page.mouse.move(200 + Math.random() * 400, 300 + Math.random() * 300, { steps: 5 });

    const response = await page.evaluate(
      async ({ dateFrom, dateTo, limitFrom }) => {
        const body = new URLSearchParams();
        body.append("country[]", "5"); // US internal id
        body.append("importance[]", "1");
        body.append("importance[]", "2");
        body.append("importance[]", "3");
        body.set("dateFrom", dateFrom);
        body.set("dateTo", dateTo);
        body.set("timeZone", "55"); // Europe/London
        body.set("timeFilter", "timeRemain");
        body.set("currentTab", "custom");
        body.set("limit_from", String(limitFrom));

        const resp = await fetch(
          "https://www.investing.com/economic-calendar/Service/getCalendarFilteredData",
          {
            method: "POST",
            credentials: "include",
            headers: {
              "X-Requested-With": "XMLHttpRequest",
              Accept: "application/json, text/javascript, */*; q=0.01",
              "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            },
            body: body.toString(),
          }
        );

        if (!resp.ok) return { status: resp.status, data: "", rows_num: 0 };
        const json = await resp.json().catch(() => ({}));
        return {
          status: resp.status,
          data: (json.data as string) || "",
          rows_num: (json.rows_num as number) || 0,
        };
      },
      { dateFrom, dateTo, limitFrom }
    );

    if (response.status === 429) {
      retryCount++;
      if (retryCount >= 5) {
        log(`[${year}] Rate limited on limit_from=${limitFrom} (retry 5/5). Saving partial and moving on.`);
        break;
      }
      // Exponential backoff: 90s, 150s, 210s, 270s
      const backoffSec = 90 + retryCount * 60;
      log(`[${year}] Rate limited (429). Waiting ${backoffSec}s then re-navigating (retry ${retryCount}/5)...`);
      await sleep(backoffSec * 1000);
      await page.goto("https://www.investing.com/economic-calendar/", { waitUntil: "domcontentloaded", timeout: 60000 }).catch(() => {});
      await humanPause(5000, 10000);
      continue;
    }

    if (response.status !== 200 || !response.data) {
      if (retryCount < 2) {
        retryCount++;
        log(`[${year}] Response status=${response.status}. Re-navigating to calendar to refresh session...`);
        await page.goto("https://www.investing.com/economic-calendar/", { waitUntil: "domcontentloaded", timeout: 30000 }).catch(() => {});
        await sleep(5000);
        continue;
      }
      log(`[${year}] Empty or non-200 response (status=${response.status}). Done.`);
      break;
    }
    retryCount = 0;

    const { rows } = parseUSCalendarHtml(response.data);
    let newRowsCount = 0;

    for (const r of rows) {
      if (!r.date) continue;
      const key = `${r.date}|${r.time}|${r.event}`;
      if (!seenKeys.has(key)) {
        seenKeys.add(key);
        allRows.push(r);
        newRowsCount++;
      }
    }

    log(`[${year}] Page ${limitFrom}: fetched ${rows.length} rows, ${newRowsCount} new (total: ${allRows.length}, reported rows_num=${response.rows_num})`);

    // Human-like pause and wheel scrolling
    await page.mouse.wheel(0, 150 + Math.random() * 200);
    await humanPause(5000, 8000);

    if (response.rows_num < 200 || newRowsCount === 0 || limitFrom >= 50) {
      log(`[${year}] Completed. Total events: ${allRows.length}`);
      keepLoading = false;
    } else {
      limitFrom++;
    }
  }

  const payload = {
    source: "investing",
    timezone: "Europe/London",
    range: { from: dateFrom, to: dateTo },
    note: "US calendar history captured from Investing.com via headless Chrome with load-more pagination",
    rows: allRows,
  };

  fs.mkdirSync(DATA_DIR, { recursive: true });
  fs.writeFileSync(outFile, JSON.stringify(payload, null, 2), "utf8");
  log(`[${year}] Saved ${allRows.length} events to ${outFile}`);
  return { file: outFile, wasFetched: true };
}

// ─── Backfill into dashboard-release-history.db ─────────────────────────────────

const MONTH_NAMES = new Map(
  ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"].map(
    (month, index) => [month.toLowerCase(), index + 1] as const
  )
);

function parseNumber(input: unknown): number | null {
  if (typeof input !== "string" || !input.trim()) return null;
  const match = input.trim().replace(/,/g, "").replace(/\u2212/g, "-")
    .match(/^([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*([KMBT])?\s*%?$/i);
  if (!match) return null;
  const multiplier: Record<string, number> = { K: 1e3, M: 1e6, B: 1e9, T: 1e12 };
  const result = Number(match[1]) * (multiplier[(match[2] ?? "").toUpperCase()] ?? 1);
  return Number.isFinite(result) ? result : null;
}

function toLondonIso(day: string, time: string): string {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || !/^\d{1,2}:\d{2}$/.test(time)) {
    throw new Error(`Invalid calendar date/time: ${day} ${time}`);
  }
  const [year, month, date] = day.split("-").map(Number);
  const [hour, minute] = time.split(":").map(Number);
  const desired = Date.UTC(year, month - 1, date, hour, minute);
  let timestamp = desired;
  const formatter = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/London", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });
  for (let i = 0; i < 3; i++) {
    const parts = Object.fromEntries(formatter.formatToParts(new Date(timestamp)).map((part) => [part.type, part.value]));
    timestamp += desired - Date.UTC(
      Number(parts.year), Number(parts.month) - 1, Number(parts.day), Number(parts.hour), Number(parts.minute)
    );
  }
  return new Date(timestamp).toISOString();
}

function referencePeriod(event: string, releasedAt: string, frequency: string): string | null {
  const type = frequency.toLowerCase();
  const yearReleased = Number(releasedAt.slice(0, 4));
  const releaseMonth = Number(releasedAt.slice(5, 7));

  if (type === "monthly") {
    const match = event.match(/\((Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\)\s*$/i);
    let periodMonth = match ? MONTH_NAMES.get(match[1].toLowerCase()) : null;
    if (!periodMonth) {
      periodMonth = releaseMonth === 1 ? 12 : releaseMonth - 1;
    }
    let year = yearReleased;
    if (periodMonth >= releaseMonth) year -= 1;
    return `${year}-${String(periodMonth).padStart(2, "0")}-01`;
  }

  if (type === "quarterly") {
    const match = event.match(/\((?:Q([1-4])|([1-4])Q)\)\s*$/i);
    const releaseQuarter = Math.ceil(releaseMonth / 3);
    const quarter = match
      ? Number(match[1] ?? match[2])
      : releaseQuarter === 1 ? 4 : releaseQuarter - 1;
    let year = yearReleased;
    if (quarter >= releaseQuarter) year -= 1;
    const month = (quarter - 1) * 3 + 1;
    return `${year}-${String(month).padStart(2, "0")}-01`;
  }

  if (type === "annual") {
    const match = event.match(/\((19\d{2}|20\d{2})\)\s*$/);
    return match ? `${match[1]}-01-01` : null;
  }

  if (type === "weekly") {
    // Check if event title contains a specific date e.g. (Nov/14) or (Nov 14)
    const titleDateMatch = event.match(/\((Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[/ ](\d{1,2})\)/i);
    if (titleDateMatch) {
      const mo = MONTH_NAMES.get(titleDateMatch[1].toLowerCase());
      if (mo) {
        let yr = yearReleased;
        if (mo === 12 && releaseMonth === 1) yr -= 1;
        return `${yr}-${String(mo).padStart(2, "0")}-${String(Number(titleDateMatch[2])).padStart(2, "0")}`;
      }
    }
    // Default to Saturday ending the prior survey week
    const releaseDate = new Date(releasedAt.slice(0, 10) + "T12:00:00Z");
    const dayOfWeek = releaseDate.getUTCDay(); // 0: Sun ... 6: Sat
    const daysBack = dayOfWeek === 6 ? 7 : dayOfWeek + 1;
    const satDate = new Date(releaseDate.getTime() - daysBack * 86400000);
    return satDate.toISOString().slice(0, 10);
  }

  return null;
}

function scaled(value: unknown, metricId: string): number | null {
  const parsed = parseNumber(value);
  return parsed === null ? null : parsed * investingToCatalogScale(metricId);
}

async function backfillSingleFile(file: string) {
  const targetPath = resolve("data/dashboard-release-history.db");
  const client = createClient({ url: pathToFileURL(targetPath).href });

  try {
    const metricResult = await client.execute("SELECT id, frequency, name, short_name, transform FROM metrics");
    const metricMetadata = new Map(metricResult.rows.map((row) => [String(row.id), {
      frequency: String(row.frequency),
      name: String(row.name),
      shortName: String(row.short_name),
      transform: String(row.transform).toLowerCase(),
    }]));

    const capture = JSON.parse(fs.readFileSync(file, "utf8")) as {
      rows: USEventRow[];
      range: { from: string; to: string };
    };

    if (!capture.rows?.length) {
      log(`  ${file}: no rows to backfill.`);
      return;
    }

    const candidatesByKey = new Map<string, Array<{
      metricId: string;
      referencePeriod: string;
      releasedAt: string;
      actual: number | null;
      consensus: number | null;
      row: USEventRow;
    }>>();

    for (const row of capture.rows) {
      const metricId = mapInvestingEvent({ eventName: row.event, country: "US", currency: "USD" });
      if (!metricId) continue;

      const metric = metricMetadata.get(metricId);
      if (!metric || !["monthly", "quarterly", "annual", "weekly"].includes(metric.frequency.toLowerCase())) {
        continue;
      }

      const eventName = row.event.toLowerCase();
      const targetName = `${metric.name} ${metric.shortName}`.toLowerCase();
      if (/\bcore\b/.test(eventName) && !/\bcore\b/.test(targetName)) continue;

      const eventHint = detectTransformHint(row.event);
      const transformHint = metric.transform.match(/pct_change_(yoy|mom|qoq)/)?.[1] ?? null;
      if ((transformHint && eventHint && transformHint !== eventHint)
        || (eventHint && ["level", "diff"].includes(metric.transform))) {
        continue;
      }

      const releasedAt = toLondonIso(row.date, row.time);
      const period = referencePeriod(row.event, releasedAt, metric.frequency);
      if (!period) continue;

      const actualVal = scaled(row.actual, metricId);
      const consensusVal = scaled(row.forecast, metricId);
      if (actualVal === null && consensusVal === null) continue;

      const candidate = {
        metricId,
        referencePeriod: period,
        releasedAt,
        actual: actualVal,
        consensus: consensusVal,
        row,
      };

      const key = `${metricId}\u0000${period}`;
      const entries = candidatesByKey.get(key) ?? [];
      entries.push(candidate);
      candidatesByKey.set(key, entries);
    }

    const vintages = [...candidatesByKey.entries()].map(([key, entries]) => {
      const [metricId, referencePeriod] = key.split("\u0000");
      const releases = entries.filter((entry) => entry.actual !== null)
        .sort((a, b) => a.releasedAt.localeCompare(b.releasedAt));
      const first = releases[0] ?? null;
      const revised = first
        ? [...releases].reverse().find((entry) => entry.releasedAt > first.releasedAt && entry.actual !== first.actual) ?? null
        : null;
      const consensus = first?.consensus !== null && first?.consensus !== undefined
        ? first
        : entries.filter((entry) => entry.consensus !== null)
          .sort((a, b) => a.releasedAt.localeCompare(b.releasedAt))[0] ?? null;
      return { metricId, referencePeriod, entries: entries.sort((a, b) => a.releasedAt.localeCompare(b.releasedAt)), first, revised, consensus };
    });

    log(`  ${file}: ${candidatesByKey.size} mapped (metric, period) candidates found`);

    const statements: Array<{ sql: string; args: import("@libsql/core/api").InArgs }> = [];
    const capturedAt = new Date().toISOString();

    for (const vintage of vintages) {
      const { first, consensus, revised } = vintage;
      statements.push({
        sql: `INSERT INTO metric_period_values
          (metric_id,reference_period,consensus_value,consensus_source,consensus_captured_at,first_release_value,first_release_at)
          VALUES (?,?,?,?,?,?,?)
          ON CONFLICT(metric_id,reference_period) DO UPDATE SET
            consensus_value=COALESCE(metric_period_values.consensus_value,excluded.consensus_value),
            consensus_source=CASE WHEN metric_period_values.consensus_value IS NULL THEN excluded.consensus_source ELSE metric_period_values.consensus_source END,
            consensus_captured_at=CASE WHEN metric_period_values.consensus_value IS NULL THEN excluded.consensus_captured_at ELSE metric_period_values.consensus_captured_at END,
            first_release_value=COALESCE(metric_period_values.first_release_value,excluded.first_release_value),
            first_release_at=CASE WHEN metric_period_values.first_release_value IS NULL THEN excluded.first_release_at ELSE metric_period_values.first_release_at END,
            revised_value=COALESCE(?,metric_period_values.revised_value),
            revised_released_at=COALESCE(?,metric_period_values.revised_released_at),
            revised_vintage_date=COALESCE(?,metric_period_values.revised_vintage_date)`,
        args: [
          vintage.metricId, vintage.referencePeriod, consensus?.consensus ?? null,
          consensus?.consensus === null || !consensus ? null : "investing", consensus?.consensus === null || !consensus ? null : capturedAt,
          first?.actual ?? null, first?.releasedAt ?? null,
          revised?.actual ?? null, revised?.releasedAt ?? null, revised?.releasedAt ? revised.releasedAt.slice(0, 10) : null
        ],
      });

      for (const candidate of vintage.entries.filter((entry) => entry.actual !== null)) {
        const note = `Investing.com calendar archive capture; file=${file}; range=${capture.range.from}..${capture.range.to}; event_id=${candidate.row.source_event_id}; event=${candidate.row.event}; raw_actual=${candidate.row.actual ?? ""}; raw_forecast=${candidate.row.forecast ?? ""}; raw_previous=${candidate.row.previous ?? ""}`;
        statements.push({
          sql: `INSERT INTO source_release_records
            (metric_id,reference_period,released_at,value,expected_value,supporting_doc_url,notes)
            SELECT ?,?,?,?,?,?,? WHERE NOT EXISTS (
              SELECT 1 FROM source_release_records
              WHERE metric_id=? AND reference_period=? AND released_at=? AND notes=?
            )`,
          args: [
            candidate.metricId, candidate.referencePeriod, candidate.releasedAt, candidate.actual,
            candidate.consensus, "https://www.investing.com/economic-calendar/", note,
            candidate.metricId, candidate.referencePeriod, candidate.releasedAt, note
          ],
        });
      }
    }

    // Execute in chunks of 500 statements
    for (let i = 0; i < statements.length; i += 500) {
      const batch = statements.slice(i, i + 500);
      await client.batch(batch, "write");
    }
    log(`  ${file}: backfilled ${statements.length} DB statements successfully.`);
  } finally {
    client.close();
  }
}

// ─── Main Orchestrator ──────────────────────────────────────────────────────────

async function main() {
  log("Starting US economic calendar capture & backfill pipeline (2010 → 2026)...");

  const context = await chromium.launchPersistentContext(PROFILE_DIR, {
    headless: false,
    channel: "chrome",
    viewport: { width: 1400, height: 900 },
    args: [
      "--headless=new",
      "--disable-blink-features=AutomationControlled",
      "--disable-infobars",
      "--no-first-run",
      "--no-default-browser-check",
      "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    ],
  });

  const page = context.pages()[0] || await context.newPage();

  try {
    let ready = false;
    for (let attempt = 1; attempt <= 4; attempt++) {
      try {
        log(`Navigating to https://www.investing.com/economic-calendar/ to initialize session (attempt ${attempt}/4)...`);
        await page.goto("https://www.investing.com/economic-calendar/", {
          waitUntil: "domcontentloaded",
          timeout: 45000,
        });
        await page.waitForSelector("table[class*=datatable]", { timeout: 25000 });
        ready = true;
        break;
      } catch (err: unknown) {
        const message = err instanceof Error ? err.message : String(err);
        log(`Session init attempt ${attempt} waiting: ${message.split("\n")[0] || message}. Waiting 15s...`);
        await sleep(15000);
      }
    }
    if (!ready) {
      log("Warning: Calendar table selector timed out, attempting to proceed anyway...");
    }
    log("Session established. Initializing US calendar scrape...");
    await humanPause(2000, 3500);

    const START_YEAR = 2010;
    const END_YEAR = 2026;

    for (let yr = START_YEAR; yr <= END_YEAR; yr++) {
      const { file, wasFetched } = await scrapeUSYear(page, yr, END_YEAR);
      if (wasFetched) {
        await backfillSingleFile(file);
        // Longer inter-year pause to avoid rate limiting (US has ~10-15 pages per year)
        const interYearPause = 25000 + Math.floor(Math.random() * 20000); // 25-45s
        log(`Inter-year pause: ${(interYearPause / 1000).toFixed(1)}s before year ${yr + 1}...`);
        await sleep(interYearPause);
      } else {
        log(`[${yr}] Skipping backfill & pause since data was already fetched and processed.`);
      }
    }
  } finally {
    await context.close();
    log("Browser context closed.");
  }

  log("ALL DONE! US historical data (2010-2026) captured and backfilled into database.");
}

main().catch((err) => {
  console.error("Pipeline failure:", err);
  process.exit(1);
});
