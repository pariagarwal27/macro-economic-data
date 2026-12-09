import { US_PPI_COMPONENTS } from '../catalog/us-ppi.mjs';

export type Region = "US" | "UK" | "EA";
export type MacroCategory = "prices" | "activity" | "labour" | "monetary" | "expectations" | "external";
type SourceMacroCategory = "inflation" | "growth" | "jobs";

export type UiNode = {
  id: string;
  label: string;
  metricId?: string;
  momMetricId?: string;
  groupOnly?: boolean;
  chartMetricIds?: string[];
  children?: UiNode[];
};

export type IndicatorSpec = {
  groupOnly?: boolean;
  spfForecastComponent?: "hicp" | "gdp" | "unemployment" | "wage";
  id: string;
  title?: string;
  metricId: string;
  yoyMetricId?: string;
  momMetricId?: string;
expectationGroup?:
  | "consumer"
  | "business"
  | "market"
  | "professional"
  | "wage"
  | "model";

  chartMetricIds?: string[];
  components?: UiNode[];
};

const n = (id: string, label: string, metricId?: string, children?: UiNode[], momMetricId?: string): UiNode => ({
  id, label, ...(metricId ? { metricId } : {}), ...(momMetricId ? { momMetricId } : {}), ...(children?.length ? { children } : {}),
});

const SOURCE_DASHBOARD: Record<Region, Record<SourceMacroCategory, IndicatorSpec[]>> = {
  US: {
  inflation: [
 {
  id: "us-cpi-card",
  metricId: "us-cpi",
  chartMetricIds: ["us-sticky-cpi", "us-core-sticky-cpi", "us-cleveland-median-pce", "us-dallas-trimmed-mean-pce", "us-cleveland-median-cpi"],
  yoyMetricId: "us-cpi-yoy",
  momMetricId: "us-cpi-mom",
  title: "CPI (Headline)",
  components: [
        n("food", "Food", "us-cpi-food"),
        n("energy", "Energy", "us-cpi-energy"),
        n("core", "Core CPI", "us-cpi-core", [
          n("core-goods", "Core Goods", "us-core-goods-cpi-yoy", [
            n("apparel", "Apparel", "us-cpi-apparel"),
            n("new-vehicles", "New Vehicles", "us-cpi-new-vehicles"),
            n("used-cars", "Used Cars & Trucks", "us-cpi-used-cars"),
            n("medical-goods", "Medical Care Commodities", "us-cpi-medical-commodities"),
            n("recreation-goods", "Recreation Commodities", "us-cpi-recreation-commodities"),
            n("education-goods", "Education & Communication Commodities", "us-cpi-education-commodities"),
            n("other-goods", "Other Core Goods", "us-cpi-other-goods"),
          ], "us-core-goods-cpi-mom"),
          n("core-services", "Core Services", "us-services-cpi-yoy", [
            n("shelter", "Shelter", "us-cpi-shelter"),
            n("medical", "Medical Care", "us-cpi-medical-services"),
            n("transport", "Transportation Services", "us-cpi-transport-services"),
            n("recreation-services", "Recreation Services", "us-cpi-recreation-services"),
            n("education-services", "Education & Communication", "us-cpi-education-services"),
            n("other-services", "Other Services", "us-cpi-other-services"),
          ], "us-services-cpi-mom"),
        ]),
      ],
    },

    {
      id: "us-core-cpi-card",
      metricId: "us-cpi-core",
      yoyMetricId: "us-core-cpi-yoy",
      momMetricId: "us-core-cpi-mom",
      title: "Core CPI",
      components: [
        n("core-goods", "Core Goods", "us-core-goods-cpi-yoy", [
          n("apparel", "Apparel", "us-cpi-apparel"),
          n("new-vehicles", "New Vehicles", "us-cpi-new-vehicles"),
          n("used-cars", "Used Cars & Trucks", "us-cpi-used-cars"),
          n("medical-goods", "Medical Care Commodities", "us-cpi-medical-commodities"),
          n("recreation-goods", "Recreation Commodities", "us-cpi-recreation-commodities"),
          n("education-goods", "Education & Communication Commodities", "us-cpi-education-commodities"),
          n("other-goods", "Other Core Goods", "us-cpi-other-goods"),
        ], "us-core-goods-cpi-mom"),
        n("core-services", "Core Services", "us-services-cpi-yoy", [
          n("shelter", "Shelter", "us-cpi-shelter"),
          n("medical", "Medical Care", "us-cpi-medical-services"),
          n("transport", "Transportation Services", "us-cpi-transport-services"),
          n("recreation-services", "Recreation Services", "us-cpi-recreation-services"),
          n("education-services", "Education & Communication", "us-cpi-education-services"),
          n("other-services", "Other Services", "us-cpi-other-services"),
        ], "us-services-cpi-mom"),
      ],
    },

    {
      id: "us-pce-card",
      metricId: "us-pce",
      title: "PCE (Headline)",
      components: [
        n("goods", "Goods", "us-pce-goods", [
          n("durable", "Durable goods", "us-pce-durable-goods", [
            n("motor-vehicles", "Motor vehicles and parts", "us-pce-motor-vehicles"),
            n("furnishings", "Furnishings and durable household equipment", "us-pce-furnishings"),
            n("recreational-goods", "Recreational goods and vehicles", "us-pce-recreational-goods"),
            n("other-durable", "Other durable goods", "us-pce-other-durable-goods"),
          ]),
          n("nondurable", "Nondurable goods", undefined, [
            n("food", "Food and beverages purchased for off-premises consumption", "us-pce-food"),
            n("clothing", "Clothing and footwear", "us-pce-clothing"),
            n("energy-goods", "Gasoline and other energy goods", "us-pce-energy"),
            n("other-nondurable", "Other nondurable goods", "us-pce-other-nondurable-goods"),
          ]),
        ]),
        n("services", "Services", "us-pce-services", [
          n("household-services", "Household consumption expenditures for services", "us-pce-household-services", [
            n("housing", "Housing and utilities", "us-pce-housing-utilities"),
            n("healthcare", "Health care", "us-pce-healthcare"),
            n("transportation-services", "Transportation services", "us-pce-transport-services"),
            n("recreation-services", "Recreation services", "us-pce-recreation-services"),
            n("food-services", "Food services and accommodations", "us-pce-food-services"),
            n("financial-services", "Financial services and insurance", "us-pce-financial-services"),
            n("other-services", "Other services", "us-pce-other-services"),
          ]),
        ]),
      ],
    },

    {
      id: "us-core-pce-card",
      metricId: "us-core-pce",
      title: "Core PCE",
      components: [],
    },
    {
      id: "us-ppi-card", metricId: "us-ppi-final-demand", yoyMetricId: "us-ppi-final-demand", momMetricId: "us-ppi-final-demand-mom", title: "Producer Price Index",
      components: US_PPI_COMPONENTS,
    },
    // ----------------------------------------------------
// US INFLATION EXPECTATIONS
// ----------------------------------------------------

{
  id: "us-inflation-expectations-consumer",
  metricId: "us-umich-inflation-exp-1y",
  title: "Consumer Expectations",
  expectationGroup: "consumer",
  components: [
    n("umich-1y", "University of Michigan — 1-Year", "us-umich-inflation-exp-1y"),
    n("umich-5y", "University of Michigan — 5-Year", "us-umich-inflation-exp-5y"),
  ],
  chartMetricIds: [
    "us-umich-inflation-exp-1y",
    "us-umich-inflation-exp-5y",
  ],
},

{
  id: "us-inflation-expectations-wage",
  metricId: "us-atlanta-wage",
  title: "Household & Wage Expectations",
  expectationGroup: "wage",
  components: [
    n("sce-inflation-1y", "NY Fed SCE Inflation — 1-Year", "us-nyfed-sce-1y"),
    n("sce-inflation-3y", "NY Fed SCE Inflation — 3-Year", "us-nyfed-sce-3y"),
    n("sce-inflation-5y", "NY Fed SCE Inflation — 5-Year", "us-nyfed-sce-5y"),

    n("sce-job-separation-1y", "NY Fed SCE Job Separation — 1-Year", "us-nyfed-sce-labor-job-separation-1y"),
    n("sce-job-finding-1y", "NY Fed SCE Job Finding — 3-Month Conditional", "us-nyfed-sce-labor-job-finding-1y"),
    n("sce-unemployment-1y", "NY Fed SCE Unemployment Expectations — 1-Year", "us-nyfed-sce-labor-unemployment-1y"),

    n("sce-income-1y", "NY Fed SCE Household Income Growth — 1-Year", "us-nyfed-sce-finance-income-1y"),
    n("sce-spending-1y", "NY Fed SCE Household Spending Growth — 1-Year", "us-nyfed-sce-finance-spending-1y"),
    n("sce-earnings-1y", "NY Fed SCE Earnings Growth — 1-Year", "us-nyfed-sce-labor-earnings-1y"),

    n("atlanta-wage", "Atlanta Fed Wage Growth Tracker", "us-atlanta-wage"),
  ],
  chartMetricIds: [
    "us-nyfed-sce-1y",
    "us-nyfed-sce-3y",
    "us-nyfed-sce-5y",
    "us-nyfed-sce-labor-earnings-1y",
    "us-nyfed-sce-labor-job-separation-1y",
    "us-nyfed-sce-labor-job-finding-1y",
    "us-nyfed-sce-labor-unemployment-1y",
    "us-nyfed-sce-finance-income-1y",
    "us-nyfed-sce-finance-spending-1y",
    "us-atlanta-wage",
  ],
},

{
  id: "us-inflation-expectations-business",
  metricId: "us-atlanta-bie-1y",
  title: "Business Expectations",
  expectationGroup: "business",
  components: [
    n("atlanta-bie", "Atlanta Fed BIE", "us-atlanta-bie-1y"),
    n("cleveland-sofie", "Cleveland Fed SoFIE", "us-cleveland-sofie-1y"),
    n("cleveland-sofie-5y", "Cleveland Fed SoFIE — 5-Year", "us-cleveland-sofie-5y"),
  ],
  chartMetricIds: [
    "us-atlanta-bie-1y",
    "us-cleveland-sofie-1y",
    "us-cleveland-sofie-5y",
  ],
},

{
  id: "us-inflation-expectations-market",
  metricId: "us-5y5y-forward",
  title: "Market-Based",
  expectationGroup: "market",
  components: [
    n("be-5y5y", "5Y5Y Forward", "us-5y5y-forward"),
    n("be-5y", "5-Year Breakeven", "us-breakeven-5y"),
    n("be-10y", "10-Year Breakeven", "us-breakeven-10y"),
  ],
  chartMetricIds: [
    "us-5y5y-forward",
    "us-breakeven-5y",
    "us-breakeven-10y",
  ],
},

{
  id: "us-inflation-expectations-model",
  metricId: "us-cleveland-exp-inf-1y",
  title: "Model-Based",
  expectationGroup: "model",
  components: [
    n("cleveland-1y", "Cleveland Fed — 1-Year", "us-cleveland-exp-inf-1y"),
    n("cleveland-3y", "Cleveland Fed — 3-Year", "us-cleveland-exp-inf-3y"),
    n("cleveland-5y", "Cleveland Fed — 5-Year", "us-cleveland-exp-inf-5y"),
    n("cleveland-10y", "Cleveland Fed — 10-Year", "us-cleveland-exp-inf-10y"),
  ],
  chartMetricIds: [
    "us-cleveland-exp-inf-1y",
    "us-cleveland-exp-inf-3y",
    "us-cleveland-exp-inf-5y",
    "us-cleveland-exp-inf-10y",
  ],
},
  ],
    growth: [
      {
        id: "us-gdp-card", metricId: "us-gdp-real", title: "Real GDP",
        components: [n("gdp", "Real GDP", "us-gdp-real")],
      },
      {
  id: "us-retail-sales-card",
  metricId: "us-retail-sales-total",
  title: "Retail Sales",
  chartMetricIds: ["us-retail-sales-control-group"],
  components: [
    n("motor-vehicles", "Motor Vehicles", "us-retail-motor-vehicles"),
    n("gasoline", "Gasoline Stations", "us-retail-gasoline"),
    n("food-beverage", "Food & Beverage", "us-retail-food-beverage"),
    n("general-merchandise", "General Merchandise", "us-retail-general-merchandise"),
    n("nonstore", "Non-store retailers", "us-retail-nonstore"),
    n("food-services", "Food Services", "us-retail-food-services"),
    n("total", "Total", "us-retail-sales-total"),
    n("total-ex-auto-gas", "Total ex Autos & Gas", "us-retail-total-ex-auto-gas"),
  ],
},

{
  id: "us-pmi-card",
  metricId: "us-ism-manufacturing-pmi",
  title: "PMI",
  components: [
    n("ism-manufacturing", "ISM Manufacturing", "us-ism-manufacturing-pmi"),
    n("ism-services", "ISM Services", "us-ism-services-pmi"),
    n("sp-global-manufacturing", "S&P Global Manufacturing", "us-sp-global-manufacturing-pmi"),
    n("sp-global-services", "S&P Global Services", "us-sp-global-services-pmi"),
  ],
},
      {
        id: "us-pce-growth-card", metricId: "us-real-pce-growth", title: "Personal Consumption",
        components: [
          n("pce", "Personal Consumption Expenditures", "us-real-pce-growth"),
          n("goods", "Goods", "us-real-pce-goods", [
            n("durable", "Durable Goods", "us-real-pce-durable-goods"),
            n("nondurable", "Nondurable Goods", "us-real-pce-nondurable-goods"),
          ]),
          n("services", "Services", "us-real-pce-services"),
        ],
      },
      {
        id: "us-investment-card", metricId: "us-real-private-investment", title: "Gross Private Domestic Investment",
        components: [
          n("private", "Gross Private Domestic Investment", "us-real-private-investment"),
          n("fixed", "Fixed Investment", "us-real-fixed-investment", [
            n("nonresidential", "Nonresidential", "us-real-nonresidential-investment", [
              n("structures", "Structures", "us-real-structures"),
              n("equipment", "Equipment", "us-real-equipment"),
              n("ipp", "Intellectual Property Products", "us-real-ipp"),
            ]),
            n("residential", "Residential", "us-real-residential-investment"),
          ]),
          n("inventories", "Change in Private Inventories", "us-real-inventories"),
        ],
      },
      {
        id: "us-net-exports-card", metricId: "us-real-net-exports", title: "Net Exports",
        components: [
          n("net", "Net Exports", "us-real-net-exports"),
          n("exports", "Exports", "us-real-exports", [
            n("goods", "Goods", "us-real-export-goods"),
            n("services", "Services", "us-real-export-services"),
          ]),
          n("imports", "Imports", "us-real-imports", [
            n("goods", "Goods", "us-real-import-goods"),
            n("services", "Services", "us-real-import-services"),
          ]),
        ],
      },
      {
        id: "us-government-card", metricId: "us-real-government", title: "Government Consumption & Investment",
        components: [
          n("government", "Government", "us-real-government", [
            n("federal", "Federal", "us-real-federal-government", [
              n("defense", "National Defense", "us-real-defense"),
              n("nondefense", "Nondefense", "us-real-nondefense"),
            ]),
            n("state-local", "State & Local", "us-real-state-local"),
          ]),
        ],
      },
      
    ],
    jobs: [
      {
        id: "us-unemployment-card", metricId: "us-unemployment", title: "Unemployment",
        components: [
          n("rate", "Unemployment Rate", "us-unemployment"),
          n("persons", "Unemployed Persons", "us-unemployed-persons"),
          n("long-term", "Long-Term Unemployment Share", "us-long-term-unemployed"),
          n("u6", "U-6 Underemployment Rate", "us-u6"),
        ],
      },
      {
  id: "us-payrolls-card", metricId: "us-payrolls-level", title: "Nonfarm Payroll Employment",
  components: [
    n("total", "Total Nonfarm Payrolls", "us-payrolls-level"),
    n("private", "Private Employment", "us-private-payrolls"),
    n("government", "Government Employment", "us-government-payrolls"),
    n("change", "3-Month Average Change", "us-nfp"),
  ],
},
      {
        id: "us-participation-card", metricId: "us-participation", title: "Labor Force Participation",
        components: [
          n("participation", "Participation Rate", "us-participation"),
          n("epop", "Employment-Population Ratio", "us-employment-population"),
          n("labor-force", "Civilian Labor Force", "us-civilian-labor-force"),
          n("not-in-lf", "Not in Labor Force", "us-not-in-labor-force"),
        ],
      },
      {
        id: "us-jolts-card", metricId: "us-jolts-openings", title: "Job Openings & Labor Turnover",
        components: [
          n("openings", "Job Openings", "us-jolts-openings"),
          n("hires", "Hires", "us-jolts-hires"),
          n("quits", "Quits", "us-jolts-quits"),
          n("layoffs", "Layoffs & Discharges", "us-jolts-layoffs"),
          n("separations", "Total Separations", "us-jolts-total-separations-rate"),
        ],
      },
      {
  id: "us-wages-card",
  metricId: "us-ahe",
  momMetricId: "us-ahe-mom",
  title: "Wage Growth",
  components: [
    n("hourly", "Average Hourly Earnings", "us-ahe"),
    n("weekly", "Average Weekly Earnings", "us-average-weekly-earnings"),
    n("hours", "Average Weekly Hours", "us-avg-workweek"),
  ],
},
      {
        id: "us-claims-card", metricId: "us-initial-claims", title: "Jobless Claims",
        components: [
          n("initial", "Initial Jobless Claims", "us-initial-claims"),
          n("continuing", "Continuing Jobless Claims", "us-continuing-claims"),
        ],
      },
      {
        id: "us-adp-card", metricId: "us-adp-change", title: "ADP Employment Change",
        components: [n("change", "Private Employment Change", "us-adp-change")],
      },
    ],
  },

  UK: {
    inflation: [
      {
        id: "uk-cpi-card", metricId: "uk-cpi-yoy", yoyMetricId: "uk-cpi-yoy", momMetricId: "uk-cpi-mom", title: "CPI",
        components: [
  n("01", "01 · Food & non-alcoholic beverages", "uk-food-cpi-yoy"),
  n("02", "02 · Alcohol & tobacco", "uk-alcohol-cpi-yoy"),
  n("03", "03 · Clothing & footwear", "uk-clothing-cpi-yoy"),
  n("04", "04 · Housing & household services", "uk-housing-cpi-yoy"),
  n("05", "05 · Furniture & household goods", "uk-furniture-cpi-yoy"),
  n("06", "06 · Health", "uk-health-cpi-yoy"),
  n("07", "07 · Transport", "uk-transport-cpi-yoy"),
  n("08", "08 · Communication", "uk-communication-cpi-yoy"),
  n("09", "09 · Recreation & culture", "uk-recreation-cpi-yoy"),
  n("10", "10 · Education", "uk-education-cpi-yoy"),
  n("11", "11 · Restaurants & hotels", "uk-restaurants-hotels-cpi-yoy"),
  n("12", "12 · Miscellaneous goods & services", "uk-miscellaneous-cpi-yoy"),
],
      },
      {
        id: "uk-cpih-card", metricId: "uk-cpih-yoy", yoyMetricId: "uk-cpih-yoy", momMetricId: "uk-cpih-mom", title: "CPIH",
        components: [
  n("01", "01 · Food & non-alcoholic beverages", "uk-food-cpih-yoy"),
  n("02", "02 · Alcohol & tobacco", "uk-alcohol-cpih-yoy"),
  n("03", "03 · Clothing & footwear", "uk-clothing-cpih-yoy"),
  n("04", "04 · Housing & household services", "uk-housing-cpih-yoy"),
  n("05", "05 · Furniture & household goods", "uk-furniture-cpih-yoy"),
  n("06", "06 · Health", "uk-health-cpih-yoy"),
  n("07", "07 · Transport", "uk-transport-cpih-yoy"),
  n("08", "08 · Communication", "uk-communication-cpih-yoy"),
  n("09", "09 · Recreation & culture", "uk-recreation-cpih-yoy"),
  n("10", "10 · Education", "uk-education-cpih-yoy"),
  n("11", "11 · Restaurants & hotels", "uk-restaurants-hotels-cpih-yoy"),
  n("12", "12 · Miscellaneous goods & services", "uk-miscellaneous-cpih-yoy"),
],
      },
      {
        id: "uk-core-card", metricId: "uk-core-cpi-yoy", yoyMetricId: "uk-core-cpi-yoy", momMetricId: "uk-core-cpi-mom", title: "Core Inflation",
        components: [
          n("core-cpi", "Core CPI", "uk-core-cpi-yoy", undefined, "uk-core-cpi-mom"),
          n("core-cpih", "Core CPIH", "uk-core-cpih-yoy", undefined, "uk-core-cpih-mom"),
        ],
      },
      {
        id: "uk-goods-card", metricId: "uk-goods-cpi-yoy", yoyMetricId: "uk-goods-cpi-yoy", momMetricId: "uk-goods-cpi-mom", title: "Goods Inflation",
        components: [
          n("cpi-goods", "CPI Goods", "uk-goods-cpi-yoy"),
          n("food", "Food & non-alcoholic beverages", "uk-food-cpi-yoy"),
          n("energy", "Energy", "uk-energy-cpi-yoy"),
          n("clothing", "Clothing & footwear"),
        ],
      },
      {
        id: "uk-services-card", metricId: "uk-services-cpi-yoy", yoyMetricId: "uk-services-cpi-yoy", momMetricId: "uk-services-cpi-mom", title: "Services Inflation",
        components: [
          n("cpi-services", "CPI Services", "uk-services-cpi-yoy"),
          n("housing", "Housing & household services", "uk-housing-cpi-yoy"),
          n("transport", "Transport"),
          n("communication", "Communication"),
          n("recreation", "Recreation & culture"),
          n("restaurants", "Restaurants & hotels"),
        ],
      },
      {
        id: "uk-food-card", metricId: "uk-food-cpi-yoy", yoyMetricId: "uk-food-cpi-yoy", momMetricId: "uk-food-cpi-mom", title: "Food Inflation",
        components: [
          n("food-cpi", "Food & non-alcoholic beverages — CPI", "uk-food-cpi-yoy"),
          n("food-cpih", "Food & non-alcoholic beverages — CPIH", "uk-food-cpih-yoy"),
        ],
      },
      {
        id: "uk-housing-card", metricId: "uk-housing-cpi-yoy", yoyMetricId: "uk-housing-cpi-yoy", momMetricId: "uk-housing-cpih-mom", title: "Housing & Household Services",
        components: [
          n("housing-cpih", "Housing & household services — CPIH", "uk-housing-cpih-yoy"),
          n("housing-cpi", "Housing & household services — CPI", "uk-housing-cpi-yoy"),
          n("electricity-gas", "Electricity, gas & other fuels", "uk-energy-cpi-yoy"),
          n("ooh", "Owner-occupiers' housing costs"),
        ],
      },
      {
        id: "uk-ppi-card", metricId: "uk-ppi-output-yoy", yoyMetricId: "uk-ppi-output-yoy", momMetricId: "uk-ppi-output-mom", title: "Producer Price Index",
        components: [
          n("output", "Output PPI · manufactured products", "uk-ppi-output-yoy", [
            n("food-beverages-tobacco", "Food, beverages & tobacco", "uk-ppi-food-beverages-tobacco-yoy", undefined, "uk-ppi-food-beverages-tobacco-mom"),
            n("alcohol-tobacco", "Alcoholic beverages & tobacco", "uk-ppi-alcohol-tobacco-yoy", undefined, "uk-ppi-alcohol-tobacco-mom"),
            n("textiles", "Textiles, apparel & leather", "uk-ppi-textiles-yoy", undefined, "uk-ppi-textiles-mom"),
            n("paper", "Paper & printed products", "uk-ppi-paper-yoy", undefined, "uk-ppi-paper-mom"),
            n("petroleum", "Coke & refined petroleum", "uk-ppi-petroleum-yoy", undefined, "uk-ppi-petroleum-mom"),
            n("chemicals", "Chemicals & pharmaceuticals", "uk-ppi-chemicals-yoy", undefined, "uk-ppi-chemicals-mom"),
            n("metals-machinery", "Metals, fabricated metals & machinery", "uk-ppi-metals-machinery-yoy", undefined, "uk-ppi-metals-machinery-mom"),
            n("computers-electronics", "Computer, electronic & electrical products", "uk-ppi-computers-electronics-yoy", undefined, "uk-ppi-computers-electronics-mom"),
            n("vehicles", "Motor vehicles & other transport equipment", "uk-ppi-vehicles-yoy", undefined, "uk-ppi-vehicles-mom"),
          ], "uk-ppi-output-mom"),
          n("input", "Input PPI · materials and fuels", "uk-ppi-input-yoy", [
            n("input-manufactured", "Manufactured products", "uk-ppi-input-manufactured-yoy", undefined, "uk-ppi-input-manufactured-mom"),
            n("input-fuel", "Fuel", "uk-ppi-input-fuel-yoy", undefined, "uk-ppi-input-fuel-mom"),
            n("input-petroleum-ores", "Petroleum, gas & metal ores", "uk-ppi-input-petroleum-ores-yoy", undefined, "uk-ppi-input-petroleum-ores-mom"),
            n("input-beverages-tobacco", "Beverages & tobacco", "uk-ppi-input-beverages-tobacco-yoy", undefined, "uk-ppi-input-beverages-tobacco-mom"),
            n("input-other", "Other materials", "uk-ppi-input-other-yoy", undefined, "uk-ppi-input-other-mom"),
            n("input-chemicals", "Chemicals", "uk-ppi-input-chemicals-yoy", undefined, "uk-ppi-input-chemicals-mom"),
            n("input-metals", "Metals & non-metallic minerals", "uk-ppi-input-metals-yoy", undefined, "uk-ppi-input-metals-mom"),
            n("input-equipment", "Parts & equipment", "uk-ppi-input-equipment-yoy", undefined, "uk-ppi-input-equipment-mom"),
            n("input-domestic-food", "Domestic food", "uk-ppi-input-domestic-food-yoy", undefined, "uk-ppi-input-domestic-food-mom"),
            n("input-imported-food", "Imported food", "uk-ppi-input-imported-food-yoy", undefined, "uk-ppi-input-imported-food-mom"),
          ], "uk-ppi-input-mom"),
          n("import", "Import Price Index", "uk-ppi-import-yoy", undefined, "uk-ppi-import-mom"),
          n("export", "Export Price Index", "uk-ppi-export-yoy", undefined, "uk-ppi-export-mom"),
        ],
      },
      // ----------------------------------------------------
// UK INFLATION EXPECTATIONS
// ----------------------------------------------------
{
  id: "uk-inflation-expectations-consumer",
  metricId: "uk-inflation-exp-1y",
  title: "Consumer Expectations",
  expectationGroup: "consumer",
  components: [
    n(
      "ias-1y",
      "BoE Inflation Attitudes Survey — 1-Year",
      "uk-inflation-exp-1y"
    ),
    n(
      "ias-2y",
      "BoE Inflation Attitudes Survey — 2-Year",
      "uk-inflation-exp-2y"
    ),
    n(
      "ias-5y",
      "BoE Inflation Attitudes Survey — 5-Year",
      "uk-inflation-exp-5y"
    ),
    n(
      "citi-yougov-1y",
      "Citi/YouGov — 1-Year",
      "uk-citi-yougov-inflation-exp-1y"
    ),
    n(
      "citi-yougov-5-10y",
      "Citi/YouGov — 5–10-Year",
      "uk-citi-yougov-inflation-exp-5-10y"
    ),
  ],
  chartMetricIds: [
    "uk-inflation-exp-1y",
    "uk-inflation-exp-2y",
    "uk-inflation-exp-5y",
    "uk-citi-yougov-inflation-exp-1y",
    "uk-citi-yougov-inflation-exp-5-10y",
  ],
},

{
  id: "uk-inflation-expectations-business",
  metricId: "uk-dmp-inflation-exp-1y",
  title: "Business Expectations",
  expectationGroup: "business",
  components: [
    n(
      "dmp-1y",
      "BoE Decision Maker Panel — CPI 1-Year",
      "uk-dmp-inflation-exp-1y"
    ),
    n(
      "dmp-3y",
      "BoE Decision Maker Panel — CPI 3-Year",
      "uk-dmp-inflation-exp-3y"
    ),
    n(
      "dmp-own-price",
      "BoE DMP — Own-Price Inflation 1-Year",
      "uk-dmp-own-price-exp-1y"
    ),
  ],
  chartMetricIds: [
    "uk-dmp-inflation-exp-1y",
    "uk-dmp-inflation-exp-3y",
    "uk-dmp-own-price-exp-1y",
  ],
},
{
  id: "uk-inflation-expectations-wage",
  metricId: "uk-dmp-wage-exp-1y",
  title: "Wage Expectations",
  expectationGroup: "wage",
  components: [
    n(
      "dmp-wage",
      "BoE DMP — Wage Growth 1-Year",
      "uk-dmp-wage-exp-1y"
    ),
  ],
  chartMetricIds: ["uk-dmp-wage-exp-1y"],
},

{
  id: "uk-inflation-expectations-market",
  metricId: "uk-inflation-comp-1y",
  title: "Market-Based",
  expectationGroup: "market",
  components: [
    n(
      "uk-market-1y",
      "UK Inflation Compensation — 1-Year",
      "uk-inflation-comp-1y"
    ),
    n(
      "uk-market-5y5y",
      "UK Inflation Compensation — 5Y5Y",
      "uk-inflation-comp-5y5y"
    ),
    n(
      "uk-market-5y",
      "UK Inflation Compensation — 5-Year",
      "uk-inflation-comp-5y"
    ),
  ],
  chartMetricIds: [
    "uk-inflation-comp-1y",
    "uk-inflation-comp-5y5y",
    "uk-inflation-comp-5y",
  ],
},

{
  id: "uk-inflation-expectations-professional",
  metricId: "uk-maps-inflation-1y",
  title: "Professional Expectations",
  expectationGroup: "professional",
  components: [
    n(
      "maps-1y",
      "BoE Market Participants Survey — 1-Year",
      "uk-maps-inflation-1y"
    ),
    n(
      "maps-2y",
      "BoE Market Participants Survey — 2-Year",
      "uk-maps-inflation-2y"
    ),
    n(
      "maps-3y",
      "BoE Market Participants Survey — 3-Year",
      "uk-maps-inflation-3y"
    ),
    n(
      "maps-5y",
      "BoE Market Participants Survey — 5-Year",
      "uk-maps-inflation-5y"
    ),
  ],
  chartMetricIds: [
    "uk-maps-inflation-1y",
    "uk-maps-inflation-2y",
    "uk-maps-inflation-3y",
    "uk-maps-inflation-5y",
  ],
},


    ],

    growth: [
  {
    id: "uk-gdp-card",
    metricId: "uk-gdp-qoq",
    title: "GDP",
    components: [
      n("quarterly", "Real GDP — quarterly", "uk-gdp-qoq"),
      n("monthly", "GDP — monthly", "uk-gdp-mom"),
    ],
    chartMetricIds: ["uk-gdp-qoq", "uk-gdp-mom"],
  },

  {
    id: "uk-retail-sales-card",
    metricId: "uk-retail-sales-total-ex-fuel",
    title: "Retail Sales",
    chartMetricIds: ["uk-retail-sales-total-yoy", "uk-retail-sales-ex-fuel-yoy", "uk-retail-sales-total-3m3m", "uk-retail-sales-ex-fuel-3m3m"],
    components: [
      n("food-stores", "Food Stores", "uk-retail-food-stores"),
      n("non-food-stores", "Non-Food Stores", "uk-retail-non-food-stores"),
      n("non-store", "Non-store retailers", "uk-retail-nonstore"),
      n("automotive-fuel", "Automotive Fuel", "uk-retail-automotive-fuel"),
      n("headline", "Headline Retail Sales", "uk-retail-sales-total-ex-fuel"),
      n("ex-fuel", "Retail Sales ex Fuel", "uk-retail-sales-ex-fuel"),
    ],
  },

  {
    id: "uk-pmi-card",
    metricId: "uk-sp-global-composite-pmi",
    title: "PMI",
    components: [
      n("manufacturing", "S&P Global Manufacturing", "uk-sp-global-manufacturing-pmi"),
      n("services", "S&P Global Services", "uk-sp-global-services-pmi"),
      n("composite", "S&P Global Composite", "uk-sp-global-composite-pmi"),
    ],
  },

  {
  id: "uk-consumption-card",
  metricId: "uk-household-consumption-level",
  title: "Consumption",
  components: [
    n("household", "Household Consumption", "uk-household-consumption-level"),
    n("government", "Government Consumption", "uk-government-consumption-level"),
  ],
},

 {
  id: "uk-capital-card",
  metricId: "uk-gfcf-level",
  yoyMetricId: "uk-gfcf-yoy",
  momMetricId: "uk-gfcf-qoq",
  title: "Gross Fixed Capital Formation",
  components: [
    n(
      "gcf",
      "Gross Fixed Capital Formation",
      "uk-gfcf-level"
    ),
    n(
      "business-investment",
      "Business Investment",
      "uk-business-investment-qoq"
    ),
  ],
},

  {
    id: "uk-net-trade-card",
    metricId: "uk-net-trade-qoq",
    title: "Net Trade Contribution",
    components: [
      n(
        "qoq",
        "Net Trade QoQ Contribution",
        "uk-net-trade-qoq"
      ),
      n(
        "yoy",
        "Net Trade YoY Contribution",
        "uk-net-trade-yoy"
      ),
    ],
  },
],
    jobs: [
      {
        id: "uk-unemployment-card", metricId: "uk-unemployment", title: "Unemployment Rate",
        components: [
          n("rate", "Unemployment Rate", "uk-unemployment"),
          n("persons", "Unemployed Persons", "uk-unemployed-persons"),
          n("long-term", "Unemployed over 12 months", "uk-long-term-unemployed"),
        ],
      },
      {
        id: "uk-employment-card", metricId: "uk-employment-level", title: "Employment",
        components: [
          n("level", "Employment Level", "uk-employment-level"),
          n("rate", "Employment Rate", "uk-employment-rate"),
          n("change", "Employment Change", "uk-lfs-employment-change"),
          n("change-3m", "Three-Month Change", "uk-lfs-employment-change-3m3m"),
          n("employee-jobs", "Employee Jobs", "uk-employee-jobs"),
        ],
      },
      {
        id: "uk-inactivity-card", metricId: "uk-inactivity-rate", title: "Inactivity Rate",
        components: [
          n("rate", "Inactivity Rate (ages 16–64)", "uk-inactivity-rate"),
          n("inactive", "Inactive Persons (ages 16–64)", "uk-inactive-persons"),
          n("change", "Inactivity Annual Change", "uk-inactivity-change"),
          n("reasons", "By Reason", undefined, [
            n("student", "Student", "uk-inactivity-student"),
            n("family", "Looking after family or home", "uk-inactivity-family"),
            n("temporary-sick", "Temporarily sick", "uk-inactivity-temporary-sick"),
            n("long-term-sick", "Long-term sick", "uk-inactivity-long-term-sick"),
            n("discouraged", "Discouraged workers", "uk-inactivity-discouraged"),
            n("retired", "Retired", "uk-inactivity-retired"),
            n("other", "Other reasons", "uk-inactivity-other"),
          ]),
        ],
      },
      {
        id: "uk-vacancies-card", metricId: "uk-vacancies", title: "Job Vacancies",
        components: [
          n("vacancies", "Total Vacancies", "uk-vacancies"),
          n("vacancy-rate", "Vacancy Rate", "uk-vacancy-rate"),
          n("vacancy-change", "Vacancy Change (3 months)", "uk-vacancy-change"),
        ],
      },
      {
        id: "uk-wages-card", metricId: "uk-awe-regular-yoy", yoyMetricId: "uk-awe-regular-yoy", momMetricId: "uk-awe-regular-mom", title: "Wage Growth",
        components: [
          n("total", "AWE Total Pay", "uk-awe-total-yoy"),
          n("regular", "AWE Regular Pay", "uk-awe-regular-yoy", undefined, "uk-awe-regular-mom"),
          n("real-total", "Real AWE Total Pay Growth", "uk-awe-real-total-yoy"),
          n("real-regular", "Real AWE Regular Pay Growth", "uk-awe-real-regular-yoy"),
        ],
      },
      {
  id: "uk-payrolled-card",
  metricId: "uk-payrolled-employees-level",
  title: "Payrolled Employment",
  components: [
    n("payrolled", "Payrolled Employees", "uk-payrolled-employees-level"),
    n("monthly", "Monthly Change", "uk-employment-change"),
    n("annual", "Annual Change", "uk-payrolled-employees-annual-change"),
  ],
},
    ],
  },

  EA: {
    inflation: [
      {
        id: "ea-hicp-card", metricId: "ea-hicp-yoy", yoyMetricId: "ea-hicp-yoy", momMetricId: "ea-hicp-mom", title: "HICP (Headline)",
        components: [
          n("all", "All-items HICP", "ea-hicp-yoy"),
          n("goods", "Non-energy industrial goods", "ea-goods-hicp-yoy"),
          n("services", "Services", "ea-services-hicp-yoy"),
        ],
      },
      {
        id: "ea-core-card", metricId: "ea-core-hicp-yoy", yoyMetricId: "ea-core-hicp-yoy", momMetricId: "ea-core-hicp-mom", title: "Core HICP",
        components: [
          n("ex-energy", "Excluding energy"),
          n("ex-energy-unprocessed", "Excluding energy & unprocessed food"),
          n("ex-energy-food", "Excluding energy, food, alcohol & tobacco", "ea-core-hicp-yoy"),
        ],
      },
      {
        id: "ea-food-card", metricId: "ea-food-hicp-yoy", yoyMetricId: "ea-food-hicp-yoy", momMetricId: "ea-food-hicp-mom", title: "Food, Alcohol & Tobacco",
        components: [
          n("food", "Food, alcohol & tobacco", "ea-food-hicp-yoy", undefined, "ea-food-hicp-mom"),
          n("processed", "Processed food, alcohol & tobacco"),
          n("unprocessed", "Unprocessed food"),
        ],
      },
      {
        id: "ea-energy-card", metricId: "ea-energy-hicp-yoy", yoyMetricId: "ea-energy-hicp-yoy", momMetricId: "ea-energy-hicp-mom", title: "Energy",
        components: [
          n("energy", "Energy", "ea-energy-hicp-yoy", undefined, "ea-energy-hicp-mom"),
          n("electricity", "Electricity / gas / solid fuels / heat"),
          n("liquid-fuels", "Liquid fuels"),
        ],
      },
      {
        id: "ea-neig-card", metricId: "ea-goods-hicp-yoy", yoyMetricId: "ea-goods-hicp-yoy", momMetricId: "ea-goods-hicp-mom", title: "Non-Energy Industrial Goods",
        components: [
          n("neig", "Non-energy industrial goods", "ea-goods-hicp-yoy", undefined, "ea-goods-hicp-mom"),
          n("durable", "Durable goods"),
          n("semi", "Semi-durable goods"),
          n("non-durable", "Non-durable goods"),
        ],
      },
      {
        id: "ea-services-card", metricId: "ea-services-hicp-yoy", yoyMetricId: "ea-services-hicp-yoy", momMetricId: "ea-services-hicp-mom", title: "Services",
        components: [
          n("services", "Services", "ea-services-hicp-yoy"),
          n("communication", "Services related to communication"),
          n("housing", "Services related to housing"),
          n("misc", "Services — miscellaneous"),
          n("recreation", "Services related to recreation & personal care"),
          n("transport", "Services related to transport"),
        ],
      },
      {
        id: "ea-ppi-card", metricId: "ea-ppi-yoy", yoyMetricId: "ea-ppi-yoy", momMetricId: "ea-ppi-mom", title: "Industrial Producer Prices",
        components: [
          n("industry", "Industry total", "ea-ppi-yoy", [
            n("capital-goods", "Capital goods", "ea-ppi-capital-goods-yoy", undefined, "ea-ppi-capital-goods-mom"),
            n("intermediate-goods", "Intermediate goods", "ea-ppi-intermediate-goods-yoy", undefined, "ea-ppi-intermediate-goods-mom"),
            n("durable-consumer-goods", "Durable consumer goods", "ea-ppi-durable-consumer-goods-yoy", undefined, "ea-ppi-durable-consumer-goods-mom"),
            n("non-durable-consumer-goods", "Non-durable consumer goods", "ea-ppi-non-durable-consumer-goods-yoy", undefined, "ea-ppi-non-durable-consumer-goods-mom"),
            n("energy", "Energy", "ea-ppi-energy-yoy", undefined, "ea-ppi-energy-mom"),
          ], "ea-ppi-mom"),
        ],
      },
      // ----------------------------------------------------
// EURO AREA INFLATION EXPECTATIONS
// ----------------------------------------------------

{
  id: "ea-inflation-expectations-consumer",
  metricId: "ea-ces-inflation-exp-1y",
  title: "Consumer Expectations",
  expectationGroup: "consumer",
  components: [
    n("ces-1y", "ECB CES — 1-Year Inflation Expectations", "ea-ces-inflation-exp-1y"),
    n("ces-3y", "ECB CES — 3-Year Inflation Expectations", "ea-ces-inflation-exp-3y"),
    n("ces-5y", "ECB CES — 5-Year Inflation Expectations", "ea-ces-inflation-exp-5y"),
  ],
  chartMetricIds: [
    "ea-ces-inflation-exp-1y",
    "ea-ces-inflation-exp-3y",
    "ea-ces-inflation-exp-5y",
  ],
},

{
  id: "ea-inflation-expectations-wage",
  metricId: "ea-wage-tracker",
  title: "Wage Expectations",
  expectationGroup: "wage",
  components: [
    n("wage-tracker", "ECB Wage Tracker", "ea-wage-tracker"),
    n("wage-tracker-ex-oneoff", "ECB Wage Tracker — Excluding One-Off Payments", "ea-wage-tracker-ex-oneoff"),
  ],
  chartMetricIds: [
    "ea-wage-tracker",
    "ea-wage-tracker-ex-oneoff",
  ],
},

{
  id: "ea-inflation-expectations-business",
  metricId: "ea-safe-selling-price-exp-1y",
  title: "Business Expectations",
  expectationGroup: "business",
  components: [
    n("safe-selling-price-1y", "ECB SAFE — Expected Selling-Price Growth 1-Year", "ea-safe-selling-price-exp-1y"),
    n("safe-input-cost-1y", "ECB SAFE — Expected Non-Labour Input-Cost Growth 1-Year", "ea-safe-input-cost-exp-1y"),
    n("safe-wage-1y", "ECB SAFE — Expected Wage Growth 1-Year", "ea-safe-wage-exp-1y"),
  ],
  chartMetricIds: [
    "ea-safe-selling-price-exp-1y",
    "ea-safe-input-cost-exp-1y",
    "ea-safe-wage-exp-1y",
  ],
},

{
  id: "ea-inflation-expectations-professional",
  metricId: "ea-spf-hicp-rolling-current",
  title: "Professional Expectations",
  expectationGroup: "professional",
  components: [
    n("spf-hicp", "ECB SPF — HICP Current-Year Forecast", "ea-spf-hicp-rolling-current"),
    n("spf-core-hicp", "ECB SPF — Core HICP Current-Year Forecast", "ea-spf-core-rolling-current"),
    n("spf-gdp", "ECB SPF — Real GDP Growth Current-Year Forecast", "ea-spf-gdp-rolling-current"),
    n("spf-unemployment", "ECB SPF — Unemployment Current-Year Forecast", "ea-spf-unemployment-rolling-current"),
    n("spf-wages", "ECB SPF — Wage Growth Current-Year Forecast", "ea-spf-wage-rolling-current"),
  ],
  chartMetricIds: (["hicp", "core", "gdp", "unemployment", "wage"] as const).flatMap(component =>
    ["current", "next", "two-years", "lt"].map(horizon => `ea-spf-${component}-rolling-${horizon}`)
  ),
},

{
  id: "ea-inflation-expectations-market",
  metricId: "ea-inflation-comp-1y",
  title: "Market-Based Expectations",
  expectationGroup: "market",
  components: [
    n("inflation-comp-1y", "EUR Inflation Compensation — 1-Year", "ea-inflation-comp-1y"),
    n("inflation-comp-2y", "EUR Inflation Compensation — 2-Year", "ea-inflation-comp-2y"),
    n("inflation-comp-5y5y", "EUR Inflation Compensation — 5Y5Y", "ea-inflation-comp-5y5y"),
  ],
  chartMetricIds: [
    "ea-inflation-comp-1y",
    "ea-inflation-comp-2y",
    "ea-inflation-comp-5y",
    "ea-inflation-comp-10y",
    "ea-inflation-comp-5y5y",
  ],
},

    ],
    growth: [
      {
        id: "ea-gdp-card", metricId: "ea-gdp-qoq", yoyMetricId: "ea-gdp-yoy", title: "Real GDP",
        components: [n("qoq", "Real GDP QoQ", "ea-gdp-qoq"), n("yoy", "Real GDP YoY", "ea-gdp-yoy")],
      },
      {
  id: "ea-retail-sales-card",
  metricId: "ea-retail-sales-total-ex-motor-vehicles",
  yoyMetricId: "ea-retail-sales-yoy",
  chartMetricIds: ["ea-retail-sales-ex-fuel-yoy"],
  title: "Retail Sales",
  components: [
    n("food-drinks-tobacco", "Food / Drinks / Tobacco", "ea-retail-food-drinks-tobacco"),
    n("non-food-ex-fuel", "Non-Food ex Fuel", "ea-retail-non-food-ex-fuel"),
    n("automotive-fuel", "Automotive Fuel", "ea-retail-automotive-fuel"),
    n("total-ex-motor-vehicles", "Total ex Motor Vehicles", "ea-retail-sales-total-ex-motor-vehicles"),
    n("ex-fuel", "Retail Sales ex Fuel", "ea-retail-sales-ex-fuel"),
  ],
},

{
  id: "ea-pmi-card",
  metricId: "ea-sp-global-composite-pmi",
  title: "PMI",
  components: [
    n("manufacturing", "S&P Global Manufacturing", "ea-sp-global-manufacturing-pmi"),
    n("services", "S&P Global Services", "ea-sp-global-services-pmi"),
    n("composite", "S&P Global Composite", "ea-sp-global-composite-pmi"),
  ],
},
      {
        id: "ea-household-card", metricId: "ea-household-consumption", title: "Household Consumption",
        components: [n("household", "Household + NPISH final consumption", "ea-household-consumption")],
      },
      {
        id: "ea-capital-card", metricId: "ea-gfcf", title: "Gross Fixed Capital Formation",
        components: [n("gfcf", "Gross Fixed Capital Formation", "ea-gfcf")],
      },
      {
        id: "ea-government-card", metricId: "ea-government-consumption", title: "Government Consumption",
        components: [n("government", "Government Final Consumption", "ea-government-consumption")],
      },
      {
        id: "ea-exports-card", metricId: "ea-exports", title: "Exports",
        components: [n("total", "Total Exports", "ea-exports")],
      },
      {
        id: "ea-imports-card", metricId: "ea-imports", title: "Imports / Net Trade",
        components: [n("imports", "Total Imports", "ea-imports")],
      },
      
    ],
        jobs: [
      {
        id: "ea-unemployment-card",
        metricId: "ea-unemployment",
        title: "Unemployment Rate",
        components: [
          n("rate", "Unemployment Rate", "ea-unemployment"),
          n("persons", "Unemployed Persons", "ea-unemployed-persons"),
          n("long-term", "Long-Term Unemployment Rate", "ea-long-term-unemployment"),
        ],
      },

      {
        id: "ea-youth-card",
        metricId: "ea-youth-unemployment",
        title: "Youth Unemployment",
        components: [
          n("rate", "Youth Unemployment Rate", "ea-youth-unemployment"),
          n("persons", "Youth Unemployed Persons", "ea-youth-unemployed-persons"),
        ],
      },

      {
        id: "ea-employment-card",
        metricId: "ea-employment-yoy",
        title: "Employment",
        components: [
          n("employment", "Employment YoY", "ea-employment-yoy"),
          n("rate", "Employment Rate", "ea-employment-rate"),
          n("change", "Employment Change", "ea-employment-change"),
        ],
      },

      {
        id: "ea-inactivity-card",
        metricId: "ea-inactivity",
        title: "Economic Inactivity",
        components: [
          n("rate", "Inactivity Rate", "ea-inactivity"),
          n("population", "Inactive Population", "ea-inactive-population"),
          n("change", "Inactivity Change", "ea-inactivity-change"),
        ],
      },

      {
        id: "ea-vacancies-card",
        metricId: "ea-job-vacancies",
        title: "Job Vacancies",
        components: [
          n("rate", "Vacancy Rate", "ea-job-vacancies"),
        ],
      },

      {
        id: "ea-wages-card",
        metricId: "ea-wage-growth",
        title: "Wage Growth",
        chartMetricIds: ["ea-labour-cost-total-yoy"],
        components: [
          n("nonwage", "Non-wage costs YoY", "ea-labour-cost-nonwage-yoy"),
          n("business-costs", "Business economy, total labour costs YoY", "ea-labour-cost-business-yoy"),
          n("nonbusiness-costs", "(Mainly) non-business economy, total labour costs YoY", "ea-labour-cost-nonbusiness-yoy"),
          n("negotiated-wages", "Negotiated wages (actual)", "ea-negotiated-wages-yoy"),
          n("compensation-per-employee", "Compensation per employee YoY", "ea-compensation-employee-yoy"),
        ],
      },
    ],
  },
};

// Reclassify the existing country cards without adding or changing any
// indicator, component, series ID, or source definition.
const MACRO_CATEGORY_ORDER: MacroCategory[] = [
  "prices",
  "activity",
  "labour",
  "monetary",
  "expectations",
  "external",
];

const CATEGORY_SPEC_IDS: Record<Region, Record<MacroCategory, string[]>> = {
  US: {
    prices: ["us-cpi-card", "us-core-cpi-card", "us-pce-card", "us-core-pce-card", "us-ppi-card"],
    activity: ["us-gdp-card", "us-retail-sales-card", "us-pmi-card", "us-pce-growth-card", "us-investment-card", "us-government-card", "us-net-exports-card"],
    labour: ["us-unemployment-card", "us-payrolls-card", "us-participation-card", "us-jolts-card", "us-wages-card", "us-claims-card", "us-adp-card"],
    monetary: [],
    expectations: ["us-inflation-expectations-consumer", "us-inflation-expectations-wage", "us-inflation-expectations-business", "us-inflation-expectations-market", "us-inflation-expectations-model"],
    external: [],
  },
  UK: {
    prices: ["uk-cpi-card", "uk-cpih-card", "uk-core-card", "uk-goods-card", "uk-services-card", "uk-food-card", "uk-housing-card", "uk-ppi-card"],
    activity: ["uk-gdp-card", "uk-consumption-card", "uk-retail-sales-card", "uk-capital-card", "uk-pmi-card", "uk-net-trade-card"],
    labour: ["uk-unemployment-card", "uk-employment-card", "uk-inactivity-card", "uk-vacancies-card", "uk-wages-card", "uk-payrolled-card"],
    monetary: [],
    expectations: ["uk-inflation-expectations-consumer", "uk-inflation-expectations-business", "uk-inflation-expectations-wage", "uk-inflation-expectations-market", "uk-inflation-expectations-professional"],
    external: [],
  },
  EA: {
    prices: ["ea-hicp-card", "ea-core-card", "ea-food-card", "ea-energy-card", "ea-neig-card", "ea-services-card", "ea-ppi-card"],
    activity: ["ea-gdp-card", "ea-retail-sales-card", "ea-pmi-card", "ea-household-card", "ea-capital-card", "ea-government-card", "ea-exports-card", "ea-imports-card"],
    labour: ["ea-unemployment-card", "ea-youth-card", "ea-employment-card", "ea-inactivity-card", "ea-vacancies-card", "ea-wages-card"],
    monetary: [],
    expectations: ["ea-inflation-expectations-consumer", "ea-inflation-expectations-wage", "ea-inflation-expectations-business", "ea-inflation-expectations-market", "ea-inflation-expectations-professional"],
    external: [],
  },
};

export const DASHBOARD: Record<Region, Record<MacroCategory, IndicatorSpec[]>> = (() => {
  const grouped = {} as Record<Region, Record<MacroCategory, IndicatorSpec[]>>;

  for (const region of ["US", "UK", "EA"] as const) {
    const remaining = new Map(
      Object.values(SOURCE_DASHBOARD[region]).flat().map((spec) => [spec.id, spec])
    );
    const categories = {} as Record<MacroCategory, IndicatorSpec[]>;

    for (const category of MACRO_CATEGORY_ORDER) {
      categories[category] = CATEGORY_SPEC_IDS[region][category].map((id) => {
        const spec = remaining.get(id);
        if (!spec) throw new Error(`Unknown or repeated ${region} dashboard card: ${id}`);
        remaining.delete(id);
        return spec;
      });
    }

    if (remaining.size) {
      throw new Error(`Unmapped ${region} dashboard cards: ${[...remaining.keys()].join(", ")}`);
    }

    // Put the expenditure-side GDP components beneath the GDP headline so
    // they remain available in its detail card without taking front-row slots.
    const gdpCard = categories.activity.find((spec) => spec.id === `${region.toLowerCase()}-gdp-card`);
    if (gdpCard) {
      const componentCardIds: Record<Region, string[]> = {
        US: ["us-pce-growth-card", "us-investment-card", "us-government-card", "us-net-exports-card"],
        UK: ["uk-consumption-card", "uk-capital-card", "uk-net-trade-card"],
        EA: ["ea-household-card", "ea-capital-card", "ea-government-card", "ea-exports-card", "ea-imports-card"],
      };
      const cardsById = new Map(categories.activity.map((spec) => [spec.id, spec]));
      const movedNodes: UiNode[] = [];
      for (const cardId of componentCardIds[region]) {
        const card = cardsById.get(cardId);
        if (!card) continue;

        if (region === "UK") {
          // The UK cards publish distinct household, government, investment,
          // business-investment and net-trade series rather than one combined
          // measure for each topic. Keep those series as separate GDP children.
          movedNodes.push(...(card.components ?? []).map((node) => ({
            ...node,
            children: node.children?.map((child) => ({ ...child })),
          })));
          continue;
        }

        const root = (card.components ?? []).find((node) => node.metricId === card.metricId);
        if (root) {
          movedNodes.push({
            id: `${card.id}-gdp-component`,
            label: card.title ?? root.label,
            metricId: card.metricId,
            children: (card.components ?? [])
              .filter((node) => node !== root)
              .map((node) => ({ ...node, children: node.children?.map((child) => ({ ...child })) })),
          });
        } else {
          movedNodes.push(...(card.components ?? []).map((node) => ({ ...node })));
        }
      }
      gdpCard.components = [...(gdpCard.components ?? []), ...movedNodes];
      categories.activity = categories.activity.filter((spec) => !componentCardIds[region].includes(spec.id));
    }

    if (region === "UK") {
      // UK expectation tabs stop at household, business, market-based, and wage.
      categories.expectations = categories.expectations.filter(
        (spec) => spec.expectationGroup !== "professional",
      );
      const employmentCard = categories.labour.find((spec) => spec.id === "uk-employment-card");
      const inactivityCard = categories.labour.find((spec) => spec.id === "uk-inactivity-card");
      if (employmentCard && inactivityCard) {
        const inactivityRate = (inactivityCard.components ?? []).find((node) => node.metricId === inactivityCard.metricId);
        const inactivityDetails = (inactivityCard.components ?? [])
          .filter((node) => node !== inactivityRate)
          .map((node) => ({ ...node, children: node.children?.map((child) => ({ ...child })) }));
        employmentCard.components = [
          ...(employmentCard.components ?? []),
          { id: "economic-inactivity", label: inactivityCard.title ?? "Inactivity Rate", metricId: inactivityCard.metricId, children: inactivityDetails },
        ];
        categories.labour = categories.labour.filter((spec) => spec.id !== inactivityCard.id);
      }
    }

    if (region === "EA") {
      const headline = categories.prices.find((spec) => spec.id === "ea-hicp-card");
      const componentCardIds = ["ea-food-card", "ea-energy-card", "ea-neig-card"];
      const cardsById = new Map(categories.prices.map((spec) => [spec.id, spec]));

      if (headline) {
        const movedComponents: UiNode[] = [];

        for (const cardId of componentCardIds) {
          const card = cardsById.get(cardId);
          if (!card) continue;

          const root = (card.components ?? []).find((node) => node.metricId === card.metricId);
          if (root) {
            movedComponents.push({
              ...root,
              id: `${card.id}-headline-component`,
              label: card.title ?? root.label,
              children: (card.components ?? [])
                .filter((node) => node !== root)
                .map((node) => ({ ...node, children: node.children?.map((child) => ({ ...child })) })),
            });
          } else {
            movedComponents.push(...(card.components ?? []).map((node) => ({ ...node })));
          }
        }

        // Services remains a dedicated front-row card by design. Core HICP
        // also stays separate because it is an overlapping exclusion measure.
        headline.components = [
          ...(headline.components ?? []).filter(
            (node) => node.metricId !== "ea-hicp-yoy" &&
              node.metricId !== "ea-goods-hicp-yoy" &&
              node.metricId !== "ea-services-hicp-yoy",
          ),
          ...movedComponents,
        ];
        categories.prices = categories.prices.filter((spec) => !componentCardIds.includes(spec.id));
      }
    }

    grouped[region] = categories;
  }

  return grouped;
})();

export const REGION_LABEL: Record<Region, string> = {
  US: "United States",
  UK: "United Kingdom",
  EA: "Euro Area",
};

export const REGION_FLAG: Record<Region, string> = { US:"🇺🇸", UK:"🇬🇧", EA:"🇪🇺" };

export function flattenMetricIds(nodes: UiNode[] | undefined): string[] {
  if (!nodes) return [];
  const out: string[] = [];
  const walk = (xs: UiNode[]) => xs.forEach(x => {
    if (x.metricId) out.push(x.metricId);
    if (x.momMetricId) out.push(x.momMetricId);
    if (x.children) walk(x.children);
  });
  walk(nodes);
  return [...new Set(out)];
}
