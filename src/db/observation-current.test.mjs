import assert from "node:assert/strict";
import { test } from "node:test";
import { createClient } from "@libsql/client";

test("normalizes duplicate current observation vintages and prevents them from returning", async () => {
  const client = createClient({ url: "file::memory:" });
  try {
    await client.execute(`CREATE TABLE observations (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      metric_id TEXT NOT NULL,
      date TEXT NOT NULL,
      value REAL NOT NULL,
      released_at TEXT,
      vintage_date TEXT,
      is_latest INTEGER DEFAULT 1
    )`);
    await client.batch([
      { sql: "INSERT INTO observations(metric_id,date,value,released_at,vintage_date,is_latest) VALUES(?,?,?,?,?,1)", args: ["pce", "2026-08-01", 130.489, "2026-10-21T13:17:05.524Z", "2026-10-21"] },
      { sql: "INSERT INTO observations(metric_id,date,value,is_latest) VALUES(?,?,?,1)", args: ["pce", "2026-08-01", 130.455] },
      { sql: "INSERT INTO observations(metric_id,date,value,released_at,vintage_date,is_latest) VALUES(?,?,?,?,?,1)", args: ["expectations", "2026-06-01", 3.173, "2026-07-20T10:00:00Z", "2026-07-20"] },
      { sql: "INSERT INTO observations(metric_id,date,value,released_at,vintage_date,is_latest) VALUES(?,?,?,?,?,1)", args: ["expectations", "2026-06-01", 3.173, "2026-10-22T09:14:15.144Z", "2026-10-22"] },
    ], "write");

    const { normalizeLatestObservations } = await import("./observation-current.ts");
    await normalizeLatestObservations(client);

    const rows = await client.execute("SELECT metric_id,value,is_latest FROM observations ORDER BY metric_id,id");
    assert.deepEqual(rows.rows, [
      { metric_id: "expectations", value: 3.173, is_latest: 0 },
      { metric_id: "expectations", value: 3.173, is_latest: 1 },
      { metric_id: "pce", value: 130.489, is_latest: 1 },
      { metric_id: "pce", value: 130.455, is_latest: 0 },
    ]);
    assert.equal((await client.execute("SELECT COUNT(*) AS count FROM observations")).rows[0].count, 4);

    await assert.rejects(client.execute({
      sql: "INSERT INTO observations(metric_id,date,value,is_latest) VALUES(?,?,?,1)",
      args: ["pce", "2026-08-01", 130.5],
    }));
  } finally {
    client.close();
  }
});
