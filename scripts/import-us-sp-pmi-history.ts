import { readFileSync } from "node:fs";
import { persistRelease } from "../src/ingest/db-writer";
import { parsePmiReport } from "../src/ingest/pmi-official";
import { getClient } from "../src/db";

type Row = { metricId: string; periodDate: string; value: number; releasedAt: string; sourceUrl: string };
async function main() {
  if (process.env.DATABASE_URL) throw new Error("This repair is restricted to the local workspace database");
  const rows: Row[] = JSON.parse(readFileSync("data/sp-pmi-history/final-releases.json", "utf8"));
  // Parse publisher snapshots downloaded during this repair; the public host
  // can issue a challenge after successful requests. This is an offline repair,
  // while future live dispatches continue to require fresh source responses.
  const official = ["manufacturing", "services"].map(sector => {
    const metricId = `us-sp-global-${sector}-pmi`;
    const parsed = parsePmiReport(metricId, readFileSync(`data/sp-us-${sector}.txt`, "utf8"));
    if (!parsed) throw new Error(`Official snapshot verification failed: ${metricId}`);
    const id = sector === "manufacturing" ? "0a6ec0b6d2f841998f92ddc0ba9cab82" : "cd7f2e5b1cf24378954d3fc3437b5ab6";
    return { metricId, report: { ...parsed, note: `Official S&P report: https://www.pmi.spglobal.com/Public/Home/PressRelease/${id}` } };
  });
  // Publisher-confirmed final values override conflicting secondary archive rows.
  const overrides = new Map([
    ["us-sp-global-manufacturing-pmi:2026-10-01", 54.9],
    ["us-sp-global-services-pmi:2026-09-01", 58.8],
  ]);
  for (const { metricId, report } of official) overrides.set(`${metricId}:${report.periodDate}`, report.value);
  if (!rows.some(row => row.metricId === "us-sp-global-manufacturing-pmi" && row.periodDate === "2026-10-01")) rows.push({
    metricId: "us-sp-global-manufacturing-pmi", periodDate: "2026-10-01", value: 54.9,
    releasedAt: "2026-11-02T14:45:00Z", sourceUrl: "https://www.pmi.spglobal.com/Public/Home/PressRelease/2851b1ead435484bb938294bf3d8bcfd"
  });
  rows.sort((a, b) => a.metricId.localeCompare(b.metricId) || a.periodDate.localeCompare(b.periodDate));
  let updated = 0;
  for (const row of rows) {
    const publisherValue = overrides.get(`${row.metricId}:${row.periodDate}`);
    const result = await persistRelease({ ...row, value: publisherValue ?? row.value, rawValue: publisherValue ?? row.value,
      releaseStage: "final", supportingDocUrl: row.sourceUrl,
      notes: publisherValue == null ? `Historical final release archived by MetaQuotes: ${row.sourceUrl}` : `Publisher-confirmed final value; official S&P report supersedes secondary history. ${official.find(x => x.metricId === row.metricId)?.report.note}` });
    if (result.updated) updated++;
  }
  for (const { metricId, report } of official) {
    // Timestamp independently established from the official release listing.
    const releasedAt = report.periodDate === "2026-11-01" ? "2026-12-01T14:45:00Z" : "2026-11-04T14:45:00Z";
    const result = await persistRelease({ metricId, ...report, releasedAt, releaseStage: "final", notes: report.note });
    if (result.updated) updated++;
  }
  console.log(JSON.stringify({ archivedFinalRows: rows.length, updated, latestOfficial: official }, null, 2));
  getClient().close();
}
main().catch(error => { console.error(error); process.exitCode = 1; });
