import { loadEnvConfig } from "@next/env";
import fs from "node:fs/promises";
import path from "node:path";
import { DAILY_BOE_YIELD_CURVE_METRIC_IDS, DAILY_FRED_METRIC_IDS } from "../src/ingest/daily-market-metrics";
import { sanitizeErrorMessage } from "../src/lib/sanitize-error";

loadEnvConfig(process.cwd());

const checkIntervalMs = 60_000;
const retryIntervalMs = 60 * 60 * 1000;
const statePath = process.env.DAILY_MARKET_REFRESH_STATE_PATH
  ?? path.join(process.cwd(), "data", "daily-market-refresh-state.json");

type JobName = "boe" | "fred";
type JobState = { lastAttemptAt?: string; lastSuccessDay?: string };
type RefreshState = Partial<Record<JobName, JobState>>;

const jobs = [
  { name: "boe", label: "UK BoE daily yield curves", minuteOfDay: 12 * 60 + 30, metricIds: DAILY_BOE_YIELD_CURVE_METRIC_IDS },
  { name: "fred", label: "US FRED daily breakevens", minuteOfDay: 22 * 60 + 17, metricIds: DAILY_FRED_METRIC_IDS },
] as const;

let state: RefreshState = {};
let checking = false;
let stopping = false;
const running = new Set<JobName>();

function dayKey(date: Date) {
  return date.toISOString().slice(0, 10);
}

function isWeekday(date: Date) {
  const day = date.getUTCDay();
  return day >= 1 && day <= 5;
}

function isDue(job: typeof jobs[number], now: Date) {
  if (!isWeekday(now) || now.getUTCHours() * 60 + now.getUTCMinutes() < job.minuteOfDay) return false;

  const jobState = state[job.name];
  if (jobState?.lastSuccessDay === dayKey(now)) return false;
  const lastAttempt = jobState?.lastAttemptAt ? Date.parse(jobState.lastAttemptAt) : Number.NaN;
  return !Number.isFinite(lastAttempt) || now.getTime() - lastAttempt >= retryIntervalMs;
}

async function loadState(): Promise<RefreshState> {
  try {
    const parsed: unknown = JSON.parse(await fs.readFile(statePath, "utf8"));
    if (!parsed || typeof parsed !== "object") return {};
    return parsed as RefreshState;
  } catch {
    return {};
  }
}

async function saveState() {
  await fs.mkdir(path.dirname(statePath), { recursive: true });
  const temporaryPath = `${statePath}.${process.pid}.tmp`;
  await fs.writeFile(temporaryPath, `${JSON.stringify(state, null, 2)}\n`, "utf8");
  await fs.rename(temporaryPath, statePath);
}

async function refresh(job: typeof jobs[number], now: Date) {
  if (running.has(job.name)) return;
  running.add(job.name);
  state[job.name] = { ...state[job.name], lastAttemptAt: now.toISOString() };

  try {
    await saveState();
    console.log(`[daily-market-refresh] started ${job.label} for ${dayKey(now)}`);
    const { runIngest } = await import("../src/ingest/pipeline");
    const result = await runIngest("refresh", { metricIds: [...job.metricIds] });
    if (result.metricsProcessed !== job.metricIds.length || result.failures.length > 0) {
      throw new Error(`Incomplete refresh: processed ${result.metricsProcessed}/${job.metricIds.length}; ${result.failures.length} metric failure(s)`);
    }

    state[job.name] = { ...state[job.name], lastSuccessDay: dayKey(now) };
    await saveState();
    console.log(`[daily-market-refresh] completed ${job.label}: ${result.observationsUpserted} observations upserted`);
  } catch (error) {
    console.error(`[daily-market-refresh] ${job.label} failed; retrying in about an hour: ${sanitizeErrorMessage(error)}`);
  } finally {
    running.delete(job.name);
  }
}

async function check() {
  if (checking || stopping) return;
  checking = true;
  try {
    const now = new Date();
    const dueJobs = jobs.filter((job) => isDue(job, now));
    // When the worker restarts after both schedule times, serialize catch-up
    // runs because they share one atomic state-file path.
    for (const job of dueJobs) await refresh(job, now);
  } finally {
    checking = false;
  }
}

async function main() {
  state = await loadState();
  console.log("[daily-market-refresh] Weekday BoE 12:30 UTC and FRED 22:17 UTC refreshes enabled; failed jobs retry hourly.");
  await check();
  const timer = setInterval(() => void check().catch((error) => {
    console.error(`[daily-market-refresh] scheduler check failed: ${sanitizeErrorMessage(error)}`);
  }), checkIntervalMs);
  const stop = () => {
    stopping = true;
    clearInterval(timer);
  };
  process.once("SIGINT", stop);
  process.once("SIGTERM", stop);
}

void main().catch((error) => {
  console.error(`[daily-market-refresh] worker failed to start: ${sanitizeErrorMessage(error)}`);
  process.exitCode = 1;
});
