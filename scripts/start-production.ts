import { spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { loadEnvConfig } from "@next/env";
import { pipeChildOutput, startFetchLogRetention } from "./fetch-log-file";
import { sanitizeErrorMessage } from "../src/lib/sanitize-error";

loadEnvConfig(process.cwd());
startFetchLogRetention();

const isWindows = process.platform === "win32";
const npm = isWindows ? "npm.cmd" : "npm";
const port = process.env.PORT || "3000";
const spawnOptions = {
  stdio: ["inherit", "pipe", "pipe"] as ["inherit", "pipe", "pipe"],
  env: { ...process.env, PORT: port },
  shell: isWindows,
  windowsHide: true,
};

type Service = { name: string; args: string[]; critical: boolean; restartCount: number };
const services: Service[] = [
  ...(process.env.MACRO_SKIP_DASHBOARD==='1'?[]:[{ name: "next", args: ["run", "start", "--", "-H", "127.0.0.1"], critical: true, restartCount: 0 }]),
  { name: "release-worker", args: ["run", "release:worker"], critical: false, restartCount: 0 },
  { name: "calendar-worker", args: ["run", "calendar:worker"], critical: false, restartCount: 0 },
  { name: "fetch-audit-worker", args: ["run", "fetch:audit"], critical: false, restartCount: 0 },
  { name: "daily-market-refresh-worker", args: ["run", "market:daily"], critical: false, restartCount: 0 },
];
if (process.env.LSEG_WORKER_AUTOSTART === "1") {
  services.push({ name: "lseg-worker", args: ["run", "release:lseg"], critical: false, restartCount: 0 });
}

const children = new Map<string, ChildProcess>();
const startedAt = new Map<string, number>();
const restartTimers = new Set<ReturnType<typeof setTimeout>>();
let stopping = false;

async function initDb() {
  const dataDir = path.join(process.cwd(), "data");
  if (!fs.existsSync(dataDir)) fs.mkdirSync(dataDir, { recursive: true });

  const { ensureSchema, seedCatalog } = await import("../src/ingest/pipeline");
  console.log("[production] Initializing database schema and catalog...");
  await ensureSchema();
  // Catalog renames must never erase stored vintages during a normal start.
  await seedCatalog({ cleanupOrphans: false });
  console.log("[production] Database ready.");
}

function terminateChild(child: ChildProcess) {
  if (!child.pid || child.exitCode !== null || child.signalCode !== null) return;
  if (isWindows) {
    const killer = spawn("taskkill", ["/pid", String(child.pid), "/t", "/f"], {
      stdio: "ignore",
      windowsHide: true,
    });
    killer.on("error", () => child.kill());
  } else {
    child.kill("SIGTERM");
  }
}

function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  for (const timer of restartTimers) clearTimeout(timer);
  restartTimers.clear();

  const active = [...children.values()];
  for (const child of active) terminateChild(child);
  const timeout = setTimeout(() => {
    for (const child of active) {
      if (child.exitCode === null && child.signalCode === null) child.kill("SIGKILL");
    }
    process.exit(code);
  }, 5_000);
  timeout.unref();
  if (active.length === 0) process.exit(code);
  Promise.all(active.map((child) => new Promise<void>((resolve) => {
    if (child.exitCode !== null || child.signalCode !== null) resolve();
    else child.once("exit", () => resolve());
  }))).then(() => {
    clearTimeout(timeout);
    process.exit(code);
  });
}

function scheduleRestart(service: Service, reason: string) {
  if (stopping) return;
  if (service.critical) {
    console.error(`[production] Critical service ${service.name} stopped (${reason}); shutting down the supervisor.`);
    stop(1);
    return;
  }

  service.restartCount += 1;
  const delay = Math.min(30_000, 1_000 * 2 ** Math.min(service.restartCount - 1, 5));
  console.error(`[production] ${service.name} stopped (${reason}); restarting in ${Math.round(delay / 1_000)}s (attempt ${service.restartCount}).`);
  const timer = setTimeout(() => {
    restartTimers.delete(timer);
    launch(service);
  }, delay);
  restartTimers.add(timer);
}

function launch(service: Service) {
  if (stopping) return;
  console.log(`[production] Starting ${service.name}...`);
  let child: ChildProcess;
  try {
    child = spawn(npm, service.args, spawnOptions);
  } catch (error) {
    scheduleRestart(service, sanitizeErrorMessage(error));
    return;
  }

  children.set(service.name, child);
  startedAt.set(service.name, Date.now());
  pipeChildOutput(child, service.name);
  let handled = false;
  const finish = (reason: string) => {
    if (handled || stopping) return;
    handled = true;
    if (children.get(service.name) === child) children.delete(service.name);
    const uptime = Date.now() - (startedAt.get(service.name) ?? Date.now());
    if (uptime >= 60_000) service.restartCount = 0;
    scheduleRestart(service, reason);
  };
  child.once("error", (error) => finish(error.message));
  child.once("exit", (code, signal) => finish(`exit code ${code ?? "unknown"}${signal ? `, signal ${signal}` : ""}`));
}

async function main() {
  await initDb();
  console.log(`[production] Starting application services on port ${port}...`);
  process.on("SIGINT", () => stop(0));
  process.on("SIGTERM", () => stop(0));
  for (const service of services) launch(service);
}

main().catch((error) => {
  console.error("Production startup failed:", sanitizeErrorMessage(error));
  process.exit(1);
});
