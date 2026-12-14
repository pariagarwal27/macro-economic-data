type DisplayRelease = {
  periodDate: string;
  releasedAt: string;
  notes: string | null;
  expectedValue?: number | null;
  priorPeriodValue?: number | null;
};

/** Release metadata belongs to its reference period. A newer observation from
 * a historical snapshot does not establish a new publication timestamp. */
export function pickDisplayRelease<T extends DisplayRelease>(rows: readonly T[], latestPeriod: string | null): T | null {
  const isInvesting = (row: T) => (row.notes ?? '').includes('investing calendar:');
  const score = (row: T) => (row.expectedValue != null ? 4 : 0) + (isInvesting(row) ? 2 : 0) + (row.priorPeriodValue != null ? 1 : 0);
  if (latestPeriod) {
    const pool = rows.filter(row => row.periodDate === latestPeriod);
    return [...pool].sort((a, b) => Date.parse(b.releasedAt) - Date.parse(a.releasedAt) || score(b) - score(a))[0] ?? null;
  }
  return rows.find(isInvesting) ?? rows[0] ?? null;
}
