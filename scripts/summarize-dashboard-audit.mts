import fs from 'node:fs';
import { METRICS } from '../src/catalog/metrics.ts';
import { getEconomicCalendarRows } from '../src/lib/economic-calendar-db.ts';
import { getSourceConfig } from '../src/ingest/source-registry.ts';
const root = 'data/reports/dashboard-audit';
const report = JSON.parse(fs.readFileSync(`${root}/complete-dashboard.json`, 'utf8'));
const timing = JSON.parse(fs.readFileSync(`${root}/fetch-timing.json`, 'utf8'));
const schedules = await getEconomicCalendarRows({ includeUnscheduled: true });
const csv = (v: unknown) => '"' + String(v ?? '').replaceAll('"', '""') + '"';
const rows = METRICS.map(metric => {
 const test = report.simulated.find((r: any) => r.metricId === metric.id);
 const live = report.live.find((r: any) => r.metricId === metric.id);
 const schedule = schedules.find(r => r.metricId === metric.id);
 const route = getSourceConfig(metric.id);
 return { metricId: metric.id, name: metric.name, frequency: metric.frequency, officialSource: metric.officialUrl,
  adapter: route?.adapter, source: route?.source, simulatedChecks: Object.values(test.checks).filter(Boolean).length,
  apiStatus: live?.status, historyPoints: live?.points, latestPeriod: live?.latest?.date, availability: live?.availability?.status, availabilityReason: live?.availability?.reason,
  scheduleDate: schedule?.nextReleaseDate, exactTime: schedule?.nextReleaseAt,
  deadline: schedule?.releaseDeadlineAt, timeKind: schedule?.releaseTimeKind,
  scheduleStatus: schedule?.status, scheduleEvidence: schedule?.officialEvidence,
  simulationErrors: test.errors.join('; '), apiError: live?.error };
});
const keys = Object.keys(rows[0]);
fs.writeFileSync(`${root}/every-metric.csv`, [keys.join(','), ...rows.map(row => keys.map(k => csv((row as any)[k])).join(','))].join('\n'));
const missing = report.summary.missingSchedules;
const text = `# Dashboard audit\n\nChecked ${report.checkedAt}. Simulation used an isolated in-memory database; no synthetic observations were written to the live database.\n\n## Release simulations\n\n${report.summary.metrics} catalog metrics; ${report.summary.simulationChecks} checks; ${report.summary.simulationFailures.length} failing metrics. Checks cover initial publication, rounded repeat, real revision, unchanged new period, stale scheduled repeat, old-period revision, pre-release rejection and release-instant eligibility. These are persistence and clock simulations, not 678 live provider downloads.\n\n## Running APIs and interface\n\n${report.summary.metrics - report.summary.apiErrors.length}/${report.summary.metrics} metric endpoints responded successfully after ${report.apiRetries?.length ?? 0} retries. ${report.summary.emptyHistory.length} endpoints returned empty histories; no invalid numeric history points were found. Overview and US/UK/Euro Area pages loaded; no browser console errors were captured during those navigations. This is a UI smoke check, not exhaustive interaction with every chart control.\n\n## Timing evidence\n\n${timing.loggedAttempts} logged release attempts cover ${timing.metricsWithLoggedAttempts} metrics. ${timing.earlyFetches.length} early fetches were found among attempts with comparable explicit timestamps. Logs do not establish actual timing coverage for the other metrics. Historical worker failure counts (including before repair): ${JSON.stringify(timing.failureCounts)}. Failures since source-repair deployment: ${JSON.stringify(timing.failureCountsSinceRepair ?? {})}.\n\n## Unresolved next schedules (${missing.length} displayed metrics)\n\n${missing.map((e: any) => `- ${e.metricId}: ${e.scheduleType}`).join('\n')}\n\nThese entries prevent certifying correct future fetch timing for every metric. Unknown dates/times must remain unknown until official evidence is available; dates must not be invented. Dates for previously completed publications are not automatically next-release dates.\n\n## Empty catalog histories (${report.summary.emptyHistory.length})\n\n${report.summary.emptyHistory.map((e: any) => `- ${e.metricId}: ${e.availability?.status ?? "missing"} — ${e.availability?.reason ?? "not determined"}`).join('\n')}\n\nThe two Euro Area vacancy-count series are intentionally unpublished/omitted by the ingestion pipeline. The remaining five empty market series require a licensed LSEG Workspace session, which the user confirmed is unavailable. They are explicitly labelled unavailable; no values were fabricated or substituted.\n\n## Files\n\n- every-metric.csv: a row for every metric with source, adapter, simulation outcome, API result and stored schedule evidence.\n- complete-dashboard.json: detailed simulation/API/calendar evidence.\n- fetch-timing.json: observed timing and worker failures.\n- timing-tests.log: 35 passing clock, dispatch, stage and calendar regression tests.\n\nThe original repeated-download release defect was not reproduced. This audit does not certify every source value or official future release time, and does not guarantee all provider outages are resolved.\n`;
fs.writeFileSync(`${root}/audit-summary.md`, text);
console.log(JSON.stringify({metrics:rows.length,simulations:report.summary.simulationChecks,failures:report.summary.simulationFailures.length,missingSchedules:missing.length,emptyHistories:report.summary.emptyHistory.length,loggedAttempts:timing.loggedAttempts}));
