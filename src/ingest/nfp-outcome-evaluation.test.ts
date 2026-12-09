import assert from 'node:assert/strict';
import test from 'node:test';
import {createClient} from '@libsql/client';
import {recordOfficialNfpOutcome} from './nfp-outcome-evaluation';

test('official outcome scores only the last real pre-release call and preserves the first outcome',async()=>{
 const db=createClient({url:':memory:'});
 try{
  await db.execute(`CREATE TABLE nfp_updated_runs(id INTEGER PRIMARY KEY,model_id TEXT,target_month TEXT,release_at TEXT,
   created_at TEXT,direction_call TEXT,consensus_value REAL,inputs_json TEXT)`);
  for(const [id,time,direction,estimate] of [[1,'12:00:00','beat',115],[2,'13:00:00','beat',114.402],[3,'14:00:00','miss',-6]] as const)
   await db.execute({sql:'INSERT INTO nfp_updated_runs VALUES (?,?,?,?,?,?,?,?)',args:[id,'model','2020-11','2020-12-04T13:30:00Z',
    '2020-12-04T'+time+'Z',direction,92,JSON.stringify({numericEstimate:{estimateK:estimate},features:{adp_current_change:76}})]});
  const names=['Mining and logging','Construction','Manufacturing','Trade, transportation, and utilities','Information',
   'Financial activities','Professional and business services','Private education and health services','Leisure and hospitality','Other services','Government'];
  const body=(value:number)=>'2020 M11 Results\nTable B-1. Employees on nonfarm payrolls\n[In thousands]\nSeasonally adjusted\n'+
   names.map(n=>n+' | 1 | 2 | 3 | 4 | '+(n==='Government'?value:0)).join('\n')+'\nTotal nonfarm | 1 | 2 | 3 | 4 | '+value;
  const url='https://www.bls.gov/news.release/archives/empsit_12042020.htm';
  const recorded=await recordOfficialNfpOutcome(url,body(-6),new Date().toISOString(),db);
  assert.equal(recorded.recorded,1);
  const first=(await db.execute('SELECT * FROM nfp_forecast_evaluations')).rows[0];
  assert.equal(first.forecast_run_id,2);assert.equal(first.actual_k,-6);assert.equal(first.direction_correct,0);
  assert.ok(Math.abs(Number(first.numeric_abs_error_k)-120.402)<1e-9);assert.equal(first.consensus_abs_error_k,98);
  assert.equal((await recordOfficialNfpOutcome(url,body(1),new Date().toISOString(),db)).recorded,0);
  assert.equal((await db.execute('SELECT actual_k FROM nfp_forecast_evaluations')).rows[0].actual_k,-6);
  await assert.rejects(recordOfficialNfpOutcome('https://example.com/empsit_12042020.htm',body(-6),new Date().toISOString(),db));
 }finally{db.close();}
});
