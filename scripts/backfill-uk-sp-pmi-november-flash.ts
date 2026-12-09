import { getClient } from "../src/db";
import { persistRelease } from "../src/ingest/db-writer";
import { fetchOfficialPmi } from "../src/ingest/pmi-official";

const periodDate = "2026-11-01";
const scheduledAt = "2026-11-23T09:30:00Z";
const ids = ["uk-sp-global-services-pmi", "uk-sp-global-composite-pmi"];

async function main() {
  if (process.env.DATABASE_URL) throw new Error("This repair is limited to the local workspace database.");
  for (const metricId of ids) {
    const reading = await fetchOfficialPmi(metricId, undefined, periodDate, true, scheduledAt);
    if (!reading || reading.periodDate !== periodDate || reading.releaseStage !== "flash" ||
        !reading.releasedAt || Date.parse(reading.releasedAt) > Date.now()) {
      throw new Error(`Verified November flash PMI is unavailable for ${metricId}`);
    }
    const result = await persistRelease({
      metricId,
      periodDate,
      value: reading.value,
      rawValue: reading.rawValue,
      releasedAt: reading.releasedAt,
      vintageDate: reading.releasedAt.slice(0, 10),
      releaseStage: "flash",
      notes: reading.note,
    });
    console.log(JSON.stringify({ metricId, value: reading.value, releasedAt: reading.releasedAt, updated: result.updated }));
  }
  getClient().close();
}

main().catch(error => {
  console.error(error);
  getClient().close();
  process.exitCode = 1;
});
