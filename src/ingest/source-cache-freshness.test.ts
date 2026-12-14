import assert from "node:assert/strict";
import test from "node:test";
import * as XLSX from "xlsx";
import { withFreshReleaseFetch } from "./release-fetch-context.js";

test("ONS vacancy release checks bypass a completed pre-release workbook cache", async () => {
  const original = globalThis.fetch;
  let value = 2.1;
  globalThis.fetch = async url => {
    if (!String(url).includes(".xlsx")) return new Response('<a href="/vacs02.xlsx">Data</a>');
    const rows: unknown[][] = [[], [], [], [], [], ["", "N4JE"], [], [], ["Sep-Nov 2026", value]];
    const book = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(book, XLSX.utils.aoa_to_sheet(rows), "job openings rate");
    return new Response(XLSX.write(book, { type: "buffer", bookType: "xlsx" }));
  };
  try {
    const { fetchOnsJobOpeningsRate } = await import("./ons-vacs02");
    assert.equal((await fetchOnsJobOpeningsRate()).at(-1)?.value, 2.1);
    value = 2.4;
    assert.equal((await withFreshReleaseFetch(fetchOnsJobOpeningsRate)).at(-1)?.value, 2.4);
  } finally { globalThis.fetch = original; }
});

test("ONS payroll release checks bypass a completed pre-release chart cache", async () => {
  const original = globalThis.fetch;
  let value = 30000000;
  globalThis.fetch = async url => {
    if (!String(url).includes("fixture.csv")) return new Response('<div class="markdown-chart-container"><h4>Payrolled employees, seasonally adjusted, UK</h4><a data-gtm-type="download-chart-csv" href="/fixture.csv">Data</a></div>');
    const rows = Array.from({ length: 110 }, (_, i) => {
      const date = new Date(Date.UTC(2017, i, 1));
      const month = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][date.getUTCMonth()];
      return `${month} ${date.getUTCFullYear()},${value + i},`;
    });
    return new Response(["Date,Payrolled employees,Flash estimate", ...rows].join("\n"));
  };
  try {
    const { fetchOnsPayeEmploymentLevel } = await import("./ons-paye-rti");
    const before = (await fetchOnsPayeEmploymentLevel()).at(-1)!.value;
    value += 1000;
    assert.equal((await withFreshReleaseFetch(fetchOnsPayeEmploymentLevel)).at(-1)?.value, before + 1);
  } finally { globalThis.fetch = original; }
});

test("ECB SPF release rounds bypass old history while sharing simultaneous downloads", async () => {
  const original = globalThis.fetch;
  let value = 2.1;
  let archives = 0;
  globalThis.fetch = async url => {
    if (String(url).includes("all_data")) {
      archives++;
      return new Response('<a href="table_3_2026q4.en.html">Round</a>');
    }
    return new Response(`<table><tr><th>Survey horizon</th><th>2026</th><th>2027</th><th>2028</th><th>Longer term</th></tr><tr><th>HICP inflation</th></tr><tr><td>SPF Q4 2026</td><td>${value}</td><td>2</td><td>2</td><td>2</td></tr></table>`);
  };
  try {
    const { fetchEcbSpfCalendarYearHistory } = await import("./ecb-spf");
    assert.equal((await fetchEcbSpfCalendarYearHistory("SPF_HICP_TARGET_2026")).at(-1)?.value, 2.1);
    value = 2.4;
    const results = await Promise.all([1, 2].map(() => withFreshReleaseFetch(() => fetchEcbSpfCalendarYearHistory("SPF_HICP_TARGET_2026"))));
    assert.ok(results.every(points => points.at(-1)?.value === 2.4));
    assert.equal(archives, 2, "simultaneous release requests share one fresh archive download");
    value = 2.5;
    assert.equal((await withFreshReleaseFetch(() => fetchEcbSpfCalendarYearHistory("SPF_HICP_TARGET_2026"))).at(-1)?.value, 2.5);
  } finally { globalThis.fetch = original; }
});
