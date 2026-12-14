import fs from "node:fs";
import path from "node:path";
import type { ChildProcess } from "node:child_process";
import { sanitizeErrorMessage } from "../src/lib/sanitize-error";

const logPath = path.join(process.cwd(), "data", "fetch-logs.md");
const retentionMs = 7 * 24 * 60 * 60 * 1000;
const maxLogBytes = 64 * 1024 * 1024;
const maxLineChars = 64 * 1024;
const header = [
  "# Local dashboard fetch logs",
  "",
  "Combined stdout and stderr from the local dashboard and its background workers.",
  "Entries are timestamped when received and older than seven days are removed.",
  "",
];
const headerText = `${header.join("\n")}\n`;
let logBytes = 0;

function ensureLogFile() {
  fs.mkdirSync(path.dirname(logPath), { recursive: true });
  if (!fs.existsSync(logPath)) {
    fs.writeFileSync(logPath, headerText, "utf8");
    logBytes = Buffer.byteLength(headerText);
  } else {
    logBytes = fs.statSync(logPath).size;
  }
}

function resetLogFile() {
  fs.writeFileSync(logPath, headerText, "utf8");
  logBytes = Buffer.byteLength(headerText);
}

function pruneExpiredLogs() {
  ensureLogFile();
  // This ignored local diagnostic log must stay small enough to read safely.
  if (logBytes > maxLogBytes) {
    resetLogFile();
    return;
  }
  const cutoff = Date.now() - retentionMs;
  const lines = fs.readFileSync(logPath, "utf8").split(/\r?\n/);
  const retained = lines.filter((line) => {
    if (!line.startsWith("- **")) return false;
    const match = line.match(/^- \*\*(\d{4}-\d{2}-\d{2}T[^*]+)\*\*/);
    if (!match) return true;
    const timestamp = Date.parse(match[1]);
    return !Number.isFinite(timestamp) || timestamp >= cutoff;
  });
  const contents = retained.length ? `${headerText}${retained.join("\n")}\n` : headerText;
  fs.writeFileSync(logPath, contents, "utf8");
  logBytes = Buffer.byteLength(contents);
}

export function startFetchLogRetention() {
  ensureLogFile();
  pruneExpiredLogs();
  const timer = setInterval(pruneExpiredLogs, 60 * 60 * 1000);
  timer.unref();
  return timer;
}

function appendLine(source: string, line: string) {
  if (!line.trim()) return;
  const timestamp = new Date().toISOString();
  const sanitized = sanitizeErrorMessage(line);
  const clippedLine = sanitized.length > maxLineChars ? `${sanitized.slice(0, maxLineChars)}… [line truncated]` : sanitized;
  const safeLine = clippedLine.replace(/\|/g, "\\|");
  const entry = `- **${timestamp}** \`${source}\` — ${safeLine}\n`;
  const entryBytes = Buffer.byteLength(entry);
  if (logBytes + entryBytes > maxLogBytes) resetLogFile();
  fs.appendFileSync(logPath, entry, "utf8");
  logBytes += entryBytes;
}

/** Forward sanitized child output to the terminal and mirror each line to Markdown. */
export function pipeChildOutput(child: ChildProcess, name: string) {
  for (const channel of ["stdout", "stderr"] as const) {
    const stream = child[channel];
    if (!stream) continue;
    let pending = "";
    stream.setEncoding("utf8");
    stream.on("data", (chunk: string) => {
      const lines = `${pending}${chunk}`.split(/\r?\n/);
      pending = lines.pop() ?? "";
      for (const line of lines) {
        const safeLine = sanitizeErrorMessage(line);
        (channel === "stdout" ? process.stdout : process.stderr).write(`${safeLine}\n`);
        appendLine(`${name} ${channel}`, safeLine);
      }
      while (pending.length > maxLineChars) {
        const safeLine = sanitizeErrorMessage(pending.slice(0, maxLineChars));
        (channel === "stdout" ? process.stdout : process.stderr).write(safeLine);
        appendLine(`${name} ${channel}`, safeLine);
        pending = pending.slice(maxLineChars);
      }
    });
    stream.on("end", () => {
      if (pending) {
        const safeLine = sanitizeErrorMessage(pending);
        (channel === "stdout" ? process.stdout : process.stderr).write(safeLine);
        appendLine(`${name} ${channel}`, safeLine);
      }
      pending = "";
    });
  }
}
