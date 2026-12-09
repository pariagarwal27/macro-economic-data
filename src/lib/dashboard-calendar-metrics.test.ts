import assert from "node:assert/strict";
import test from "node:test";
import { getDashboardCalendarMetrics } from "./dashboard-calendar-metrics";

test('release diary includes NFP and euro area headline retail readings', () => {
  const ids = new Set(getDashboardCalendarMetrics().map(metric => metric.id));
  for (const id of ['us-nfp', 'ea-retail-sales', 'ea-retail-sales-mom', 'us-umich-sentiment']) {
    assert.equal(ids.has(id), true, id);
  }
});

test("release diary names every US, UK, and Euro Area PMI component", () => {
  const byId = new Map(getDashboardCalendarMetrics().map(metric => [metric.id, metric.name]));
  for (const [id, name] of [
    ["us-ism-manufacturing-pmi", "US ISM Manufacturing PMI"],
    ["us-ism-services-pmi", "US ISM Services PMI"],
    ["us-sp-global-manufacturing-pmi", "US S&P Global Manufacturing PMI"],
    ["us-sp-global-services-pmi", "US S&P Global Services PMI"],
    ["uk-sp-global-manufacturing-pmi", "UK S&P Global Manufacturing PMI"],
    ["uk-sp-global-services-pmi", "UK S&P Global Services PMI"],
    ["uk-sp-global-composite-pmi", "UK S&P Global Composite PMI"],
    ["ea-sp-global-manufacturing-pmi", "Euro Area S&P Global Manufacturing PMI"],
    ["ea-sp-global-services-pmi", "Euro Area S&P Global Services PMI"],
    ["ea-sp-global-composite-pmi", "Euro Area S&P Global Composite PMI"],
  ]) assert.equal(byId.get(id), name, id);
});

test("US PPI release diary labels distinguish monthly and yearly rates", () => {
  const byId = new Map(getDashboardCalendarMetrics().map(metric => [metric.id, metric.name]));
  assert.equal(byId.get("us-ppi-final-demand"), "Headline PPI YoY");
  assert.equal(byId.get("us-ppi-final-demand-mom"), "Headline PPI MoM");
  assert.equal(byId.get("us-ppi-core"), "Core PPI YoY");
  assert.equal(byId.get("us-ppi-core-mom"), "Core PPI MoM");
});

test("release diary includes only intended UK inflation cards and labels their YoY and MoM releases", () => {
  const ukMetrics = getDashboardCalendarMetrics().filter(metric => metric.region === "UK");
  const ukById = new Map(ukMetrics.map(metric => [metric.id, metric]));

  for (const hiddenId of ["uk-food-cpi-yoy", "uk-food-cpi-mom", "uk-goods-cpi-yoy", "uk-goods-cpi-mom", "uk-housing-cpi-yoy", "uk-housing-cpih-mom"]) {
    assert.equal(ukById.has(hiddenId), false, `${hiddenId} should not appear in the Release Diary`);
  }

  for (const [metricId, expectedName] of [
    ["uk-cpi-yoy", "CPI YoY"],
    ["uk-cpi-mom", "CPI MoM"],
    ["uk-cpih-yoy", "CPIH YoY"],
    ["uk-cpih-mom", "CPIH MoM"],
    ["uk-core-cpi-yoy", "Core Inflation YoY"],
    ["uk-core-cpi-mom", "Core Inflation MoM"],
    ["uk-services-cpi-yoy", "Services Inflation YoY"],
    ["uk-services-cpi-mom", "Services Inflation MoM"],
    ["uk-ppi-output-yoy", "Producer Price Index YoY"],
    ["uk-ppi-output-mom", "Producer Price Index MoM"],
  ]) {
    assert.equal(ukById.get(metricId)?.name, expectedName, `${metricId} should be labeled with its measure`);
  }
});

test("release diary omits chart-only metric series", () => {
  const metricIds = new Set(getDashboardCalendarMetrics().map(metric => metric.id));
  assert.equal(metricIds.has("uk-retail-sales-total-yoy"), false);
});

test('UK retail diary shows both published MoM series exactly once', () => {
  const retail = getDashboardCalendarMetrics().filter(metric => metric.id.startsWith('uk-retail-sales'));
  assert.deepEqual(retail.map(metric => [metric.id,metric.name]).sort(), [
    ['uk-retail-sales-ex-fuel','Retail Sales ex Fuel MoM'],
    ['uk-retail-sales-total-ex-fuel','Retail Sales Headline MoM'],
  ]);
});

test("release diary lists PCE rates instead of PCE price index levels", () => {
  const metrics = getDashboardCalendarMetrics();
  const byId = new Map(metrics.map(metric => [metric.id, metric]));

  for (const id of ["us-pce-mom", "us-pce-yoy", "us-core-pce-yoy", "us-core-pce-mom"]) {
    assert.ok(byId.has(id), `${id} should appear in the Release Diary`);
  }
  assert.equal(byId.get("us-pce-mom")?.name, "PCE (Headline) MoM");
  assert.equal(byId.get("us-pce-yoy")?.name, "PCE (Headline) YoY");
  assert.equal(byId.get("us-core-pce-yoy")?.name, "PCE (Core) YoY");
  assert.equal(byId.get("us-core-pce-mom")?.name, "PCE (Core) MoM");
});
