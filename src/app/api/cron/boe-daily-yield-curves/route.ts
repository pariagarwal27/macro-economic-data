import { NextResponse } from "next/server";
import { runIngest } from "@/ingest/pipeline";
import { DAILY_BOE_YIELD_CURVE_METRIC_IDS } from "@/ingest/daily-market-metrics";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";
export const maxDuration = 120;

export async function GET(request: Request) {
  const secret = process.env.CRON_SECRET;
  if (!secret) return NextResponse.json({ ok: false, error: "CRON_SECRET is not configured" }, { status: 503 });
  if (request.headers.get("authorization") !== `Bearer ${secret}`) {
    return NextResponse.json({ ok: false, error: "Unauthorized" }, { status: 401 });
  }

  try {
    // The BoE aims to publish daily yield curves by noon on the next business day.
    // This 12:30 UTC weekday refresh runs after that deadline year-round.
    const result = await runIngest("refresh", { metricIds: [...DAILY_BOE_YIELD_CURVE_METRIC_IDS] });
    const ok = result.metricsProcessed === DAILY_BOE_YIELD_CURVE_METRIC_IDS.length && result.failures.length === 0;
    return NextResponse.json(
      { ok, ...result },
      { status: ok ? 200 : 502, headers: { "Cache-Control": "no-store" } },
    );
  } catch (error) {
    console.error("[cron/boe-daily-yield-curves]", error);
    return NextResponse.json({ ok: false, error: "Daily BoE yield-curve refresh failed; see Worker logs." }, { status: 500 });
  }
}
