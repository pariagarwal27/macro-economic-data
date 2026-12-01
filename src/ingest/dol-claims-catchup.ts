import { fetchDolClaims } from "./dol-claims";
import { processFetchedRelease } from "./release-processor";
import { persistPublishedRevisions } from "./published-revisions";

/** Record advance readings when the official bulletin is available despite a missing calendar entry. */
export async function refreshPublishedDolClaims(now = Date.now()) {
  const claims = await fetchDolClaims();
  const publishedAt = claims.publishedAt;
  if (!publishedAt || Date.parse(publishedAt) > now) return 0;

  const series = [
    ["us-initial-claims", claims.initial],
    ["us-continuing-claims", claims.continuing],
    ["us-initial-claims-4wk-average", claims.initialAverage],
    ["us-continuing-claims-4wk-average", claims.continuingAverage],
  ] as const;
  let recorded = 0;
  for (const [metricId, points] of series) {
    const point = points.at(-1);
    if (!point) continue;
    // The report's advance initial/continuing periods can never be newer than
    // its publication day. Limit this fallback to the current bulletin's tip.
    const age = Date.parse(publishedAt) - Date.parse(point.date);
    if (!(age > 0 && age < 21 * 86_400_000)) continue;
    const result = await processFetchedRelease({
      metricId,
      scheduledAt: publishedAt,
      expectedPeriodDate: point.date,
      result: {
        periodDate: point.date, value: point.value, rawValue: point.value,
        releasedAt: publishedAt, note: "Official DOL weekly claims bulletin",
      },
    });
    if (result.updated) recorded++;
    if (result.updated || result.reason === "already-recorded") {
      await persistPublishedRevisions(metricId, points.filter(prior => prior.date < point.date), publishedAt);
    }
  }
  return recorded;
}
