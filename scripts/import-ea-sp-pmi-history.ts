import { readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { getClient, getDb, executeSql } from "../src/db";
import { getSeriesHistory } from "../src/data/dashboard";
import { persistRelease } from "../src/ingest/db-writer";
import { metrics } from "../src/db/schema";
import { eq } from "drizzle-orm";

type ArchiveRow = {
  metricId: string;
  periodDate: string;
  value: number;
  releasedAt: string;
  releaseStage: "flash" | "final";
  sourceUrl: string;
  archiveUrl: string;
};

const METRIC_IDS = [
  "ea-sp-global-manufacturing-pmi",
  "ea-sp-global-services-pmi",
  "ea-sp-global-composite-pmi",
] as const;

async function main() {
  if (process.env.DATABASE_URL) {
    throw new Error("This backfill updates only the local workspace database; unset DATABASE_URL to continue.");
  }
  const archivePath = path.join(process.cwd(), "data", "ea-sp-pmi-history", "releases.json");
  const rows = JSON.parse(readFileSync(archivePath, "utf8")) as ArchiveRow[];
  const now = Date.now();
  const byMetric = new Map<string, ArchiveRow[]>();
  for (const row of rows) {
    if (!METRIC_IDS.includes(row.metricId as (typeof METRIC_IDS)[number])) {
      throw new Error(`Unexpected Euro Area PMI metric in archive: ${row.metricId}`);
    }
    if (!/^\d{4}-\d{2}-01$/.test(row.periodDate) ||
        !Number.isFinite(row.value) || row.value < 0 || row.value > 100 ||
        !Number.isFinite(Date.parse(row.releasedAt)) || Date.parse(row.releasedAt) > now) {
      throw new Error(`Invalid or future Euro Area PMI row: ${JSON.stringify(row)}`);
    }
    const list = byMetric.get(row.metricId) ?? [];
    list.push(row);
    byMetric.set(row.metricId, list);
  }
  for (const metricId of METRIC_IDS) {
    const metricRows = byMetric.get(metricId) ?? [];
    if (new Set(metricRows.map(row => row.periodDate)).size < 100) {
      throw new Error(`Refusing to import incomplete history for ${metricId}`);
    }
  }

  let updated = 0;
  for (const row of [...rows].sort((a, b) =>
    a.metricId.localeCompare(b.metricId) ||
    a.periodDate.localeCompare(b.periodDate) ||
    a.releasedAt.localeCompare(b.releasedAt)
  )) {
    const result = await persistRelease({
      metricId: row.metricId,
      periodDate: row.periodDate,
      value: row.value,
      rawValue: row.value,
      releasedAt: row.releasedAt,
      vintageDate: row.releasedAt.slice(0, 10),
      releaseStage: row.releaseStage,
      supportingDocUrl: row.sourceUrl,
      notes: `Historical S&P Global PMI release mirrored from the public MQL5 archive: ${row.archiveUrl}`,
    });
    if (result.updated) updated++;
  }

  const db = getDb();
  const summary: Record<string, { releases: number; periods: number; earliest: string; latest: string; latestValue: number }> = {};
  for (const metricId of METRIC_IDS) {
    const metricRows = byMetric.get(metricId)!;
    const values = await db.select().from(metrics).where(eq(metrics.id, metricId)).limit(1);
    if (!values[0]) throw new Error(`Metric is missing from catalog: ${metricId}`);
    const dates = [...new Set(metricRows.map(row => row.periodDate))].sort();
    const lastReleaseAt = metricRows.map(row => row.releasedAt).sort().at(-1)!;
    await executeSql({
      sql: "UPDATE metrics SET earliest_available = ?, observation_count = ?, last_ingested_at = ? WHERE id = ?",
      args: [dates[0], dates.length, lastReleaseAt, metricId],
    });

    const series = await getSeriesHistory(metricId, 5000);
    if (!series?.history.length) throw new Error(`Dashboard history did not load after import: ${metricId}`);
    const latest = series.history.at(-1)!;
    const prior = series.history.at(-2) ?? null;
    const currentRelease = series.releases.find(row => row.periodDate === latest.date) ?? null;

    const fallbackFile = path.join(process.cwd(), "public", "data-fallback", "api", "metrics", `${metricId}.json`);
    const fallback = JSON.parse(readFileSync(fallbackFile, "utf8"));
    fallback.meta = {
      ...fallback.meta,
      earliestAvailable: dates[0],
      observationCount: series.history.length,
      lastIngestedAt: lastReleaseAt,
      latest,
      prior,
      delta: prior ? latest.value - prior.value : null,
      release: currentRelease,
      feedNote: currentRelease?.notes ?? null,
      releaseStage: series.releaseStage,
      displayReleasedAt: series.displayReleasedAt,
      expectedValue: series.expectedValue,
      surprise: series.surprise,
      priorPeriodValue: series.priorPeriodValue,
      periodLabel: latest.date,
    };
    fallback.history = series.history;
    fallback.releases = series.releases;
    fallback.displayReleasedAt = series.displayReleasedAt;
    fallback.expectedValue = series.expectedValue;
    fallback.surprise = series.surprise;
    fallback.priorPeriodValue = series.priorPeriodValue;
    fallback.priorPeriodDate = series.priorPeriodDate;
    writeFileSync(fallbackFile, `${JSON.stringify(fallback, null, 2)}\n`);

    summary[metricId] = {
      releases: metricRows.length,
      periods: series.history.length,
      earliest: dates[0],
      latest: latest.date,
      latestValue: latest.value,
    };
  }
  console.log(JSON.stringify({ archivedRows: rows.length, updated, series: summary }, null, 2));
  getClient().close();
}

main().catch(error => {
  console.error(error);
  getClient().close();
  process.exitCode = 1;
});
