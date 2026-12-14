import assert from "node:assert/strict";
import test from "node:test";

const uri = "/economy/grossdomesticproductgdp/timeseries/ecyx/mgdp";
const csv = (date: string, period: string, value: number) => `"CDID","ECYX"\n"Release date","${date}"\n"${period}","${value}"`;
const json = (date: string, period: string, value: number) => JSON.stringify({ description: { cdid: "ECYX", releaseDate: date }, months: [{ date: period, value: String(value) }] });
const options = { scheduledAt: "2026-12-11T07:00:00Z", expectedPeriodDate: "2026-10-01", monthlyOnly: true };

test("UK monthly GDP release validates the reference month across year boundaries", async () => {
  const { expectedPublicationPeriod } = await import("../lib/release-publication");
  assert.equal(expectedPublicationPeriod("uk-gdp-mom", "2026-12-11T07:00:00Z"), "2026-10-01");
  assert.equal(expectedPublicationPeriod("uk-gdp-mom", "2027-01-15T07:00:00Z"), "2026-11-01");
});

test("fast current ONS JSON wins without waiting for slow CSV", async () => {
  const { createOnsReleaseFetcher } = await import("./ons-release");
  let cancelled = false;
  const fetcher = createOnsReleaseFetcher(async (url, init) => {
    if (String(url).includes("generator")) return new Promise<Response>((_, reject) => {
      init?.signal?.addEventListener("abort", () => { cancelled = true; reject(Error("aborted")); });
    });
    return new Response(json("2026-12-11", "2026 OCT", 0));
  });
  const points = await fetcher(uri, "ECYX", options);
  assert.equal(points.at(-1)?.value, 0);
  assert.equal(points.at(-1)?.date, "2026-10-01");
  assert.equal(cancelled, true);
});

test("fast stale ONS response cannot beat a slower new publication", async () => {
  const { createOnsReleaseFetcher } = await import("./ons-release");
  const fetcher = createOnsReleaseFetcher(async url => {
    if (String(url).includes("generator")) return new Response(csv("12-11-2026", "2026 SEP", 0.2));
    await new Promise(resolve => setTimeout(resolve, 20));
    return new Response(json("2026-12-11", "2026 OCT", 0));
  });
  assert.equal((await fetcher(uri, "ECYX", options)).at(-1)?.date, "2026-10-01");
});

test("a slow request survives short polls without preventing retries of the other endpoint", async () => {
  const { createOnsReleaseFetcher } = await import("./ons-release");
  let csvCalls = 0;
  let jsonCalls = 0;
  let finish!: (response: Response) => void;
  const fetcher = createOnsReleaseFetcher(async url => {
    if (String(url).includes("generator")) {
      csvCalls++;
      return new Response(csv("12-11-2026", "2026 SEP", 0.2));
    }
    jsonCalls++;
    return new Promise<Response>(resolve => { finish = resolve; });
  }, { pollWindowMs: 15 });
  assert.deepEqual(await fetcher(uri, "ECYX", options), []);
  const retry = fetcher(uri, "ECYX", options);
  finish(new Response(json("2026-12-11", "2026 OCT", 0)));
  assert.equal((await retry).at(-1)?.value, 0);
  assert.equal(jsonCalls, 1, "do not pile up duplicate requests behind a slow endpoint");
  assert.equal(csvCalls, 2, "continue checking the responsive endpoint");
});

test("CSV can win when JSON is stale, invalid or unavailable", async () => {
  const { createOnsReleaseFetcher } = await import("./ons-release");
  for (const body of [json("2026-11-12", "2026 SEP", 0.2), "<html>Unavailable</html>"]) {
    const fetcher = createOnsReleaseFetcher(async url => new Response(String(url).includes("generator") ? csv("11-12-2026", "2026 OCT", 0) : body));
    assert.equal((await fetcher(uri, "ECYX", options)).at(-1)?.value, 0);
  }
});

test("the verified new reference month is accepted even if ONS publication metadata lags", async () => {
  const { createOnsReleaseFetcher } = await import("./ons-release");
  const fetcher = createOnsReleaseFetcher(async url => new Response(String(url).includes("generator")
    ? csv("12-11-2026", "2026 SEP", 0.2) : json("2026-11-12", "2026 OCT", 0)));
  assert.equal((await fetcher(uri, "ECYX", options)).at(-1)?.date, "2026-10-01");
});
