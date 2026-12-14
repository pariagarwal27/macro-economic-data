import assert from "node:assert/strict";
import test from "node:test";

test("public macro releases do not require the unavailable LSEG bridge", async () => {
  const { getSourceConfig } = await import("./source-registry");
  for (const [id, source] of [
    ["us-manufacturers-new-orders", "fred"], ["us-eci-wages", "bls"],
    ["us-eci-total", "fred"], ["us-industrial-production", "fred"],
    ["us-capacity-utilization", "fred"], ["us-retail-sales-ex-auto", "fred"],
    ["us-empire-state", "fred"], ["us-personal-spending", "bea"],
    ["uk-gdp-yoy", "ons"], ["uk-industrial-production", "ons"],
    ["uk-retail-sales", "ons"], ["ea-industrial-production", "eurostat"],
    ["de-unemployment", "fred"],
  ]) {
    const config = getSourceConfig(id);
    assert.equal(config?.adapter, "pipeline", id);
    assert.equal(config?.source, source, id);
  }
  assert.equal(getSourceConfig("ea-inflation-comp-5y")?.source, "lseg");
});
