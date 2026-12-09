import assert from "node:assert/strict";
import test from "node:test";
import runtime from "../../nfp_model/results/unified_main_nfp/runtime.json";
import registry from "../../nfp_model/results/active_nfp_direction_model.json";
import { nfpDirectionReadiness, predictNfpBeatProbability, forecastNfpDirectionForRelease } from "./nfp-direction-live-model";
test("Downloads direction worker and dashboard share frozen model and hash", () => {
 const r=nfpDirectionReadiness();
 assert.equal(r.model,registry.selected_candidate); assert.equal(r.modelHash,registry.selected_candidate_artifact_sha256);
 assert.equal(r.artifactCompatible,true);
 assert.equal(r.shadowAllowed,true); assert.equal(registry.artifact_sha256,runtime.artifact_sha256);
});
for (const [i,p] of runtime.probes.entries()) test(`Downloads direction scorer matches Python ${i}`,()=>{
 assert.ok(Math.abs(predictNfpBeatProbability(p.values).probabilityAbove-p.probability)<1e-12);
});
test("Downloads worker uses 50% cutoff and blocks incomplete live inputs",()=>{
 const r=forecastNfpDirectionForRelease({targetMonth:"2026-11",releaseAt:"2026-12-04T13:30:00Z",asOf:"2026-12-03T00:00:00Z",releases:[],calendarEvents:[]});
 assert.equal(r.model,registry.selected_candidate);assert.equal(r.threshold,.5);assert.equal(r.directionCall,null);
 assert.equal(r.probabilityAbove,null); assert.equal(r.status,"awaiting-consensus");
});
test('unverified registry exposes a blocking evidence reason',()=>{
 const r=nfpDirectionReadiness();
 assert.equal(r.evidenceContract,'not_ready');
 assert.equal(r.verifiedInputsReady,false);
 assert.ok(r.reason.includes('verified'));
});
