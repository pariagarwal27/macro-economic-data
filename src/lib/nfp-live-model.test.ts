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
