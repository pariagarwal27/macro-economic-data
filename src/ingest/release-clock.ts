export const RELEASE_PREPARE_LEAD_MS = 5_000;
/** A scheduled release can be fetched on its publication day and bounded recovery days after it. */
export function isWithinReleaseFetchWindow(
  scheduledAt: string,
  now = Date.now(),
  allowBeforeReleaseMs = 0,
  timeZone = "UTC",
  recoveryDays = 0,
) {
  const releaseAt = exactReleaseTimestamp(scheduledAt);
  const scheduledDate = releaseAt == null
    ? scheduledAt.match(/^\d{4}-\d{2}-\d{2}$/)?.[0]
    : dateInTimeZone(new Date(releaseAt), timeZone);
  if (!scheduledDate) return false;
  const localToday = dateInTimeZone(new Date(now), timeZone);
  const ageDays = (Date.parse(localToday) - Date.parse(scheduledDate)) / 86_400_000;
  if (!Number.isFinite(ageDays) || ageDays < 0 || ageDays > recoveryDays) return false;
  return releaseAt == null || now >= releaseAt - allowBeforeReleaseMs;
}

function dateInTimeZone(date: Date, timeZone: string) {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(date);
}

/** A date or an unzoned wall time is not a confirmed publication instant. */
export function exactReleaseTimestamp(scheduledAt: string): number | null {
  if (!/T\d{2}:\d{2}.*(?:Z|[+-]\d{2}:\d{2})$/i.test(scheduledAt)) return null;
  const instant = Date.parse(scheduledAt);
  return Number.isFinite(instant) ? instant : null;
}

export async function waitForReleaseInstant(scheduledAt: string, clock = {
  now: () => Date.now(),
  sleep: (ms: number) => new Promise<void>(resolve => setTimeout(resolve, ms)),
}, leadMs = 0): Promise<void> {
  const instant = exactReleaseTimestamp(scheduledAt);
  if (instant == null) return;
  // Recheck the clock after every wake: timers can run early or the system
  // clock can be corrected. Never send a release request before its deadline.
  for (let remaining = instant - leadMs - clock.now(); remaining > 0; remaining = instant - leadMs - clock.now()) {
    await clock.sleep(Math.min(remaining, 1_000));
  }
}

export function releaseRetryDelayMs(
  adapter: string | undefined,
  scheduledAt: string,
  now = Date.now(),
  timeZone = "UTC",
): number {
  const instant = exactReleaseTimestamp(scheduledAt);
  if (instant == null) {
    const scheduledDate = scheduledAt.match(/^\d{4}-\d{2}-\d{2}/)?.[0];
    if (!scheduledDate) return 5_000;
    const today = dateInTimeZone(new Date(now), timeZone);
    const ageDays = (Date.parse(today) - Date.parse(scheduledDate)) / 86_400_000;
    if (!Number.isFinite(ageDays) || ageDays <= 0) return 5_000;
    return adapter === "lseg" ? 15 * 60_000 : 30 * 60_000;
  }
  if (now < instant) return 5_000;
  const elapsed = now - instant;
  // Preserve fast release-time checks, then back off during bounded recovery
  // so missed schedules do not turn into days of tight provider polling.
  if (adapter === "lseg") {
    if (elapsed < 30_000) return 1_000;
    if (elapsed <= 300_000) return 5_000;
    if (elapsed < 30 * 60_000) return 30_000;
    if (elapsed < 6 * 60 * 60_000) return 2 * 60_000;
    return 15 * 60_000;
  }
  if (elapsed < 60_000) return 500;
  if (elapsed < 300_000) return 1_000;
  if (elapsed <= 300_000) return 5_000;
  if (elapsed < 30 * 60_000) return 30_000;
  if (elapsed < 2 * 60 * 60_000) return 2 * 60_000;
  if (elapsed < 24 * 60 * 60_000) return 5 * 60_000;
  return 30 * 60_000;
}
