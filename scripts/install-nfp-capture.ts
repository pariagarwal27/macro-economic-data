import { initializeNfpCapture } from "../src/ingest/nfp-capture";
import { executeSql } from "../src/db";

async function main() {
  await initializeNfpCapture();
  const result = await executeSql("SELECT count(*) AS snapshots FROM nfp_consensus_capture");
  console.log("NFP consensus capture installed.", result.rows[0]);
}
main().catch(error => { console.error(error); process.exitCode = 1; });
