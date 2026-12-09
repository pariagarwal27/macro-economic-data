import assert from 'node:assert/strict';
import test from 'node:test';
import { getSourceConfig } from './source-registry';
import { LIVE_MAP } from '../catalog/live-map';

test('missed payrolls and euro area retail releases use their official public adapters', () => {
  for (const [id, source] of [
    ['us-nfp', 'bls'],
    ['us-private-payrolls', 'bls'],
    ['us-civilian-labor-force', 'bls'],
    ['ea-retail-sales', 'eurostat'],
    ['ea-retail-sales-mom', 'eurostat'],
    ['us-umich-sentiment', 'umich'],
  ]) {
    const config = getSourceConfig(id);
    assert.equal(config?.adapter, 'pipeline', id);
    assert.equal(config?.source, source, id);
  }
});

test('temporary help uses the BLS seasonal series for temporary help services', () => {
  assert.equal(LIVE_MAP['us-temp-help']?.seriesId, 'CES6056132001');
});
