import fs from "node:fs";
import { METRICS } from "../src/catalog/metrics.ts";
import { getEconomicCalendarRows } from "../src/lib/economic-calendar-db.ts";
import { getDueReleaseCandidates } from "../src/ingest/release-dispatcher.ts";
import { getSourceConfig, isExcludedFromDashboardReleasePolling } from "../src/ingest/source-registry.ts";

const destination = "data/reports/dashboard-audit";
fs.mkdirSync(destination, { recursive: true });
const baseline = JSON.parse(fs.readFileSync(`${destination}/complete-dashboard.json`, "utf8"));
const schedules = await getEconomicCalendarRows({ includeUnscheduled: true });
const today = new Date().toISOString().slice(0, 10);
const future = schedules.filter(row => row.nextReleaseDate && row.nextReleaseDate >= today);
const days = [...new Set(future.map(row => row.nextReleaseDate!))];
const dispatch = new Set<string>();
for (const day of days) {
  const times = future.filter(row => row.nextReleaseDate === day)
    .map(row => Date.parse(row.nextReleaseAt ?? "")).filter(Number.isFinite);
  const preview = new Date(Math.max(Date.parse(`${day}T18:00:00Z`), ...times) + 1000);
  for (const candidate of await getDueReleaseCandidates(preview)) dispatch.add(`${candidate.metricId}@${day}`);
}
const metrics = METRICS.map(metric => {
  const schedule = schedules.find(row => row.metricId === metric.id);
  const route = getSourceConfig(metric.id);
  const api = baseline.live.find((row: { metricId: string }) => row.metricId === metric.id);
  const licensed = route?.adapter === "lseg" || route?.source.toLowerCase() === "lseg";
  const excluded = isExcludedFromDashboardReleasePolling(metric.id);
  return {
    metricId: metric.id, region: metric.region, frequency: metric.frequency,
    source: route?.source ?? null, adapter: route?.adapter ?? null,
    mode: excluded ? "intentionally-not-polled" : api?.availability?.status === "not-published" ? "not-published"
      : licensed ? "licensed-source" : schedule?.nextReleaseDate ? "scheduled" : "unscheduled-publication-check",
    scheduleDate: schedule?.nextReleaseDate ?? null, scheduledAt: schedule?.nextReleaseAt ?? null,
    scheduleEvidence: schedule?.officialEvidence ?? null,
    futureDispatchEligible: schedule?.nextReleaseDate && schedule.nextReleaseDate >= today
      ? dispatch.has(`${metric.id}@${schedule.nextReleaseDate}`) : null,
    apiStatus: api?.status, historyPoints: api?.points, latestStoredPeriod: api?.latest?.date ?? null,
    availability: api?.availability ?? null,
  };
});
const summary = {
  checkedAt: new Date().toISOString(), metrics: metrics.length, previewedReleaseDays: days.length,
  scheduledDispatchGaps: metrics.filter(row => row.mode === "scheduled" && row.futureDispatchEligible === false),
  missingSourceRoutes: metrics.filter(row => !row.adapter && row.mode !== "intentionally-not-polled"),
  modeCounts: Object.fromEntries([...new Set(metrics.map(row => row.mode))].map(mode => [mode, metrics.filter(row => row.mode === mode).length])),
  simulation: { checks: baseline.summary.simulationChecks, failures: baseline.summary.simulationFailures.length },
  liveApi: { errors: baseline.summary.apiErrors.length, invalidHistory: baseline.summary.invalidHistory.length },
};
fs.writeFileSync(`${destination}/release-readiness.json`, JSON.stringify({ summary, metrics }, null, 2));
console.log(JSON.stringify(summary, null, 2));
if (summary.scheduledDispatchGaps.length || summary.missingSourceRoutes.length) process.exitCode = 1;
