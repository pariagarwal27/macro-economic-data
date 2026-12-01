import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { loadEnvConfig } from "@next/env";

const logPath = path.join(process.cwd(), "data", "fetch-logs.md");
const statePath = path.join(process.cwd(), "data", "daily-fetch-audit-state.json");
const checkIntervalMs = 60_000;
const startOfDayDelayMs = 5 * 60_000;

type AuditState = { lastAuditedDay?: string };
type Failure = { metricId: string; reason: string; source: "ingest" | "release" };
type ConsensusFailure = { date: string; mode: "forecast" | "actuals" };

function localDayStart(date: Date) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate());
}

function dateKey(date: Date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function readState(): AuditState {
  try {
    return JSON.parse(fs.readFileSync(statePath, "utf8")) as AuditState;
  } catch {
    return {};
  }
}

function writeState(state: AuditState) {
  fs.mkdirSync(path.dirname(statePath), { recursive: true });
  fs.writeFileSync(statePath, `${JSON.stringify(state, null, 2)}\n`, "utf8");
}

function parseDayFailures(log: string, startMs: number, endMs: number, knownMetricIds: Set<string>) {
  const ingestFailures = new Map<string, Failure>();
  const releaseFailures = new Map<string, Failure>();
  let loggedFailureCount = 0;

  for (const line of log.split(/\r?\n/)) {
    const entry = line.match(/^- \*\*(\d{4}-\d{2}-\d{2}T[^*]+)\*\* `[^`]*` — (.*)$/);
    if (!entry) continue;
    const receivedAt = Date.parse(entry[1]);
    if (!Number.isFinite(receivedAt) || receivedAt < startMs || receivedAt >= endMs) continue;
    const message = entry[2];

    const ingestMatch = message.match(/^\[ingest\]\s+([a-z0-9][a-z0-9-]*):\s+(.+)$/i);
    if (ingestMatch && knownMetricIds.has(ingestMatch[1])) {
      loggedFailureCount += 1;
      ingestFailures.set(ingestMatch[1], {
        metricId: ingestMatch[1],
        reason: ingestMatch[2],
        source: "ingest",
      });
      continue;
    }

    const releaseMatch = message.match(/^\[release-worker\]\s+(\{.*\})$/);
    if (!releaseMatch) continue;

    let event: Record<string, unknown>;
    try {
      event = JSON.parse(releaseMatch[1]) as Record<string, unknown>;
    } catch {
      continue;
    }
    const metricId = typeof event.metricId === "string" ? event.metricId : "";
    const scheduledAt = typeof event.scheduledAt === "string" ? event.scheduledAt : "unknown";
    if (!knownMetricIds.has(metricId)) continue;

    const key = `${metricId}|${scheduledAt}`;
    if (event.event === "attempt_failed" || event.event === "release_window_expired" || event.event === "source_preparation_failed") {
      loggedFailureCount += 1;
      releaseFailures.set(key, {
        metricId,
        reason: typeof event.error === "string" ? event.error : String(event.event),
        source: "release",
      });
    } else if (event.event === "attempt_updated" || event.event === "attempt_checked_unchanged") {
      releaseFailures.delete(key);
    }
  }

  const failures = new Map<string, Failure>();
  for (const failure of [...ingestFailures.values(), ...releaseFailures.values()]) {
    const existing = failures.get(failure.metricId);
    if (!existing || failure.source === "release") failures.set(failure.metricId, failure);
  }
  return { failures: [...failures.values()], loggedFailureCount };
}

function parseConsensusFailures(startMs: number, endMs: number) {
  const logDir = path.join(process.cwd(), "data", "investing", "logs");
  if (!fs.existsSync(logDir)) return [] as ConsensusFailure[];

  const outcomes = new Map<string, { date: string; mode: "forecast" | "actuals"; failed: boolean }>();
  const files = fs.readdirSync(logDir)
    .filter(name => /^\d{4}-\d{2}-\d{2}\.log$/.test(name))
    .sort();
  let active: { date: string; mode: "forecast" | "actuals" } | null = null;

  for (const name of files) {
    const fileDay = Date.parse(`${name.slice(0, 10)}T00:00:00.000Z`);
    if (fileDay < startMs - 24 * 60 * 60 * 1000 || fileDay >= endMs + 24 * 60 * 60 * 1000) continue;
    const contents = fs.readFileSync(path.join(logDir, name), "utf8");
    for (const line of contents.split(/\r?\n/)) {
      const match = line.match(/^\[(\d{4}-\d{2}-\d{2}T[^\]]+)\]\s+(.*)$/);
      if (!match) continue;
      const at = Date.parse(match[1]);
      if (!Number.isFinite(at) || at < startMs || at >= endMs) continue;
      const message = match[2];
      const header = message.match(/^Date:\s*(\d{4}-\d{2}-\d{2})\s*\|\s*Mode:\s*(forecast|actuals)\b/);
      if (header) {
        active = { date: header[1], mode: header[2] as "forecast" | "actuals" };
        outcomes.set(`${active.date}|${active.mode}`, { ...active, failed: false });
      } else if (active && /^FAILED after \d+ attempts\b/.test(message)) {
        outcomes.set(`${active.date}|${active.mode}`, { ...active, failed: true });
      } else if (active && message.includes('"status": "success"')) {
        outcomes.set(`${active.date}|${active.mode}`, { ...active, failed: false });
      }
    }
  }

  return [...outcomes.values()]
    .filter(outcome => outcome.failed)
    .map(({ date, mode }) => ({ date, mode }));
}

function rerunConsensus(date: string, mode: ConsensusFailure["mode"]) {
  return new Promise<void>((resolve, reject) => {
    const cliPath = path.join(process.cwd(), "node_modules", "tsx", "dist", "cli.mjs");
    const child = spawn(process.execPath, [cliPath, "scripts/daily-investing-consensus.ts", date, `--mode=${mode}`], {
      cwd: process.cwd(),
      env: process.env,
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    });
    child.stdout.on("data", chunk => process.stdout.write(chunk));
    child.stderr.on("data", chunk => process.stderr.write(chunk));
    child.once("error", reject);
    child.once("exit", code => code === 0
      ? resolve()
      : reject(new Error(`Investing.com ${mode} retry for ${date} exited ${code ?? "unknown"}`)));
  });
}

async function auditPreviousDay() {
  const now = new Date();
  if (now.getHours() === 0 && now.getTime() - localDayStart(now).getTime() < startOfDayDelayMs) return;

  const todayStart = localDayStart(now);
  const previousStart = new Date(todayStart);
  previousStart.setDate(previousStart.getDate() - 1);
  const day = dateKey(previousStart);
  if (readState().lastAuditedDay === day) return;

  if (!fs.existsSync(logPath)) throw new Error(`Fetch log is missing: ${logPath}`);
  const log = fs.readFileSync(logPath, "utf8");
  const { METRICS } = await import("../src/catalog/metrics");
  const knownMetricIds = new Set(METRICS.map(metric => metric.id));
  const { failures, loggedFailureCount } = parseDayFailures(
    log,
    previousStart.getTime(),
    todayStart.getTime(),
    knownMetricIds,
  );
  const consensusFailures = parseConsensusFailures(previousStart.getTime(), todayStart.getTime());

  console.log(`[daily-fetch-audit] started ${JSON.stringify({ day, loggedFailureCount, metricIds: failures.map(item => item.metricId), consensusFailures })}`);

  let repairSummary: Record<string, unknown> = { requested: 0, failures: [] };
  if (failures.length) {
    const { runIngest } = await import("../src/ingest/pipeline");
    const result = await runIngest("refresh", { metricIds: failures.map(item => item.metricId) });
    repairSummary = {
      requested: failures.length,
      processed: result.metricsProcessed,
      observationsUpserted: result.observationsUpserted,
      failures: result.failures,
    };
  }

  const consensusRepairs: Array<ConsensusFailure & { status: "recovered" | "failed"; error?: string }> = [];
  for (const failure of consensusFailures) {
    try {
      await rerunConsensus(failure.date, failure.mode);
      consensusRepairs.push({ ...failure, status: "recovered" });
    } catch (error) {
      consensusRepairs.push({ ...failure, status: "failed", error: error instanceof Error ? error.message : String(error) });
    }
  }

  console.log(`[daily-fetch-audit] completed ${JSON.stringify({ day, loggedFailureCount, detected: failures, repair: repairSummary, consensusRepairs })}`);
  writeState({ lastAuditedDay: day });
}

async function main() {
  loadEnvConfig(process.cwd());
  console.log("[daily-fetch-audit] Worker started; audits the previous local day after 00:05.");
  let running = false;
  const check = async () => {
    if (running) return;
    running = true;
    try {
      await auditPreviousDay();
    } catch (error) {
      console.error("[daily-fetch-audit] Audit failed; it will retry on the next check.", error);
    } finally {
      running = false;
    }
  };
  await check();
  setInterval(() => void check(), checkIntervalMs);
}

void main();
