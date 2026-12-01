import { allDeskMatrixMetricIds } from "@/catalog/desk-matrix";
import { allDeskSmoothedMetricIds } from "@/catalog/desk-smoothed";
import { METRICS } from "@/catalog/metrics";
import { getDb } from "@/db";
import { revisedDashboardValues } from "@/db/schema";
import { and, desc, gte, inArray, lt, sql } from "drizzle-orm";

const QUARTERLY_IDS = new Set([
  "us-gdp-real",
  "uk-gdp-qoq",
  "ea-gdp-qoq",
  "ea-employment-change",
  "ea-wage-growth",
  "ea-wage-growth-qoq",
  "ea-safe-wage-exp-1y",
]);

const SURVEY_IDS = new Set([
  "uk-inflation-exp-1y",
  "uk-inflation-exp-5y",
  "ea-inflation-exp-1y",
  "ea-core-inflation-exp-1y",
  "ea-inflation-exp-lt",
]);

export type FreshnessStatus = "ok" | "lag" | "survey" | "quarterly" | "missing";

export interface FreshnessRow {
  metricId: string;
  shortName: string;
  region: string;
  frequency: string;
  latestDate: string | null;
  latestValue: number | null;
  latestMonthValue: number | null;
  previousMonthValue: number | null;
  status: FreshnessStatus;
  note: string | null;
}

export interface DataFreshnessReport {
  checkedAt: string;
  targetMonths: { latest: string; previous: string };
  summary: {
    total: number;
    latestMonthPresent: number;
    previousMonthPresent: number;
    lagging: number;
  };
  rows: FreshnessRow[];
}

function monthStart(date: Date, offset = 0): string {
  const shifted = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + offset, 1));
  return `${shifted.getUTCFullYear()}-${String(shifted.getUTCMonth() + 1).padStart(2, "0")}-01`;
}

function monthOffset(month: string, offset: number): string {
  const [year, value] = month.slice(0, 7).split("-").map(Number);
  const shifted = new Date(Date.UTC(year, value - 1 + offset, 1));
  return `${shifted.getUTCFullYear()}-${String(shifted.getUTCMonth() + 1).padStart(2, "0")}-01`;
}

function monthDistance(older: string, newer: string): number {
  return (Number(newer.slice(0, 4)) - Number(older.slice(0, 4))) * 12 +
    Number(newer.slice(5, 7)) - Number(older.slice(5, 7));
}

function classifyStatus(
  metricId: string,
  frequency: string,
  latestDate: string | null,
  now: Date,
): { status: FreshnessStatus; note: string | null } {
  // Absence must win over cadence labels: a quarterly or survey series with no
  // observations is a data gap, not a healthy low-frequency series.
  if (!latestDate) return { status: "missing", note: "No observations in database" };

  const latestMonth = latestDate.slice(0, 7);
  const thisMonth = monthStart(now).slice(0, 7);
  const ageMonths = monthDistance(latestMonth, thisMonth);

  if (SURVEY_IDS.has(metricId)) {
    if (ageMonths > 6) {
      return { status: "lag", note: `Survey data is stale — latest print is ${latestMonth}` };
    }
    return { status: "survey", note: `Survey series — latest print is ${latestMonth}` };
  }

  if (QUARTERLY_IDS.has(metricId) || frequency === "quarterly") {
    if (ageMonths > 6) {
      return { status: "lag", note: `Quarterly data is stale — latest print is ${latestMonth}` };
    }
    return { status: "quarterly", note: `Quarterly series — latest print is ${latestMonth}` };
  }

  const maxAgeMonths = frequency === "annual" ? 18 : frequency === "daily" || frequency === "weekly" ? 1 : 2;
  if (ageMonths > maxAgeMonths) {
    return { status: "lag", note: `Stale — latest print is ${latestMonth}` };
  }
  if (metricId.startsWith("uk-dmp-")) {
    return { status: "ok", note: `BoE DMP monthly survey — latest print is ${latestMonth}` };
  }
  return { status: "ok", note: null };
}

export async function getDataFreshness(now = new Date()): Promise<DataFreshnessReport> {
  const metricIds = [
    ...new Set([...allDeskMatrixMetricIds(), ...allDeskSmoothedMetricIds()]),
  ].sort();
  const metricIdSet = new Set(metricIds);
  const meta = new Map(METRICS.filter((metric) => metricIdSet.has(metric.id)).map((metric) => [metric.id, metric]));

  // Compare the two most recent fully elapsed calendar months. This avoids
  // labelling an in-progress month as missing before its release schedule runs.
  const latestMonth = monthStart(now, -1);
  const previousMonth = monthOffset(latestMonth, -1);
  const nextMonth = monthOffset(latestMonth, 1);

  const db = getDb();
  const latestRows = await db
    .select({ metricId: revisedDashboardValues.metricId, date: revisedDashboardValues.date, value: revisedDashboardValues.value })
    .from(revisedDashboardValues)
    .where(and(
      inArray(revisedDashboardValues.metricId, metricIds),
      sql`${revisedDashboardValues.id} IN (
        SELECT id FROM revised_dashboard_values latest
        WHERE latest.metric_id = ${revisedDashboardValues.metricId}
        ORDER BY latest.date DESC, latest.id DESC LIMIT 1
      )`,
    ))
    .orderBy(desc(revisedDashboardValues.date), desc(revisedDashboardValues.id));

  const latestByMetric = new Map(latestRows.map((row) => [row.metricId, { date: row.date, value: row.value }]));
  const recentRows = await db
    .select({ metricId: revisedDashboardValues.metricId, date: revisedDashboardValues.date, value: revisedDashboardValues.value })
    .from(revisedDashboardValues)
    .where(and(
      inArray(revisedDashboardValues.metricId, metricIds),
      gte(revisedDashboardValues.date, previousMonth),
      lt(revisedDashboardValues.date, nextMonth),
    ))
    .orderBy(desc(revisedDashboardValues.date), desc(revisedDashboardValues.id));

  const monthValues = new Map<string, number>();
  for (const row of recentRows) {
    const period = row.date.slice(0, 7);
    const valueKey = `${row.metricId}:${period}`;
    if (!monthValues.has(valueKey)) monthValues.set(valueKey, row.value);
  }

  const rows: FreshnessRow[] = metricIds.map((metricId) => {
    const metric = meta.get(metricId);
    const latest = latestByMetric.get(metricId);
    const { status, note } = classifyStatus(metricId, metric?.frequency ?? "monthly", latest?.date ?? null, now);
    return {
      metricId,
      shortName: metric?.shortName ?? metricId,
      region: metric?.region ?? "?",
      frequency: metric?.frequency ?? "monthly",
      latestDate: latest?.date ?? null,
      latestValue: latest?.value ?? null,
      latestMonthValue: monthValues.get(`${metricId}:${latestMonth.slice(0, 7)}`) ?? null,
      previousMonthValue: monthValues.get(`${metricId}:${previousMonth.slice(0, 7)}`) ?? null,
      status,
      note,
    };
  });

  return {
    checkedAt: now.toISOString(),
    targetMonths: { latest: latestMonth.slice(0, 7), previous: previousMonth.slice(0, 7) },
    summary: {
      total: rows.length,
      latestMonthPresent: rows.filter((row) => row.latestMonthValue != null).length,
      previousMonthPresent: rows.filter((row) => row.previousMonthValue != null).length,
      lagging: rows.filter((row) => row.status === "lag" || row.status === "missing").length,
    },
    rows,
  };
}
