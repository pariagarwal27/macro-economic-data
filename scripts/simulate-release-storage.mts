import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

// Refuse to run against the application database. This file is created by a SQLite backup.
const isolated = path.resolve('data/reports/release-simulation/isolated.db');
if (!fs.existsSync(isolated)) throw new Error('Create isolated.db using SQLite backup first');
process.env.DATABASE_URL = pathToFileURL(isolated).href;
delete process.env.DATABASE_AUTH_TOKEN;
const { getClient } = await import('../src/db/index.ts');
const { persistRelease } = await import('../src/ingest/db-writer.ts');
const { persistPublishedRevisions } = await import('../src/ingest/published-revisions.ts');
const { processFetchedRelease } = await import('../src/ingest/release-processor.ts');
const { getSeriesHistory } = await import('../src/data/dashboard.ts');
const db = getClient();
type MetricHistoryPayload = {
  history: Array<{ date: string; value: number }>;
  periodHistory: Array<{ period: string; firstRelease: number | null; revision1: number | null; finalRevision: number | null }>;
  revisions: Array<{ period: string; value: number }>;
};
const results: Array<{name:string; passed:boolean; detail?:string}> = [];
async function check(name:string, fn:()=>Promise<void>) {
  try { await fn(); results.push({name,passed:true}); }
  catch(e) { results.push({name,passed:false,detail:String(e)}); }
}
async function summary(id:string, period:string) {
  return (await db.execute({sql:'SELECT * FROM metric_period_values WHERE metric_id=? AND reference_period=?',args:[id,period]})).rows[0];
}
async function release(id:string,period:string,value:number,day:string,extra={}) {
  return persistRelease({metricId:id,periodDate:period,value,releasedAt:day+'T12:30:00Z',...extra});
}
for (const id of ['us-nfp','uk-unemployment','ea-gdp-qoq']) {
  for(let n=0;n<=3;n++) {
    const period=`2090-0${n+1}-01`;
    await check(`${id}: ${n} revisions; values, dates, period, ledger, dashboard`,async()=>{
      await release(id,period,100,'2090-05-05',{expectedValue:99});
      for(let j=1;j<=n;j++) await release(id,period,100+j,`2090-0${5+j}-05`);
      const row=await summary(id,period);
      assert.equal(row.reference_period,period);
      assert.equal(row.consensus_value,99);
      assert.equal(row.first_release_value,100);
      assert.equal(row.first_release_at,'2090-05-05T12:30:00Z');
      assert.equal(row.revision_1_value,n?101:100);
      assert.equal(row.revision_1_at,n?'2090-06-05T12:30:00Z':null);
      assert.equal(row.final_revision_value,100+n);
      assert.equal(row.revised_released_at,`2090-0${5+n}-05T12:30:00Z`);
      const ledger=await db.execute({sql:'SELECT value,reference_period FROM metric_release_vintages WHERE metric_id=? AND reference_period=? ORDER BY vintage_at',args:[id,period]});
      assert.deepEqual(ledger.rows.map(r=>r.value),Array.from({length:n+1},(_,i)=>100+i));
      assert(ledger.rows.every(r=>r.reference_period===period));
      const history=await getSeriesHistory(id,5000);
      assert.equal(history?.history.find(r=>r.date===period)?.value,100+n);
    });
  }
}
const id='us-nfp';
await check('duplicate fetch is idempotent',async()=>{
  const before=await db.execute("SELECT count(*) n FROM releases");
  const result=await release(id,'2090-04-01',103,'2090-08-05');
  assert.equal(result.updated,false);
  assert.equal((await db.execute('SELECT count(*) n FROM releases')).rows[0].n,before.rows[0].n);
});
await check('revision can return to original value without losing revision 1',async()=>{
  const p='2091-01-01';await release(id,p,100,'2091-02-05');await release(id,p,101,'2091-03-05');await release(id,p,100,'2091-04-05');
  const s=await summary(id,p);assert.deepEqual([s.first_release_value,s.revision_1_value,s.final_revision_value],[100,101,100]);
});
await check('new month and prior month revision stay in separate rows',async()=>{
  await release(id,'2092-01-01',10,'2092-02-05');await release(id,'2092-02-01',20,'2092-03-05');
  await persistPublishedRevisions(id,[{date:'2092-01-01',value:11}],'2092-03-05T13:00:00Z');
  assert.equal((await summary(id,'2092-01-01')).final_revision_value,11);
  assert.equal((await summary(id,'2092-02-01')).final_revision_value,20);
});
await check('historical snapshot does not invent first release',async()=>{
  const p='2093-01-01';await persistPublishedRevisions(id,[{date:p,value:50}],'2093-03-01T12:00:00Z');
  const s=await summary(id,p);assert.equal(s.first_release_value,null);assert.equal(s.final_revision_value,50);
});
await check('older historical snapshot cannot overwrite newer value',async()=>{
  const p='2093-02-01';await release(id,p,50,'2093-03-05');await persistPublishedRevisions(id,[{date:p,value:51}],'2093-04-05T12:00:00Z');
  await persistPublishedRevisions(id,[{date:p,value:40}],'2093-03-06T12:00:00Z');assert.equal((await summary(id,p)).final_revision_value,51);
});
await check('older scheduled release cannot overwrite newer revision',async()=>{
  const p='2093-03-01';await release(id,p,50,'2093-04-05');await release(id,p,52,'2093-06-05');await release(id,p,51,'2093-05-05');
  assert.equal((await summary(id,p)).final_revision_value,52);
});
await check('malformed snapshot is rejected before any rows are written',async()=>{
  await assert.rejects(persistPublishedRevisions(id,[{date:'2098-01-01',value:10},{date:'2098-02-31',value:12}],'2098-03-05T12:00:00Z'));
  assert.equal(await summary(id,'2098-01-01'),undefined);
});
await check('empty historical snapshot is a no-op',async()=>{
  assert.equal(await persistPublishedRevisions(id,[],'2094-01-01T12:00:00Z'),0);
});
await check('zero and negative values are retained',async()=>{
  const p='2094-01-01';await release(id,p,0,'2094-02-05');await release(id,p,-1,'2094-03-05');
  const s=await summary(id,p);assert.deepEqual([s.first_release_value,s.revision_1_value,s.final_revision_value],[0,-1,-1]);
});
await check('first release and revisions are rounded once to 1dp',async()=>{
  const p='2094-02-01';await release(id,p,0.349,'2094-03-05');await release(id,p,0.451,'2094-04-05');
  const s=await summary(id,p);assert.deepEqual([s.first_release_value,s.revision_1_value,s.final_revision_value],[0.3,0.5,0.5]);
});
await check('NaN fetched value is rejected before saving',async()=>{
  await assert.rejects(processFetchedRelease({metricId:id,result:{periodDate:'2094-03-01',value:NaN}}));assert.equal(await summary(id,'2094-03-01'),undefined);
});
await check('wrong expected period is rejected before saving',async()=>{
  const r=await processFetchedRelease({metricId:id,expectedPeriodDate:'2094-04-01',result:{periodDate:'2094-03-01',value:20}});
  assert.equal(r.updated,false);assert.equal(await summary(id,'2094-03-01'),undefined);
});
await check('invalid calendar date is rejected before saving',async()=>{
  await assert.rejects(processFetchedRelease({metricId:id,result:{periodDate:'2094-02-31',value:20}}));
});
await check('same displayed value refresh preserves final value and revision 1',async()=>{
  const p='2094-05-01';await release(id,p,0.31,'2094-06-05');await persistPublishedRevisions(id,[{date:p,value:0.34}],'2094-07-05T12:00:00Z');
  const s=await summary(id,p);assert.equal(s.final_revision_value,0.3);assert.equal(s.revision_1_value,0.3);
});
await check('transaction rollback leaves no partial period row',async()=>{
  const tx=await db.transaction('write');try{await tx.execute("INSERT INTO metric_period_values(metric_id,reference_period,final_revision_value) VALUES('us-nfp','2095-01-01',12)");await tx.rollback();}finally{tx.close();}
  assert.equal(await summary(id,'2095-01-01'),undefined);
});
await check('single latest observation per metric-period',async()=>{
  assert.equal((await db.execute('SELECT count(*) n FROM (SELECT metric_id,date FROM observations WHERE is_latest=1 GROUP BY metric_id,date HAVING count(*)>1)')).rows[0].n,0);
});
await check('database integrity and foreign keys',async()=>{
  assert.equal((await db.execute('PRAGMA integrity_check')).rows[0].integrity_check,'ok');assert.equal((await db.execute('PRAGMA foreign_key_check')).rows.length,0);
});
await check('HTTP metric endpoint returns final display value and separate release stages',async()=>{
  const { GET }=await import('../src/app/api/metrics/[id]/route.ts');
  const { NextRequest }=await import('next/server');
  const response=await GET(new NextRequest('http://localhost/api/metrics/us-nfp?limit=5000&releaseHistory=1&revisionPeriod=2090-04-01'),{params:Promise.resolve({id})});
  assert.equal(response.status,200);
  const payload=await response.json() as MetricHistoryPayload;
  assert.equal(payload.history.find(r=>r.date==='2090-04-01')?.value,103);
  const stages=payload.periodHistory.find(r=>r.period==='2090-04-01');
  assert.ok(stages);
  assert.deepEqual([stages.firstRelease,stages.revision1,stages.finalRevision],[100,101,103]);
  assert.deepEqual(payload.revisions.map(r=>r.value),[100,101,102,103]);
  assert(payload.revisions.every(r=>r.period==='2090-04-01'));
});
await check('overlapping duplicate release writers succeed idempotently',async()=>{
  const outcomes=await Promise.allSettled([release(id,'2096-01-01',20,'2096-02-05'),release(id,'2096-01-01',20,'2096-02-05')]);
  assert(outcomes.every(r=>r.status==='fulfilled'),'An overlapping writer failed: '+outcomes.map(r=>r.status==='rejected'?String(r.reason):r.value.reason).join('; '));
  const rows=await db.execute({sql:'SELECT count(*) n FROM releases WHERE metric_id=? AND period_date=?',args:[id,'2096-01-01']});
  assert.equal(rows.rows[0].n,1);
});
const report={testedAt:new Date().toISOString(),database:isolated,passed:results.filter(r=>r.passed).length,failed:results.filter(r=>!r.passed).length,results};
fs.writeFileSync(path.resolve('data/reports/release-simulation/results.json'),JSON.stringify(report,null,2));
for(const r of results) console.log(`${r.passed?'PASS':'FAIL'} ${r.name}${r.detail?'\n  '+r.detail:''}`);
console.log(`TOTAL: ${report.passed} passed, ${report.failed} failed`);
db.close();
process.exitCode=report.failed?1:0;
