import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { parseOnsCsv } from "./ons-csv";
import { onsUsesMonthlyObservations } from "./ons";

test("wages and vacancies ingest only ONS monthly observations, not annual or quarterly rows", () => {
  for (const [id, file] of [["AP2Y", "vacancies"], ["KAI9", "regular-pay"], ["KAC3", "total-pay"]]) {
    assert.equal(onsUsesMonthlyObservations(id), true);
    const data = parseOnsCsv(readFileSync(`data/ons-${file}-november-2026.csv`, "utf8"), onsUsesMonthlyObservations(id));
    assert.equal(new Set(data.map(p => p.date)).size, data.length);
    assert.equal(data.at(-1)?.date, "2026-09-01");
    assert.equal(data[0].date, id === "AP2Y" ? "2001-05-01" : "2001-03-01");
  }
});
