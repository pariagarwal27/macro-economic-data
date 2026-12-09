import { capturedNfpInputs, initializeNfpCapture } from "./nfp-capture";
import { initializeNfpInputHistory,readNfpInputHistory } from './nfp-input-history';
import { nfpCutoff } from '../lib/nfp-input-contract';
import { refreshOfficialNfpDocuments } from './nfp-official-document';
import { createHash } from "node:crypto";
import { and, asc, desc, eq, inArray, lte } from "drizzle-orm";
import { executeSql, getDb } from "@/db";
import { calendarEvents, nfpDirectionRuns } from "@/db/schema";
import {
  NFP_MODEL_ID,
  NFP_MODEL_HASH,
  forecastNfpDirectionForRelease,
  nfpDirectionReadiness,
  type NfpDirectionSnapshot,
} from "@/lib/nfp-direction-live-model";
import { isNfpForecastWindow, type NfpCalendarEvent, type NfpModelRelease } from "@/lib/nfp-live-model";
import { getNextNfpForecastWindow } from "@/ingest/nfp-forecast";
import { predictNfpNumber, NFP_NUMERIC_HASH } from '../lib/nfp-numeric-model';
import {saveUpdatedNfpRun} from './nfp-updated-runs';
import {assessNfpForecastQuality,NFP_PUBLICATION_POLICY_VERSION} from '../lib/nfp-forecast-quality';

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

function snapshotHash(snapshot: NfpDirectionSnapshot, releasesInput: NfpModelRelease[], events: NfpCalendarEvent[], adpIndustry: Awaited<ReturnType<typeof capturedNfpInputs>>["adpIndustry"]) {
  return createHash("sha256").update(JSON.stringify({
    targetMonth: snapshot.targetMonth,
    releaseAt: snapshot.releaseAt,
    model: snapshot.model,
    modelHash: NFP_MODEL_HASH,
    numericModelHash: NFP_NUMERIC_HASH,
    publicationPolicy:NFP_PUBLICATION_POLICY_VERSION,
    status: snapshot.status,
    consensus: snapshot.consensus,
    probabilityAbove: snapshot.probabilityAbove,
    directionCall: snapshot.directionCall,
    threshold: snapshot.threshold,
    inputs: snapshot.inputs,
    releases: releasesInput,
    events,
    adpIndustry,
  })).digest("hex");
}

/** Record a shadow direction signal during the week before the scheduled NFP release. */
export async function refreshNfpDirection(asOf?: Date,inputMode:'frozen'|'updated-pre-release'='frozen') {
  const updated=inputMode==='updated-pre-release';
  let now = asOf ?? new Date();
  await initializeNfpInputHistory();
  await initializeNfpCapture();
  const window = await getNextNfpForecastWindow(now);
  if (!window) return { active: false, reason: "No upcoming NFP release is scheduled." };
  if (!isNfpForecastWindow(window.releaseAt, now)) {
    return { active: false, reason: "Outside the one-week NFP direction window.", releaseAt: window.releaseAt };
  }
  const targetMonth = window.targetMonth;
  if (!targetMonth) return { active: false, reason: "Could not determine the payroll target month.", releaseAt: window.releaseAt };
  const sourceCapture=!asOf&&Date.now()<Date.parse(updated?window.releaseAt:nfpCutoff(window.releaseAt))
    ?await refreshOfficialNfpDocuments(targetMonth):null;

  let captured = await capturedNfpInputs(targetMonth, window.releaseAt, now,updated);
  if (!asOf) {
    // Captures made during this pass are only eligible for a snapshot created
    // after their recorded capture time. Re-read once with that later timestamp.
    now = new Date();
    captured = await capturedNfpInputs(targetMonth, window.releaseAt, now,updated);
  }
  const readiness = nfpDirectionReadiness();
  if (!readiness.shadowAllowed) return { active: false, reason: readiness.reason };
  await ensureNfpDirectionSchema();

  const db = getDb();
  const releaseRows = await readNfpInputHistory(updated?now.toISOString():nfpCutoff(window.releaseAt,now.toISOString()));
  if(updated&&releaseRows.some(r=>r.metricId==='us-nfp'&&r.periodDate.slice(0,7)===targetMonth))
    return {active:false,reason:'Target NFP result is already present; forecast closed.'};

  const events = await db.select({
    metricId: calendarEvents.metricId,
    source: calendarEvents.source,
    releasedAt: calendarEvents.releasedAt,
    forecast: calendarEvents.forecast,
    importedAt: calendarEvents.importedAt,
  }).from(calendarEvents).where(and(
    inArray(calendarEvents.metricId, [...CONSENSUS_METRICS]),
    inArray(calendarEvents.source, ["investing","showmytrades"]),
    lte(calendarEvents.releasedAt, window.releaseAt),
  )).orderBy(asc(calendarEvents.releasedAt)) as NfpCalendarEvent[];

  releaseRows.push(...captured.releases);
  const priorCaptures=(await executeSql({sql:`SELECT * FROM nfp_consensus_capture WHERE release_at<?
    ORDER BY imported_at DESC,captured_at DESC,rowid DESC`,args:[window.releaseAt]})).rows;
  const chosen=new Set<string>();
  const frozenPastEvents:NfpCalendarEvent[]=[];
  for(const row of priorCaptures) {
    const releaseAt=String(row.release_at),period=String(row.period),key=releaseAt+':'+period;
    if(!/^\d{4}-\d{2}/.test(period)||chosen.has(key)
      ||Date.parse(String(row.captured_at))>Date.parse(nfpCutoff(releaseAt)))continue;
    chosen.add(key);frozenPastEvents.push({metricId:'us-nfp',source:String(row.source),releasedAt:releaseAt,
      forecast:Number(row.forecast),importedAt:String(row.captured_at),periodDate:period});
  }
  const modelEvents = [...events.filter(event => event.metricId !== "us-nfp"),...frozenPastEvents,...captured.events];
  const snapshot = forecastNfpDirectionForRelease({
    targetMonth,
    releaseAt: window.releaseAt,
    asOf: now.toISOString(),
    releases: releaseRows,
    calendarEvents: modelEvents,
    adpIndustry: captured.adpIndustry,
    inputMode,
  });
  const eligibleEvents = modelEvents.filter(event => !event.importedAt || Date.parse(event.importedAt) <= now.getTime());
  const inputHash = snapshotHash(snapshot, releaseRows, eligibleEvents, captured.adpIndustry);
  if(updated){
    const saved=await saveUpdatedNfpRun(snapshot,inputHash,releaseRows,eligibleEvents);
    return {active:true,inserted:saved.inserted,snapshot,sourceCapture};
  }
  const prior = await db.select({ id: nfpDirectionRuns.id }).from(nfpDirectionRuns).where(and(
    eq(nfpDirectionRuns.targetMonth, targetMonth),
    eq(nfpDirectionRuns.modelId, MODEL_ID),
    eq(nfpDirectionRuns.inputHash, inputHash),
  )).limit(1);
  if (prior.length) return { active: true, inserted: false, snapshot, sourceCapture };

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
        numericEstimate: snapshot.status==='experimental'&&snapshot.consensus!=null
          ?predictNfpNumber(snapshot.inputs,snapshot.consensus):null,
        forecastQuality:assessNfpForecastQuality(snapshot.inputs,snapshot.correctionTrace?.baseScore,
          snapshot.status==='experimental'&&snapshot.consensus!=null?predictNfpNumber(snapshot.inputs,snapshot.consensus):null),
        adpMissProbability: snapshot.adpMissProbability,
        correctionApplied: snapshot.correctionApplied,
        correctionTrace: snapshot.correctionTrace,
        features: snapshot.inputs,
        sourceReleaseCount: snapshot.sourceReleaseCount,
        releases: releaseRows,
        calendarEvents: eligibleEvents,
        adpIndustry: captured.adpIndustry,
        provenance: "experimental shadow: ADP industry report is source-hashed and captured before the forecast cutoff; other historical vintages and predictor source publication evidence are not fully verified",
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
    return { active: true, inserted: false, snapshot, sourceCapture };
  }
  return { active: true, inserted: true, snapshot, sourceCapture };
}

/** Current-data sidebar scenario; the frozen forecast retains its original cutoff. */
export function refreshNfpUpdatedForecast(asOf?:Date){
  return refreshNfpDirection(asOf,'updated-pre-release');
}

export async function getLatestNfpDirection(targetMonth?: string): Promise<StoredNfpDirection | null> {
  const readiness=nfpDirectionReadiness();
  if (!readiness.shadowAllowed) return null;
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
  const storedInputs=JSON.parse(row.inputsJson);
  return { ...fields, status: row.status as NfpDirectionSnapshot["status"], directionCall: row.directionCall as NfpDirectionSnapshot["directionCall"],
    adpMissProbability:storedInputs.adpMissProbability ?? null, correctionApplied:Boolean(storedInputs.correctionApplied),
    correctionTrace:storedInputs.correctionTrace ?? null,
    adpIndustry:storedInputs.adpIndustry ?? null, isFinalDay };
}
