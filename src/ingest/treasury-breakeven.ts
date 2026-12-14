import { releaseHttp as fetch } from "./release-http";
import * as XLSX from "xlsx";
import { load } from "cheerio";
import type { RawPoint } from "./transforms";

export const TREASURY_TBI_SOURCE_URL = "https://home.treasury.gov/data/treasury-coupon-issues-and-corporate-bond-yield-curves/treasury-coupon-issues";

/** Treasury TBI monthly average spot breakevens; not daily FRED TIPS rates. */
export async function fetchTreasuryBreakeven(horizon: 1 | 2): Promise<RawPoint[]> {
  const response = await fetch(TREASURY_TBI_SOURCE_URL, { cache: "no-store" });
  if (!response.ok) throw new Error(`Treasury TBI index ${response.status}`);
  const html = await response.text();
  const $ = load(html);
  const links = $("a[href]").toArray()
    .filter(anchor => /TBI Treasury Curve Breakeven Rates, Monthly Average/i.test($(anchor).text()))
    .map(anchor => new URL($(anchor).attr("href")!, TREASURY_TBI_SOURCE_URL).href);
  if (!links.length) throw new Error("Treasury TBI monthly average workbook links missing");
  const points = new Map<string, RawPoint>();
  for (const url of [...new Set(links)]) {
    const workbookResponse = await fetch(url, { cache: "no-store" });
    if (!workbookResponse.ok) throw new Error(`Treasury TBI workbook ${workbookResponse.status}`);
    const workbook = XLSX.read(Buffer.from(await workbookResponse.arrayBuffer()), { type: "buffer" });
    const parsed = parseTreasuryBreakevenWorkbook(workbook, horizon);
    if (!parsed.length) throw new Error(`Treasury TBI ${horizon}Y workbook has no observations: ${url}`);
    for (const point of parsed) points.set(point.date, point);
  }
  return [...points.values()].sort((a, b) => a.date.localeCompare(b.date));
}

export function parseTreasuryBreakevenWorkbook(workbook: XLSX.WorkBook, horizon: 1 | 2, now = new Date()): RawPoint[] {
  const points = new Map<string, RawPoint>();
  const months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
  for (const name of workbook.SheetNames) {
    const rows = XLSX.utils.sheet_to_json<unknown[]>(workbook.Sheets[name], { header: 1, defval: null, raw: true });
    if (!rows.some(row => row.some(cell => typeof cell === "string" && /Monthly Average Rates, Percent/i.test(cell)))) continue;
    const headerIndex = rows.findIndex(row => row[0] === "Maturity");
    if (headerIndex < 1) continue;
    const values = rows.slice(headerIndex + 1).find(row => row[0] === horizon);
    if (!values) continue;
    let year: number | null = null;
    for (let column = 2; column < rows[headerIndex].length; column++) {
      const yearCell = rows[headerIndex - 1][column];
      if (/^\d{4}$/.test(String(yearCell))) year = Number(yearCell);
      const month = months.indexOf(String(rows[headerIndex][column]).toLowerCase());
      const value = values[column];
      if (!year || month < 0 || typeof value !== "number" || !Number.isFinite(value)) continue;
      // Monthly averages only become observations once the month has ended.
      if (new Date(Date.UTC(year, month + 1, 1)) > now) continue;
      const date = `${year}-${String(month + 1).padStart(2, "0")}-01`;
      points.set(date, { date, value });
    }
  }
  return [...points.values()].sort((a, b) => a.date.localeCompare(b.date));
}
