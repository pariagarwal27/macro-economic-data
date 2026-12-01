import test from 'node:test';
import assert from 'node:assert/strict';
import { METRICS } from '@/catalog/metrics';
import { buildThreeMonthMethodMap } from './three-month-trend';
import { normalizeUkUnemploymentPeriod } from '@/ingest/ons';

test('ONS MGSX middle month maps to the end of the three-month period', () => {
  assert.equal(normalizeUkUnemploymentPeriod('2026-08-01'), '2026-09-01');
  assert.equal(normalizeUkUnemploymentPeriod('2025-12-01'), '2026-01-01');
});

test('the published UK unemployment rate has no additional calculated moving average', () => {
  assert.equal(buildThreeMonthMethodMap(METRICS).get('uk-unemployment')?.method, 'not-applicable');
});
