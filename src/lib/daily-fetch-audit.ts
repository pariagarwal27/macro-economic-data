export type AuditState = {
  lastAuditedDay?: string;
  retryDay?: string;
  retryCount?: number;
  retryAfter?: string;
};

export type Failure = { metricId: string; reason: string; source: "ingest" | "release" };
export type ConsensusFailure = { date: string; mode: "forecast" | "actuals" };
export type ConsensusLog = { name: string; contents: string };

const DAY_MS = 24 * 60 * 60 * 1000;
const START_OF_DAY_DELAY_MS = 5 * 60 * 1000;
const INITIAL_RETRY_DELAY_MS = 5 * 60 * 1000;
const MAX_RETRY_DELAY_MS = 60 * 60 * 1000;

function localDayStart(date: Date) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate());
}

function dateKey(date: Date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function validDayKey(value: string | undefined): value is string {
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(`${value}T00:00:00`);
  return Number.isFinite(date.getTime()) && dateKey(date) === value;
}

function nextDay(day: string) {
  const date = new Date(`${day}T00:00:00`);
  date.setDate(date.getDate() + 1);
  return dateKey(date);
}

/** Pick the oldest unaudited local day, honoring a pending retry and its backoff. */
export function selectAuditDay(now: Date, state: AuditState): string | null {
  const todayStart = localDayStart(now);
  if (now.getHours() === 0 && now.getTime() - todayStart.getTime() < START_OF_DAY_DELAY_MS) return null;

  const previousStart = new Date(todayStart);
  previousStart.setDate(previousStart.getDate() - 1);
  const previousDay = dateKey(previousStart);
  let day = previousDay;

  if (validDayKey(state.retryDay) && state.retryDay <= previousDay) {
    day = state.retryDay;
    if (state.retryAfter && Date.parse(state.retryAfter) > now.getTime()) return null;
  } else if (validDayKey(state.lastAuditedDay)) {
    if (state.lastAuditedDay >= previousDay) return null;
    day = nextDay(state.lastAuditedDay);
  }

  return day <= previousDay ? day : null;
}

export function retryDelayMs(attempt: number) {
  const safeAttempt = Math.max(1, Math.floor(Number.isFinite(attempt) ? attempt : 1));
  return Math.min(MAX_RETRY_DELAY_MS, INITIAL_RETRY_DELAY_MS * 2 ** Math.min(safeAttempt - 1, 10));
}

export function auditCompletedWithoutFailures(
  repairFailures: unknown,
  consensusRepairs: ReadonlyArray<{ status: "recovered" | "failed" }>,
) {
  return Array.isArray(repairFailures) && repairFailures.length === 0 &&
    consensusRepairs.every(repair => repair.status === "recovered");
}

export function parseDayFailures(log: string, startMs: number, endMs: number, knownMetricIds: Set<string>) {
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

export function parseConsensusFailures(logs: ReadonlyArray<ConsensusLog>, startMs: number, endMs: number): ConsensusFailure[] {
  const outcomes = new Map<string, { date: string; mode: "forecast" | "actuals"; failed: boolean }>();
  let active: { date: string; mode: "forecast" | "actuals" } | null = null;

  for (const { name, contents } of [...logs].sort((a, b) => a.name.localeCompare(b.name))) {
    if (!/^\d{4}-\d{2}-\d{2}\.log$/.test(name)) continue;
    const fileDay = Date.parse(`${name.slice(0, 10)}T00:00:00.000Z`);
    if (fileDay < startMs - DAY_MS || fileDay >= endMs + DAY_MS) continue;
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
