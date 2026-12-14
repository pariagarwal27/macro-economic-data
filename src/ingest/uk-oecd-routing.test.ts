import assert from 'node:assert/strict';
import test from 'node:test';
import { METRICS } from '../catalog/metrics';
import { getSourceConfig } from './source-registry';

test('UK OECD indicators poll their publisher instead of the optional desktop bridge', () => {
  for (const id of ['uk-cli', 'uk-business-confidence']) {
    const metric = METRICS.find(metric => metric.id === id)!;
    const route = getSourceConfig(id)!;
    assert.equal(metric.source, 'oecd');
    assert.equal(route.adapter, 'pipeline');
    assert.equal(route.source, 'oecd');
    assert.equal(metric.unit, 'index');
    assert.equal(metric.transform, 'level');
    assert.ok(metric.officialUrl.startsWith('https://www.oecd.org/'));
  }
});
