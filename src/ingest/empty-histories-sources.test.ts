import assert from "node:assert/strict";
import { test } from "node:test";
import * as XLSX from "xlsx";

test("SAFE uses published whole-sample median, correct horizon, and displayed survey dates", async () => {
  const { parseSafeInflationWorkbook } = await import("./ecb-safe");
  const workbook = XLSX.utils.book_new();
  const sheet = XLSX.utils.aoa_to_sheet([
    ["Title:", null, "Firms' expectations for euro area inflation at different horizons"],
    [null, null, "Mean", "Median", "Median (panel firms)", "Median", "Median"],
    [null, null, "Inflation expectations (one year ahead)", "Inflation expectations (one year ahead)", "Inflation expectations (one year ahead)", "Inflation expectations (three years ahead)", "Inflation expectations (five years ahead)"],
    [null, 46289, 3.451, 2.893, 9, 2.913, 2.914],
    [null, 46107, 3.716, 2.972, 9, 3.028, 3.032],
    [null, 46381, 9, 9, 9, 9, 9],
  ]);
  sheet.B4.w = "24-Sep"; sheet.B5.w = "26-Mar"; sheet.B6.w = "27-Dec";
  XLSX.utils.book_append_sheet(workbook, sheet, "Renumbered chart");
  assert.deepEqual(parseSafeInflationWorkbook(workbook, 1, new Date("2026-12-10")), [
    { date: "2024-09-01", value: 2.893 }, { date: "2026-03-01", value: 2.972 },
  ]);
  assert.equal(parseSafeInflationWorkbook(workbook, 3, new Date("2026-12-10"))[0].value, 2.913);
  assert.equal(parseSafeInflationWorkbook(workbook, 5, new Date("2026-12-10"))[0].value, 2.914);
});

test("CES uncertainty uses c1150 whole-wave Uncertainty_med, preserving zero and excluding subgroups", async () => {
  const { parseEcbCesInflationUncertainty } = await import("./ecb-ces");
  const workbook = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(workbook, XLSX.utils.aoa_to_sheet([
    ["wave", "Var", "Breakdown", "Uncertainty_med", "Expectations_med"],
    ["09/2026", "c1150", "Age", 9, 8],
    ["10/2026", "c1150", "Wave", 2, 3.8],
    ["09/2026", "c1150", "Wave", 0, 3.4],
    ["11/2026", "c1150", "Wave", null, 4],
    ["12/2027", "c1150", "Wave", 9, 9],
  ]), "Inflation");
  assert.deepEqual(parseEcbCesInflationUncertainty(workbook, new Date("2026-12-10")), [
    { date: "2026-09-01", value: 0 }, { date: "2026-10-01", value: 2 },
  ]);
});

test("Treasury TBI selects monthly average maturity rows and skips unpublished cells", async () => {
  const { parseTreasuryBreakevenWorkbook } = await import("./treasury-breakeven");
  const workbook = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(workbook, XLSX.utils.aoa_to_sheet([
    ["The Treasury Breakeven Inflation (TBI) Yield Curve"],
    ["Monthly Average Rates, Percent"],
    [null, null, "2025", null, "2026"],
    ["Maturity", null, "Nov", "Dec", "Jan", "Feb", "Mar"],
    [1, null, 0, 2.23, 2.44, null, "N/A"],
    [2, null, 2.37, 2.22, 2.39, 2.56, 2.86],
  ]), "Sheet1");
  assert.deepEqual(parseTreasuryBreakevenWorkbook(workbook, 1, new Date("2026-03-12")), [
    { date: "2025-11-01", value: 0 }, { date: "2025-12-01", value: 2.23 }, { date: "2026-01-01", value: 2.44 },
  ]);
  assert.equal(parseTreasuryBreakevenWorkbook(workbook, 2, new Date("2026-03-12")).at(-1)?.date, "2026-02-01");
});

test("Treasury follows unquoted workbook links in its official index", async (t) => {
  const { fetchTreasuryBreakeven } = await import("./treasury-breakeven");
  const workbook = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(workbook, XLSX.utils.aoa_to_sheet([
    ["Monthly Average Rates, Percent"], [null, null, "2025"], ["Maturity", null, "Jan"], [1, null, 2.7],
  ]), "Sheet1");
  const original = globalThis.fetch;
  const visited: string[] = [];
  globalThis.fetch = async (url) => {
    visited.push(String(url));
    return visited.length === 1
      ? new Response('<a href=/system/files/226/tbi_23_27.xlsx>TBI Treasury Curve Breakeven Rates, Monthly Average, 2023-Present</a><a href=/bad.xls>TBI Treasury Curve Forward Breakeven Rates, Monthly Average</a>')
      : new Response(XLSX.write(workbook, { type: "buffer", bookType: "xlsx" }));
  };
  t.after(() => { globalThis.fetch = original; });
  assert.deepEqual(await fetchTreasuryBreakeven(1), [{ date: "2025-01-01", value: 2.7 }]);
  assert.equal(visited[1], "https://home.treasury.gov/system/files/226/tbi_23_27.xlsx");
  assert.equal(visited.length, 2);
});
