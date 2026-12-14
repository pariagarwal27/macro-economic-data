import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

test("a poisoned local connection is replaced without losing committed publications", async () => {
  process.env.DATABASE_URL = pathToFileURL(join(mkdtempSync(join(tmpdir(), "release-reconnect-")), "test.db")).href;
  const { getClient, recoverReleaseConnection } = await import("./index");
  const first = getClient();
  await first.execute("CREATE TABLE publications (id INTEGER PRIMARY KEY, value REAL)");
  await first.execute("INSERT INTO publications VALUES (1, 193000)");
  assert.equal(recoverReleaseConnection(new Error("SQLITE_BUSY: database is locked")), false);
  assert.equal(getClient(), first);
  assert.equal(recoverReleaseConnection(new Error("SQLITE_BUSY: cannot commit transaction - SQL statements in progress")), true);
  const next = getClient();
  assert.notEqual(next, first);
  await next.batch(["INSERT INTO publications VALUES (2, 1661000)"]);
  assert.equal((await next.execute("SELECT count(*) AS n FROM publications")).rows[0].n, 2);
  next.close();
});
