import { sanitizeErrorMessage } from "@/lib/sanitize-error";

// Keep release-day polling responsive while avoiding a tight request loop
// when an official source has not published the observation yet.
export const RELEASE_RETRY_COOLDOWN_MS = 5_000;
// This lease protects an unfinished request; it is not a retry delay.
export const RELEASE_PROCESSING_LEASE_MS = 2 * 60_000;

export type ReleaseLogFields = Record<string, unknown> & {
  event: string;
  at?: string;
};

export function nextReleaseRetryAt(
  attemptStartedAt: string,
  cooldownMs = RELEASE_RETRY_COOLDOWN_MS,
) {
  return new Date(Date.parse(attemptStartedAt) + cooldownMs).toISOString();
}

export function formatReleaseLog(fields: ReleaseLogFields) {
  const safeFields: Record<string, unknown> = {
    ...fields,
    at: fields.at ?? new Date().toISOString(),
  };
  if (typeof safeFields.error === "string") safeFields.error = sanitizeErrorMessage(safeFields.error);
  return `[release-worker] ${JSON.stringify(safeFields)}`;
}

export function logReleaseEvent(fields: ReleaseLogFields) {
  console.log(formatReleaseLog(fields));
}
