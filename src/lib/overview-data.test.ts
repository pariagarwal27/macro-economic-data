import assert from "node:assert/strict";
import test from "node:test";

test("US three-month inflation remains available when its prior-year index is missing", async () => {
  const { buildOverviewInflationSeries } = await import("./overview-data");
  for (const key of ["usHeadline", "usCore"]) {
    const history = [332.8, 334.1, 336.3, 337.5].map((value, index) => ({ date: `2026-${String(index + 7).padStart(2, "0")}-01`, value }));
    const chart = buildOverviewInflationSeries({ [key === "usHeadline" ? "us-cpi" : "us-cpi-core"]: { history, meta: { unit: "index" } } }, "yoy", new Date("2026-12-10T12:00:00Z"));
    const october = chart.find(point => point.period === "2026-10");
    assert.ok(october, "trend-only months are retained");
    assert.equal(october[key], null, "missing annual base remains a gap");
    assert.ok(Math.abs(Number(october[`${key}3m3m`]) - (Math.pow(337.5 / 332.8, 4) - 1) * 100) < 1e-10);
    const missingBase = buildOverviewInflationSeries({ "us-cpi": { history: history.slice(1), meta: { unit: "index" } } }, "yoy", new Date("2026-12-10T12:00:00Z"));
    assert.equal(missingBase.find(point => point.period === "2026-10")?.usHeadline3m3m ?? null, null);
  }
});

test("overview monthly chart follows the latest available observation back twelve months", async () => {
  const { buildOverviewSeries } = await import("./overview-data");
  const history = [
    { date: "2025-07-01", value: 100 },
    { date: "2025-08-01", value: 101 },
    { date: "2026-07-01", value: 112 },
    { date: "2026-08-01", value: 113 },
  ];
  const chart = buildOverviewSeries({ "us-cpi": { history, meta: { unit: "index" } } }, "inflation", new Date("2026-10-13T12:00:00Z"));

  assert.equal(chart.length, 13);
  assert.equal(chart[0]?.period, "2025-08");
  assert.equal(chart.at(-1)?.period, "2026-08");
  assert.equal(chart.find(point => point.period === "2025-07")?.US, undefined);
});

test("UK and Euro Area headline/core SAAR matches the country-tab estimator", async () => {
  const { buildOverviewInflationSeries } = await import("./overview-data");
  const { buildThreeMonthMethodMap, buildThreeMonthTrend } = await import("./three-month-trend");
  const { METRICS } = await import("../catalog/metrics");
  const methods = buildThreeMonthMethodMap(METRICS);
  for (const [id, key] of [["uk-cpi-yoy", "ukHeadline"], ["uk-core-cpi-yoy", "ukCore"], ["ea-hicp-yoy", "eaHeadline"], ["ea-core-hicp-yoy", "eaCore"]]) {
    const mom = Array.from({ length: 70 }, (_, i) => ({ date: new Date(Date.UTC(2021, i, 1)).toISOString().slice(0, 10), value: 0.15 + (i % 12) * 0.03 + (i > 65 ? 0.2 : 0) }));
    const history = mom.map(point => ({ ...point, value: 3 }));
    const metric = METRICS.find(item => item.id === id)!;
    const expected = buildThreeMonthTrend(metric, history, methods.get(id)!, mom)!;
    const payload = { [id]: { history }, [id.replace(/-yoy$/, "-mom")]: { history: mom } };
    const chart = buildOverviewInflationSeries(payload, "yoy", new Date("2026-12-10T12:00:00Z"));
    assert.ok(expected.history.length > 0);
    for (const point of expected.history) {
      assert.equal(chart.find(item => item.period === point.date.slice(0, 7))?.[`${key}3m3m`], point.value);
    }
    const short = buildOverviewInflationSeries({ [id]: { history: history.slice(-3) }, [id.replace(/-yoy$/, "-mom")]: { history: mom.slice(-3) } }, "yoy", new Date("2026-12-10T12:00:00Z"));
    assert.equal(short.at(-1)?.[`${key}3m3m`], null, "insufficient seasonal history stays missing, never replaced by an average");
  }
});

test("non-inflation overview series retain older observations for the year-range picker", async () => {
  const { buildOverviewSeries } = await import("./overview-data");
  const chart = buildOverviewSeries({ "us-unemployment": { history: [
    { date: "2023-01-01", value: 4.2 },
    { date: "2025-10-01", value: 4.1 },
    { date: "2026-10-01", value: 4.3 },
  ] } }, "unemployment", new Date("2026-10-13T12:00:00Z"));

  assert.equal(chart[0]?.date, "2023-01-01");
  assert.equal(chart.find(point => point.period === "2023-01")?.US, 4.2);
});

test("unemployment axes scale US and UK separately from the Euro Area series", async () => {
  const { overviewAxisDomain, overviewRegionAxisTicks } = await import("./overview-data");
  const data = [
    { date: "2026-01-01", period: "2026-01", label: "Jan", US: 4.3, UK: 4.9, EA: 6.3 },
    { date: "2026-02-01", period: "2026-02", label: "Feb", US: 4.4, UK: 5.0, EA: 6.4 },
    { date: "2026-03-01", period: "2026-03", label: "Mar", US: 4.1, UK: 4.9, EA: 6.5 },
  ];
  const left = overviewAxisDomain(overviewRegionAxisTicks(data, ["US", "UK"]));
  const right = overviewAxisDomain(overviewRegionAxisTicks(data, ["EA"]));

  assert.ok(left[0] < 4.1 && left[1] > 5.0, "the left scale covers US and UK values with breathing room");
  assert.ok(right[0] < 6.3 && right[1] > 6.5, "the right scale covers Euro Area values with breathing room");
  assert.ok(left[1] - left[0] < 2 && right[1] - right[0] < 1, "each series group uses a close-fit scale to reveal changes");
});
