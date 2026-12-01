import { randomBytes, timingSafeEqual } from "node:crypto";
import { spawn } from "node:child_process";
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";

const HOST = "127.0.0.1";
const PORT = Number(process.env.INVESTING_IMPORT_BRIDGE_PORT || 8767);
const ROOT = process.cwd();
const MAX_BODY_BYTES = 15 * 1024 * 1024;
const ALLOWED_ORIGINS = new Set(["https://www.investing.com", "https://investing.com"]);
const token = randomBytes(24).toString("hex");
let importInProgress = false;

type CaptureRow = { country: string; date: string; event: string; time: string; [key: string]: unknown };
type ValidCapture = {
  source: "investing";
  timezone: "Europe/London";
  complete: true;
  range: { from: string; to: string };
  rows: CaptureRow[];
  [key: string]: unknown;
};
type ImportSummary = { target: unknown; capture: unknown; stats: unknown; missingTargetCount: number };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function sendJson(res: ServerResponse, status: number, value: unknown) {
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
  });
  res.end(JSON.stringify(value));
}

function addCors(req: IncomingMessage, res: ServerResponse): boolean {
  const origin = req.headers.origin || "";
  if (!ALLOWED_ORIGINS.has(origin)) return false;
  res.setHeader("Access-Control-Allow-Origin", origin);
  res.setHeader("Vary", "Origin");
  res.setHeader("Access-Control-Allow-Methods", "POST, OPTIONS");
  res.setHeader("Access-Control-Allow-Headers", "content-type, x-capture-token");
  // Chrome may send a Private Network Access preflight for localhost requests.
  res.setHeader("Access-Control-Allow-Private-Network", "true");
  return true;
}

async function readBody(req: IncomingMessage): Promise<string> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of req) {
    const buffer = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    size += buffer.length;
    if (size > MAX_BODY_BYTES) throw new Error("Capture exceeds the 15 MB limit.");
    chunks.push(buffer);
  }
  return Buffer.concat(chunks).toString("utf8");
}

function authorizedHeader(value: string | undefined): boolean {
  if (!value) return false;
  const received = Buffer.from(value);
  const expected = Buffer.from(token);
  return received.length === expected.length && timingSafeEqual(received, expected);
}

function validateCapture(value: unknown): { capture: ValidCapture; year: number } {
  if (!isRecord(value)) throw new Error("Capture must be a JSON object.");
  const capture = value;
  if (capture?.source !== "investing" || capture?.timezone !== "Europe/London" || capture?.complete !== true) {
    throw new Error("Capture must be complete Investing.com data using Europe/London time.");
  }
  if (!isRecord(capture.range)) throw new Error("Capture must include its annual date range.");
  const from = String(capture.range.from || "");
  const to = String(capture.range.to || "");
  if (!/^\d{4}-01-01$/.test(from) || !/^\d{4}-\d{2}-\d{2}$/.test(to) || from.slice(0, 4) !== to.slice(0, 4) || from > to) {
    throw new Error("Expected one annual capture from January 1 through a date in that same year.");
  }
  if (!Array.isArray(capture.rows) || capture.rows.length === 0) {
    throw new Error("Capture has no rows.");
  }
  for (const row of capture.rows) {
    if (!isRecord(row) || typeof row.date !== "string" || typeof row.country !== "string" ||
        row.country !== "US" || !/^\d{4}-\d{2}-\d{2}$/.test(row.date) || row.date < from || row.date > to) {
      throw new Error("Capture contains a non-US row or a date outside its declared range.");
    }
    if (typeof row.event !== "string" || !row.event.trim() || typeof row.time !== "string" || !/^\d{1,2}:\d{2}$/.test(row.time)) {
      throw new Error("Capture contains an invalid event name or release time.");
    }
  }
  return { capture: capture as ValidCapture, year: Number(from.slice(0, 4)) };
}

function runImporter(capturePath: string): Promise<ImportSummary> {
  const tsxCli = resolve(ROOT, "node_modules/tsx/dist/cli.mjs");
  const importer = resolve(ROOT, "scripts/backfill-investing-history.ts");
  return new Promise((resolvePromise, rejectPromise) => {
    const child = spawn(process.execPath, [tsxCli, importer, capturePath], {
      cwd: ROOT,
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
    });
    let stdout = "";
    let stderr = "";
    const timeout = setTimeout(() => child.kill(), 180_000);
    child.stdout.setEncoding("utf8").on("data", chunk => { stdout += chunk; });
    child.stderr.setEncoding("utf8").on("data", chunk => { stderr += chunk; });
    child.once("error", error => {
      clearTimeout(timeout);
      rejectPromise(error);
    });
    child.once("close", code => {
      clearTimeout(timeout);
      if (code !== 0) {
        rejectPromise(new Error((stderr || stdout || `Importer exited with code ${code}`).slice(-6000)));
        return;
      }
      try {
        const parsed: unknown = JSON.parse(stdout);
        if (!isRecord(parsed)) throw new Error("Importer output must be a JSON object.");
        const result = parsed;
        resolvePromise({
          target: result.target,
          capture: result.capture,
          stats: result.stats,
          missingTargetCount: Array.isArray(result.missingTargets) ? result.missingTargets.length : 0,
        });
      } catch {
        rejectPromise(new Error(`Importer completed but returned unreadable output: ${stdout.slice(-3000)}`));
      }
    });
  });
}

const server = createServer(async (req, res) => {
  const corsAllowed = addCors(req, res);
  if (!corsAllowed) {
    sendJson(res, 403, { ok: false, error: "Origin is not allowed." });
    return;
  }
  if (req.method === "GET" && req.url === "/capture.js") {
    res.writeHead(200, { "Content-Type": "application/javascript; charset=utf-8", "Cache-Control": "no-store" });
    res.end(await readFile(resolve(ROOT, "scripts/investing-us-console-capture.js"), "utf8"));
    return;
  }
  if (req.method === "OPTIONS") {
    res.writeHead(204);
    res.end();
    return;
  }
  if (req.method !== "POST" || req.url !== "/import") {
    sendJson(res, 404, { ok: false, error: "Use POST /import." });
    return;
  }
  const captureToken = req.headers["x-capture-token"];
  if (!authorizedHeader(typeof captureToken === "string" ? captureToken : undefined)) {
    sendJson(res, 401, { ok: false, error: "Invalid import bridge token." });
    return;
  }
  if (importInProgress) {
    sendJson(res, 409, { ok: false, error: "An import is already running." });
    return;
  }

  importInProgress = true;
  try {
    const { capture, year } = validateCapture(JSON.parse(await readBody(req)) as unknown);
    const captureDir = resolve(ROOT, "data/investing/console-captures");
    await mkdir(captureDir, { recursive: true });
    const capturePath = resolve(captureDir, `${year}-US-history.json`);
    await writeFile(capturePath, `${JSON.stringify(capture, null, 2)}\n`, "utf8");
    const imported = await runImporter(capturePath);
    sendJson(res, 200, { ok: true, year, rows: capture.rows.length, imported });
    console.log(`[${year}] imported ${capture.rows.length} captured rows into the database.`);
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    sendJson(res, 400, { ok: false, error: message });
    console.error(`Capture import failed: ${message}`);
  } finally {
    importInProgress = false;
  }
});

server.listen(PORT, HOST, () => {
  console.log(`Investing capture import bridge listening at http://${HOST}:${PORT}`);
  console.log(`Paste this token into the browser prompt: ${token}`);
  console.log("Leave this terminal running while the browser capture runs.");
});

server.on("error", error => {
  console.error(error);
  process.exitCode = 1;
});
