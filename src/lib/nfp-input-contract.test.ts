import assert from 'node:assert/strict';
import test from 'node:test';
import fixtures from '../../nfp_model/contracts/parity-fixtures.json';
import { buildNfpInputSnapshot, nfpCutoff, type NfpEvidence } from './nfp-input-contract';

for (const fixture of fixtures) {
  test(`Python/TypeScript evidence parity: ${fixture.name}`, () => {
    const result = buildNfpInputSnapshot(fixture.origin, fixture.observations as NfpEvidence[], fixture.mode as 'verified' | 'conditional');
    assert.deepEqual(result.values, fixture.values);
    assert.deepEqual(result.model_values, fixture.model_values);
    assert.equal(result.ready, fixture.ready);
    assert.equal(Date.parse(result.cutoff), Date.parse(fixture.cutoff));
  });
}
test('cutoffs respect DST and generation closes at release', () => {
  assert.equal(nfpCutoff('2026-07-02T12:30:00Z'), '2026-07-02T00:00:00.000Z');
  assert.throws(() => nfpCutoff('2026-12-04T13:30:00'));
  assert.throws(() => buildNfpInputSnapshot({...fixtures[0].origin, as_of:fixtures[0].origin.release_at}, []));
});
test('conflicting evidence cannot silently depend on row ordering', () => {
  const obs = fixtures[0].observations[0] as NfpEvidence;
  const other={...obs,value:200000,verification:obs.verification?{...obs.verification,binding:{...obs.verification.binding,value:200000}}:null};
  assert.throws(() => buildNfpInputSnapshot(fixtures[0].origin, [obs, other]));
});
