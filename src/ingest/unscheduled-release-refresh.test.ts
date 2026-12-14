import assert from "node:assert/strict";
import test from "node:test";

test("unscheduled sources are checked every minute without overlapping fetches or delaying timed releases", async () => {
  const { createUnscheduledReleaseRefresh } = await import("./unscheduled-release-refresh");
  const saved: string[] = [];
  let reads = 0;
  let finish!: () => void;
  const gate = new Promise<void>(resolve => { finish = resolve; });
  const poll = createUnscheduledReleaseRefresh({
    metricIds: async () => ["us-atlanta-wage", "uk-undated-survey"],
    fetchLatest: async id => {
      reads++;
      if (id.startsWith("us-")) await gate;
      return { periodDate: "2026-11-01", value: 3.9 };
    },
    persist: async id => { saved.push(id); return { updated: true }; },
  });
  const running = poll(1000);
  await new Promise(resolve => setTimeout(resolve, 0));
  await poll(2000);
  assert.equal(reads, 2);
  assert.deepEqual(saved, ["uk-undated-survey"]);
  await poll(61000);
  assert.equal(reads, 3, "a slow US response does not stop the next UK publication check");
  finish();
  await running;
  await poll(62000);
  assert.equal(reads, 4, "only the now-finished US stream can run again");
});

test("one unavailable source does not prevent other unscheduled sources from updating", async () => {
  const { createUnscheduledReleaseRefresh } = await import("./unscheduled-release-refresh");
  const saved: string[] = [];
  const poll = createUnscheduledReleaseRefresh({
    metricIds: async () => ["failed", "ready"],
    fetchLatest: async id => { if (id === "failed") throw Error("provider unavailable"); return { periodDate: "2026-11-01", value: 1 }; },
    persist: async id => { saved.push(id); return { updated: true }; },
  });
  const result = await poll(1000);
  assert.deepEqual(saved, ["ready"]);
  assert.equal(result?.failures.length, 1);
});
