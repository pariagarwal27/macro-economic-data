import { fetchOfficialPmi } from "./pmi-official";
import { getSourceConfig } from "./source-registry";
import { fetchLsegLatest } from "./adapters/lseg";
import { fetchPhiladelphiaLatest } from "./philadelphia";
import { fetchOfficialLatestFromPipeline } from "./pipeline";
import { fetchIsmEmploymentIndex, fetchIsmManufacturingNewOrders } from "./ism-employment";
import { withFreshReleaseFetch } from "./release-fetch-context.js";

type OfficialReleaseResult = {
  periodDate: string;
  value: number;
  rawValue?: string | number | null;
  releasedAt?: string;
  supportingDocUrl?: string;
  releaseStage?: string;
  note?: string | null;
  history?: Array<{ date: string; value: number }>;
};

export async function fetchMetricFromOfficialSource(
  metricId: string,
  signal?: AbortSignal,
  pmiRelease?: { expectedPeriod?: string; flash: boolean; scheduledAt?: string },
): Promise<OfficialReleaseResult | null> {
  return withFreshReleaseFetch(() => fetchMetricFromOfficialSourceUncached(metricId, signal, pmiRelease), {
    scheduledAt: pmiRelease?.scheduledAt, expectedPeriodDate: pmiRelease?.expectedPeriod, signal,
  });
}

async function fetchMetricFromOfficialSourceUncached(
  metricId: string,
  signal?: AbortSignal,
  pmiRelease?: { expectedPeriod?: string; flash: boolean; scheduledAt?: string },
): Promise<OfficialReleaseResult | null> {
  const config = getSourceConfig(metricId);
  if (!config) throw new Error(`No source registry entry for ${metricId}`);

  let result: OfficialReleaseResult | null;
  switch (config.adapter) {
    case "pmi":
      result = await fetchOfficialPmi(metricId, signal, pmiRelease?.expectedPeriod, pmiRelease?.flash, pmiRelease?.scheduledAt);
      break;
    case "lseg":
      result = await fetchLsegLatest(config.sourceId, signal);
      break;
    case "philadelphia":
      result = await fetchPhiladelphiaLatest(config.sourceId, signal);
      break;
    case "ism":
      result = metricId === "us-ism-manufacturing-new-orders"
        ? await fetchIsmManufacturingNewOrders(signal)
        : await fetchIsmEmploymentIndex(config.sourceId as "manufacturing" | "services", signal);
      break;
    case "pipeline":
      result = await fetchOfficialLatestFromPipeline(metricId);
      break;
    default:
      throw new Error(`Unsupported adapter ${config.adapter} for ${metricId}`);
  }
  return result ? { ...result, releasedAt: result.releasedAt } : null;
}
