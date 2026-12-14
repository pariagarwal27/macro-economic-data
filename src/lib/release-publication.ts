/** Reference months with established publication conventions. Fed model
 * estimates use the current month; CPI and DMP report the preceding month.
 * Do not apply a blanket monthly lag: other publishers use different lags. */
export function expectedPublicationPeriod(metricId: string, scheduledAt: string): string | undefined {
  if (!/^\d{4}-\d{2}-\d{2}(?:T|$)/.test(scheduledAt)) return undefined;
  const month = scheduledAt.slice(0, 7);
  if (metricId.startsWith('us-ppi-')) {
    const date = new Date(`${month}-01T00:00:00Z`);
    date.setUTCMonth(date.getUTCMonth() - 1);
    return date.toISOString().slice(0, 10);
  }
  if (/^us-cleveland-exp-inf-/.test(metricId)) return `${month}-01`;
  if (metricId === "uk-gdp-mom") {
    const date = new Date(`${month}-01T00:00:00Z`);
    if (!Number.isFinite(date.getTime())) return undefined;
    date.setUTCMonth(date.getUTCMonth() - 2);
    return date.toISOString().slice(0, 10);
  }
  if (!metricId.startsWith('uk-dmp-') && !/^us-(?:(?:core-)?sticky-cpi|flexible-cpi|cleveland-(?:median-cpi|trimmed-cpi))(?:-mom)?$/.test(metricId)) return undefined;
  const date = new Date(`${month}-01T00:00:00Z`);
  if (!Number.isFinite(date.getTime())) return undefined;
  date.setUTCMonth(date.getUTCMonth() - 1);
  return date.toISOString().slice(0, 10);
}
