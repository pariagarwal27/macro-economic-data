import { createHash } from "node:crypto";
import { and, asc, desc, eq, inArray, lte } from "drizzle-orm";
import { executeSql, getDb } from "@/db";
import { calendarEvents, nfpDirectionRuns, observations, releases } from "@/db/schema";
import { mergeNfpStoredHistory } from "@/lib/nfp-stored-history";
import { getEconomicCalendarRows } from "@/lib/economic-calendar-db";
import {
  NFP_MODEL_ID,
  NFP_MODEL_HASH,
  forecastNfpDirectionForRelease,
  nfpDirectionReadiness,
  type NfpDirectionSnapshot,
} from "@/lib/nfp-direction-live-model";
import { isNfpForecastWindow, type NfpCalendarEvent, type NfpModelRelease } from "@/lib/nfp-live-model";
import { getNextNfpForecastWindow } from "@/ingest/nfp-forecast";

const SOURCE_METRICS = [
  "us-nfp", "us-adp-change", "us-initial-claims", "us-continuing-claims",
  "us-jolts-openings", "us-jolts-hires", "us-jolts-hires-level", "us-jolts-quits",
  "us-jolts-quits-level", "us-jolts-layoffs", "us-jolts-layoffs-level",
  "us-jolts-total-separations-rate", "us-jolts-total-separations", "us-payrolls-level",
  "us-temp-help", "us-private-payrolls", "us-avg-workweek", "us-ism-manufacturing-pmi",
  "us-ism-services-pmi", "us-ism-manufacturing-employment", "us-ism-services-employment",
] as const;
const CONSENSUS_METRICS = ["us-nfp", "us-adp-change"] as const;
const MODEL_ID = NFP_MODEL_ID;

export type StoredNfpDirection = Omit<NfpDirectionSnapshot, "inputs" | "sourceReleaseCount"> & {
  inputHash: string;
  isFinalDay: boolean;
};

let directionSchemaReady: Promise<void> | null = null;

async function ensureNfpDirectionSchema() {
  if (!directionSchemaReady) {
    directionSchemaReady = (async () => {
      await executeSql(`CREATE TABLE IF NOT EXISTS nfp_direction_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        target_month TEXT NOT NULL,
        release_at TEXT NOT NULL,
        model_id TEXT NOT NULL,
        status TEXT NOT NULL,
        model_status TEXT NOT NULL,
        consensus_value REAL,
        probability_above REAL,
        direction_call TEXT,
        threshold REAL NOT NULL,
        feature_count INTEGER NOT NULL,
        feature_total INTEGER NOT NULL,
        input_hash TEXT NOT NULL,
        inputs_json TEXT NOT NULL,
        created_at TEXT NOT NULL
      )`);
      await executeSql("CREATE UNIQUE INDEX IF NOT EXISTS nfp_direction_input_uniq ON nfp_direction_runs(target_month, model_id, input_hash)");
      await executeSql("CREATE INDEX IF NOT EXISTS nfp_direction_latest_idx ON nfp_direction_runs(target_month, created_at)");
    })().catch(error => {
      directionSchemaReady = null;
      throw error;
    });
  }
  await directionSchemaReady;
}

function snapshotHash(snapshot: NfpDirectionSnapshot, releasesInput: NfpModelRelease[], events: NfpCalendarEvent[]) {
  return createHash("sha256").update(JSON.stringify({
    targetMonth: snapshot.targetMonth,
    releaseAt: snapshot.releaseAt,
    model: snapshot.model,
    modelHash: NFP_MODEL_HASH,
    status: snapshot.status,
    consensus: snapshot.consensus,
    probabilityAbove: snapshot.probabilityAbove,
    directionCall: snapshot.directionCall,
    threshold: snapshot.threshold,
    inputs: snapshot.inputs,
    releases: releasesInput,
    events,
  })).digest("hex");
}

/** Record a shadow direction signal during the week before the scheduled NFP release. */
export async function refreshNfpDirection(now = new Date()) {
  const readiness = nfpDirectionReadiness();
  if (!readiness.shadowAllowed) return { active: false, reason: readiness.reason };
  if (!readiness.verifiedInputsReady) return { active: false, reason: readiness.reason };
  await ensureNfpDirectionSchema();

  const window = await getNextNfpForecastWindow(now);
  if (!window) return { active: false, reason: "No upcoming NFP release is scheduled." };
  if (!isNfpForecastWindow(window.releaseAt, now)) {
    return { active: false, reason: "Outside the one-week NFP direction window.", releaseAt: window.releaseAt };
  }
  const targetMonth = window.targetMonth;
  if (!targetMonth) return { active: false, reason: "Could not determine the payroll target month.", releaseAt: window.releaseAt };

  const db = getDb();
  const storedReleases = await db.select({
    metricId: releases.metricId,
    periodDate: releases.periodDate,
    releasedAt: releases.releasedAt,
    value: releases.value,
    expectedValue: releases.expectedValue,
  }).from(releases).where(and(
    inArray(releases.metricId, [...SOURCE_METRICS]),
    lte(releases.releasedAt, now.toISOString()),
    lte(releases.releasedAt, window.releaseAt),
  )).orderBy(asc(releases.releasedAt)) as NfpModelRelease[];

  const storedObservations = await db.select({
    metricId: observations.metricId,
    periodDate: observations.date,
    releasedAt: observations.releasedAt,
    value: observations.value,
  }).from(observations).where(and(
    inArray(observations.metricId, [...SOURCE_METRICS]),
    eq(observations.isLatest, true),
    lte(observations.releasedAt, now.toISOString()),
    lte(observations.releasedAt, window.releaseAt),
  )).orderBy(desc(observations.releasedAt));
  const releaseRows = mergeNfpStoredHistory(storedReleases,
    storedObservations.filter((row): row is typeof row & { releasedAt: string } => row.releasedAt != null), now.toISOString());

  const events = await db.select({
    metricId: calendarEvents.metricId,
    source: calendarEvents.source,
    releasedAt: calendarEvents.releasedAt,
    forecast: calendarEvents.forecast,
    importedAt: calendarEvents.importedAt,
  }).from(calendarEvents).where(and(
    inArray(calendarEvents.metricId, [...CONSENSUS_METRICS]),
    eq(calendarEvents.source, "investing"),
    lte(calendarEvents.releasedAt, window.releaseAt),
  )).orderBy(asc(calendarEvents.releasedAt)) as NfpCalendarEvent[];

  const snapshot = forecastNfpDirectionForRelease({
    targetMonth,
    releaseAt: window.releaseAt,
    asOf: now.toISOString(),
    releases: releaseRows,
    calendarEvents: events,
  });
  const eligibleEvents = events.filter(event => !event.importedAt || Date.parse(event.importedAt) <= now.getTime());
  const inputHash = snapshotHash(snapshot, releaseRows, eligibleEvents);
  const prior = await db.select({ id: nfpDirectionRuns.id }).from(nfpDirectionRuns).where(and(
    eq(nfpDirectionRuns.targetMonth, targetMonth),
    eq(nfpDirectionRuns.modelId, MODEL_ID),
    eq(nfpDirectionRuns.inputHash, inputHash),
  )).limit(1);
  if (prior.length) return { active: true, inserted: false, snapshot };

  try {
    await db.insert(nfpDirectionRuns).values({
      targetMonth,
      releaseAt: window.releaseAt,
      modelId: MODEL_ID,
      status: snapshot.status,
      modelStatus: snapshot.modelStatus,
      consensusValue: snapshot.consensus,
      probabilityAbove: snapshot.probabilityAbove,
      directionCall: snapshot.directionCall,
      threshold: snapshot.threshold,
      featureCount: snapshot.featureCount,
      featureTotal: snapshot.featureTotal,
      inputHash,
      inputsJson: JSON.stringify({
        modelHash: NFP_MODEL_HASH,
        features: snapshot.inputs,
        sourceReleaseCount: snapshot.sourceReleaseCount,
        releases: releaseRows,
        calendarEvents: eligibleEvents,
        provenance: "experimental shadow: historical vintages and consensus cutoffs are conditional; latest stored observations may include revisions and source publication evidence is not fully verified",
      }),
      createdAt: snapshot.asOf,
    });
  } catch (error) {
    const retry = await db.select({ id: nfpDirectionRuns.id }).from(nfpDirectionRuns).where(and(
      eq(nfpDirectionRuns.targetMonth, targetMonth),
      eq(nfpDirectionRuns.modelId, MODEL_ID),
      eq(nfpDirectionRuns.inputHash, inputHash),
    )).limit(1);
    if (!retry.length) throw error;
    return { active: true, inserted: false, snapshot };
  }
  return { active: true, inserted: true, snapshot };
}

export async function getLatestNfpDirection(targetMonth?: string): Promise<StoredNfpDirection | null> {
  const readiness=nfpDirectionReadiness();
  if (!readiness.shadowAllowed || !readiness.verifiedInputsReady) return null;
  await ensureNfpDirectionSchema();
  const db = getDb();
  const query = db.select({
    inputsJson: nfpDirectionRuns.inputsJson,
    targetMonth: nfpDirectionRuns.targetMonth,
    releaseAt: nfpDirectionRuns.releaseAt,
    model: nfpDirectionRuns.modelId,
    status: nfpDirectionRuns.status,
    modelStatus: nfpDirectionRuns.modelStatus,
    consensus: nfpDirectionRuns.consensusValue,
    probabilityAbove: nfpDirectionRuns.probabilityAbove,
    directionCall: nfpDirectionRuns.directionCall,
    threshold: nfpDirectionRuns.threshold,
    featureCount: nfpDirectionRuns.featureCount,
    featureTotal: nfpDirectionRuns.featureTotal,
    inputHash: nfpDirectionRuns.inputHash,
    asOf: nfpDirectionRuns.createdAt,
  }).from(nfpDirectionRuns);
  const [row] = await query.where(and(eq(nfpDirectionRuns.modelId, MODEL_ID), ...(targetMonth ? [eq(nfpDirectionRuns.targetMonth, targetMonth)] : [])))
    .orderBy(desc(nfpDirectionRuns.createdAt), desc(nfpDirectionRuns.id)).limit(1);
  if (!row || JSON.parse(row.inputsJson).modelHash !== NFP_MODEL_HASH) return null;
  const nyDate = (value: string | Date) => new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit",
  }).format(new Date(value));
  const releaseDate = nyDate(row.releaseAt);
  const previousDay = new Date(`${releaseDate}T12:00:00Z`);
  previousDay.setUTCDate(previousDay.getUTCDate() - 1);
  const isFinalDay = nyDate(new Date()) === previousDay.toISOString().slice(0, 10);
  const { inputsJson: _inputsJson, ...fields } = row;
  return { ...fields, status: row.status as NfpDirectionSnapshot["status"], directionCall: row.directionCall as NfpDirectionSnapshot["directionCall"], isFinalDay };
}
