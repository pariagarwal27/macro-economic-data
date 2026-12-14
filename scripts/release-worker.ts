import { loadEnvConfig } from "@next/env";
import path from "node:path";
import { acquireReleaseWorkerLease } from "../src/ingest/release-worker-lease";
import { createUnscheduledReleaseRefresh } from "../src/ingest/unscheduled-release-refresh";
import { CITI_YOUGOV_IDS } from "../src/ingest/citi-yougov";
import type { ReleaseStage } from "../src/ingest/release-stages";
import { logReleaseEvent } from "../src/ingest/release-logging";
import { METRICS } from "../src/catalog/metrics";
import { UK_RETAIL_RELEASE_IDS } from "../src/lib/uk-retail";
import { createEaMarketRefresh, EA_MARKET_METRIC_IDS } from "../src/ingest/ea-market-refresh";
import { createUkLabourRefresh, UK_LABOUR_COMPONENT_IDS } from "../src/ingest/uk-labour-refresh";

loadEnvConfig(process.cwd());

async function main() {
  const databaseKey = process.env.DATABASE_URL ?? path.resolve(process.cwd(), "data/macro-with-release-history.db");
  let lease = await acquireReleaseWorkerLease(databaseKey);
  if (!lease) logReleaseEvent({ event: "worker_standby", reason: "Another local worker owns this database" });
  while (!lease) {
    await new Promise(resolve => setTimeout(resolve, 1000));
    lease = await acquireReleaseWorkerLease(databaseKey);
  }
  logReleaseEvent({ event: "worker_ownership_acquired", pid: process.pid, lockPort: lease.port });
  const { ensureSchema, seedCatalog, runIngest } = await import("../src/ingest/pipeline");
  const { executeRead } = await import("../src/db");
  const underlyingIds = METRICS
    .filter(metric => metric.id === "us-sticky-cpi" || metric.id === "us-core-sticky-cpi" || metric.id === "us-flexible-cpi" || metric.id === "us-cleveland-median-pce" || metric.id === "us-cleveland-median-pce-mom" || metric.id === "us-dallas-trimmed-mean-pce" || metric.id === "us-dallas-trimmed-mean-pce-mom" || metric.id === "us-cleveland-median-cpi" || metric.id === "us-cleveland-trimmed-cpi" || metric.id.endsWith("-sticky-cpi-mom") || metric.id.endsWith("-flexible-cpi-mom") || metric.id.endsWith("-cleveland-median-cpi-mom") || metric.id.endsWith("-cleveland-trimmed-cpi-mom"))
    .map(metric => metric.id);
  await ensureSchema();
  await seedCatalog({ metricIds: [...underlyingIds, ...UK_RETAIL_RELEASE_IDS, ...UK_LABOUR_COMPONENT_IDS, ...CITI_YOUGOV_IDS] });
  const refreshUkLabour = createUkLabourRefresh({ ingest: runIngest });
  const pollUkLabour = async () => {
    try { await refreshUkLabour(); }
    catch (error) { logReleaseEvent({ event: "uk_labour_refresh_failed", error: error instanceof Error ? error.message : String(error) }); }
  };

  // Market quotes do not have monthly release events. Keep their local LSEG
  // history and tip updated independently of calendar-driven dispatch.
  const marketEnabled = Boolean(process.env.LSEG_WORKER_URL);
  if (marketEnabled) await seedCatalog({ metricIds: EA_MARKET_METRIC_IDS });
  const refreshEaMarket = createEaMarketRefresh({
    missingHistory: async () => {
      const result = await executeRead({
        sql: `SELECT m.id FROM metrics m WHERE m.id IN (${EA_MARKET_METRIC_IDS.map(() => "?").join(",")})
          AND NOT EXISTS (SELECT 1 FROM observations o WHERE o.metric_id = m.id)`,
        args: EA_MARKET_METRIC_IDS,
      });
      return result.rows.map(row => String(row.id));
    },
    ingest: runIngest,
  });
  const pollEaMarket = async () => {
    if (!marketEnabled) return;
    try {
      await refreshEaMarket();
    } catch (error) {
      logReleaseEvent({ event: "ea_market_refresh_failed", error: error instanceof Error ? error.message : String(error) });
      if (process.env.RUN_ONCE === "1") process.exitCode = 1;
    }
  };

  const { dispatchDueReleases } = await import("../src/ingest/release-dispatcher");
  const { refreshNfpDirection,refreshNfpUpdatedForecast } = await import("../src/ingest/nfp-direction");
  const {refreshNfpOutcomeEvaluations}=await import('../src/ingest/nfp-outcome-evaluation');
  const { refreshPceForecast } = await import('../src/ingest/pce-forecast');
  const { refreshPublishedDolClaims } = await import("../src/ingest/dol-claims-catchup");
  const { getEconomicCalendarRows } = await import("../src/lib/economic-calendar-db");
  const { getSourceConfig, isExcludedFromDashboardReleasePolling } = await import("../src/ingest/source-registry");
  const { fetchMetricFromOfficialSource } = await import("../src/ingest/source-adapter");
  const { processFetchedRelease } = await import("../src/ingest/release-processor");

  const refreshUnscheduled = createUnscheduledReleaseRefresh({
    metricIds: async () => {
      const rows = await getEconomicCalendarRows({ includeUnscheduled: true });
      const dated = new Set(rows.filter(row => row.nextReleaseDate).map(row => row.metricId));
      return METRICS.filter(metric => {
        // Citi/YouGov is release-calendar driven. Do not discover it on the
        // unscheduled minute-poll path, even while no future date is posted.
        if (metric.source === 'citi_yougov') return false;
        if (dated.has(metric.id) || isExcludedFromDashboardReleasePolling(metric.id)) return false;
        const config = getSourceConfig(metric.id);
        // Licensed live quotes have their own session-aware refresh path.
        return config && config.adapter !== "lseg" && config.source.toLowerCase() !== "lseg";
      }).map(metric => metric.id);
    },
    fetchLatest: fetchMetricFromOfficialSource,
    persist: (metricId, result) => processFetchedRelease({ metricId,
      result: { ...result, releaseStage: result.releaseStage as ReleaseStage | undefined } }),
  });
  const pollUnscheduled = async () => {
    try {
      const result = await refreshUnscheduled();
      if (result) logReleaseEvent({ event: "unscheduled_publication_check", ...result });
    } catch (error) {
      logReleaseEvent({ event: "unscheduled_publication_check_failed", error: String(error) });
    }
  };

  let nextClaimsCheck = 0;
  let claimsRunning = false;
  const pollClaims = async () => {
    if (claimsRunning || Date.now() < nextClaimsCheck) return;
    claimsRunning = true;
    nextClaimsCheck = Date.now() + 15 * 60_000;
    try {
      const recorded = await refreshPublishedDolClaims();
      if (recorded) logReleaseEvent({ event: "dol_claims_catchup", recorded });
    } catch (error) {
      logReleaseEvent({ event: "dol_claims_catchup_failed", error: error instanceof Error ? error.message : String(error) });
    } finally {
      claimsRunning = false;
    }
  };

  // Scan provider history for revisions published outside scheduled releases.
  const revisionInterval = Number(process.env.REVISION_REFRESH_INTERVAL_MS ?? 86_400_000);
  let revisionRunning = false;
  let nextRevisionRefresh = Date.now() + 60_000;
  const pollRevisions = async () => {
    if (!Number.isFinite(revisionInterval) || revisionInterval <= 0 ||
        revisionRunning || Date.now() < nextRevisionRefresh) return;
    revisionRunning = true;
    try {
      const summary = await runIngest("refresh", { revisionsOnly: true });
      logReleaseEvent({ event: "revision_refresh_completed",
        observationsUpserted: summary.observationsUpserted, failures: summary.failures.length });
    } catch (error) {
      logReleaseEvent({ event: "revision_refresh_failed", error: error instanceof Error ? error.message : String(error) });
    } finally {
      nextRevisionRefresh = Date.now() + revisionInterval;
      revisionRunning = false;
    }
  };

  // Run independently of dispatch: a source can keep retrying while other
  // releases have already been saved and are ready for the forecast.
  let forecastRunning = false;
  let lastForecastAttempt = 0;
  const pollNfpForecast = async () => {
    if (forecastRunning || Date.now() - lastForecastAttempt < 60_000) return;
    forecastRunning = true;
    lastForecastAttempt = Date.now();
    try {
      await refreshNfpOutcomeEvaluations();
      await refreshNfpUpdatedForecast();
      await refreshNfpDirection();
    } catch (error) {
      logReleaseEvent({ event: "nfp_direction_refresh_failed", error: error instanceof Error ? error.message : String(error) });
      if (process.env.RUN_ONCE === "1") process.exitCode = 1;
    } finally {
      forecastRunning = false;
    }
  };

  const interval = Number(process.env.RELEASE_WORKER_INTERVAL_MS ?? 1000);
  if (!Number.isFinite(interval) || interval < 1000) {
    throw new Error("RELEASE_WORKER_INTERVAL_MS must be at least 1000");
  }

  const runOnce = process.env.RUN_ONCE === "1";
  logReleaseEvent({
    event: "worker_started",
    discoveryIntervalMs: interval,
    retryDelayMs: "Fast checks near release, then bounded backoff during recovery; date-only schedules back off after their local publication day",
    dispatchMode: "all-eligible-metrics-concurrent",
    retryMode: "source-aware-independent-per-metric",
    runOnce,
  });

  const prepareAheadMs = Math.min(60_000, Math.max(10_000, interval + 5_000));
  const dispatch = () => dispatchDueReleases({ retryForMs: runOnce ? 0 : Infinity, prepareAheadMs: runOnce ? 0 : prepareAheadMs })
    .then(result => {
      if (result.attempted > 0) {
        logReleaseEvent({
          event: "cycle_completed",
          checkedAt: result.checkedAt,
          scheduledDue: result.scheduledDue,
          safetyDue: result.safetyDue,
          eligible: result.eligible,
          attempted: result.attempted,
        });
      }
    }).catch(async error => {
      const { recoverReleaseConnection } = await import("../src/db");
      recoverReleaseConnection(error);
      logReleaseEvent({
        event: "worker_cycle_failed",
        error: error instanceof Error ? error.message : String(error),
      });
      if (runOnce) process.exitCode = 1;
    });

  if (runOnce) {
    await Promise.all([dispatch(), pollEaMarket(), pollUkLabour(), pollClaims(), pollUnscheduled()]);
    await pollNfpForecast();
    await refreshPceForecast();
    return;
  }

  do {
    // Discover new releases while earlier metrics are still fetching/retrying.
    // The dispatcher owns one independent request stream per metric.
    void dispatch();
    void pollEaMarket();
    void pollUkLabour();
    void pollClaims();
    void pollUnscheduled();
    void pollNfpForecast();
    void refreshPceForecast();
    void pollRevisions();
    await new Promise((resolve) => setTimeout(resolve, interval));
  } while (true);
}

main().catch((error) => {
  logReleaseEvent({
    event: "worker_start_failed",
    error: error instanceof Error ? error.message : String(error),
  });
  process.exitCode = 1;
});
