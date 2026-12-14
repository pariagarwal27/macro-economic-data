import { releaseHttp as fetch } from "./release-http";
import * as XLSX from "xlsx";
import type { RawPoint } from "./transforms";

export const ECB_CES_AGGREGATES_URL = "https://www.ecb.europa.eu/stats/ecb_surveys/consumer_exp_survey/shared/pdf/ecb.CES_aggregate_indicators.en.xlsx";

/** Median implied interquartile range of consumers' subjective inflation distributions, EA11. */
export async function fetchEcbCesInflationUncertainty(): Promise<RawPoint[]> {
  const response = await fetch(ECB_CES_AGGREGATES_URL, { cache: "no-store" });
  if (!response.ok) throw new Error(`ECB CES aggregate workbook ${response.status}`);
  const workbook = XLSX.read(Buffer.from(await response.arrayBuffer()), { type: "buffer" });
  const points = parseEcbCesInflationUncertainty(workbook);
  if (!points.length) throw new Error("ECB CES c1150 Wave Uncertainty_med has no published values");
  return points;
}

export function parseEcbCesInflationUncertainty(workbook: XLSX.WorkBook, now = new Date()): RawPoint[] {
  const sheet = workbook.Sheets.Inflation;
  if (!sheet) return [];
  const rows = XLSX.utils.sheet_to_json<Record<string, unknown>>(sheet, { defval: null, raw: true });
  const points = new Map<string, RawPoint>();
  for (const row of rows) {
    if (String(row.Var).toLowerCase() !== "c1150" || row.Breakdown !== "Wave") continue;
    const period = String(row.wave).match(/^(\d{2})\/(\d{4})$/);
    const value = row.Uncertainty_med;
    if (!period || Number(period[1]) < 1 || Number(period[1]) > 12 || typeof value !== "number" || !Number.isFinite(value)) continue;
    const date = `${period[2]}-${period[1]}-01`;
    if (new Date(date) > now) continue;
    points.set(date, { date, value });
  }
  return [...points.values()].sort((a, b) => a.date.localeCompare(b.date));
}
