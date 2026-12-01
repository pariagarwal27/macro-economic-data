import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { createClient } from "@libsql/client";
import {
  detectTransformHint,
  investingToCatalogScale,
  mapInvestingEvent,
} from "../src/catalog/investing-map";

type CaptureRow = {
  date: string;
  time: string;
  country: string;
  event: string;
  actual?: string | null;
  forecast?: string | null;
  previous?: string | null;
  source_event_id?: string | null;
  capture_file?: string;
};

type Capture = {
  source: string;
  timezone: string;
  range: { from: string; to: string };
  rows: CaptureRow[];
};

type Candidate = {
  metricId: string;
  referencePeriod: string;
  releasedAt: string;
  actual: number | null;
  consensus: number | null;
  row: CaptureRow;
};

const MONTHS = new Map(
  ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"].map(
    (month, index) => [month.toLowerCase(), index + 1] as const,
  ),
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
  if (new Date(desired).toISOString().slice(0, 10) !== day || hour > 23 || minute > 59) {
    throw new Error(`Invalid calendar date/time: ${day} ${time}`);
  }
  let timestamp = desired;
  const formatter = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/London", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });
  for (let i = 0; i < 3; i++) {
    const parts = Object.fromEntries(formatter.formatToParts(new Date(timestamp)).map((part) => [part.type, part.value]));
    timestamp += desired - Date.UTC(
      Number(parts.year), Number(parts.month) - 1, Number(parts.day), Number(parts.hour), Number(parts.minute),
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
    let periodMonth = match ? MONTHS.get(match[1].toLowerCase()) : null;
    if (!periodMonth) {
      // Most Eurostat monthly series in the Investing calendar publish in the
      // following month. Headline flash releases often omit the period suffix.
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
  return null;
}

function scaled(value: unknown, metricId: string): number | null {
  const parsed = parseNumber(value);
  return parsed === null ? null : parsed * investingToCatalogScale(metricId);
}

function countryCurrency(country: string): string | null {
  const value = country.toUpperCase().trim();
  if (["US", "USA", "UNITED STATES"].includes(value)) return "USD";
  if (["UK", "GB", "GBR", "UNITED KINGDOM"].includes(value)) return "GBP";
  if (["EA", "EU", "EZ", "EMU", "EUROZONE", "EURO AREA"].includes(value)) return "EUR";
  if (["AU", "AUS", "AUSTRALIA"].includes(value)) return "AUD";
  return null;
}

async function main() {
  const args = process.argv.slice(2);
  const inputPaths = args.filter((arg) => !arg.startsWith("--"));
  const inputPath = inputPaths[0];
  if (!inputPath) throw new Error("Usage: tsx scripts/backfill-investing-history.ts <capture.json> [capture.json ...] [--dry-run]");
  const dryRun = args.includes("--dry-run");
  const targetPath = resolve("data/dashboard-release-history.db");
  const capturePath = resolve(inputPath);
  const captures = await Promise.all(inputPaths.map(async (file) => ({
    path: resolve(file), capture: JSON.parse(await readFile(resolve(file), "utf8")) as Capture,
  })));
  if (captures.some(({ capture }) => !capture.rows?.length || !capture.range?.from || !capture.range?.to)) {
    throw new Error("A capture is missing rows or its date range.");
  }
  const capture: Capture = {
    source: "investing",
    timezone: captures[0].capture.timezone,
    range: {
      from: captures.map(({ capture }) => capture.range.from).sort()[0],
      to: captures.map(({ capture }) => capture.range.to).sort().at(-1)!,
    },
    rows: captures.flatMap(({ path, capture }) => capture.rows.map((row) => ({
      ...row,
      capture_file: row.capture_file ?? path,
    }))),
  };

  const client = createClient({ url: pathToFileURL(targetPath).href });
  try {
    const metricResult = await client.execute("SELECT id, frequency, name, short_name, transform FROM metrics");
    const metricMetadata = new Map(metricResult.rows.map((row) => [String(row.id), {
      frequency: String(row.frequency),
      name: String(row.name),
      shortName: String(row.short_name),
      transform: String(row.transform).toLowerCase(),
    }]));
    const stats = {
      sourceRows: capture.rows.length,
      mappedRows: 0,
      unsupportedFrequency: 0,
      incompatibleTransform: 0,
      incompatibleVariant: 0,
      noReferencePeriod: 0,
      unmapped: 0,
      duplicateConflicts: 0,
      candidates: 0,
      existingTargetRows: 0,
      firstReleaseWrites: 0,
      consensusWrites: 0,
      releaseRecordsInserted: 0,
    };
    const missingTargets: Array<Record<string, unknown>> = [];
    const candidatesByKey = new Map<string, Candidate[]>();

    for (const row of capture.rows) {
      const currency = countryCurrency(row.country);
      const metricId = mapInvestingEvent({ eventName: row.event, country: row.country, currency });
      if (!metricId) {
        stats.unmapped++;
        continue;
      }
      stats.mappedRows++;
      const metric = metricMetadata.get(metricId);
      const frequency = metric?.frequency;
      if (!metric || !frequency || !["monthly", "quarterly", "annual"].includes(frequency.toLowerCase())) {
        stats.unsupportedFrequency++;
        continue;
      }
      const eventName = row.event.toLowerCase();
      const targetName = `${metric.name} ${metric.shortName}`.toLowerCase();
      if (/\bcore\b/.test(eventName) && !/\bcore\b/.test(targetName)) {
        stats.incompatibleVariant++;
        continue;
      }
      const eventHint = detectTransformHint(row.event);
      const transformHint = metric.transform.match(/pct_change_(yoy|mom|qoq)/)?.[1] ?? null;
      if ((transformHint && eventHint && transformHint !== eventHint)
        || (eventHint && ["level", "diff"].includes(metric.transform))) {
        stats.incompatibleTransform++;
        continue;
      }
      const releasedAt = toLondonIso(row.date, row.time);
      const period = referencePeriod(row.event, releasedAt, frequency);
      if (!period) {
        stats.noReferencePeriod++;
        continue;
      }
      const candidate: Candidate = {
        metricId,
        referencePeriod: period,
        releasedAt,
        actual: scaled(row.actual, metricId),
        consensus: scaled(row.forecast, metricId),
        row,
      };
      if (candidate.actual === null && candidate.consensus === null) continue;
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
    stats.candidates = vintages.length;

    const actions = [];
    for (const vintage of vintages) {
      const current = await client.execute({
        sql: "SELECT first_release_value, consensus_value, revised_value FROM metric_period_values WHERE metric_id=? AND reference_period=?",
        args: [vintage.metricId, vintage.referencePeriod],
      });
      const row = current.rows[0];
      if (!row) {
        missingTargets.push({ metricId: vintage.metricId, referencePeriod: vintage.referencePeriod, event: vintage.first?.row.event ?? vintage.entries[0]?.row.event });
      }
      if (row) stats.existingTargetRows++;
      const existingFirst = row ? row.first_release_value !== null : false;
      const existingConsensus = row ? row.consensus_value !== null : false;
      if (!existingFirst && vintage.first) stats.firstReleaseWrites++;
      if (!existingConsensus && vintage.consensus) stats.consensusWrites++;
      actions.push({ vintage, existingFirst, existingConsensus, existingRevised: row?.revised_value !== null && row?.revised_value !== undefined });
    }

    if (!dryRun) {
      const statements = [];
      const capturedAt = new Date().toISOString();
      for (const action of actions) {
        const { vintage } = action;
        const first = vintage.first;
        const consensus = vintage.consensus;
        const revised = vintage.revised;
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
          args: [vintage.metricId, vintage.referencePeriod, consensus?.consensus ?? null,
            consensus?.consensus === null || !consensus ? null : "investing", consensus?.consensus === null || !consensus ? null : capturedAt,
            first?.actual ?? null, first?.releasedAt ?? null,
            revised?.actual ?? null, revised?.releasedAt ?? null, revised?.releasedAt.slice(0, 10) ?? null],
        });
        for (const candidate of vintage.entries.filter((entry) => entry.actual !== null)) {
          const note = `Investing.com calendar archive capture; file=${candidate.row.capture_file ?? capturePath}; range=${capture.range.from}..${capture.range.to}; event_id=${candidate.row.source_event_id ?? "unknown"}; event=${candidate.row.event}; raw_actual=${candidate.row.actual ?? ""}; raw_forecast=${candidate.row.forecast ?? ""}; raw_previous=${candidate.row.previous ?? ""}`;
          statements.push({
            sql: `INSERT INTO source_release_records
              (metric_id,reference_period,released_at,value,expected_value,supporting_doc_url,notes)
              SELECT ?,?,?,?,?,?,? WHERE NOT EXISTS (
                SELECT 1 FROM source_release_records
                WHERE metric_id=? AND reference_period=? AND released_at=? AND value=? AND expected_value IS ?
              )`,
            args: [candidate.metricId, candidate.referencePeriod, candidate.releasedAt, candidate.actual,
              candidate.consensus, "https://www.investing.com/economic-calendar/", note,
              candidate.metricId, candidate.referencePeriod, candidate.releasedAt, candidate.actual, candidate.consensus],
          });
        }
      }
      if (statements.length) await client.batch(statements, "write");
      stats.releaseRecordsInserted = vintages.reduce((sum, vintage) => sum + vintage.entries.filter((entry) => entry.actual !== null).length, 0);
    }

    console.log(JSON.stringify({
      capture: { file: capturePath, source: capture.source, range: capture.range, timezone: capture.timezone },
      target: targetPath,
      dryRun,
      stats,
      missingTargets,
      note: "All dated mapped releases are archived. The earliest actual is first release; the latest later actual that differs from first is stored as revised. Existing non-null history fields are preserved.",
    }, null, 2));
  } finally {
    client.close();
  }
}

main().catch((error) => {
  console.error(error instanceof Error ? error.stack ?? error.message : String(error));
  process.exitCode = 1;
});
