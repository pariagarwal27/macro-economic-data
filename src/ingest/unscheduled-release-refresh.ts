import type { fetchMetricFromOfficialSource } from "./source-adapter";

type Latest = NonNullable<Awaited<ReturnType<typeof fetchMetricFromOfficialSource>>>;
type Dependencies = {
  metricIds: () => Promise<string[]>;
  fetchLatest: (id: string) => Promise<Latest | null>;
  persist: (id: string, result: Latest) => Promise<{ updated: boolean }>;
};

/** Publication discovery when the publisher has supplied no future release date.
 * Timed releases keep their separate, faster dispatch path. */
export function createUnscheduledReleaseRefresh(dependencies: Dependencies) {
  const running = new Set<string>();
  const nextAttemptAt = new Map<string, number>();
  let ids: string[] = [];
  let nextDiscoveryAt = 0;
  let discovery: Promise<void> | null = null;
  return async (now = Date.now()) => {
    if (now >= nextDiscoveryAt && !discovery) {
      nextDiscoveryAt = now + 60_000;
      discovery = dependencies.metricIds().then(result => { ids = [...new Set(result)]; })
        .finally(() => { discovery = null; });
    }
    if (discovery) await discovery;
    const eligible = ids.filter(id => !running.has(id) && now >= (nextAttemptAt.get(id) ?? 0));
    if (!eligible.length) return;
    for (const id of eligible) {
      running.add(id);
      nextAttemptAt.set(id, now + 60_000);
    }
    const failures: Array<{ metricId: string; error: string }> = [];
    let updated = 0;
    await Promise.all(eligible.map(async metricId => {
      try {
        const result = await dependencies.fetchLatest(metricId);
        if (result && (await dependencies.persist(metricId, result)).updated) updated++;
      } catch (error) {
        failures.push({ metricId, error: error instanceof Error ? error.message : String(error) });
      } finally { running.delete(metricId); }
    }));
    return { checked: eligible.length, updated, failures };
  };
}
