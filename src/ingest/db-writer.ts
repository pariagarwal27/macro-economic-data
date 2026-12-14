import { validateReferencePeriod } from "./reference-period";
import { and, desc, eq } from "drizzle-orm";
import { getDb, recoverReleaseConnection } from "@/db";
import { metrics, observations, releases } from "@/db/schema";
import { releaseStageFromNote, withReleaseStageNote, type ReleaseStage } from "./release-stages";
import { releaseValueForStorage } from './release-value';

export type PersistReleaseInput = {
  metricId: string;
  periodDate: string;
  value: number;
  rawValue?: string | number | null;
  releasedAt: string;
  vintageDate?: string | null;
  releaseStage?: ReleaseStage;
  /** Record a distinct scheduled publication even when its value is unchanged. */
  forceNewRelease?: boolean;
  expectedValue?: number | null;
  priorPeriodValue?: number | null;
  priorPeriodDate?: string | null;
  priorReleaseValue?: number | null;
  changeVsPriorPeriod?: number | null;
  changeVsPriorRelease?: number | null;
  supportingDocUrl?: string | null;
  notes?: string | null;
};

export async function persistRelease(input: PersistReleaseInput) {
  for (let attempt = 0; ; attempt++) {
    try { return await persistReleaseOnce(input); }
    catch (error) {
      if (attempt >= 2 || !String(error).includes("SQLITE_BUSY")) throw error;
      recoverReleaseConnection(error);
      await new Promise(resolve => setTimeout(resolve, attempt === 0 ? 25 : 100));
    }
  }
}

async function persistReleaseOnce(input: PersistReleaseInput) {
  validateReferencePeriod(input.metricId, input.periodDate);
  if (!Number.isFinite(input.value) || !Number.isFinite(Date.parse(input.releasedAt))) {
    throw new Error(`Invalid release value or release date for ${input.metricId}`);
  }
  const db = getDb();
  const storedValue = await releaseValueForStorage(input.value);

  /*
   * 1. Make sure the metric exists.
   */
  const metric = await db
    .select({
      id: metrics.id,
    })
    .from(metrics)
    .where(eq(metrics.id, input.metricId))
    .limit(1);

  if (metric.length === 0) {
    throw new Error(
      `Cannot persist release: metric "${input.metricId}" does not exist`
    );
  }

  const current = await db.select({ releasedAt: observations.releasedAt })
    .from(observations)
    .where(and(eq(observations.metricId, input.metricId),
      eq(observations.date, input.periodDate), eq(observations.isLatest, true)))
    .limit(1);
  if (current[0]?.releasedAt && Date.parse(current[0].releasedAt) > Date.parse(input.releasedAt)) {
    return { updated: false, reason: 'older-than-current-vintage', releaseId: null, observationId: null };
  }

  /*
   * 2. Find the latest release already recorded for this
   *    metric + observation period.
   *
   *    This gives us idempotency:
   *
   *    same period + same value
   *         -> do nothing
   *
   *    same period + changed value
   *         -> record a revision
   */
  const existingReleases = await db
    .select()
    .from(releases)
    .where(
      and(
        eq(releases.metricId, input.metricId),
        eq(releases.periodDate, input.periodDate)
      )
    )
    .orderBy(desc(releases.id))
    .limit(8);

  const existingRelease = input.releaseStage
    ? existingReleases.find(row => releaseStageFromNote(row.notes) === input.releaseStage)
    : existingReleases[0];
  const latestExistingRelease = existingReleases[0];
  const firstPublication = !latestExistingRelease && input.releaseStage !== "final" && input.releaseStage !== "revised";
  const notes = [firstPublication ? "[first-publication]" : "", input.notes ?? ""].filter(Boolean).join(" ");
  const expectedValue = input.expectedValue ?? latestExistingRelease?.expectedValue ?? null;
  const priorPeriodValue = input.priorPeriodValue ?? latestExistingRelease?.priorPeriodValue ?? null;
  const priorPeriodDate = input.priorPeriodDate ?? latestExistingRelease?.priorPeriodDate ?? null;
  const priorReleaseValue = input.priorReleaseValue ?? latestExistingRelease?.value ?? null;
  const changeVsPriorPeriod = input.changeVsPriorPeriod ?? (priorPeriodValue == null ? null : input.value - Number(priorPeriodValue));
  const changeVsPriorRelease = input.changeVsPriorRelease ?? (priorReleaseValue == null ? null : input.value - Number(priorReleaseValue));

  if (
    !input.forceNewRelease &&
    existingRelease &&
    Number(existingRelease.value) === storedValue
  ) {
    return {
      updated: false,
      reason: "already-recorded",
      releaseId: existingRelease.id,
      observationId: null,
    };
  }

  /*
   * 3. Convert rawValue to the DB's actual numeric type.
   *
   *    The source adapters may return "7079" as a string,
   *    but observations.raw_value is REAL in your schema.
   */
  let rawValue: number | null = null;

  if (input.rawValue !== null && input.rawValue !== undefined) {
    const parsed = Number(input.rawValue);

    if (Number.isFinite(parsed)) {
      rawValue = parsed;
    }
  }

  /*
   * 4. Mark previous observations for this metric/period
   *    as no longer latest.
   */
  const retirePrevious = db
    .update(observations)
    .set({
      isLatest: false,
    })
    .where(
      and(
        eq(observations.metricId, input.metricId),
        eq(observations.date, input.periodDate)
      )
    );

  /*
   * 5. Insert the new observation.
   */
  const insertObservation = db
    .insert(observations)
    .values({
      metricId: input.metricId,
      date: input.periodDate,
      value: input.value,
      rawValue,
      releasedAt: input.releasedAt,
      vintageDate: input.vintageDate ?? null,
      isLatest: true,
    })
    .returning({
      id: observations.id,
    });

  /*
   * 6. Insert the release record.
   *
   *    If the source later revises the same period/value,
   *    this creates a new release row rather than destroying
   *    the original release history.
   */
  const insertRelease = db
    .insert(releases)
    .values({
      metricId: input.metricId,
      periodDate: input.periodDate,
      releasedAt: input.releasedAt,
      value: input.value,

      expectedValue,

      priorPeriodValue,
      priorPeriodDate,

      priorReleaseValue,

      changeVsPriorPeriod,
      changeVsPriorRelease,

      supportingDocUrl: input.supportingDocUrl ?? null,
      notes: input.releaseStage ? withReleaseStageNote(input.releaseStage, notes) : notes || null,
    })
    .returning({
      id: releases.id,
    });

  /*
   * 7. Update metric ingestion metadata.
   */
  const updateMetric = db
    .update(metrics)
    .set({
      lastIngestedAt: input.releasedAt,
    })
    .where(eq(metrics.id, input.metricId));

  const committed = await (async () => {
    try {
      return await db.batch([retirePrevious, insertObservation, insertRelease, updateMetric]);
    } catch (error) {
      // A second worker may commit the same publication after our initial read.
      // The failed batch rolls back; accept only an identical committed publication.
      if (!String(error).includes('UNIQUE constraint failed: releases.metric_id, releases.period_date, releases.released_at')) throw error;
      const duplicate = await db.select({ id: releases.id, value: releases.value }).from(releases)
        .where(and(eq(releases.metricId, input.metricId), eq(releases.periodDate, input.periodDate),
          eq(releases.releasedAt, input.releasedAt))).limit(1);
      if (!duplicate[0] || Number(duplicate[0].value) !== storedValue) throw error;
      return null;
    }
  })();
  if (!committed) {
    return { updated: false, reason: 'already-recorded', observationId: null, releaseId: null };
  }
  const [, insertedObservation, insertedRelease] = committed;

  return {
    updated: true,
    reason: existingRelease ? "revision-recorded" : "new-release",
    observationId: insertedObservation[0]?.id ?? null,
    releaseId: insertedRelease[0]?.id ?? null,
  };
}
