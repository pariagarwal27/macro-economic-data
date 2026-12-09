import assert from "node:assert/strict";
import test from "node:test";
import path from "node:path";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { pathToFileURL } from "node:url";
import { createClient } from "@libsql/client";

test("a scheduled release is discovered during preparation but retains its exact publication time", async () => {
  const directory = await mkdtemp(path.join(tmpdir(), "macro-release-calendar-"));
  const calendarPath = path.join(directory, "calendar.db");
  process.env.CALENDAR_DB_PATH = calendarPath;
  process.env.DATABASE_URL = pathToFileURL(path.join(directory, "macro.db")).href;
  const calendar = createClient({url:pathToFileURL(calendarPath).href});
  try {
    await calendar.execute("CREATE TABLE calendar(metric_id TEXT, metric TEXT, source TEXT, family TEXT, next_release_date TEXT, next_release_at TEXT, status TEXT, official_source TEXT, official_evidence TEXT, updated_at TEXT)");
    await calendar.execute({sql:"INSERT INTO calendar VALUES (?,?,?,?,?,?,?,?,?,?)",args:["us-umich-sentiment", "Sentiment", "LSEG", "survey", "2026-10-28", "2026-10-28T13:30:00Z", "scheduled", null, null, null]});
    await calendar.execute({sql:"INSERT INTO calendar VALUES (?,?,?,?,?,?,?,?,?,?)",args:["us-nfp", "Payrolls", "BLS", "jobs", "2026-10-28", "2026-10-28T13:30:00Z", "scheduled", null, null, null]});
    await calendar.execute({sql:"INSERT INTO calendar VALUES (?,?,?,?,?,?,?,?,?,?)",args:["uk-dmp-wage-exp-1y", "DMP wages", "BoE", "DMP", "2026-12-04", "2026-12-04T09:30:00Z", "scheduled", "https://www.bankofengland.co.uk/decision-maker-panel/2026/november-2026", null, null]});
    await calendar.execute("CREATE TABLE calendar_history(metric_id TEXT, metric TEXT, source TEXT, family TEXT, next_release_date TEXT, next_release_at TEXT, status TEXT, official_source TEXT, official_evidence TEXT, updated_at TEXT)");
    await calendar.execute({sql:"INSERT INTO calendar_history VALUES (?,?,?,?,?,?,?,?,?,?)",args:["us-nfp", "Payrolls", "BLS", "Employment Situation", "2026-12-04", "2026-12-04T08:30:00-05:00", "scheduled", null, null, null]});
    await calendar.execute({sql:"INSERT INTO calendar_history VALUES (?,?,?,?,?,?,?,?,?,?)",args:["ea-retail-sales", "Retail sales", "Eurostat", "RETAIL_TRADE", "2026-12-04", "2026-12-04T11:00:00+01:00", "scheduled", null, null, null]});
    await calendar.execute({sql:"INSERT INTO calendar_history VALUES (?,?,?,?,?,?,?,?,?,?)",args:["us-umich-inflation-exp-1y", "UMich inflation", "Michigan", "UMICH_CONSUMERS", "2026-12-04", "2026-12-04T10:00:00-05:00", "scheduled", null, null, null]});
    await calendar.execute({sql:"INSERT INTO calendar VALUES (?,?,?,?,?,?,?,?,?,?)",args:["us-nyfed-sce-inflation-exp-1y", "SCE inflation", "NY Fed", "SCE", "2026-12-07", "2026-12-07T11:00:00-05:00", "source_error", null, null, null]});
    const { getDueReleaseCandidates } = await import("./release-dispatcher");
    const before = new Date("2026-10-28T13:29:55Z");
    assert.equal((await getDueReleaseCandidates(before)).some(item => item.metricId === "us-umich-sentiment"), false);
    const prepared = (await getDueReleaseCandidates(before, 5000)).find(item => item.metricId === "us-umich-sentiment");
    assert.equal(prepared?.scheduledAt, "2026-10-28T13:30:00Z");
    assert.equal((await getDueReleaseCandidates(before, 5000)).find(item => item.metricId === "us-unemployment")?.scheduledAt, "2026-10-28T13:30:00Z", "dashboard metrics in the same official release must share its clock");
    const dmp = (await getDueReleaseCandidates(new Date('2026-12-04T09:30:00Z'))).find(item => item.metricId === 'uk-dmp-wage-exp-1y');
    assert.equal(dmp?.expectedPeriodDate, '2026-11-01', 'revised or unrounded October data must not satisfy the November release');
    const recovered = await getDueReleaseCandidates(new Date('2026-12-08T16:00:00Z'));
    assert.equal(recovered.find(item => item.metricId === 'us-nfp')?.expectedPeriodDate, '2026-11-01');
    assert.equal(recovered.find(item => item.metricId === 'us-nyfed-sce-inflation-exp-1y')?.expectedPeriodDate, '2026-11-01');
    assert.equal(recovered.find(item => item.metricId === 'ea-retail-sales')?.scheduledAt, '2026-12-04T11:00:00+01:00');
    assert.equal(recovered.find(item => item.metricId === 'us-umich-inflation-exp-1y')?.expectedPeriodDate, '2026-12-01');
  } finally {
    calendar.close();
    assert.equal(path.dirname(path.resolve(directory)), path.resolve(tmpdir()));
    await rm(directory, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  }
});
