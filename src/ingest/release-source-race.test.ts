import assert from "node:assert/strict";
import test from "node:test";

test("a fast fresh publication wins over slow or stale official endpoints", async () => {
  const { raceFreshRelease } = await import("./release-source-race");
  let cancelled = false;
  const result = await raceFreshRelease([
    async signal => new Promise<{ periodDate: string; value: number }>((_, reject) => signal.addEventListener("abort", () => { cancelled = true; reject(Error("aborted")); })),
    async () => ({ periodDate: "2026-10-01", value: 3.7 }),
    async () => ({ periodDate: "2026-11-01", value: 3.6 }),
  ], value => value.periodDate === "2026-11-01");
  assert.equal(result?.value, 3.6);
  assert.equal(cancelled, true);
});

test("an unavailable endpoint cannot hide a valid publication from another endpoint", async () => {
  const { raceFreshRelease } = await import("./release-source-race");
  const result = await raceFreshRelease([
    async () => { throw Error("source unavailable"); },
    async () => ({ value: 0 }),
  ], () => true);
  assert.equal(result?.value, 0);
  assert.equal(await raceFreshRelease([async () => null], () => true), null);
});
