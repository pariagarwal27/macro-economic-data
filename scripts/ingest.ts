// Keep CLI and application ingestion on the same publication-safe pipeline.
import { runIngest } from "../src/ingest/pipeline";
export * from "../src/ingest/pipeline";

const mode = process.argv[2];
const metricsFlagIndex = process.argv.indexOf("--metrics");
const metricsEqualsArg = process.argv.find((arg) => arg.startsWith("--metrics="));
const metricsArg = metricsEqualsArg
  ? metricsEqualsArg.slice("--metrics=".length)
  : metricsFlagIndex >= 0
    ? process.argv[metricsFlagIndex + 1]
    : undefined;

if ((metricsFlagIndex >= 0 || metricsEqualsArg) && !metricsArg) {
  console.error("\n=== INGEST FAILED ===");
  console.error("--metrics requires a comma-separated list of metric IDs");
  process.exitCode = 1;
} else if (mode === "backfill" || mode === "refresh") {
  const metricIds = metricsArg
    ? metricsArg
        .split(",")
        .map((id) => id.trim())
        .filter(Boolean)
    : undefined;

  runIngest(mode, metricIds?.length ? { metricIds } : undefined)
    .then((summary) => {
      console.log("\n=== INGEST COMPLETE ===");
      console.log(JSON.stringify(summary, null, 2));
    })
    .catch((err) => {
      console.error("\n=== INGEST FAILED ===");
      console.error(err);
      process.exitCode = 1;
    });
}
