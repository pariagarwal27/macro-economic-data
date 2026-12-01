import assert from 'node:assert/strict';
import test from 'node:test';
import candidate from '../../nfp_model/results/compact_rebuild_2026-11-18/candidate.json';
import fixtures from '../../nfp_model/contracts/parity-fixtures.json';
import estimators from '../../nfp_model/contracts/estimator-parity-fixtures.json';
import { evaluateCompactNfp, forecastCompactNfpShadow } from './nfp-compact-shadow';
import type { NfpEvidence } from './nfp-input-contract';

for (const [i,probe] of candidate.probes.entries()) {
  test(`exported compact probability matches Python: ${i}`, () => {
    assert.ok(Math.abs(evaluateCompactNfp(candidate,probe.values).probability-probe.probability)<1e-12);
  });
}
for (const estimator of estimators) for (const [i,probe] of estimator.probes.entries()) {
  test(`all estimator parity ${estimator.candidate.name}: ${i}`,()=>{
    assert.ok(Math.abs(evaluateCompactNfp(estimator,probe.values).probability-probe.probability)<1e-12);
  });
}
test('shadow rejects conditional artifact and incomplete evidence as a verified call', () => {
  const result=forecastCompactNfpShadow(candidate,fixtures[0].origin,fixtures[0].observations as NfpEvidence[]);
  assert.equal(result.direction,null);
  assert.equal(result.productionAllowed,false);
  assert.ok(result.reasons.includes('conditional-training-history'));
  assert.ok(result.reasons.includes('insufficient-verified-inputs'));
});
test('contract mismatch cannot run silently', () => {
  assert.throws(()=>evaluateCompactNfp({...candidate,contract:'unknown'},{}));
});
