import assert from "node:assert/strict";
import test from "node:test";
import runtime from "../../nfp_model/results/unified_main_nfp/runtime.json";
import selection from "../../nfp_model/results/unified_main_nfp/selection.json";
import { predictNfpDirection, forecastNfpForRelease, NFP_MODEL_ID, NFP_MODEL_THRESHOLD } from "./nfp-live-model";
test("dashboard and live runtime share the frozen model and cutoff", () => {
  assert.equal(NFP_MODEL_ID, selection.modelId);
  assert.equal(NFP_MODEL_THRESHOLD, selection.threshold);
  assert.equal(runtime.selected_features.length, 56);
  assert.equal(runtime.trees.length, 80);
});
for (const [index, probe] of runtime.probes.entries()) {
  test(`classifier matches Python including missing branches: ${index}`, () => {
    const result = predictNfpDirection(probe.values);
    assert.ok(Math.abs(result.probabilityBeat - probe.probability) < 1e-12);
    assert.equal(result.direction, probe.probability >= .5 ? "Beat" : "Miss");
  });
}
test("incomplete inputs suppress live and numeric forecasts", () => {
  const result = forecastNfpForRelease({targetMonth:"2026-11",releaseAt:"2026-12-04T13:30:00Z",asOf:"2026-12-03T00:00:00Z",releases:[],calendarEvents:[{metricId:"us-nfp",source:"investing",releasedAt:"2026-12-04T13:30:00Z",importedAt:"2026-12-02T00:00:00Z",forecast:65000}]});
  assert.equal(result.model, NFP_MODEL_ID);
  assert.equal(result.status,"awaiting-inputs");
  assert.equal(result.probabilityBeat,null);
  assert.equal(result.direction,null);
  assert.equal(result.forecast,null);
  assert.equal(result.predictedSurprise,null);
});
test("future data and late consensus are excluded", () => {
  const result = forecastNfpForRelease({targetMonth:"2026-11",releaseAt:"2026-12-04T13:30:00Z",asOf:"2026-12-03T00:00:00Z",releases:[{metricId:"us-adp-change",periodDate:"2026-11-01",releasedAt:"2026-12-03T01:00:00Z",value:100}],calendarEvents:[{metricId:"us-nfp",source:"investing",releasedAt:"2026-12-04T13:30:00Z",importedAt:"2026-12-03T01:00:00Z",forecast:65000}]});
  assert.equal(result.status,"awaiting-consensus");
  assert.equal(result.inputs.adp_current_change,null);
  assert.equal(result.consensus,null);
});
test('no new frozen-model forecast can be generated at or after release', () => {
  assert.throws(()=>forecastNfpForRelease({targetMonth:'2026-11',releaseAt:'2026-12-04T13:30:00Z',asOf:'2026-12-04T13:30:00Z',releases:[],calendarEvents:[]}));
});

test('updated pre-release mode admits newly captured input without admitting future data',()=>{
 const input={targetMonth:'2026-11',releaseAt:'2026-12-04T13:30:00Z',asOf:'2026-12-04T08:00:00Z',
  calendarEvents:[{metricId:'us-nfp',source:'investing',releasedAt:'2026-12-04T13:30:00Z',importedAt:'2026-12-04T07:00:00Z',forecast:92000}],
  releases:[{metricId:'us-ism-services-employment',periodDate:'2026-11-01',releasedAt:'2026-12-03T15:00:00Z',capturedAt:'2026-12-04T07:00:00Z',value:48.9},
   {metricId:'us-adp-change',periodDate:'2026-11-01',releasedAt:'2026-12-04T09:00:00Z',capturedAt:'2026-12-04T09:00:00Z',value:999}]};
 assert.equal(forecastNfpForRelease(input).inputs.ism_services_employment_latest,null);
 const updated=forecastNfpForRelease({...input,inputMode:'updated-pre-release'});
 assert.equal(updated.inputs.ism_services_employment_latest,48.9);assert.equal(updated.consensus,92);
 assert.equal(updated.inputs.adp_current_change,null);
 assert.throws(()=>forecastNfpForRelease({...input,inputMode:'updated-pre-release',asOf:input.releaseAt}));
});

test('ISM employment compares distinct months using the latest eligible vintage',()=>{
 const releases=['services','manufacturing'].flatMap(family=>[
  {metricId:`us-ism-${family}-employment`,periodDate:'2026-09-01',releasedAt:'2026-11-01T10:00:00Z',value:50},
  {metricId:`us-ism-${family}-employment`,periodDate:'2026-10-01',releasedAt:'2026-11-04T15:00:00Z',value:51.4},
  {metricId:`us-ism-${family}-employment`,periodDate:'2026-11-01',releasedAt:'2026-12-03T15:00:00Z',value:49},
  {metricId:`us-ism-${family}-employment`,periodDate:'2026-11-01',releasedAt:'2026-12-03T16:00:00Z',value:48.9},
  {metricId:`us-ism-${family}-employment`,periodDate:'2026-11-01',releasedAt:'2026-12-03T17:00:00Z',value:48.9},
 ]);
 for(const rows of [releases,[...releases].reverse()]){
  const result=forecastNfpForRelease({targetMonth:'2026-11',releaseAt:'2026-12-04T13:30:00Z',
   asOf:'2026-12-03T18:00:00Z',releases:rows,calendarEvents:[]});
  for(const prefix of ['ism_mfg','ism_services']){
   assert.equal(result.inputs[prefix+'_employment_latest'],48.9);
   assert.equal(result.inputs[prefix+'_employment_previous'],51.4);
   assert.equal(result.inputs[prefix+'_employment_change'],-2.5);
   assert.ok(Math.abs(result.inputs[prefix+'_employment_3m_avg']!-50.1)<1e-10);
  }
 }
});

test('same-day delayed payroll releases use the consensus for their explicit reference month',()=>{
  const result=forecastNfpForRelease({targetMonth:'2026-11',releaseAt:'2026-12-04T13:30:00Z',asOf:'2026-12-02T12:00:00Z',
    releases:[{metricId:'us-nfp',periodDate:'2026-10-01',releasedAt:'2026-11-06T13:30:00Z',value:165}],
    calendarEvents:[
      {metricId:'us-nfp',source:'investing',periodDate:'2026-09-01',releasedAt:'2026-11-06T13:30:00Z',forecast:900000,importedAt:'2026-12-02T11:00:00Z'},
      {metricId:'us-nfp',source:'investing',periodDate:'2026-10-01',releasedAt:'2026-11-06T13:30:00Z',forecast:65000,importedAt:'2026-12-02T10:00:00Z'},
    ]});
  assert.equal(result.inputs.previous_surprise,100);
});
