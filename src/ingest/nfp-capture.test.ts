import assert from "node:assert/strict";
import test from "node:test";
import AdmZip from "adm-zip";
import { forecastNfpForRelease } from "../lib/nfp-live-model";

test("sector vintage and pre-release consensus capture", async () => {
  process.env.DATABASE_URL = ":memory:";
  const { executeSql } = await import("../db");
  const { initializeNfpCapture, capturedNfpInputs, sectorChange } = await import("./nfp-capture");
  const zip = new AdmZip("nfp_model/data/ces/raw/cesvinall.zip");
  assert.equal(sectorChange(zip.readAsText("tri_550000_SA.csv"), "2026-01"), -22);
  await executeSql("CREATE TABLE calendar_events(metric_id,source,period_date,released_at,imported_at,forecast,actual)");
  await initializeNfpCapture();
  const release = "2099-03-06T13:30:00.000Z";
  await executeSql({sql:"INSERT INTO calendar_events VALUES ('us-nfp','investing','2099-02-01',?,'2020-01-01T00:00:00Z',80000,NULL)",args:[release]});
  await executeSql("UPDATE calendar_events SET forecast=90000");
  await executeSql("UPDATE calendar_events SET actual=100000, forecast=100000");
  assert.equal((await executeSql("SELECT * FROM nfp_consensus_capture")).rows.length,2);
  await executeSql("INSERT INTO nfp_sector_capture VALUES ('2099-01',12,-3,'2020-01-01T00:00:00Z','fixture')");
  const now = new Date("2099-03-01T00:00:00Z");
  const captured = await capturedNfpInputs("2099-02",release,now);
  const snapshot = forecastNfpForRelease({targetMonth:"2099-02",asOf:now.toISOString(),releaseAt:release,
    releases:captured.releases,calendarEvents:captured.events});
  assert.equal(snapshot.consensus,90);
  assert.equal(snapshot.inputs.ces_prev_financial,-3);
  assert.equal(snapshot.inputs.ces_prev_leisure_hospitality,12);
});
