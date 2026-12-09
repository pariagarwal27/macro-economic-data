import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { createClient } from '@libsql/client';
import { CalendarRefreshScheduler, hasElapsedCalendarRelease, WEEK_MS, dmpScheduleRefreshInterval } from './calendar-refresh-scheduler.mjs';
import dotenv from 'dotenv';
import path from 'node:path';

dotenv.config({path:['.env.local','.env'],quiet:true});

let child;
let consensusChild;
let dmpChild;
let dmpTimer;
let stopping = false;
let retryFailedFetchersOnly = false;
const PARTIAL_RETRY_INTERVAL_MS = 60 * 60 * 1000;

async function readDmpReleaseTimes() {
  const databasePath = path.resolve(process.env.CALENDAR_DB_PATH ?? 'Economic_calendar/economic_calendar.db');
  if (!existsSync(databasePath)) return [];
  const client = createClient({ url: `file:${databasePath.replace(/\\/g, '/')}` });
  try {
    const result = await client.execute("SELECT next_release_at FROM calendar WHERE family='DMP' AND next_release_at IS NOT NULL");
    return result.rows.map(row => String(row.next_release_at));
  } finally { client.close(); }
}

async function readCalendarRefreshOutcome() {
  const databasePath = path.resolve(process.env.CALENDAR_DB_PATH ?? path.join(process.cwd(), 'Economic_calendar', 'economic_calendar.db'));
  if (!existsSync(databasePath)) return null;
  const client = createClient({ url: `file:${databasePath.replace(/\\/g, '/')}` });
  try {
    const result = await client.execute('SELECT status, last_attempt_at, last_error, failed_fetchers_json, source_error_count FROM calendar_refresh_status WHERE singleton = 1');
    const row = result.rows[0];
    if (!row) return null;
    let failedFetchers = [];
    try {
      const parsed = JSON.parse(String(row.failed_fetchers_json ?? '[]'));
      if (Array.isArray(parsed)) failedFetchers = parsed.filter(item => typeof item === 'string');
    } catch { /* Keep the health read available if older state is malformed. */ }
    const sourceErrorCount = Number(row.source_error_count ?? 0);
    const warning = row.status === 'partial'
      ? `Partial calendar refresh: ${sourceErrorCount} metric schedule(s) could not be confirmed${failedFetchers.length ? `; failed fetchers: ${failedFetchers.join(', ')}` : ''}.`
      : null;
    return {
      status: String(row.status ?? ''),
      lastAttemptAt: row.last_attempt_at ? String(row.last_attempt_at) : null,
      failedFetchers,
      warning,
      error: row.status === 'failed' ? String(row.last_error ?? 'Calendar refresh failed.') : null,
    };
  } catch {
    return null;
  } finally {
    client.close();
  }
}

const scheduler = new CalendarRefreshScheduler({
  isReleaseDue: async ({ since, now }) => {
    retryFailedFetchersOnly = false;
    const outcome = await readCalendarRefreshOutcome();
    const attemptTime = outcome?.lastAttemptAt ? Date.parse(outcome.lastAttemptAt) : Number.NaN;
    const retryDue = Number.isFinite(attemptTime) && now - attemptTime >= PARTIAL_RETRY_INTERVAL_MS;
    if (retryDue && outcome && ['partial', 'failed', 'running'].includes(outcome.status)) {
      if (outcome.failedFetchers.length) retryFailedFetchersOnly = true;
      return true;
    }
    return hasElapsedCalendarRelease({ since, now });
  },
  retryIntervalMs: PARTIAL_RETRY_INTERVAL_MS,
  refreshIntervalMs: WEEK_MS,
  run: () => new Promise((resolve, reject) => {
    const retryOnly = retryFailedFetchersOnly;
    retryFailedFetchersOnly = false;
    child = spawn(process.execPath, ['scripts/refresh-calendar.mjs'], {
      stdio: 'inherit', windowsHide: true,
      env: {
        ...process.env,
        CALENDAR_REFRESH_LOCK_HELD: '1',
        ...(retryOnly ? { CALENDAR_RETRY_FAILED_ONLY: '1' } : {}),
      },
    });
    child.once('error', reject);
    child.once('exit', code => {
      child = null;
      void readCalendarRefreshOutcome().then(outcome => {
        if (code === 0) resolve({ warning: outcome?.warning ?? null, fullRefresh: !retryOnly });
        else reject(Error(outcome?.error ?? `Calendar refresh exited ${code ?? 'unknown'}.`));
      }, reject);
    });
  }),
  onError: error => console.error('[calendar-worker]', error.message),
});
// DMP announcements and times can appear on the weekly events page between
// full-calendar refreshes. Use a separate lock/state and preserve known dates.
const dmpScheduler = new CalendarRefreshScheduler({
  statePath: path.join(process.cwd(), 'data', 'dmp-calendar-refresh-state.json'),
  refreshIntervalMs: 60 * 60 * 1000,
  retryIntervalMs: 60 * 60 * 1000,
  isReleaseDue: async () => false,
  run: () => new Promise((resolve, reject) => {
    dmpChild = spawn(process.env.PYTHON_COMMAND ?? (process.platform === 'win32' ? 'python' : 'python3'),
      ['-X', 'utf8', 'refresh_dmp_calendar.py'], {
        cwd: path.join(process.cwd(), 'Economic_calendar'), stdio: 'inherit', windowsHide: true,
        env: { ...process.env, CALENDAR_DB_PATH: path.resolve(process.env.CALENDAR_DB_PATH ?? 'Economic_calendar/economic_calendar.db') },
      });
    dmpChild.once('error', reject);
    dmpChild.once('exit', code => {
      dmpChild = null;
      if (code === 0) resolve();
      else reject(Error(`DMP schedule refresh exited ${code}`));
    });
  }),
  onError: error => console.error('[dmp-calendar-worker]', error.message),
});
// ShowMyTrades provides a public economic-calendar API without an API key.
const consensusScheduler = new CalendarRefreshScheduler({
  statePath: process.env.SHOWMYTRADES_CONSENSUS_REFRESH_STATE_PATH ?? path.join(process.cwd(), 'data', 'showmytrades-consensus-refresh-state.json'),
  isReleaseDue: async () => false,
  retryIntervalMs: 24 * 60 * 60 * 1000,
  run: () => new Promise((resolve, reject) => {
    consensusChild = spawn(process.execPath, ['node_modules/tsx/dist/cli.mjs', 'scripts/refresh-showmytrades.ts'], { stdio: 'inherit', windowsHide: true, env: { ...process.env } });
    consensusChild.once('error', reject);
    consensusChild.once('exit', code => { consensusChild = null; code === 0 ? resolve() : reject(Error(`ShowMyTrades consensus refresh exited ${code}`)); });
  }),
  onError: error => console.error('[showmytrades-worker]', error.message),
});
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => { stopping = true; clearInterval(dmpTimer); child?.kill(signal); consensusChild?.kill(signal); dmpChild?.kill(signal); });
console.log('[calendar-worker] Weekly and post-release calendar refresh enabled; failed sources retry hourly. Checks every minute. ShowMyTrades consensus retries at most once daily.');
console.log('[calendar-worker] DMP official dates and times refresh hourly, every minute from T-30m through T+5m.');
async function pollDmpSchedules() {
  if (stopping) return;
  try {
    const dmpInterval = dmpScheduleRefreshInterval(await readDmpReleaseTimes());
    dmpScheduler.retryIntervalMs = dmpInterval;
    dmpScheduler.refreshIntervalMs = dmpInterval;
    const outcome = await dmpScheduler.tick();
    if (outcome !== 'not-due') console.log(`[dmp-calendar-worker] ${outcome}`);
  } catch (error) { console.error('[dmp-calendar-worker]', error.message); }
}

// Full-calendar provider requests must not block DMP schedule confirmation.
if (process.env.CALENDAR_RUN_ONCE !== '1') dmpTimer = setInterval(() => { void pollDmpSchedules(); }, 60_000);
await pollDmpSchedules();

do {
  try {
    const outcome = await scheduler.tick();
    if (outcome !== 'not-due') console.log(`[calendar-worker] ${outcome}`);
  } catch (error) { console.error('[calendar-worker]', error.message); }
  if (!stopping) {
    try {
      const outcome = await consensusScheduler.tick();
      if (outcome !== 'not-due') console.log(`[showmytrades-worker] ${outcome}`);
    } catch (error) { console.error('[showmytrades-worker]', error.message); }
  }
  if (!stopping && process.env.CALENDAR_RUN_ONCE !== '1') await new Promise(resolve => {
    const stop = () => { clearTimeout(timer); process.off('SIGTERM', stop); process.off('SIGINT', stop); resolve(); };
    const timer = setTimeout(stop, 60_000);
    process.once('SIGTERM', stop); process.once('SIGINT', stop);
  });
} while (!stopping && process.env.CALENDAR_RUN_ONCE !== '1');
