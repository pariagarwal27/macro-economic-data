import test from 'node:test';
import assert from 'node:assert/strict';
import { METRICS } from '@/catalog/metrics';
import { buildThreeMonthMethodMap, buildThreeMonthTrend } from './three-month-trend';

test('UK and euro area inflation use corresponding monthly rates for estimated SAAR', () => {
  const methods = buildThreeMonthMethodMap(METRICS);
  for (const [id, mom] of [['uk-cpi-yoy','uk-cpi-mom'], ['uk-cpih-yoy','uk-cpih-mom'], ['uk-core-cpi-yoy','uk-core-cpi-mom'], ['uk-goods-cpi-yoy','uk-goods-cpi-mom'], ['uk-services-cpi-yoy','uk-services-cpi-mom'], ['ea-hicp-yoy','ea-hicp-mom'], ['ea-core-hicp-yoy','ea-core-hicp-mom'], ['ea-ppi-yoy','ea-ppi-mom'], ['uk-ppi-output-yoy','uk-ppi-output-mom']]) {
    assert.equal(methods.get(id)?.method, 'estimated-saar', id);
    assert.deepEqual(methods.get(id)?.sourceMetricIds, [mom], id);
  }
});

test('estimated SAAR removes recurring monthly seasonality and annualises three monthly changes', () => {
  const metric = METRICS.find(item => item.id === 'uk-cpi-yoy')!;
  const method = buildThreeMonthMethodMap(METRICS).get(metric.id)!;
  const monthly = Array.from({length: 84}, (_, i) => ({date: `${2020 + Math.floor(i/12)}-${String(i%12+1).padStart(2,'0')}-01`, value: i%12 === 0 ? 1 : 0}));
  const trend = buildThreeMonthTrend(metric, [{date:'2026-12-01',value:3}], method, monthly)!;
  assert.ok(trend.history.length > 0);
  assert.ok(Math.abs(trend.history.at(-1)!.value - ((Math.pow(1.01, 1) - 1) * 100)) < 0.001);
  assert.match(trend.note, /estimated/i);
});
