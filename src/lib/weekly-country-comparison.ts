export const comparisonRegions = ["US", "UK", "EA"] as const;
type Region = typeof comparisonRegions[number];

/** Map comparable definitions explicitly. Country-specific series stay in the detailed list. */
export const countryComparisonIndicators: ReadonlyArray<{
  label: string;
  metrics: Partial<Record<Region, string>>;
}> = [
  { label: "Headline consumer inflation · YoY", metrics: { US: "us-cpi-yoy", UK: "uk-cpi-yoy", EA: "ea-hicp-yoy" } },
  { label: "Headline consumer inflation · MoM", metrics: { US: "us-cpi-mom", UK: "uk-cpi-mom", EA: "ea-hicp-mom" } },
  { label: "Core consumer inflation · YoY", metrics: { US: "us-core-cpi-yoy", UK: "uk-core-cpi-yoy", EA: "ea-core-hicp-yoy" } },
  { label: "Core consumer inflation · MoM", metrics: { US: "us-core-cpi-mom", UK: "uk-core-cpi-mom", EA: "ea-core-hicp-mom" } },
  { label: "Services inflation · YoY", metrics: { US: "us-services-cpi-yoy", UK: "uk-services-cpi-yoy", EA: "ea-services-hicp-yoy" } },
  { label: "Services inflation · MoM", metrics: { US: "us-services-cpi-mom", UK: "uk-services-cpi-mom", EA: "ea-services-hicp-mom" } },
  { label: "Headline producer inflation · YoY", metrics: { US: "us-ppi-final-demand", UK: "uk-ppi-output-yoy", EA: "ea-ppi-yoy" } },
  { label: "Headline producer inflation · MoM", metrics: { US: "us-ppi-final-demand-mom", UK: "uk-ppi-output-mom", EA: "ea-ppi-mom" } },
  { label: "Unemployment rate", metrics: { US: "us-unemployment", UK: "uk-unemployment", EA: "ea-unemployment" } },
  { label: "Wage growth · YoY", metrics: { US: "us-ahe", UK: "uk-awe-regular-yoy", EA: "ea-wage-growth" } },
  { label: "Job vacancies / openings", metrics: { US: "us-jolts-openings", UK: "uk-vacancies", EA: "ea-job-vacancies" } },
  { label: "Real GDP growth · QoQ", metrics: { US: "us-gdp-real", UK: "uk-gdp-qoq", EA: "ea-gdp-qoq" } },
  { label: "Real GDP growth · YoY", metrics: { UK: "uk-gdp-yoy", EA: "ea-gdp-yoy" } },
  { label: "Headline retail sales · MoM", metrics: { US: "us-retail-sales-total", UK: "uk-retail-sales-total-ex-fuel", EA: "ea-retail-sales-total-ex-motor-vehicles" } },
  { label: "Industrial production · YoY", metrics: { US: "us-industrial-production", UK: "uk-industrial-production", EA: "ea-industrial-production" } },
  { label: "S&P Global manufacturing PMI", metrics: { US: "us-sp-global-manufacturing-pmi", UK: "uk-sp-global-manufacturing-pmi", EA: "ea-sp-global-manufacturing-pmi" } },
  { label: "S&P Global services PMI", metrics: { US: "us-sp-global-services-pmi", UK: "uk-sp-global-services-pmi", EA: "ea-sp-global-services-pmi" } },
  { label: "S&P Global composite PMI", metrics: { UK: "uk-sp-global-composite-pmi", EA: "ea-sp-global-composite-pmi" } },
];

export const countryComparisonMetricIds = new Set(countryComparisonIndicators.flatMap(({ metrics }) => Object.values(metrics)));

/** US real GDP is published at an annual rate. Convert each reading before differencing. */
export function countryComparisonChange(row: { id: string; current: { value: number }; previous: { value: number }; change: number }) {
  if (row.id !== "us-gdp-real") return row.change;
  const quarterly = (value: number) => ((1 + value / 100) ** 0.25 - 1) * 100;
  return quarterly(row.current.value) - quarterly(row.previous.value);
}
