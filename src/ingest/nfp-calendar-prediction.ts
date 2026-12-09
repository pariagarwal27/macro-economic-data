import {executeRead} from '../db';
import {getNextNfpForecastWindow} from './nfp-forecast';
import {NFP_MODEL_HASH,NFP_MODEL_ID,nfpDirectionReadiness} from '../lib/nfp-direction-live-model';
import {buildNfpCalendarPrediction,selectNfpCalendarPrediction,withNfpSourceAvailability,type NfpPredictionRow} from '../lib/nfp-calendar-prediction';

function newYorkDate(value:string|Date){
 return new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(value));
}

/** Read saved model output only; calendar requests never trigger source fetches or scoring. */
export async function getNfpCalendarPrediction(now=new Date()){
 try{
  if(!nfpDirectionReadiness().shadowAllowed)return null;
  const today=newYorkDate(now);
  let window=await getNextNfpForecastWindow(now);
  if(!window||newYorkDate(window.releaseAt)!==today){
   // The calendar's "next release" moves on after its scheduled time. Retain
   // the release-day card from the persisted forecast until the official
   // target-month payroll result is actually written.
   const table=await executeRead({sql:"SELECT name FROM sqlite_master WHERE type='table' AND name='nfp_direction_runs'"});
   if(!table.rows.length)return null;
   const saved=await executeRead({sql:`SELECT target_month AS targetMonth,release_at AS releaseAt FROM nfp_direction_runs
    WHERE model_id=? ORDER BY created_at DESC,id DESC LIMIT 100`,args:[NFP_MODEL_ID]});
   const row=saved.rows.find(item=>newYorkDate(String(item.releaseAt))===today);
   window=row?{targetMonth:String(row.targetMonth),releaseAt:new Date(String(row.releaseAt)).toISOString(),startsAt:''}:null;
  }
  if(!window||newYorkDate(window.releaseAt)!==today)return null;
  const actual=await executeRead({sql:`SELECT 1 AS found FROM releases
   WHERE metric_id='us-nfp' AND substr(period_date,1,7)=?
   UNION ALL
   SELECT 1 AS found FROM observations
   WHERE metric_id='us-nfp' AND substr(date,1,7)=? LIMIT 1`,args:[window.targetMonth,window.targetMonth]});
  if(actual.rows.length)return null;
  const rows=await executeRead({sql:`SELECT * FROM nfp_direction_runs
   WHERE target_month=? AND model_id=? AND julianday(release_at)=julianday(?)
    AND julianday(created_at)<=julianday(?) AND json_valid(inputs_json)
    AND json_extract(inputs_json,'$.modelHash')=? ORDER BY created_at DESC,id DESC LIMIT 100`,
   args:[window.targetMonth,NFP_MODEL_ID,window.releaseAt,now.toISOString(),NFP_MODEL_HASH]});
  const prediction=selectNfpCalendarPrediction(window,rows.rows as unknown as NfpPredictionRow[],NFP_MODEL_HASH,NFP_MODEL_ID,now);
  if(!prediction)return null;
  const captured=await executeRead({sql:`SELECT metric_id AS metricId,period_date AS periodDate,value,
   published_at AS releasedAt,captured_at AS capturedAt FROM nfp_input_history
   WHERE metric_id IN ('us-ism-services-pmi','us-ism-services-employment','us-ism-services-business-activity','us-ism-services-new-orders')
    AND substr(period_date,1,7)=? AND julianday(captured_at)<=julianday(?)`,args:[window.targetMonth,now.toISOString()]});
  return withNfpSourceAvailability(prediction,captured.rows as unknown as Array<{metricId:string;periodDate:string;value:number;releasedAt:string;capturedAt:string}>,now);
 }catch(error){console.warn('NFP calendar prediction unavailable:',error instanceof Error?error.message:String(error));return null;}
}
