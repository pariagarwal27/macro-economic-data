import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { ensureLocalDatabase } from "./local-seed.ts";

test("copies the seed on first use and preserves later local changes", () => {
  const directory = mkdtempSync(path.join(tmpdir(), "macro-db-seed-"));
  try {
    const seed = path.join(directory, "seed.db");
    const live = path.join(directory, "live.db");
    writeFileSync(seed, "initial snapshot");
    ensureLocalDatabase(live, seed);
    assert.equal(readFileSync(live, "utf8"), "initial snapshot");
    writeFileSync(live, "new local data");
    ensureLocalDatabase(live, seed);
    assert.equal(readFileSync(live, "utf8"), "new local data");
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
});
