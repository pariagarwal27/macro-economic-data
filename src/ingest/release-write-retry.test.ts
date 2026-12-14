import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

test("a failed commit retries the already fetched release without duplication", async () => {
  process.env.DATABASE_URL = pathToFileURL(join(mkdtempSync(join(tmpdir(), "release-write-")), "test.db")).href;
  const { ensureSchema, seedCatalog } = await import("./pipeline");
  const { getClient } = await import("../db");
  const { persistRelease } = await import("./db-writer");
  await ensureSchema();
  await seedCatalog({ metricIds: ["us-initial-claims"], cleanupOrphans: false });
  const client = getClient();
  client.batch = async () => { throw new Error("SQLITE_BUSY: cannot commit transaction - SQL statements in progress"); };
  const result = await persistRelease({ metricId: "us-initial-claims", periodDate: "2026-12-05", value: 193000, releasedAt: "2026-12-10T13:30:01Z" });
  assert.equal(result.updated, true);
  assert.notEqual(getClient(), client);
  const rows = await getClient().execute("SELECT value FROM releases WHERE metric_id='us-initial-claims'");
  assert.equal(rows.rows.length, 1);
  assert.equal(rows.rows[0].value, 193000);
  getClient().close();
});
