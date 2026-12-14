import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { loadEnvConfig } from "@next/env";
import { acquireRefreshLock } from "./calendar-refresh-scheduler.mjs";
import {
  auditCompletedWithoutFailures,
  parseConsensusFailures,
  parseDayFailures,
  retryDelayMs,
  selectAuditDay,
  type AuditState,
  type ConsensusFailure,
  type ConsensusLog,
} from "../src/lib/daily-fetch-audit";

const logPath = path.join(process.cwd(), "data", "fetch-logs.md");
const statePath = path.join(process.cwd(), "data", "daily-fetch-audit-state.json");
const checkIntervalMs = 60_000;

function readState(): AuditState {
  try {
    return JSON.parse(fs.readFileSync(statePath, "utf8")) as AuditState;
  } catch {
    return {};
  }
}

function writeState(state: AuditState) {
  fs.mkdirSync(path.dirname(statePath), { recursive: true });
  const temporaryPath = `${statePath}.${process.pid}.tmp`;
  fs.writeFileSync(temporaryPath, `${JSON.stringify(state, null, 2)}\n`, "utf8");
  fs.renameSync(temporaryPath, statePath);
}

function readConsensusLogs(startMs: number, endMs: number): ConsensusLog[] {
  const logDir = path.join(process.cwd(), "data", "investing", "logs");
  if (!fs.existsSync(logDir)) return [];
  const files = fs.readdirSync(logDir)
    .filter(name => /^\d{4}-\d{2}-\d{2}\.log$/.test(name))
    .sort();
  const logs: ConsensusLog[] = [];
  for (const name of files) {
    const fileDay = Date.parse(`${name.slice(0, 10)}T00:00:00.000Z`);
    if (fileDay < startMs - 24 * 60 * 60 * 1000 || fileDay >= endMs + 24 * 60 * 60 * 1000) continue;
    logs.push({ name, contents: fs.readFileSync(path.join(logDir, name), "utf8") });
  }
  return logs;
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

function scheduleRetry(day: string, state: AuditState, reason = "unresolved repair failures") {
  const retryCount = state.retryDay === day ? (state.retryCount ?? 0) + 1 : 1;
  const retryAfter = new Date(Date.now() + retryDelayMs(retryCount)).toISOString();
  writeState({
    ...(state.lastAuditedDay ? { lastAuditedDay: state.lastAuditedDay } : {}),
    retryDay: day,
    retryCount,
    retryAfter,
  });
  console.error(`[daily-fetch-audit] ${day} has ${reason}; retry ${retryCount} scheduled for ${retryAfter}.`);
}

async function auditDay(day: string) {
  const previousStart = new Date(`${day}T00:00:00`);
  const todayStart = new Date(previousStart);
  todayStart.setDate(todayStart.getDate() + 1);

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
  const consensusFailures = parseConsensusFailures(readConsensusLogs(previousStart.getTime(), todayStart.getTime()), previousStart.getTime(), todayStart.getTime());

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
  return auditCompletedWithoutFailures(repairSummary.failures, consensusRepairs);
}

async function auditPreviousDay() {
  const unlock = await acquireRefreshLock(statePath);
  if (!unlock) return;
  try {
    const now = new Date();
    const state = readState();
    const day = selectAuditDay(now, state);
    if (!day) return;

    try {
      if (await auditDay(day)) {
        writeState({ lastAuditedDay: day });
        return;
      }
      scheduleRetry(day, state);
    } catch (error) {
      scheduleRetry(day, state, "an audit error");
      throw error;
    }
  } finally {
    await unlock();
  }
}

async function main() {
  loadEnvConfig(process.cwd());
  console.log("[daily-fetch-audit] Worker started; audits pending local days after 00:05.");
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
