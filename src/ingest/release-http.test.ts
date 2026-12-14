import assert from "node:assert/strict";
import test from "node:test";
import { withFreshReleaseFetch } from "./release-fetch-context.js";

test("release requests have bounded network waits without changing background fetches", async () => {
  const { createReleaseHttp } = await import("./release-http");
  const seen: RequestInit[] = [];
  const request = createReleaseHttp(async (_, init) => { seen.push(init ?? {}); return new Response("ok"); });
  await request("https://example.test/data");
  assert.equal(seen[0].signal, undefined);
  await withFreshReleaseFetch(() => request("https://example.test/data"));
  assert.ok(seen[1].signal);
  assert.equal(seen[1].cache, "no-store");
});

test("a hung release request is aborted and the next request can succeed", async () => {
  const { createReleaseHttp } = await import("./release-http");
  let calls = 0;
  const request = createReleaseHttp(async (_, init) => {
    if (++calls === 2) return new Response("new value");
    return new Promise<Response>((_, reject) => init?.signal?.addEventListener("abort", () => reject(init.signal?.reason)));
  }, { regularMs: 10, documentMs: 40 });
  // A referenced timer keeps Node alive while AbortSignal.timeout fires.
  const keepAlive = setTimeout(() => {}, 1000);
  try {
    await assert.rejects(withFreshReleaseFetch(() => request("https://example.test/data")));
    assert.equal(await (await withFreshReleaseFetch(() => request("https://example.test/data"))).text(), "new value");
  } finally { clearTimeout(keepAlive); }
});

test("publication downloads get a longer budget and cancellation still propagates", async () => {
  const { createReleaseHttp } = await import("./release-http");
  const request = createReleaseHttp(async (_, init) => {
    await new Promise<void>((resolve, reject) => {
      const timer = setTimeout(resolve, 20);
      init?.signal?.addEventListener("abort", () => { clearTimeout(timer); reject(init.signal?.reason); });
    });
    return new Response("workbook");
  }, { regularMs: 5, documentMs: 100 });
  assert.equal(await (await withFreshReleaseFetch(() => request("https://example.test/data.xlsx"))).text(), "workbook");
  const controller = new AbortController();
  const pending = withFreshReleaseFetch(() => request("https://example.test/data.pdf", { signal: controller.signal }));
  controller.abort();
  await assert.rejects(pending);
});

test("pipeline context cancellation reaches requests even without an explicit signal", async () => {
  const { createReleaseHttp } = await import("./release-http");
  const controller = new AbortController();
  const request = createReleaseHttp(async (_, init) => new Promise<Response>((_, reject) => {
    init?.signal?.addEventListener("abort", () => reject(Error("cancelled")));
  }));
  const pending = withFreshReleaseFetch(() => request("https://example.test/data"), { signal: controller.signal });
  controller.abort();
  await assert.rejects(pending, /cancelled/);
});
