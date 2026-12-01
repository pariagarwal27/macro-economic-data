import { loadEnvConfig } from "@next/env";

loadEnvConfig(process.cwd());

const metricIds = ["uk-retail-food-stores", "uk-retail-automotive-fuel"];

async function main() {
  if (process.env.DATABASE_URL && !process.env.DATABASE_URL.startsWith("file:")) {
    throw new Error("This targeted UK retail refresh is limited to a local dashboard database.");
  }

  const { runIngest } = await import("../src/ingest/pipeline");
  const result = await runIngest("backfill", { metricIds });
  console.log("UK_RETAIL_COMPONENTS_RESULT", JSON.stringify({
    metricsProcessed: result.metricsProcessed,
    observationsUpserted: result.observationsUpserted,
    failures: result.failures,
  }));
  if (result.failures.length) process.exitCode = 1;
}

main().catch(error => {
  console.error(error instanceof Error ? error.message : String(error));
  process.exitCode = 1;
});
