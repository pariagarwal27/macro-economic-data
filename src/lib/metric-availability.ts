/** A missing value is not zero. Keep publisher limitations separate from
 * temporary fetch defects, without concealing either from audits. */
export function metricAvailability(metricId: string, hasHistory: boolean) {
  if (hasHistory) return { status: 'available', reason: null };
  if (['ea-vacant-posts', 'ea-vacancy-change'].includes(metricId)) return {
    status: 'not-published',
    reason: 'Eurostat publishes the euro-area vacancy rate but does not publish a comparable aggregate count of vacant posts. A count cannot be recovered from the rate alone.',
    source: 'https://ec.europa.eu/eurostat/statistics-explained/index.php?title=Job_vacancy_statistics',
  };
  if (/^ea-inflation-comp-(?:1y|2y|5y|10y|5y5y)$/.test(metricId)) return {
    status: 'requires-licensed-source',
    reason: 'This HICP inflation-swap quote requires a licensed LSEG Workspace session. Bond breakevens and model expectations are different measures and are not substitutes.',
    source: 'https://www.lseg.com/en/data-catalogue/fixed-income',
  };
  return { status: 'missing', reason: 'The configured source has not supplied a valid history.' };
}
