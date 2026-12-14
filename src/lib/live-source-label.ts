const SOURCE_LABELS: Record<string, string> = {
  citi_yougov: "Citi/YouGov (Reuters)",
  adp: "ADP",
  atlanta: "Atlanta Fed",
  atlanta_gdpnow: "Atlanta Fed GDPNow",
  atlanta_sticky: "Atlanta Fed",
  atlanta_wage: "Atlanta Fed",
  bea: "BEA",
  bls: "BLS",
  boe: "Bank of England",
  census: "Census Bureau",
  cleveland: "Cleveland Fed",
  cleveland_cpi: "Cleveland Fed",
  dallas_pce: "Dallas Fed",
  dallas: "Dallas Fed",
  cleveland_sofie: "Cleveland Fed",
  dol: "DOL",
  ecb: "ECB",
  eurostat: "Eurostat",
  fred: "FRED",
  "fred-fallback": "FRED fallback",
  lseg: "LSEG",
  nyfed: "NY Fed",
  ons: "ONS",
  philadelphia: "Philadelphia Fed",
  pmi_scrape: "PMI release source",
  ism: "Institute for Supply Management (ISM)",
  spglobal: "S&P Global",
  umich: "University of Michigan",
};

export function formatLiveSourceLabel(source: string | null | undefined): string {
  if (!source?.trim()) return "Not configured";
  const key = source.trim().toLowerCase();
  return SOURCE_LABELS[key] ?? source.trim().toUpperCase();
}
