import { createClient } from "@libsql/client";
import { readFileSync } from "node:fs";
import { parseOnsCsv } from "../src/ingest/ons-csv";

const specs = [
  ["uk-awe-regular-yoy", "regular-pay", "KAI9", 307],
  ["uk-awe-total-yoy", "total-pay", "KAC3", 307],
  ["uk-vacancies", "vacancies", "AP2Y", 305],
] as const;
async function main() {
  const client = createClient({url:`file:${process.cwd().replaceAll("\\", "/")}/data/macro.db`});
  const statements: Parameters<typeof client.batch>[0] = [];
  try {
    for (const [id, file, code, count] of specs) {
      const csv = readFileSync(`data/ons-${file}-november-2026.csv`, "utf8");
      if (!csv.includes('"Release date","17-11-2026"') || !csv.includes(`"CDID","${code}"`)) throw new Error(`Unexpected source for ${id}`);
      const points = parseOnsCsv(csv, true);
      if (points.length !== count || points.at(-1)?.date !== "2026-09-01" || new Set(points.map(p => p.date)).size !== count) throw new Error(`Unexpected history for ${id}`);
      const current = await client.execute({sql:"SELECT MAX(date) AS latest FROM observations WHERE metric_id=?",args:[id]});
      if (String(current.rows[0]?.latest ?? "") > "2026-09-01") throw new Error(`Newer data exists for ${id}`);
      statements.push({sql:"DELETE FROM observations WHERE metric_id=?",args:[id]});
      for (const p of points) statements.push({sql:"INSERT INTO observations (metric_id,date,value,raw_value,released_at,vintage_date,is_latest) VALUES (?,?,?,?,?,?,1)",args:[id,p.date,p.value,p.value,"2026-11-17T07:00:00.000Z","2026-11-17"]});
      statements.push({sql:"UPDATE metrics SET earliest_available=?,observation_count=?,last_ingested_at=? WHERE id=?",args:[points[0].date,points.length,"2026-11-17T07:00:00.000Z",id]});
      const last=points.at(-1)!, prior=points.at(-2)!;
      statements.push({sql:"UPDATE releases SET value=?,prior_period_value=?,prior_period_date=?,change_vs_prior_period=? WHERE metric_id=? AND period_date=?",args:[last.value,prior.value,prior.date,Number((last.value-prior.value).toFixed(4)),id,last.date]});
    }
    await client.batch(statements,"write");
    for (const [id] of specs) console.log(id, JSON.stringify((await client.execute({sql:"SELECT date,value FROM observations WHERE metric_id=? ORDER BY date DESC LIMIT 2",args:[id]})).rows));
  } finally { client.close(); }
}
main().catch(error => {console.error(error); process.exitCode=1;});
