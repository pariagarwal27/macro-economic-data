import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { parsePayeEmploymentChart, findPayeEmploymentChartUrl } from "./ons-paye-rti";

test("reads the complete ONS UK employment series including the flash estimate", () => {
  const points = parsePayeEmploymentChart(readFileSync("data/ons-paye-october-2026.csv", "utf8"));
  assert.equal(points.length, 147);
  assert.deepEqual(points.at(-2), {date:"2026-08-01", value:30268.214});
  assert.deepEqual(points.at(-1), {date:"2026-09-01", value:30280.86});
  assert.equal(Math.round((points.at(-1)!.value - points.at(-2)!.value) * 1000), 12646);
});
test("selects only the seasonally adjusted UK employee chart", () => {
  const html = `<div class="markdown-chart-container"><h3>Figure 1</h3><h4>Payrolled employees, seasonally adjusted, UK, July 2014 to September 2026</h4><a data-gtm-type="download-chart-csv" href="/generator?uri=/test&amp;format=csv">csv</a></div>`;
  assert.equal(findPayeEmploymentChartUrl(html), "https://www.ons.gov.uk/generator?uri=/test&format=csv");
  assert.throws(() => findPayeEmploymentChartUrl(html.replace("seasonally adjusted", "not adjusted")));
});
