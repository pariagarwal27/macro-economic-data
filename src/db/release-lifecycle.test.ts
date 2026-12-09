import assert from 'node:assert/strict';
import test from 'node:test';
import { createClient } from '@libsql/client';
import { ensureReleaseHistory } from './release-history';

test('main period rows receive consensus, first release, and ordered revisions without fabricating stages',async()=>{
 const db=createClient({url:':memory:'});
 try {
  await db.execute('CREATE TABLE metrics(id TEXT PRIMARY KEY)');
  await db.execute("INSERT INTO metrics VALUES ('us-nfp')");
  await db.execute(`CREATE TABLE observations(id INTEGER PRIMARY KEY,metric_id,date,value,raw_value,released_at,vintage_date,is_latest)`);
  await db.execute(`CREATE TABLE releases(id INTEGER PRIMARY KEY,metric_id,period_date,released_at,value,expected_value,
   prior_period_value,prior_period_date,prior_release_value,change_vs_prior_period,change_vs_prior_release,supporting_doc_url,notes)`);
  await db.execute(`CREATE TABLE calendar_events(id INTEGER PRIMARY KEY,metric_id,source,period_date,released_at,imported_at,forecast,actual)`);
  await ensureReleaseHistory(db);
  const period='2099-01-01',release='2099-02-06T13:30:00Z';
  await db.execute({sql:'INSERT INTO calendar_events VALUES (1,?,?,?,?,?,?,NULL)',args:['us-nfp','investing',period,release,new Date().toISOString(),90000]});
  const get=async()=> (await db.execute("SELECT * FROM metric_period_values WHERE metric_id='us-nfp'")).rows[0];
  assert.equal((await get()).consensus_value,90,'raw calendar jobs normalize to catalog thousands');
  await db.execute('UPDATE calendar_events SET forecast=95000 WHERE id=1');
  assert.equal((await get()).consensus_value,95);
  await db.execute({sql:'INSERT INTO releases(id,metric_id,period_date,released_at,value,notes) VALUES(1,?,?,?,?,?)',
   args:['us-nfp',period,release,100,'[first-publication] official']});
  assert.equal((await get()).first_release_value,100);
  assert.equal((await get()).revision_1_value,null,'an unrevised release must not invent revision 1');
  await db.execute('UPDATE calendar_events SET actual=100000,forecast=120000 WHERE id=1');
  assert.equal((await get()).consensus_value,95,'post-actual calendar changes cannot overwrite frozen consensus');
  await db.execute({sql:'INSERT INTO releases(id,metric_id,period_date,released_at,value,notes) VALUES(2,?,?,?,?,?)',
   args:['us-nfp',period,'2099-03-06T13:30:00Z',110,'[release-stage:revised] official']});
  assert.equal((await get()).revision_1_value,110);
  await db.execute({sql:'INSERT INTO releases(id,metric_id,period_date,released_at,value,notes) VALUES(3,?,?,?,?,?)',
   args:['us-nfp',period,'2099-04-03T13:30:00Z',120,'[release-stage:revised] official']});
  assert.equal((await get()).revision_1_value,110);
  assert.equal((await get()).final_revision_value,120);
  assert.equal((await get()).first_release_value,100);
  await db.execute({sql:'INSERT INTO releases(id,metric_id,period_date,released_at,value,notes) VALUES(4,?,?,?,?,?)',
   args:['us-nfp',period,'2099-02-10T13:30:00Z',105,'[release-stage:revised] late import']});
  assert.equal((await get()).final_revision_value,120,'late imports cannot roll the latest value backward');
  assert.equal((await get()).revision_1_value,105,'late earlier publications repair chronological first revision');
  assert.equal(Number((await db.execute('SELECT count(*) AS n FROM metric_release_vintages')).rows[0].n)>=4,true);
  await db.execute("INSERT INTO calendar_events VALUES (2,'us-nfp','investing',NULL,'2099-06-06T13:30:00Z','2026-01-01T00:00:00Z',50000,NULL)");
  assert.equal((await db.execute('SELECT count(*) AS n FROM unresolved_consensus_periods')).rows[0].n,1);
  await db.execute("INSERT INTO metrics VALUES ('us-initial-claims')");
  await db.execute("INSERT INTO calendar_events VALUES (3,'us-initial-claims','investing','2099-01-01','2099-02-06T13:30:00Z','2026-01-01T00:00:00Z',220000,NULL)");
  assert.equal((await db.execute("SELECT consensus_value FROM metric_period_values WHERE metric_id='us-initial-claims'")).rows[0].consensus_value,220000);
  await ensureReleaseHistory(db);
  assert.equal((await get()).consensus_value,95,'reinstalling does not overwrite frozen consensus');
  await db.execute("INSERT INTO observations VALUES (1,'us-nfp','2099-01-01',130,130,'2099-05-01T13:30:00Z','2099-05-01',1)");
  await db.execute("INSERT INTO observations VALUES (2,'us-nfp','2099-01-01',125,125,'2099-04-04T13:30:00Z','2099-04-04',1)");
  assert.equal((await get()).final_revision_value,130,'older observation backfills cannot replace the latest revision');
  await db.execute("ALTER TABLE metrics ADD COLUMN frequency TEXT DEFAULT 'monthly'");
  await db.execute("UPDATE metrics SET frequency='weekly' WHERE id='us-initial-claims'");
  await db.execute('ALTER TABLE calendar_events ADD COLUMN period_label TEXT');
  await ensureReleaseHistory(db);
  await db.execute("INSERT INTO calendar_events(id,metric_id,source,released_at,imported_at,forecast,period_label) VALUES (4,'us-nfp','showmytrades','2099-07-06T13:30:00Z','2026-01-01T00:00:00Z',150000,'2099-06')");
  assert.equal((await db.execute("SELECT consensus_value FROM metric_period_values WHERE metric_id='us-nfp' AND reference_period='2099-06-01'")).rows[0].consensus_value,150);
  await db.execute("INSERT INTO calendar_events(id,metric_id,source,released_at,imported_at,forecast,period_label) VALUES (5,'us-initial-claims','showmytrades','2099-07-06T13:30:00Z','2026-01-01T00:00:00Z',220000,'2099-06')");
  assert.equal((await db.execute('SELECT period_date FROM calendar_events WHERE id=5')).rows[0].period_date,null,'a month label cannot identify a weekly claims period');
  await db.execute("INSERT INTO releases(id,metric_id,period_date,released_at,value,notes) VALUES(5,'us-initial-claims','2099-06-27','2099-07-06T13:30:00Z',215000,'[first-publication] official weekly period')");
  assert.equal((await db.execute("SELECT consensus_value FROM metric_period_values WHERE metric_id='us-initial-claims' AND reference_period='2099-06-27'")).rows[0].consensus_value,220000,
   'an archived event forecast is bound when the official release identifies the weekly period');
  await db.execute("INSERT INTO calendar_events(id,metric_id,source,period_date,released_at,imported_at,forecast,period_label) VALUES (6,'us-initial-claims','showmytrades','2099-08-01','2099-09-06T13:30:00Z','2026-01-01T00:00:00Z',225000,'2099-08')");
  assert.equal((await db.execute("SELECT count(*) AS n FROM metric_period_values WHERE metric_id='us-initial-claims' AND reference_period='2099-08-01'")).rows[0].n,0,
   'older collectors cannot turn an imprecise month label into a false weekly reference date');
 } finally {db.close();}
});
