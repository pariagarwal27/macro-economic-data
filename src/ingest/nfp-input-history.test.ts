import assert from 'node:assert/strict';
import test from 'node:test';
import { createClient } from '@libsql/client';
import { installNfpInputHistory,readNfpInputHistory } from './nfp-input-history';

test('ingestion backfills model history, preserves revisions, and excludes late knowledge',async()=>{
  const db=createClient({url:':memory:'});
  try {
    await db.execute('CREATE TABLE metrics(id TEXT PRIMARY KEY,source TEXT,official_url TEXT,unit TEXT)');
    await db.execute("INSERT INTO metrics VALUES ('us-adp-change','adp','https://mediacenter.adp.com','thousands')");
    await db.execute('CREATE TABLE observations(id INTEGER PRIMARY KEY,metric_id TEXT,date TEXT,value REAL,released_at TEXT,vintage_date TEXT,is_latest INTEGER)');
    await db.execute('CREATE TABLE releases(id INTEGER PRIMARY KEY,metric_id TEXT,period_date TEXT,value REAL,released_at TEXT,expected_value REAL,supporting_doc_url TEXT,notes TEXT)');
    await db.execute("INSERT INTO observations VALUES (1,'us-adp-change','2020-01-01',100,'2020-02-05T13:15:00Z','2020-02-05',1)");
    await installNfpInputHistory(db);
    const past=new Date(Date.now()-60_000).toISOString();
    assert.equal((await readNfpInputHistory(past,db)).length,0,'a backfill captured today cannot enter past forecasts');
    const first=await readNfpInputHistory('2100-01-01T00:00:00Z',db);
    assert.equal(first.length,1);assert.equal(first[0].value,100);
    await db.execute("UPDATE observations SET value=110 WHERE id=1");
    await db.execute("INSERT INTO observations VALUES (2,'us-adp-change','2099-01-01',90,'2099-02-05T13:15:00Z','2099-02-05',1)");
    await db.execute("INSERT INTO observations VALUES (3,'unrelated-metric','2020-01-01',123,'2020-02-05T13:15:00Z','2020-02-05',1)");
    await db.execute("INSERT INTO observations VALUES (4,'us-adp-change','2020-02-01',50,'2020-03-05T13:15:00','2020-03-05',1)");
    const rows=await readNfpInputHistory('2030-01-01T00:00:00Z',db);
    assert.deepEqual(rows.map(r=>r.value),[100,110]);
    const count=Number((await db.execute('SELECT count(*) AS n FROM nfp_input_history')).rows[0].n);
    assert.equal(count,4,'all relevant versions recorded, including unusable publication timestamps');
    await installNfpInputHistory(db);
    assert.equal(Number((await db.execute('SELECT count(*) AS n FROM nfp_input_history')).rows[0].n),count,'bootstrap is idempotent');
    await db.execute("INSERT INTO releases VALUES (1,'us-adp-change','2020-01-01',100,'2020-02-05T13:15:00Z',90,'https://mediacenter.adp.com/report','official report')");
    await db.execute("UPDATE releases SET value=95 WHERE id=1");
    const explicit=await readNfpInputHistory('2030-01-01T00:00:00Z',db);
    assert.deepEqual(explicit.map(r=>r.value),[100,95],'explicit release versions outrank reconstructed observations');
    assert.equal(explicit[0].expectedValue,90);
    assert.equal(explicit[0].sourceUrl,'https://mediacenter.adp.com/report');
    assert.equal(explicit[0].evidenceStatus,'capture_only_unverified');
    assert.ok(explicit[0].capturedAt);
    await db.execute(`INSERT INTO nfp_input_history
      (identity_key,metric_id,period_date,value,published_at,captured_at,expected_value,origin,capture_kind,evidence_status)
      VALUES ('paired-test','us-adp-change','2020-01-01',100,'2020-02-05T13:15:00Z',
        strftime('%Y-%m-%dT%H:%M:%fZ','now'),90,'historical_consensus_archive','authorized_consensus_backfill','conditional_consensus_vintage')`);
    assert.deepEqual((await readNfpInputHistory('2030-01-01T00:00:00Z',db)).map(r=>r.value),[100],
      'authorized first-print/consensus pair prevents later revised values from changing the surprise label');
    assert.equal((await readNfpInputHistory(past,db)).length,0);
  } finally {db.close();}
});
