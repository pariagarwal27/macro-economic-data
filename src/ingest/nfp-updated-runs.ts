import type {Client} from '@libsql/client';
import {getClient} from '../db';
import type {NfpDirectionSnapshot} from '../lib/nfp-direction-live-model';
import {NFP_MODEL_HASH} from '../lib/nfp-direction-live-model';
import {predictNfpNumber} from '../lib/nfp-numeric-model';
import type {NfpModelRelease,NfpCalendarEvent} from '../lib/nfp-live-model';
import {assessNfpForecastQuality} from '../lib/nfp-forecast-quality';

export async function saveUpdatedNfpRun(snapshot:NfpDirectionSnapshot,inputHash:string,
 releases:readonly NfpModelRelease[],calendarEvents:readonly NfpCalendarEvent[],db:Client=getClient()){
 if(Date.parse(snapshot.asOf)>=Date.parse(snapshot.releaseAt)||Date.now()>=Date.parse(snapshot.releaseAt))
  return {inserted:false,reason:'release-closed'};
 const time=Date.parse(snapshot.asOf);
 if(!Number.isFinite(time)||time>Date.now()||releases.some(r=>!r.capturedAt||!Number.isFinite(Date.parse(r.releasedAt))||
  !Number.isFinite(Date.parse(r.capturedAt))||Date.parse(r.releasedAt)>time||Date.parse(r.capturedAt)>time||
  (r.metricId==='us-nfp'&&r.periodDate.slice(0,7)===snapshot.targetMonth)))
  return {inserted:false,reason:'ineligible-input'};
 if(snapshot.consensus==null||!snapshot.directionCall)return {inserted:false,reason:'awaiting-inputs'};
 await db.execute(`CREATE TABLE IF NOT EXISTS nfp_updated_runs(id INTEGER PRIMARY KEY AUTOINCREMENT,
  target_month TEXT NOT NULL,release_at TEXT NOT NULL,model_id TEXT NOT NULL,status TEXT NOT NULL,
  direction_call TEXT NOT NULL,consensus_value REAL NOT NULL,created_at TEXT NOT NULL,
  feature_count INTEGER NOT NULL,feature_total INTEGER NOT NULL,inputs_json TEXT NOT NULL,input_hash TEXT NOT NULL UNIQUE)`);
 const numericEstimate=predictNfpNumber(snapshot.inputs,snapshot.consensus);
 const payload={forecastMode:'updated-pre-release',modelHash:NFP_MODEL_HASH,
  numericEstimate,forecastQuality:assessNfpForecastQuality(snapshot.inputs,snapshot.correctionTrace?.baseScore,numericEstimate),features:snapshot.inputs,
  releases,calendarEvents,adpIndustry:snapshot.adpIndustry,correctionTrace:snapshot.correctionTrace};
 const written=await db.execute({sql:`INSERT OR IGNORE INTO nfp_updated_runs
  (target_month,release_at,model_id,status,direction_call,consensus_value,created_at,feature_count,feature_total,inputs_json,input_hash)
  SELECT ?,?,?,?,?,?,?,?,?,?,? WHERE julianday('now')<julianday(?)`,args:[snapshot.targetMonth,snapshot.releaseAt,snapshot.model,
  snapshot.status,snapshot.directionCall,snapshot.consensus,snapshot.asOf,snapshot.featureCount,snapshot.featureTotal,
  JSON.stringify(payload),inputHash,snapshot.releaseAt]});
 return {inserted:written.rowsAffected>0,reason:written.rowsAffected?'updated':'unchanged-or-closed'};
}
