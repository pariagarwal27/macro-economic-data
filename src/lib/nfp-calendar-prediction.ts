import {nfpCutoff} from './nfp-input-contract';
import {NFP_NUMERIC_HASH,type NfpNumericEstimate} from './nfp-numeric-model';

export type NfpCalendarPrediction={targetMonth:string;releaseAt:string;asOf:string;direction:'beat'|'miss'|null;
 inputsThrough?:string;
 numericAsOf?:string;
 servicesCapturedAt?:string;
 forecastMode?:'frozen'|'updated-pre-release';
 directionCaution?:boolean;numericStatus?:'model-estimate'|'no-demonstrated-edge';
 consensusK:number|null;estimateJobs:number|null;lower80Jobs:number|null;upper80Jobs:number|null;
 numericDirection:'beat'|'miss'|null;disagreement:boolean;claimsReady:boolean;servicesReady:boolean;
 featureCount:number;featureTotal:number;maeK:number|null;consensusMaeK:number|null;backtestMonths:number|null};
export type NfpPredictionRow={target_month:unknown;release_at:unknown;model_id:unknown;status:unknown;
 direction_call:unknown;consensus_value:unknown;created_at:unknown;feature_count:unknown;feature_total:unknown;inputs_json:unknown};
export function buildNfpCalendarPrediction(window:{targetMonth:string;releaseAt:string},row:NfpPredictionRow|null,
 expectedHash:string,expectedModel:string,now=new Date(),mode:'frozen'|'updated-pre-release'='frozen'):NfpCalendarPrediction|null {
 if(!row)return null;
 const release=Date.parse(window.releaseAt),created=Date.parse(String(row.created_at));
 if(row.target_month!==window.targetMonth||Date.parse(String(row.release_at))!==release||row.model_id!==expectedModel
  ||!Number.isFinite(created)||created>now.getTime()||created>=release
  ||(mode==='updated-pre-release'&&now.getTime()>=release))return null;
 let payload:{modelHash?:string;forecastMode?:string;forecastQuality?:{numericPublishable:boolean;directionCaution:boolean};numericEstimate?:NfpNumericEstimate;releases?:Array<{metricId:string;periodDate:string;value?:number;releasedAt?:string;capturedAt?:string}>};
 try{payload=JSON.parse(String(row.inputs_json));}catch{return null;}
 if(payload.modelHash!==expectedHash)return null;
 if(mode==='frozen'&&payload.forecastMode==='updated-pre-release')return null;
 if(mode==='updated-pre-release'&&(payload.forecastMode!==mode||!payload.releases?.length||payload.releases.some(r=>
  !r.releasedAt||!r.capturedAt||!Number.isFinite(Date.parse(r.releasedAt))||!Number.isFinite(Date.parse(r.capturedAt))||
  Date.parse(r.releasedAt)>created||Date.parse(r.capturedAt)>created||
  (r.metricId==='us-nfp'&&r.periodDate.slice(0,7)===window.targetMonth))))return null;
 const boundary=mode==='updated-pre-release'?created:Math.min(created,Date.parse(nfpCutoff(window.releaseAt)));
 const source=(payload.releases??[]).filter(r=>Number.isFinite(r.value)&&r.releasedAt&&r.capturedAt&&
  Date.parse(r.releasedAt)<=boundary&&Date.parse(r.capturedAt)<=boundary);
 const servicesReady=['pmi','employment','business-activity','new-orders'].every(suffix=>source.some(r=>
  r.metricId==='us-ism-services-'+suffix&&r.periodDate.slice(0,7)===window.targetMonth));
 // Last Thursday strictly before payroll release, then its preceding Saturday.
 const thursday=new Date(window.releaseAt);thursday.setUTCHours(0,0,0,0);
 let days=(thursday.getUTCDay()-4+7)%7;if(days===0)days=7;thursday.setUTCDate(thursday.getUTCDate()-days);
 const initial=new Date(thursday);initial.setUTCDate(initial.getUTCDate()-5);
 const continuing=new Date(initial);continuing.setUTCDate(continuing.getUTCDate()-7);
 const claimsReady=[['us-initial-claims',initial],['us-continuing-claims',continuing]].every(([metric,day])=>
  source.some(r=>r.metricId===metric&&r.periodDate===(day as Date).toISOString().slice(0,10)));
 const direction=row.status==='experimental'&&(row.direction_call==='beat'||row.direction_call==='miss')?row.direction_call:null;
 const candidate=payload.numericEstimate;
 const numeric=direction&&candidate?.modelHash===NFP_NUMERIC_HASH&&
  [candidate.estimateK,candidate.lower80K,candidate.upper80K].every(Number.isFinite)?candidate:null;
 const numericPublishable=payload.forecastQuality?.numericPublishable!==false;
 return {targetMonth:window.targetMonth,releaseAt:window.releaseAt,asOf:String(row.created_at),
  inputsThrough:new Date(boundary).toISOString(),direction,
  forecastMode:mode,
  directionCaution:payload.forecastQuality?.directionCaution??false,
  numericStatus:numericPublishable?'model-estimate':'no-demonstrated-edge',
  consensusK:typeof row.consensus_value==='number'?row.consensus_value:null,
  numericAsOf:numeric?String(row.created_at):undefined,
  estimateJobs:numeric&&numericPublishable?Math.round(numeric.estimateK*1000):null,lower80Jobs:numeric&&numericPublishable?Math.round(numeric.lower80K*1000):null,
  upper80Jobs:numeric&&numericPublishable?Math.round(numeric.upper80K*1000):null,numericDirection:numericPublishable?numeric?.numericDirection??null:null,
  disagreement:!!numeric&&numeric.numericDirection!==direction,claimsReady,servicesReady,
  featureCount:Number(row.feature_count),featureTotal:Number(row.feature_total),maeK:numeric?.maeK??null,
  consensusMaeK:numeric?.consensusMaeK??null,backtestMonths:numeric?.backtestMonths??null};
}

/** Source availability is separate from what was included in a frozen forecast. */
export function withNfpSourceAvailability(prediction:NfpCalendarPrediction,
 rows:readonly {metricId:string;periodDate:string;value:number;releasedAt:string;capturedAt:string}[],now=new Date()):NfpCalendarPrediction{
 const captures=['pmi','employment','business-activity','new-orders'].map(suffix=>rows.filter(r=>
  r.metricId==='us-ism-services-'+suffix&&r.periodDate.slice(0,7)===prediction.targetMonth&&Number.isFinite(r.value)&&
  Number.isFinite(Date.parse(r.releasedAt))&&Number.isFinite(Date.parse(r.capturedAt))&&
  Date.parse(r.releasedAt)<=Date.parse(r.capturedAt)&&Date.parse(r.capturedAt)<=now.getTime())
  .map(r=>r.capturedAt).sort().at(-1));
 if(captures.some(value=>!value))return prediction;
 return {...prediction,servicesCapturedAt:(captures as string[]).sort().at(-1)};
}
/** A legacy worker may write direction-only snapshots. Reuse a saved number only
 * when every feature and the consensus/direction are identical; never rescore in GET. */
export function selectNfpCalendarPrediction(window:{targetMonth:string;releaseAt:string},rows:readonly NfpPredictionRow[],
 expectedHash:string,expectedModel:string,now=new Date()):NfpCalendarPrediction|null{
 const candidates=rows.map(row=>({row,result:buildNfpCalendarPrediction(window,row,expectedHash,expectedModel,now)}))
  .filter((c):c is {row:NfpPredictionRow;result:NfpCalendarPrediction}=>c.result!=null);
 const latest=candidates[0];if(!latest)return null;
 if(latest.result.estimateJobs!=null||latest.result.numericStatus==='no-demonstrated-edge')return latest.result;
 const signature=(row:NfpPredictionRow)=>{
  const features=JSON.parse(String(row.inputs_json)).features as Record<string,unknown>|undefined;
  return features&&Object.keys(features).length?JSON.stringify(Object.keys(features).sort().map(k=>[k,features[k]])):null;
 };
 const key=signature(latest.row);
 const donor=key?candidates.find(c=>c.result.estimateJobs!=null&&c.result.consensusK===latest.result.consensusK&&
  c.result.direction===latest.result.direction&&signature(c.row)===key):undefined;
 if(!donor)return latest.result;
 return {...latest.result,estimateJobs:donor.result.estimateJobs,lower80Jobs:donor.result.lower80Jobs,
  upper80Jobs:donor.result.upper80Jobs,numericDirection:donor.result.numericDirection,disagreement:donor.result.disagreement,
  maeK:donor.result.maeK,consensusMaeK:donor.result.consensusMaeK,backtestMonths:donor.result.backtestMonths,numericAsOf:donor.result.asOf};
}
