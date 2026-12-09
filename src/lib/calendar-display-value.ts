import { round } from '../ingest/transforms';

/** Official releases are stored in catalog units; imported calendar prints are not. */
export function calendarDisplayValue(
  official: number | null | undefined,
  imported: number | null | undefined,
  importedScale: number,
): number | null {
  if (official != null && Number.isFinite(official)) return round(official);
  if (imported != null && Number.isFinite(imported)) return round(imported * importedScale);
  return null;
}
