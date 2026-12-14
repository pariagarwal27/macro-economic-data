import assert from "node:assert/strict";
import test from "node:test";

test("only one worker owns ingestion and standby can take over after it stops", async () => {
  const { acquireReleaseWorkerLease } = await import("./release-worker-lease");
  const owner = await acquireReleaseWorkerLease("test", 0);
  assert.ok(owner);
  const port = owner.port;
  assert.equal(await acquireReleaseWorkerLease("test", port), null);
  await owner.close();
  const replacement = await acquireReleaseWorkerLease("test", port);
  assert.ok(replacement);
  await replacement.close();
});
