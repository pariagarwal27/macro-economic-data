export function validateReferencePeriod(metricId: string, period: string) {
  // Validate before any write; Date.parse alone normalizes dates such as February 31.
  const periodTime = Date.parse(`${period}T00:00:00Z`);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(period) ||
      !Number.isFinite(periodTime) || new Date(periodTime).toISOString().slice(0, 10) !== period) {
    throw new Error(`Invalid reference period for ${metricId}: ${period}`);
  }
}
