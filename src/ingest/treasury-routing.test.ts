import assert from 'node:assert/strict';
import test from 'node:test';
import { METRICS } from '../catalog/metrics';
import { getSourceConfig } from './source-registry';

test('short-maturity breakevens use the published monthly Treasury curve rather than nonexistent FRED aliases', () => {
  for (const id of ['us-breakeven-1y', 'us-breakeven-2y']) {
    const metric = METRICS.find(metric => metric.id === id)!;
    assert.equal(metric.source, 'treasury');
    assert.equal(metric.frequency, 'monthly');
    assert.ok(metric.officialUrl.startsWith('https://home.treasury.gov/'));
    assert.equal(getSourceConfig(id)?.source, 'treasury');
  }
});
