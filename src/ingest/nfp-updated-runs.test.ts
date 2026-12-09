import assert from 'node:assert/strict';
import test from 'node:test';
import {createClient} from '@libsql/client';
import {saveUpdatedNfpRun} from './nfp-updated-runs';
import {buildNfpCalendarPrediction,type NfpPredictionRow} from '../lib/nfp-calendar-prediction';
import {NFP_MODEL_ID,NFP_MODEL_HASH,type NfpDirectionSnapshot} from '../lib/nfp-direction-live-model';

test('changed captured inputs save a newer sidebar forecast; repeats and future outcomes cannot replace it',async()=>{
 const db=createClient({url:':memory:'});
 try{
  const now=Date.now(),stamp=(offset:number)=>new Date(now+offset).toISOString();
  const releaseAt=stamp(86400000),targetMonth=new Date(now).toISOString().slice(0,7);
  const source=['pmi','employment','business-activity','new-orders'].map(s=>({metricId:'us-ism-services-'+s,
   periodDate:targetMonth+'-01',value:50,releasedAt:stamp(-120000),capturedAt:stamp(-60000)}));
  const initial:NfpDirectionSnapshot={targetMonth,releaseAt,asOf:stamp(-30000),model:NFP_MODEL_ID,modelStatus:'experimental',
   status:'experimental',consensus:92,directionCall:'beat',probabilityAbove:null,threshold:.5,featureCount:53,featureTotal:56,
   inputs:{current_consensus:92,adp_current_change:76,ism_services_employment_latest:50},sourceReleaseCount:source.length};
  assert.equal((await saveUpdatedNfpRun(initial,'first',source,[],db)).inserted,true);
  const updated={...initial,asOf:stamp(-10000),inputs:{...initial.inputs,ism_services_employment_latest:48.9,adp_current_change:80}};
  const newSource=source.map(r=>({...r,value:r.metricId.endsWith('employment')?48.9:r.value,capturedAt:stamp(-15000)}));
  assert.equal((await saveUpdatedNfpRun(updated,'second',newSource,[],db)).inserted,true);
  assert.equal((await saveUpdatedNfpRun({...updated,asOf:stamp(-5000)},'second',newSource,[],db)).inserted,false);
  const rows=(await db.execute('SELECT * FROM nfp_updated_runs ORDER BY created_at DESC')).rows;
  assert.equal(rows.length,2);
  const prediction=buildNfpCalendarPrediction({targetMonth,releaseAt},rows[0] as unknown as NfpPredictionRow,
   NFP_MODEL_HASH,NFP_MODEL_ID,new Date(now),'updated-pre-release')!;
  assert.equal(prediction.asOf,updated.asOf);assert.equal(prediction.servicesReady,true);
  assert.equal(prediction.estimateJobs,null);assert.equal(prediction.numericStatus,'no-demonstrated-edge');
  assert.equal(JSON.parse(String(rows[0].inputs_json)).features.adp_current_change,80);
  assert.equal((await saveUpdatedNfpRun(updated,'future',[...newSource,{...newSource[0],capturedAt:stamp(10000)}],[],db)).reason,'ineligible-input');
  assert.equal((await saveUpdatedNfpRun(updated,'outcome',[...newSource,{...newSource[0],metricId:'us-nfp'}],[],db)).reason,'ineligible-input');
  assert.equal((await saveUpdatedNfpRun({...updated,releaseAt:stamp(-1)},'closed',newSource,[],db)).reason,'release-closed');
  assert.equal((await db.execute('SELECT count(*) AS n FROM nfp_updated_runs')).rows[0].n,2);
 }finally{db.close();}
});
