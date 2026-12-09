import type {Client} from '@libsql/client';
import {createHash} from 'node:crypto';
import {getClient} from '../db';
import {parseOfficialNfpOutcome} from './nfp-official-document';

export async function recordOfficialNfpOutcome(url:string,body:string,capturedAt=new Date().toISOString(),db:Client=getClient()){
 if(!Number.isFinite(Date.parse(capturedAt))||Date.parse(capturedAt)>Date.now())throw new Error('Actual capture time required');
 const source=new URL(url);
 if(!/(^|\.)bls\.gov$/.test(source.hostname)||!/^\/news\.release\/archives\/empsit_\d{8}\.htm$/.test(source.pathname))
  throw new Error('An archived official BLS release is required');
 const {targetMonth,actualK}=parseOfficialNfpOutcome(body);
 const hash=createHash('sha256').update(body).digest('hex');
 await db.execute(`CREATE TABLE IF NOT EXISTS nfp_forecast_evaluations (
  model_id TEXT NOT NULL,target_month TEXT NOT NULL,release_at TEXT NOT NULL,forecast_run_id INTEGER NOT NULL,
  forecast_created_at TEXT NOT NULL,direction_call TEXT NOT NULL,actual_k REAL NOT NULL,consensus_k REAL NOT NULL,
  estimate_k REAL,direction_correct INTEGER NOT NULL,numeric_abs_error_k REAL,consensus_abs_error_k REAL NOT NULL,
  source_url TEXT NOT NULL,source_sha256 TEXT NOT NULL,source_captured_at TEXT NOT NULL,features_json TEXT NOT NULL,
  PRIMARY KEY(model_id,target_month,release_at))`);
 await db.execute(`CREATE TABLE IF NOT EXISTS nfp_outcome_documents (
  sha256 TEXT PRIMARY KEY,source_url TEXT NOT NULL,captured_at TEXT NOT NULL,body TEXT NOT NULL)`);
 const rows=(await db.execute({sql:`SELECT * FROM nfp_updated_runs WHERE target_month=?
  AND julianday(created_at)<julianday(release_at) AND julianday(release_at)<=julianday(?)
  AND direction_call IN ('beat','miss') ORDER BY created_at DESC,id DESC`,args:[targetMonth,capturedAt]})).rows;
 const seen=new Set<string>();let recorded=0;
 for(const row of rows){
  const releaseAt=new Date(String(row.release_at)).toISOString();
  const date=releaseAt.slice(0,10).replace(/-/g,'');
  if(!source.pathname.endsWith('empsit_'+date.slice(4,8)+date.slice(0,4)+'.htm'))continue;
  const key=String(row.model_id)+':'+releaseAt;if(seen.has(key))continue;seen.add(key);
  const payload=JSON.parse(String(row.inputs_json));
  const estimate=payload.numericEstimate?.estimateK;
  const consensus=Number(row.consensus_value);if(!Number.isFinite(consensus))continue;
  const actualDirection=actualK>consensus?'beat':'miss';
  const result=await db.batch([
   {sql:'INSERT OR IGNORE INTO nfp_outcome_documents VALUES (?,?,?,?)',args:[hash,url,capturedAt,body]},
   {sql:`INSERT OR IGNORE INTO nfp_forecast_evaluations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)`,args:[
    String(row.model_id),targetMonth,releaseAt,Number(row.id),String(row.created_at),String(row.direction_call),actualK,consensus,
    Number.isFinite(estimate)?Number(estimate):null,actualDirection===row.direction_call?1:0,
    Number.isFinite(estimate)?Math.abs(estimate-actualK):null,Math.abs(consensus-actualK),url,hash,capturedAt,JSON.stringify(payload.features??{})]},
  ],'write');
  recorded+=result[1].rowsAffected;
 }
 return {targetMonth,actualK,recorded,sourceSha256:hash};
}

let retryAt=0;
/** Once outcomes exist, score the last actual pre-release call rather than rewriting it. */
export async function refreshNfpOutcomeEvaluations(){
 if(Date.now()<retryAt)return {skipped:true};retryAt=Date.now()+300000;
 const db=getClient();
 const exists=await db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='nfp_updated_runs'");
 if(!exists.rows.length)return {skipped:true};
 const evaluated=await db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='nfp_forecast_evaluations'");
 const pending=(await db.execute({sql:`SELECT DISTINCT target_month,release_at FROM nfp_updated_runs r
  WHERE julianday(release_at)<julianday(?) ${evaluated.rows.length?`AND NOT EXISTS (SELECT 1 FROM nfp_forecast_evaluations e
   WHERE e.target_month=r.target_month AND e.model_id=r.model_id AND julianday(e.release_at)=julianday(r.release_at))`:''}
  ORDER BY release_at DESC LIMIT 12`,args:[new Date().toISOString()]})).rows;
 const results=[];
 for(const row of pending){
  const date=new Date(String(row.release_at)).toISOString().slice(0,10).replace(/-/g,'');
  const url='https://www.bls.gov/news.release/archives/empsit_'+date.slice(4,8)+date.slice(0,4)+'.htm';
  try{
   const response=await fetch(url,{headers:{'User-Agent':'Mozilla/5.0'},signal:AbortSignal.timeout(20000)});
   if(!response.ok)throw new Error('BLS HTTP '+response.status);
   const body=await response.text();
   if(parseOfficialNfpOutcome(body).targetMonth!==row.target_month)throw new Error('Wrong outcome reference month');
   results.push(await recordOfficialNfpOutcome(url,body));
  }catch(e){console.warn('NFP outcome evaluation:',e instanceof Error?e.message:String(e));}
 }
 return {skipped:false,results};
}
