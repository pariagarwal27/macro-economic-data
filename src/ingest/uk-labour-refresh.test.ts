import test from "node:test";
import assert from "node:assert/strict";
import { parsePayeEmploymentChart, payeMonthlyChanges } from "./ons-paye-rti";
import { readFileSync } from "node:fs";
import { getSourceConfig } from "./source-registry";
import { METRICS } from "../catalog/metrics";
import { UK_LABOUR_COMPONENT_IDS, createUkLabourRefresh } from "./uk-labour-refresh";

test("PAYE monthly changes use the same fully revised level series", () => {
 const points=parsePayeEmploymentChart(readFileSync("data/ons-paye-october-2026.csv", "utf8"));
 assert.equal(Math.round(payeMonthlyChanges(points).at(-1)!.value*1000),12646);
});
test("UK labour components route to their ONS sources", () => {
 for (const id of UK_LABOUR_COMPONENT_IDS) assert.equal(getSourceConfig(id)?.source,"ons", id);
 assert.equal(METRICS.find(m=>m.id==="uk-lfs-employment-change")?.seriesId,"MGRZ");
});
test("refresh retries failed components and waits after success", async () => {
 let now=0; const calls:string[][]=[];
 const refresh=createUkLabourRefresh({now:()=>now,ingest:async (_mode, opts) => { calls.push(opts.metricIds); return {failures: calls.length===1 ? [{metricId:"uk-vacancy-rate", error:"temporary"}] : []}; }});
 await refresh(); now=60_000; await refresh(); assert.equal(calls.length,1);
 now=600_001; await refresh(); assert.deepEqual(calls[1],["uk-vacancy-rate"]);
 now=660_000; await refresh(); assert.equal(calls.length,2);
});
