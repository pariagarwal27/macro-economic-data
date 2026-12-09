import assert from 'node:assert/strict';
import test from 'node:test';
import artifact from '../../nfp_model/results/nfp-numeric-runtime.json';
import { predictNfpNumber, NFP_NUMERIC_HASH } from './nfp-numeric-model';
import { buildNfpCalendarPrediction, selectNfpCalendarPrediction, withNfpSourceAvailability } from './nfp-calendar-prediction';
import {baseRuntime,frozenCorrections,frozenAdp,numericRuntime} from './nfp-frozen-artifacts';
import originalBase from '../../nfp_model/results/unified_main_nfp/runtime.json';
import originalCorrections from '../../nfp_model/results/full_direction_corrections.json';
import originalAdp from '../../nfp_model/results/adp_breadth_override.json';

test('lossless runtime envelopes preserve every original artifact value',()=>{
 assert.deepEqual(baseRuntime,originalBase);assert.deepEqual(frozenCorrections,originalCorrections);
 assert.deepEqual(frozenAdp,originalAdp);assert.deepEqual(numericRuntime,artifact);
});

test('numeric runtime reproduces Python including missing branches',()=>{
 for(const probe of artifact.probes){
  const result=predictNfpNumber(probe.values,90);
  assert.ok(Math.abs(result.estimateK-90-probe.surpriseK)<1e-9);
 }
});
const window={targetMonth:'2026-11',releaseAt:'2026-12-04T13:30:00Z'};
const row={target_month:'2026-11',release_at:window.releaseAt,model_id:'hybrid',status:'experimental',
 direction_call:'beat',consensus_value:90,created_at:'2026-12-03T16:00:00Z',feature_count:53,feature_total:56,
 inputs_json:JSON.stringify({modelHash:'good',numericEstimate:{...predictNfpNumber(artifact.probes[0].values,90),modelHash:NFP_NUMERIC_HASH},releases:[]})};
test('matching forecast exposes number and pending reference periods',()=>{
 const result=buildNfpCalendarPrediction(window,row,'good','hybrid',new Date('2026-12-03T17:00:00Z'))!;
 assert.equal(result.direction,'beat');assert.ok(result.estimateJobs!=null);
 assert.equal(result.claimsReady,false);assert.equal(result.servicesReady,false);
});

test('explicit updated pre-release runs can use sources after the frozen cutoff',()=>{
 const now=new Date('2026-12-04T09:00:00Z');
 const p=JSON.parse(row.inputs_json);p.forecastMode='updated-pre-release';
 p.releases=['pmi','employment','business-activity','new-orders'].map(s=>({metricId:'us-ism-services-'+s,
  periodDate:'2026-11-01',value:50,releasedAt:'2026-12-03T15:00:00Z',capturedAt:'2026-12-04T08:00:00Z'}));
 const updated={...row,created_at:'2026-12-04T08:30:00Z',inputs_json:JSON.stringify(p)};
 assert.equal(buildNfpCalendarPrediction(window,updated,'good','hybrid',now),null);
 const result=buildNfpCalendarPrediction(window,updated,'good','hybrid',now,'updated-pre-release')!;
 assert.equal(result.forecastMode,'updated-pre-release');assert.equal(result.servicesReady,true);assert.ok(result.estimateJobs!=null);
 assert.equal(buildNfpCalendarPrediction(window,updated,'good','hybrid',new Date(window.releaseAt),'updated-pre-release'),null);
 p.releases[0].capturedAt='2026-12-04T10:00:00Z';
 assert.equal(buildNfpCalendarPrediction(window,{...updated,inputs_json:JSON.stringify(p)},'good','hybrid',now,'updated-pre-release'),null);
 delete p.forecastMode;
 assert.equal(buildNfpCalendarPrediction(window,{...updated,inputs_json:JSON.stringify(p)},'good','hybrid',now,'updated-pre-release'),null);
});

test('new ISM captures update availability without rewriting frozen forecast readiness',()=>{
 const prediction=buildNfpCalendarPrediction(window,row,'good','hybrid',new Date('2026-12-04T08:00:00Z'))!;
 const records=['pmi','employment','business-activity','new-orders'].map(s=>({metricId:'us-ism-services-'+s,
  periodDate:'2026-11-01',value:50,releasedAt:'2026-12-03T15:00:00Z',capturedAt:'2026-12-04T07:00:00Z'}));
 const updated=withNfpSourceAvailability(prediction,records,new Date('2026-12-04T08:00:00Z'));
 assert.equal(updated.servicesCapturedAt,'2026-12-04T07:00:00Z');
 assert.equal(updated.servicesReady,false);assert.equal(updated.asOf,prediction.asOf);
 assert.equal(updated.estimateJobs,prediction.estimateJobs);
 assert.equal(withNfpSourceAvailability(prediction,records.slice(1),new Date('2026-12-04T08:00:00Z')).servicesCapturedAt,undefined);
 assert.equal(withNfpSourceAvailability(prediction,records,new Date('2026-12-04T06:00:00Z')).servicesCapturedAt,undefined);
 assert.equal(withNfpSourceAvailability(prediction,records.map(r=>({...r,periodDate:'2026-10-01'})),new Date('2026-12-04T08:00:00Z')).servicesCapturedAt,undefined);
});
test('wrong month, release, identity, future and post-cutoff records are excluded',()=>{
 for(const patch of [{target_month:'2026-10'},{release_at:'2026-12-11T13:30:00Z'},{model_id:'other'},
  {created_at:'2026-12-04T03:00:00Z'},{created_at:'2026-12-03T18:00:00Z'},
  {inputs_json:JSON.stringify({modelHash:'wrong'})}]){
  assert.equal(buildNfpCalendarPrediction(window,{...row,...patch},'good','hybrid',new Date('2026-12-03T17:00:00Z')),null);
 }
});
test('readiness needs current claims and target-month services in saved inputs',()=>{
 const payload=JSON.parse(row.inputs_json);
 payload.releases=[{metricId:'us-initial-claims',periodDate:'2026-11-28'},
 {metricId:'us-continuing-claims',periodDate:'2026-11-21'},
 ...['pmi','employment','business-activity','new-orders'].map(s=>({metricId:'us-ism-services-'+s,periodDate:'2026-11-01'}))]
 .map(r=>({...r,value:50,releasedAt:'2026-12-03T15:00:00Z',capturedAt:'2026-12-03T15:01:00Z'}));
 const result=buildNfpCalendarPrediction(window,{...row,inputs_json:JSON.stringify(payload)},'good','hybrid',new Date('2026-12-03T17:00:00Z'))!;
 assert.equal(result.claimsReady,true);assert.equal(result.servicesReady,true);
 payload.numericEstimate.modelHash='old';
 assert.equal(buildNfpCalendarPrediction(window,{...row,inputs_json:JSON.stringify(payload)},'good','hybrid',new Date('2026-12-03T17:00:00Z'))!.estimateJobs,null);
});
test('future, invalid and late source rows cannot declare current readiness',()=>{
 const p=JSON.parse(row.inputs_json);
 p.releases=[{metricId:'us-initial-claims',periodDate:'2026-12-05',value:181000,releasedAt:'2026-12-03T13:30:00Z',capturedAt:'2026-12-03T13:31:00Z'},
 {metricId:'us-continuing-claims',periodDate:'2026-11-21',value:1730000,releasedAt:'2026-12-03T13:30:00Z',capturedAt:'2026-12-03T13:31:00Z'},
 ...['pmi','employment','business-activity','new-orders'].map(s=>({metricId:'us-ism-services-'+s,periodDate:'2026-11-01',value:50,releasedAt:'2026-12-03T15:00:00Z',capturedAt:'2026-12-04T02:00:00Z'}))];
 const result=buildNfpCalendarPrediction(window,{...row,inputs_json:JSON.stringify(p)},'good','hybrid',new Date('2026-12-03T17:00:00Z'))!;
 assert.equal(result.claimsReady,false);assert.equal(result.servicesReady,false);
});
test('invalid newer snapshots cannot hide valid saved output',()=>{
 const result=selectNfpCalendarPrediction(window,[{...row,model_id:'wrong'},row],'good','hybrid',new Date('2026-12-03T17:00:00Z'))!;
 assert.equal(result.estimateJobs,Math.round(predictNfpNumber(artifact.probes[0].values,90).estimateK*1000));
});
test('legacy writer cannot erase numeric estimate for identical feature values',()=>{
 const p=JSON.parse(row.inputs_json);p.features=artifact.probes[0].values;
 const older={...row,inputs_json:JSON.stringify(p)};
 delete p.numericEstimate;
 const newer={...row,created_at:'2026-12-03T16:01:00Z',inputs_json:JSON.stringify(p)};
 const result=selectNfpCalendarPrediction(window,[newer,older],'good','hybrid',new Date('2026-12-03T17:00:00Z'))!;
 assert.ok(result.estimateJobs!=null);assert.equal(result.asOf,newer.created_at);
 p.features={...p.features,current_consensus:123};
 assert.equal(selectNfpCalendarPrediction(window,[{...newer,inputs_json:JSON.stringify(p)},older],'good','hybrid',new Date('2026-12-03T17:00:00Z'))!.estimateJobs,null);
});

test('publication gate cannot reuse an older unqualified numeric model estimate',()=>{
 const older={...row,inputs_json:JSON.stringify({...JSON.parse(row.inputs_json),features:{current_consensus:90}})};
 const payload={...JSON.parse(older.inputs_json),forecastQuality:{numericPublishable:false,directionCaution:true}};
 const newer={...older,created_at:'2026-12-03T16:01:00Z',inputs_json:JSON.stringify(payload)};
 const result=selectNfpCalendarPrediction(window,[newer,older],'good','hybrid',new Date('2026-12-03T17:00:00Z'))!;
 assert.equal(result.estimateJobs,null);assert.equal(result.numericStatus,'no-demonstrated-edge');assert.equal(result.directionCaution,true);
});
