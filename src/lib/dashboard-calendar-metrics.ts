import { METRICS } from '@/catalog/metrics';
import { DASHBOARD, type Region } from '@/components/macro-ui-hierarchy';
import { calendarMetricName, shouldShowCalendarMetric } from './economic-calendar-metrics';

const UK_INFLATION_CARDS_HIDDEN_FROM_FRONT = new Set([
  'uk-food-card',
  'uk-goods-card',
  'uk-housing-card',
]);

/** Front-card series, their published rate pairs, and continuous metrics. */
export function getDashboardCalendarMetrics() {
  const displayed = new Set<string>();
  const titles = new Map<string, string>();
  for (const [region, categories] of Object.entries(DASHBOARD) as [Region, typeof DASHBOARD[Region]][]) {
    for (const spec of Object.values(categories).flat()) {
      if (region === 'UK' && UK_INFLATION_CARDS_HIDDEN_FROM_FRONT.has(spec.id)) continue;

      for (const id of [spec.metricId, spec.yoyMetricId, spec.momMetricId]) {
        if (id) displayed.add(id);
      }
      // Retail chart-only YoY and rolling 3M/3M views are derived/alternate
      // presentation series, not separate ONS release diary events. Keep the
      // two published monthly headline measures registered below.
      if (spec.id !== 'uk-retail-sales-card') {
        for (const id of spec.chartMetricIds ?? []) displayed.add(id);
      }
      if (region === 'UK' && spec.title) {
        if (spec.yoyMetricId) titles.set(spec.yoyMetricId, `${spec.title} YoY`);
        if (spec.momMetricId) titles.set(spec.momMetricId, `${spec.title} MoM`);
      } else if (spec.title) {
        titles.set(spec.metricId, spec.title);
      }
    }
  }
  // The claims card displays two separately published weekly readings.
  for (const [id, name] of [
    ['uk-retail-sales-total-ex-fuel', 'Retail Sales Headline MoM'],
    ['uk-retail-sales-ex-fuel', 'Retail Sales ex Fuel MoM'],
  ]) {
    displayed.add(id);
    titles.set(id, name);
  }
  // PMI readings live under card components and need explicit calendar rows.
  for (const [id, name] of [
    ['uk-sp-global-manufacturing-pmi', 'UK S&P Global Manufacturing PMI'],
    ['uk-sp-global-services-pmi', 'UK S&P Global Services PMI'],
    ['uk-sp-global-composite-pmi', 'UK S&P Global Composite PMI'],
    ['ea-sp-global-manufacturing-pmi', 'Euro Area S&P Global Manufacturing PMI'],
    ['ea-sp-global-services-pmi', 'Euro Area S&P Global Services PMI'],
    ['ea-sp-global-composite-pmi', 'Euro Area S&P Global Composite PMI'],
  ]) {
    displayed.add(id);
    titles.set(id, name);
  }
  // Keep both in the release diary rather than only the card's primary metric.
  for (const id of ['us-initial-claims', 'us-continuing-claims']) {
    displayed.add(id);
    const metric = METRICS.find(item => item.id === id);
    if (metric) titles.set(id, metric.name);
  }
  // UMich publishes preliminary and final readings for both inflation horizons.
  // Keep each horizon in the calendar so its release date and actual value are
  // visible even when the final value matches the preliminary estimate.
  for (const [id, name] of [
    ['us-umich-inflation-exp-1y', 'UMich Inflation Expectations 1Y'],
    ['us-umich-inflation-exp-5y', 'UMich Inflation Expectations 5Y'],
  ]) {
    displayed.add(id);
    titles.set(id, name);
  }
  displayed.add('us-adp-change');
  titles.set('us-adp-change', 'ADP Nonfarm Private Employment Change');
  // The payrolls card uses the level as its primary metric, but the monthly
  // NFP change is the headline Employment Situation release.
  displayed.add('us-nfp');
  titles.set('us-nfp', 'Nonfarm Payrolls Change');
  displayed.add('us-umich-sentiment');
  titles.set('us-umich-sentiment', 'UMich Consumer Sentiment');
  for (const [id, name] of [
    ['ea-retail-sales', 'Euro Area Retail Sales YoY'],
    ['ea-retail-sales-mom', 'Euro Area Retail Sales MoM'],
  ]) {
    displayed.add(id);
    titles.set(id, name);
  }
  // The PMI card's sector readings are component metrics, not card roots.
  // Register them so their scheduled releases and available consensus appear.
  for (const [id, name] of [
    ['us-ism-manufacturing-pmi', 'US ISM Manufacturing PMI'],
    ['us-ism-services-pmi', 'US ISM Services PMI'],
    ['us-sp-global-manufacturing-pmi', 'US S&P Global Manufacturing PMI'],
    ['us-sp-global-services-pmi', 'US S&P Global Services PMI'],
  ]) {
    displayed.add(id);
    titles.set(id, name);
  }
  for (const [id, name] of [
    ['us-ppi-final-demand', 'Headline PPI YoY'],
    ['us-ppi-final-demand-mom', 'Headline PPI MoM'],
    ['us-ppi-core', 'Core PPI YoY'],
    ['us-ppi-core-mom', 'Core PPI MoM'],
  ]) {
    displayed.add(id);
    titles.set(id, name);
  }
  // One SPF row per main component, comparing successive survey vintages
  // for the same 2026 target year. Other horizons remain chart choices.
  for (const metric of METRICS) {
    if (metric.region === 'EA' && metric.releaseName === 'ECB Survey of Professional Forecasters') displayed.delete(metric.id);
  }
  for (const [id, name] of [
    ['ea-spf-hicp-target-2026', 'ECB SPF HICP (2026)'],
    ['ea-spf-gdp-target-2026', 'ECB SPF Real GDP growth (2026)'],
    ['ea-spf-unemployment-target-2026', 'ECB SPF Unemployment rate (2026)'],
    ['ea-spf-wage-target-2026', 'ECB SPF Wage growth (2026)'],
  ]) {
    displayed.add(id);
    titles.set(id, name);
  }
  // PCE diary rows should report published inflation rates, not price-index levels.
  for (const [id, name] of [
    ['us-pce-mom', 'PCE (Headline) MoM'],
    ['us-pce-yoy', 'PCE (Headline) YoY'],
    ['us-core-pce-yoy', 'PCE (Core) YoY'],
    ['us-core-pce-mom', 'PCE (Core) MoM'],
    ['us-cleveland-median-pce', 'Cleveland Fed Median PCE YoY'],
    ['us-cleveland-median-pce-mom', 'Cleveland Fed Median PCE MoM'],
  ]) {
    displayed.add(id);
    titles.set(id, name);
  }
  for (const id of ["us-sticky-cpi", "us-core-sticky-cpi", "us-cleveland-median-pce", "us-dallas-trimmed-mean-pce", "us-cleveland-median-cpi", "us-cleveland-trimmed-cpi"]) {
    displayed.add(id);
    const metric = METRICS.find(item => item.id === id);
    if (metric) titles.set(id, metric.name);
  }
  const visibleMetrics = METRICS.filter(metric =>
    (displayed.has(metric.id) || metric.frequency === "daily" || metric.frequency === "hourly") &&
    shouldShowCalendarMetric(metric, METRICS),
  );
  return visibleMetrics.map(metric => ({
    ...metric,
    name: titles.get(metric.id) ?? calendarMetricName(metric),
  }));
}
