import assert from "node:assert/strict";
import test from "node:test";
import { fetchFredSeries } from "./fred";
import { withFreshReleaseFetch } from "./release-fetch-context.js";

test("FRED release returns fresh CSV without waiting for a slow API", async () => {
  const original = globalThis.fetch;
  const key = process.env.FRED_API_KEY;
  process.env.FRED_API_KEY = "fixture";
  let cancelled = false;
  globalThis.fetch = async (url, init) => {
    if (String(url).includes("api.stlouisfed.org")) return new Promise<Response>((_, reject) => {
      init?.signal?.addEventListener("abort", () => { cancelled = true; reject(Error("aborted")); });
    });
    return new Response("observation_date,TEST\n2026-10-01,1\n2026-11-01,0\n");
  };
  try {
    const result = await withFreshReleaseFetch(() => fetchFredSeries("TEST"), { expectedPeriodDate: "2026-11-01" });
    assert.equal(result.via, "csv");
    assert.equal(result.points.at(-1)?.value, 0);
    assert.equal(cancelled, true);
  } finally {
    globalThis.fetch = original;
    if (key === undefined) delete process.env.FRED_API_KEY; else process.env.FRED_API_KEY = key;
  }
});

test("FRED release ignores fast stale CSV and waits for the current API period", async () => {
  const original = globalThis.fetch;
  const key = process.env.FRED_API_KEY;
  process.env.FRED_API_KEY = "fixture";
  globalThis.fetch = async url => {
    if (!String(url).includes("api.stlouisfed.org")) return new Response("observation_date,TEST\n2026-10-01,9\n");
    await new Promise(resolve => setTimeout(resolve, 10));
    return Response.json({ observations: [{ date: "2026-11-01", value: "2.5" }] });
  };
  try {
    const result = await withFreshReleaseFetch(() => fetchFredSeries("TEST"), { expectedPeriodDate: "2026-11-01" });
    assert.equal(result.via, "api");
    assert.equal(result.points.at(-1)?.value, 2.5);
  } finally {
    globalThis.fetch = original;
    if (key === undefined) delete process.env.FRED_API_KEY; else process.env.FRED_API_KEY = key;
  }
});
