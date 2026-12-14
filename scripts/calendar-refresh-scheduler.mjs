import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { createClient } from '@libsql/client';
import { existsSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

export const DAY_MS = 24 * 60 * 60 * 1000;
export const WEEK_MS = 7 * DAY_MS;
export function dmpScheduleRefreshInterval(releaseTimes, now = Date.now()) {
  const nearRelease = releaseTimes.some(value => {
    const instant = Date.parse(value);
    return Number.isFinite(instant) && instant - now <= 30 * 60_000 && now - instant <= 5 * 60_000;
  });
  return nearRelease ? 60_000 : 60 * 60_000;
}
export const refreshStatePath = () => process.env.CALENDAR_REFRESH_STATE_PATH ?? path.join(process.cwd(), 'data', 'calendar-refresh-state.json');
export async function readRefreshState(statePath) {
  try { return JSON.parse(await readFile(statePath, 'utf8')); }
  catch (error) { if (error.code === 'ENOENT' || error instanceof SyntaxError) return {}; throw error; }
}
export async function saveRefreshState(statePath, state) {
  await mkdir(path.dirname(statePath), { recursive: true });
  const temporary = `${statePath}.${process.pid}.tmp`;
  await writeFile(temporary, JSON.stringify(state, null, 2));
  await rename(temporary, statePath);
}

function safeErrorMessage(error) {
  return String(error?.message ?? error)
    .replace(/((?:api_key|registrationkey|token|apikey)=)[^&\s]+/gi, '$1[redacted]')
    .slice(0, 1000);
}
export async function acquireRefreshLock(statePath) {
  await mkdir(path.dirname(statePath), { recursive: true });
  // This database is exclusively for coordination, so holding its transaction
  // never blocks dashboard reads or the actual calendar database loader.
  // SQLite's OS lock disappears on process death, irrespective of PID reuse.
  const client = createClient({url:pathToFileURL(path.resolve(`${statePath}.lock.db`)).href});
  try {
    await client.execute('PRAGMA busy_timeout=0');
    // Use this local client's connection directly, so close() also releases
    // the native file handle (important for Windows and long-lived workers).
    await client.execute('BEGIN IMMEDIATE');
    return async () => { try { await client.execute('ROLLBACK'); } finally { client.close(); } };
  } catch (error) {
    client.close();
    if (/SQLITE_BUSY|database is locked/i.test(String(error))) return null;
    throw error;
  }
}

/** A known publication elapsed since the last successful schedule fetch. */
export async function hasElapsedCalendarRelease({ since, now, databasePath = process.env.CALENDAR_DB_PATH ?? path.join(process.cwd(), 'Economic_calendar', 'economic_calendar.db') }) {
  if (!since || !existsSync(databasePath)) return false;
  const client = createClient({ url: pathToFileURL(path.resolve(databasePath)).href });
  try {
    const result = await client.execute({
      sql: `SELECT 1 FROM calendar WHERE status != 'daily_series' AND (
        (COALESCE(next_release_at, release_deadline_at) IS NOT NULL AND
          julianday(COALESCE(next_release_at, release_deadline_at)) > julianday(?) AND
          julianday(COALESCE(next_release_at, release_deadline_at)) <= julianday(?)) OR
        (next_release_at IS NULL AND release_deadline_at IS NULL AND next_release_date IS NOT NULL AND
          next_release_date >= substr(?, 1, 10) AND next_release_date < substr(?, 1, 10))
      ) LIMIT 1`,
      args: [since, new Date(now).toISOString(), since, new Date(now).toISOString()],
    });
    return result.rows.length > 0;
  } finally { client.close(); }
}

export class CalendarRefreshScheduler {
  running = false;
  constructor({ statePath = refreshStatePath(), run, now = Date.now, onError = () => {}, isReleaseDue = hasElapsedCalendarRelease, retryIntervalMs = 3_600_000, refreshIntervalMs = WEEK_MS }) {
    this.statePath = statePath; this.run = run; this.now = now; this.onError = onError;
    this.isReleaseDue = isReleaseDue; this.retryIntervalMs = retryIntervalMs; this.refreshIntervalMs = refreshIntervalMs;
  }
  async tick() {
    if (this.running) return 'busy';
    this.running = true;
    let unlock;
    try {
      const now = this.now();
      unlock = await acquireRefreshLock(this.statePath);
      if (!unlock) return 'busy';
      // Re-read after taking the lock in case another process just finished.
      const latest = await readRefreshState(this.statePath);
      if (latest.lastAttemptAt && now - Date.parse(latest.lastAttemptAt) < this.retryIntervalMs) return 'not-due';
      const lastFullRefreshAt = latest.lastFullRefreshAt ?? latest.lastSuccessAt;
      if (lastFullRefreshAt && now - Date.parse(lastFullRefreshAt) < this.refreshIntervalMs &&
        !await this.isReleaseDue({ since: lastFullRefreshAt, now })) return 'not-due';
      const attempt = { ...latest, lastAttemptAt: new Date(now).toISOString() };
      await saveRefreshState(this.statePath, attempt);
      try {
        const result = await this.run();
        const completedAt = new Date(this.now()).toISOString();
        await saveRefreshState(this.statePath, {
          ...attempt,
          lastSuccessAt: completedAt,
          ...(result?.fullRefresh === true ? { lastFullRefreshAt: completedAt } : {}),
          ...(result?.fullRefresh === false && !attempt.lastFullRefreshAt && attempt.lastSuccessAt
            ? { lastFullRefreshAt: attempt.lastSuccessAt }
            : {}),
          lastError: null,
          lastWarning: result?.warning ?? null,
        });
        return 'refreshed';
      } catch (error) {
        await saveRefreshState(this.statePath, { ...attempt, lastError: safeErrorMessage(error), lastWarning: null });
        this.onError(error);
        return 'failed';
      }
    } finally { if (unlock) await unlock(); this.running = false; }
  }
}
