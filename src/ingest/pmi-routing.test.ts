import assert from "node:assert/strict";
import test from "node:test";
import { getActiveLiveSource, getSourceConfig } from "./source-registry";
import { formatLiveSourceLabel } from "@/lib/live-source-label";

test("PMI live routing names the official publisher instead of the old LSEG mapping", () => {
  for (const id of ["us-ism-manufacturing-pmi", "us-ism-services-pmi"]) {
    assert.equal(getSourceConfig(id)?.adapter, "pmi");
    assert.equal(getActiveLiveSource(id), "ism");
  }
  for (const id of ["us-sp-global-manufacturing-pmi", "us-sp-global-services-pmi"]) {
    assert.equal(getSourceConfig(id)?.adapter, "pmi");
    assert.equal(getActiveLiveSource(id), "spglobal");
  }
  assert.equal(formatLiveSourceLabel("ism"), "Institute for Supply Management (ISM)");
  assert.equal(formatLiveSourceLabel("spglobal"), "S&P Global");
});
