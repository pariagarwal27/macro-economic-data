import { NextRequest, NextResponse } from "next/server";
import { getSeriesHistory } from "@/data/dashboard";
import { executeRead } from "@/db";
import { METRICS } from "@/catalog/metrics";
import { metricAvailability } from '@/lib/metric-availability';
import { buildThreeMonthMethodMap, buildThreeMonthTrend } from "@/lib/three-month-trend";

const THREE_MONTH_METHODS = buildThreeMonthMethodMap(METRICS);

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export async function GET(
  req: NextRequest,
  ctx: { params: Promise<{ id: string }> }
) {
  const { id } = await ctx.params;
  const limit = Number(req.nextUrl.searchParams.get("limit") ?? "240");
  if (!Number.isSafeInteger(limit) || limit < 1) {
    return NextResponse.json({ error: "Invalid history limit" }, { status: 400 });
  }
  const historyLimit = Math.min(Math.max(limit, 24), 5000);
  const data = await getSeriesHistory(id, historyLimit);
  if (!data) return NextResponse.json({ error: "Not found" }, { status: 404 });

  const metric = METRICS.find((candidate) => candidate.id === id);
  if (metric?.region === "US" || metric?.region === "UK" || metric?.region === "EA") {
    const method = THREE_MONTH_METHODS.get(metric.id);
    const companionId = method?.sourceMetricIds.find((sourceId) => sourceId !== metric.id);
    let momHistory: Array<{ date: string; value: number }> | undefined;
    if (companionId) {
      const momData = await getSeriesHistory(companionId, historyLimit);
      momHistory = momData?.history;
    }
    const threeMonth = method ? buildThreeMonthTrend(metric, data.history, method, momHistory) : null;
    if (threeMonth?.history.length) Object.assign(data, { threeMonth });
  }

  const periodHistory = req.nextUrl.searchParams.get("releaseHistory") === "1"
    ? (await executeRead({
        sql: `SELECT reference_period AS period, consensus_value AS consensus,
            first_release_value AS firstRelease, revision_1_value AS revision1,
            final_revision_value AS finalRevision,
            first_release_at AS firstReleaseAt, revision_1_at AS revision1At,
            revised_released_at AS revisedAt
          FROM metric_period_values WHERE metric_id = ?
          ORDER BY reference_period DESC LIMIT ?`,
        args: [id, historyLimit],
      })).rows
    : undefined;
  const revisionPeriod = req.nextUrl.searchParams.get("revisionPeriod");
  const revisions = revisionPeriod
    ? (await executeRead({
        sql: `SELECT reference_period AS period, vintage_at AS vintageAt, value, original_value AS originalValue,
            is_first_release AS isFirstRelease, source, source_url AS sourceUrl
          FROM metric_release_vintages WHERE metric_id = ? AND reference_period = ?
          ORDER BY vintage_at, source`,
        args: [id, revisionPeriod],
      })).rows
    : undefined;
  return NextResponse.json({ ...data, periodHistory, revisions, dataAvailability: metricAvailability(id, data.history.length > 0) }, { headers: { "Cache-Control": "no-store" } });
}

