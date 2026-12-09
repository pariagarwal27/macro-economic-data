import assert from "node:assert/strict";
import test from "node:test";
import { expectedPmiPeriod, fetchOfficialPmi, pmiReleaseMatches, parsePmiReport } from "./pmi-official";

test("S&P final PDFs use the collected month and current headline rather than embargo month or prior value", () => {
  assert.deepEqual(parsePmiReport("us-sp-global-manufacturing-pmi", "Embargoed 1 December 2026. Data were collected 12-25 November 2026. The seasonally adjusted S&P Global US Manufacturing Purchasing Managers’ Index (PMI) remained above 50.0. However, falling from 54.9 in October to 53.8 in November, the index slowed."), { periodDate: "2026-11-01", value: 53.8, rawValue: 53.8 });
  assert.equal(parsePmiReport("us-sp-global-services-pmi", "Embargoed 4 November 2026. Data were collected 9-28 October 2026. The headline S&P Global US Services PMI Business Activity Index remained above 50.0 in October. Although lower than September's 58.8, at 56.1 the index signaled growth.")?.value, 56.1);
});

test("PMI release title matching accepts regional S&P flash releases", () => {
  assert.equal(pmiReleaseMatches("us-sp-global-manufacturing-pmi", "S&P Global Flash US PMI"), true);
  assert.equal(pmiReleaseMatches("uk-sp-global-services-pmi", "S&P Global Flash UK PMI"), true);
  assert.equal(pmiReleaseMatches("ea-sp-global-services-pmi", "S&P Global Flash Eurozone PMI"), true);
  assert.equal(pmiReleaseMatches("ea-sp-global-composite-pmi", "HCOB Flash Eurozone PMI"), true);
});

test("S&P flash key findings distinguish the headline manufacturing PMI from its output index", () => {
  const report = "Data were collected 12-21 November 2026. Flash US Manufacturing PMI Output Index(4) at 57.5. Flash US Manufacturing PMI(3) at 54.5. Flash US Services PMI Business Activity Index(2) at 54.7.";
  assert.equal(parsePmiReport("us-sp-global-manufacturing-pmi", report)?.value, 54.5);
  assert.equal(parsePmiReport("us-sp-global-services-pmi", report)?.value, 54.7);
});

test("an HTTP 202 challenge is a retryable fetch error, not an empty successful release", async () => {
  const original = globalThis.fetch;
  globalThis.fetch = async () => new Response("Challenge", { status: 202 });
  try { await assert.rejects(fetchOfficialPmi("us-sp-global-services-pmi"), /challenge page/); }
  finally { globalThis.fetch = original; }
});

test("Euro Area S&P fallback requires the scheduled period and flash/final stage, and retains release time", async () => {
  const original = globalThis.fetch;
  const originalNow = Date.now;
  Date.now = () => Date.parse("2026-12-03T09:00:01Z");
  const calls: string[] = [];
  const finalReleaseAt = Date.parse("2026-12-03T09:00:00Z");
  const flashReleaseAt = Date.parse("2026-11-23T09:00:00Z");
  globalThis.fetch = async input => {
    const url = String(input);
    calls.push(url);
    if (url.includes("pmi.spglobal.com")) return new Response("blocked", { status: 403 });
    const html =
      '<html><body>' +
      '<div class="event-table-history__item"><span class="event-table-history__period">Nov 2026</span>' +
      '<span class="event-table-history__actual">51.4</span><span class="event-table-history__date" data-date="' +
      finalReleaseAt + '"></span></div>' +
      '<div class="event-table-history__item"><span class="event-table-history__period">Nov 2026 prelim.</span>' +
      '<span class="event-table-history__actual">51.2</span><span class="event-table-history__date" data-date="' +
      flashReleaseAt + '"></span></div>' +
      '</body></html>';
    return new Response(html, { status: 200, headers: { "content-type": "text/html" } });
  };
  try {
    const final = await fetchOfficialPmi(
      "ea-sp-global-services-pmi", undefined, "2026-11-01", false, "2026-12-03T09:00:00Z",
    );
    assert.equal(final?.value, 51.4);
    assert.equal(final?.periodDate, "2026-11-01");
    assert.equal(final?.releaseStage, "final");
    assert.equal(final?.releasedAt, "2026-12-03T09:00:00.000Z");

    const flash = await fetchOfficialPmi(
      "ea-sp-global-services-pmi", undefined, "2026-11-01", true, "2026-11-23T09:00:00Z",
    );
    assert.equal(flash?.value, 51.2);
    assert.equal(flash?.releaseStage, "flash");
    assert.equal(flash?.releasedAt, "2026-11-23T09:00:00.000Z");
    assert.ok(calls.some(url => url.includes("pmi.spglobal.com")));
    assert.ok(calls.some(url => url.includes("mql5.com/en/economic-calendar/european-union/markit-services-pmi")));
  } finally {
    globalThis.fetch = original;
    Date.now = originalNow;
  }
});

test("US S&P Services uses a final archive reading when the publisher is blocked", async () => {
  const originalFetch = globalThis.fetch;
  const originalNow = Date.now;
  const releasedAt = Date.parse("2026-12-03T14:45:00Z");
  Date.now = () => releasedAt + 1000;
  globalThis.fetch = async input => {
    if (String(input).includes("pmi.spglobal.com")) return new Response("blocked", { status: 403 });
    assert.match(String(input), /united-states\/markit-services-pmi/);
    return new Response(`<div class="event-table-history__item"><span class="event-table-history__period">Nov 2026</span><span class="event-table-history__actual">53.8</span><span class="event-table-history__date" data-date="${releasedAt}"></span></div>`, { status: 200 });
  };
  try {
    const result = await fetchOfficialPmi("us-sp-global-services-pmi", undefined, "2026-11-01", false, "2026-12-03T14:45:00Z");
    assert.equal(result?.value, 53.8);
    assert.equal(result?.releasedAt, "2026-12-03T14:45:00.000Z");
  } finally {
    globalThis.fetch = originalFetch;
    Date.now = originalNow;
  }
});

test("scheduled UK and Euro Area S&P services and composite releases use the live mirror only after publication", async () => {
  const originalFetch = globalThis.fetch;
  const originalNow = Date.now;
  let now = Date.parse("2026-12-03T08:59:59Z");
  Date.now = () => now;
  const releaseTimes = {
    ea: Date.parse("2026-12-03T09:00:00Z"),
    uk: Date.parse("2026-12-03T09:30:00Z"),
  };
  globalThis.fetch = async input => {
    const url = String(input);
    if (url.includes("pmi.spglobal.com")) return new Response("blocked", { status: 403 });
    const region = url.includes("united-kingdom") ? "uk" : "ea";
    const sector = url.includes("composite") ? "composite" : "services";
    const value = { ea: { services: 51.4, composite: 51.9 }, uk: { services: 52.2, composite: 52.4 } }[region][sector];
    return new Response(`<div class="event-table-history__item"><span class="event-table-history__period">Nov 2026</span><span class="event-table-history__actual">${value}</span><span class="event-table-history__date" data-date="${releaseTimes[region]}"></span></div>`, { status: 200 });
  };
  try {
    for (const region of ["ea", "uk"] as const) {
      const scheduledAt = new Date(releaseTimes[region]).toISOString();
      for (const sector of ["services", "composite"] as const) {
        const id = `${region}-sp-global-${sector}-pmi`;
        now = releaseTimes[region] - 1;
        await assert.rejects(fetchOfficialPmi(id, undefined, "2026-11-01", false, scheduledAt), /HTTP 403/, `${id} before release`);
        now = releaseTimes[region];
        const reading = await fetchOfficialPmi(id, undefined, "2026-11-01", false, scheduledAt);
        assert.equal(reading?.periodDate, "2026-11-01");
        assert.equal(reading?.releasedAt, scheduledAt);
        assert.equal(reading?.releaseStage, "final");
        assert.ok(Number.isFinite(reading?.value));
      }
    }
  } finally {
    globalThis.fetch = originalFetch;
    Date.now = originalNow;
  }
});

test("PMI schedule periods use the dashboard's first-of-month convention", () => {
  assert.equal(expectedPmiPeriod("2026-12-01T15:00:00Z"), "2026-11-01");
  assert.equal(expectedPmiPeriod("2026-11-23T14:45:00Z", true), "2026-11-01");
});

test("official PMI fetch parses sample ISM and S&P reports for scheduled periods", async () => {
  const samples = [
    {
      id: "us-ism-manufacturing-pmi", scheduledAt: "2026-03-02T15:00:00Z", flash: false,
      title: "View Report", url: "https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/pmi/february/",
      body: "February 2026 ISM Manufacturing PMI Report. Manufacturing PMI® at 52.1%.", period: "2026-02-01", value: 52.1,
    },
    {
      id: "us-ism-services-pmi", scheduledAt: "2026-03-04T15:00:00Z", flash: false,
      title: "View Report", url: "https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/services/february/",
      body: "February 2026 ISM Services PMI Report. Services PMI® at 53.2%.", period: "2026-02-01", value: 53.2,
    },
    {
      id: "us-ism-manufacturing-pmi", scheduledAt: "2026-12-01T15:00:00Z", flash: false,
      title: "View Report", url: "https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/pmi/november/",
      body: "November 2026 ISM Manufacturing PMI Report. The Manufacturing PMI® registered 55.4 percent in November, 0.1 percentage point lower than October.", period: "2026-11-01", value: 55.4,
    },
    {
      id: "us-sp-global-manufacturing-pmi", scheduledAt: "2026-03-20T13:45:00Z", flash: true,
      title: "S&P Global Flash US PMI March 2026", url: "https://www.pmi.spglobal.com/Public/Release/PressRelease/US1",
      body: "March 2026. US Manufacturing PMI registered 51.4. US Services PMI registered 52.5.", period: "2026-03-01", value: 51.4,
    },
    {
      id: "uk-sp-global-composite-pmi", scheduledAt: "2026-03-20T09:30:00Z", flash: true,
      title: "S&P Global Flash UK PMI March 2026", url: "https://www.pmi.spglobal.com/Public/Release/PressRelease/UK1",
      body: "March 2026. UK PMI Composite Output Index registered 50.8. UK Manufacturing PMI registered 50.1. UK Services PMI registered 51.3.", period: "2026-03-01", value: 50.8,
    },
    {
      id: "ea-sp-global-services-pmi", scheduledAt: "2026-03-20T09:00:00Z", flash: true,
      title: "S&P Global Flash Eurozone PMI March 2026", url: "https://www.pmi.spglobal.com/Public/Release/PressRelease/EA1",
      body: "March 2026. Eurozone Services PMI registered 51.7. Eurozone Manufacturing PMI registered 49.2. Eurozone Composite PMI registered 50.9.", period: "2026-03-01", value: 51.7,
    },
  ];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (input, init) => {
    const url = String(input);
    const sample = samples.find(item => item.url === url);
    const html = sample
      ? `<html><body>${sample.body}</body></html>`
      : `<html><body>${samples.map(item => `<div class="listItem"><span class="releaseTitle">${item.title}</span><a href="${item.url}">View More</a></div>`).join("")}</body></html>`;
    assert.equal((init?.headers as Record<string, string>)["Accept-Language"], "en-US,en;q=0.9");
    return new Response(html, { status: 200, headers: { "content-type": "text/html" } });
  };
  try {
    for (const sample of samples) {
      const expected = expectedPmiPeriod(sample.scheduledAt, sample.flash);
      assert.equal(expected, sample.period, `${sample.id}: expected schedule period`);
      const result = await fetchOfficialPmi(sample.id, undefined, expected, sample.flash);
      assert.equal(result?.periodDate, sample.period, `${sample.id}: parsed period`);
      assert.equal(result?.value, sample.value, `${sample.id}: parsed value`);
      assert.equal(result?.releaseStage, sample.flash ? "flash" : "final", `${sample.id}: release stage`);
    }
    const staleResult = await fetchOfficialPmi(samples[2].id, undefined, "2026-10-01", false);
    assert.equal(staleResult, null, "a report for the wrong expected period is rejected");
  } finally {
    globalThis.fetch = originalFetch;
  }
});
