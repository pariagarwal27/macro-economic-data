import { createClient } from "@libsql/client";
import { readFileSync } from "node:fs";
import { parsePayeEmploymentChart } from "../src/ingest/ons-paye-rti";

// Snapshot of ONS's chart accompanying the 20 October 2026 release.
const points = parsePayeEmploymentChart(readFileSync("data/ons-paye-october-2026.csv", "utf8"));
if (points.length !== 147 || points.at(-1)?.date !== "2026-09-01") throw new Error("Unexpected ONS snapshot");
const levels = new Map(points.map(p => [p.date, p.value]));
const annual = points.flatMap(p => {
  const yearAgo = `${Number(p.date.slice(0, 4)) - 1}${p.date.slice(4)}`;
  const prior = levels.get(yearAgo);
  return prior === undefined ? [] : [{date: p.date, value: Number(((p.value - prior) / prior * 100).toFixed(4)), rawValue: p.value}];
});
const client = createClient({url: `file:${process.cwd().replaceAll("\\", "/")}/data/macro.db`});
const release = "2026-10-20T06:00:00.000Z";
const source = "https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/bulletins/earningsandemploymentfrompayasyouearnrealtimeinformationuk/october2026";
async function main() {
try {
  const stmts: Parameters<typeof client.batch>[0] = [];
  for (const [id, data] of [["uk-payrolled-employees-level", points.map(p => ({...p, rawValue:p.value}))], ["uk-payrolled-employees-annual-change", annual]] as const) {
    const latest = await client.execute({sql:"SELECT MAX(date) AS latest FROM observations WHERE metric_id = ?", args:[id]});
    if (latest.rows[0]?.latest && String(latest.rows[0].latest) > "2026-09-01") throw new Error(`${id} contains newer data; refusing to replace`);
    stmts.push({sql:"DELETE FROM observations WHERE metric_id = ?", args:[id]});
    for (const p of data) stmts.push({sql:"INSERT INTO observations (metric_id,date,value,raw_value,released_at,vintage_date,is_latest) VALUES (?,?,?,?,?,?,1)",args:[id,p.date,p.value,p.rawValue,release,"2026-10-20"]});
    stmts.push({sql:"UPDATE metrics SET earliest_available=?, observation_count=?, last_ingested_at=? WHERE id=?",args:[data[0].date,data.length,release,id]});
    const last = data.at(-1)!; const prior = data.at(-2)!;
    stmts.push({sql:"UPDATE releases SET value=?,prior_period_value=?,prior_period_date=?,change_vs_prior_period=?,supporting_doc_url=?,notes=? WHERE metric_id=? AND period_date=?",args:[last.value,prior.value,prior.date,Number((last.value-prior.value).toFixed(4)),source,"ONS October 2026 revised series",id,last.date]});
    if (id === "uk-payrolled-employees-annual-change") stmts.push({sql:"UPDATE releases SET released_at=? WHERE metric_id=? AND period_date=? AND released_at>?", args:[release,id,last.date,release]});
  }
  await client.batch(stmts,"write");
  for (const id of ["uk-payrolled-employees-level","uk-payrolled-employees-annual-change"]) {
    const r=await client.execute({sql:"SELECT date,value FROM observations WHERE metric_id=? ORDER BY date DESC LIMIT 3",args:[id]});
    console.log(id, JSON.stringify(r.rows));
  }
} finally { client.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
