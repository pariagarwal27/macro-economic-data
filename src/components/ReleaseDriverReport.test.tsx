import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { renderToStaticMarkup } from "react-dom/server";
import { ReleaseDriverReport } from "./ReleaseDriverReport";
import type { ReleaseDriverRow } from "../lib/release-driver-model";

const row: ReleaseDriverRow = {
  id: "rent", label: "Rent", weight: 35, rate: 0.5, current: 0.18, previous: 0.15,
  classification: "sticky", history: [0.08, 0.10, 0.11, 0.13, 0.15, 0.18].map((value, index) => ({period:`2026-${String(index + 4).padStart(2,"0")}`,value})),
};
const render = (effects = true, rows = [row]) => renderToStaticMarkup(<ReleaseDriverReport title="CPI" period="2026-09" mode="mom" rows={rows} effects={effects} published={0.32} note="Source note" />);
test("rate tables do not sum rates or basket weights", () => {
  const html = render();
  const table = html.match(/<table class="momentum-table momentum-rates">[\s\S]*?<\/table>/)![0];
  assert.doesNotMatch(table, /momentum-total/);
  assert.match(table, /35\.00%/);
});
test("six monthly cells expose dated component values", () => {
  const html = render(true, [{...row,effectHistory:row.history,rateHistory:row.history}]);
  assert.match(html, /April 2026/);
  assert.match(html, /September 2026/);
  assert.match(html, /\+0\.18 pp/);
  assert.ok(!html.includes("NaN"));
  assert.ok(!html.includes("Infinity"));
});
test("unweighted component rates never receive an additive waterfall total", () => {
  const html = render(false, [{...row, classification:"unclassified",current:null,history:row.history}]);
  assert.ok(html.includes("Component rates are not weighted contributions and cannot be summed"));
  assert.ok(!html.includes("release-grand-total"));
  assert.ok(!html.includes("Shown net"));
  assert.ok(!html.includes("Group subtotal"));
});
