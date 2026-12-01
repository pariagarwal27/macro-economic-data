import {createClient} from "@libsql/client";
import {applyTransform} from "../src/ingest/transforms";
import {payeMonthlyChanges} from "../src/ingest/ons-paye-rti";
async function main() {
 const db=createClient({url:`file:${process.cwd().replaceAll("\\","/")}/data/macro.db`});
 try {
  const metadata=await db.execute({sql:"SELECT last_ingested_at FROM metrics WHERE id=?",args:["uk-payrolled-employees-level"]});
  if(String(metadata.rows[0]?.last_ingested_at??"") < "2026-11-17T07:00") throw new Error("PAYE source has not been refreshed to November");
  const result=await db.execute({sql:"SELECT date,value FROM observations WHERE metric_id=? ORDER BY date",args:["uk-payrolled-employees-level"]});
  const levels=result.rows.map(r=>({date:String(r.date),value:Number(r.value)}));
  if(levels.at(-1)?.date !== "2026-10-01" || levels.length < 100) throw new Error("Unexpected PAYE source history");
  const series = [
   ["uk-employment-change",payeMonthlyChanges(levels).map(p=>({...p,rawValue:p.value}))],
   ["uk-payrolled-employees-annual-change",applyTransform(levels,"pct_change_yoy").map(p=>({...p,value:Number(p.value.toFixed(4))}))],
  ] as const;
  const now=new Date().toISOString(), stmts:Parameters<typeof db.batch>[0]=[];
  for (const [id,points] of series) {
   stmts.push({sql:"DELETE FROM observations WHERE metric_id=?",args:[id]});
   for(const p of points) stmts.push({sql:"INSERT INTO observations(metric_id,date,value,raw_value,released_at,vintage_date,is_latest) VALUES(?,?,?,?,?,?,1)",args:[id,p.date,p.value,p.rawValue,now,now.slice(0,10)]});
   stmts.push({sql:"UPDATE metrics SET earliest_available=?,observation_count=?,last_ingested_at=? WHERE id=?",args:[points[0].date,points.length,now,id]});
   const last=points.at(-1)!, prior=points.at(-2)!;
   stmts.push({sql:"INSERT INTO releases(metric_id,period_date,released_at,value,prior_period_value,prior_period_date,change_vs_prior_period,supporting_doc_url,notes) VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(metric_id,period_date,released_at) DO UPDATE SET value=excluded.value,prior_period_value=excluded.prior_period_value,prior_period_date=excluded.prior_period_date,change_vs_prior_period=excluded.change_vs_prior_period",args:[id,last.date,"2026-11-17T07:00:00.000Z",last.value,prior.value,prior.date,Number((last.value-prior.value).toFixed(4)),"https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/earningsandworkinghours/bulletins/earningsandemploymentfrompayasyouearnrealtimeinformationuk/november2026","Calculated from ONS PAYE levels"]});
  }
  await db.batch(stmts,"write");
  for (const [id] of series) console.log(id, JSON.stringify((await db.execute({sql:"SELECT date,value FROM observations WHERE metric_id=? ORDER BY date DESC LIMIT 2",args:[id]})).rows));
 } finally {db.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1});
