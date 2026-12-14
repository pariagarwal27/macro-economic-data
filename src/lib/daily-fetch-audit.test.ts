import assert from "node:assert/strict";
import test from "node:test";
import {
  auditCompletedWithoutFailures,
  parseConsensusFailures,
  parseDayFailures,
  retryDelayMs,
  selectAuditDay,
  type AuditState,
} from "./daily-fetch-audit";

test("daily audit waits until 00:05 and starts with the previous local day", () => {
  const justAfterMidnight = new Date(2026, 11, 1, 0, 4, 59);
  assert.equal(selectAuditDay(justAfterMidnight, {}), null);

  const ready = new Date(2026, 11, 1, 0, 5, 0);
  const previous = new Date(2026, 10, 30, 0, 0, 0);
  const expected = `${previous.getFullYear()}-${String(previous.getMonth() + 1).padStart(2, "0")}-${String(previous.getDate()).padStart(2, "0")}`;
  assert.equal(selectAuditDay(ready, {}), expected);
});

test("daily audit catches up from the oldest missed day and does not repeat a completed day", () => {
  const now = new Date(2026, 11, 3, 8, 0, 0);
  assert.equal(selectAuditDay(now, { lastAuditedDay: "2026-11-29" }), "2026-11-30");
  assert.equal(selectAuditDay(now, { lastAuditedDay: "2026-12-02" }), null);
});

test("pending repairs keep priority and respect their retry backoff", () => {
  const now = new Date(2026, 11, 2, 8, 0, 0);
  const state: AuditState = {
    lastAuditedDay: "2026-11-29",
    retryDay: "2026-11-30",
    retryAfter: new Date(now.getTime() + 60_000).toISOString(),
  };
  assert.equal(selectAuditDay(now, state), null);
  assert.equal(selectAuditDay(new Date(now.getTime() + 60_000), state), "2026-11-30");
});

test("repair retries back off exponentially and cap at one hour", () => {
  assert.equal(retryDelayMs(1), 5 * 60_000);
  assert.equal(retryDelayMs(2), 10 * 60_000);
  assert.equal(retryDelayMs(20), 60 * 60_000);
});

test("audit completion requires every requested repair to succeed", () => {
  assert.equal(auditCompletedWithoutFailures([], []), true);
  assert.equal(auditCompletedWithoutFailures([{ metricId: "us-cpi" }], []), false);
  assert.equal(auditCompletedWithoutFailures([], [{ status: "failed" }]), false);
  assert.equal(auditCompletedWithoutFailures([], [{ status: "recovered" }]), true);
});

test("daily log parser recognizes known failures and clears resolved release attempts", () => {
  const start = Date.parse("2026-11-30T00:00:00Z");
  const end = Date.parse("2026-12-01T00:00:00Z");
  const log = [
    "- **2026-11-30T10:00:00.000Z** `ingest:us-cpi` — [ingest] us-cpi: source timeout",
    '- **2026-11-30T11:00:00.000Z** `release-worker` — [release-worker] {"event":"attempt_failed","metricId":"us-nfp","scheduledAt":"2026-11-30T12:30:00Z","error":"timeout"}',
    '- **2026-11-30T11:05:00.000Z** `release-worker` — [release-worker] {"event":"attempt_updated","metricId":"us-nfp","scheduledAt":"2026-11-30T12:30:00Z"}',
    '- **2026-11-30T11:10:00.000Z** `release-worker` — [release-worker] {"event":"source_preparation_failed","metricId":"uk-unemployment","scheduledAt":"2026-11-30T07:00:00Z","error":"workbook unavailable"}',
    "- **2026-12-01T00:00:00.000Z** `ingest:uk-cpi` — [ingest] uk-cpi: outside audit window",
    "- **2026-11-30T12:00:00.000Z** `ingest:unknown-metric` — [ingest] unknown-metric: ignored",
  ].join("\n");

  const result = parseDayFailures(log, start, end, new Set(["us-cpi", "us-nfp", "uk-unemployment", "uk-cpi"]));
  assert.equal(result.loggedFailureCount, 3);
  assert.deepEqual(result.failures, [
    { metricId: "us-cpi", reason: "source timeout", source: "ingest" },
    { metricId: "uk-unemployment", reason: "workbook unavailable", source: "release" },
  ]);
});

test("consensus log parser returns only failed date and mode jobs", () => {
  const start = Date.parse("2026-11-30T00:00:00Z");
  const end = Date.parse("2026-12-01T00:00:00Z");
  const logs = [{
    name: "2026-11-30.log",
    contents: [
      "[2026-11-30T10:00:00.000Z] Date: 2026-11-30 | Mode: forecast",
      "[2026-11-30T10:01:00.000Z] FAILED after 3 attempts",
      "[2026-11-30T11:00:00.000Z] Date: 2026-11-30 | Mode: actuals",
      '[2026-11-30T11:01:00.000Z] {"status": "success"}',
    ].join("\n"),
  }];
  assert.deepEqual(parseConsensusFailures(logs, start, end), [{ date: "2026-11-30", mode: "forecast" }]);
});
