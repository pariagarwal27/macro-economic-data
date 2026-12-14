import assert from 'node:assert/strict';
import { US_PCE_PPI_SERIES, US_PPI_METRIC_IDS } from '../src/catalog/us-ppi.mjs';
import { METRICS } from '../src/catalog/metrics';
import { LIVE_MAP } from '../src/catalog/live-map';
import { inheritUsPpiReleaseSchedules } from '../src/ingest/release-schedule-retries';
import { DASHBOARD } from '../src/components/macro-ui-hierarchy';
import { ppiComparisonSpecs } from '../src/components/inflation-view-specs';
import { buildThreeMonthMethodMap } from '../src/lib/three-month-trend';

assert.equal(US_PCE_PPI_SERIES.length, 30);
const trends=buildThreeMonthMethodMap(METRICS);
for (const s of US_PCE_PPI_SERIES) {
  assert.equal(s.saSeriesId, s.seriesId, 'NSA industry indexes must not have invented SA IDs');
  for (const [id, transform] of [[s.id, 'pct_change_yoy'], [s.momId, 'pct_change_mom'], [s.indexId, 'index']]) {
    assert.ok(id);
    const m = METRICS.find(m => m.id === id);
    assert.equal(m?.seriesId, s.seriesId);
    assert.equal(m?.transform, transform);
    assert.equal(m?.releaseName, 'Producer Price Index');
    assert.equal(LIVE_MAP[id]?.provider, 'bls');
    assert.equal(LIVE_MAP[id]?.seriesId, s.seriesId);
    assert.ok(US_PPI_METRIC_IDS.includes(id));
    assert.match(m?.description ?? '', /not seasonally adjusted/i);
    assert.equal(trends.get(id)?.seasonallyAdjusted, false, 'Explicit NSA metadata must not be mistaken for SA');
  }
}
const schedule = inheritUsPpiReleaseSchedules([{ metricId:'us-ppi-final-demand', metricName:'PPI',
  nextReleaseDate:'2026-12-15T13:30:00Z', nextReleaseAt:'2026-12-15T13:30:00Z',
  source:'bls',family:'ppi',status:'scheduled',officialSource:'BLS',updatedAt:null }]);
for (const s of US_PCE_PPI_SERIES) for (const id of [s.id,s.momId,s.indexId]) {
  assert.ok(schedule.some(row => row.metricId === id), `${id} must inherit the PPI release`);
}
const card = DASHBOARD.US.prices.find(s => s.id === 'us-ppi-card');
assert.deepEqual(ppiComparisonSpecs(card).map(s => s.title), ['Headline PPI', 'Core PPI'], 'Only headline and core belong on the front comparison');
const group = card?.components?.find(s => s.id === 'us-ppi-pce-inputs');
assert.ok(group?.groupOnly, 'PCE source inputs must not be shown as a made-up aggregate');
assert.equal(group?.children?.length, 30);
console.log('30 detailed PCE PPI inputs have level/MoM/YoY routes, NSA labels, dashboard coverage and inherited schedules.');
