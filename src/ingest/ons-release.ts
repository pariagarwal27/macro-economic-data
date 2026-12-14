import { releaseHttp as fetch } from "./release-http";
import { parseOnsCsv } from "./ons-csv";
import type { RawPoint } from "./transforms";

type Options = { monthlyOnly?: boolean; scheduledAt: string; expectedPeriodDate?: string };
type Snapshot = { points: RawPoint[]; published: string | null };
type Flight = { promise: Promise<Snapshot>; controller: AbortController };

function publicationDate(value: string): string | null {
  const uk = value.match(/^(\d{2})[-/](\d{2})[-/](\d{4})$/);
  if (uk) return `${uk[3]}-${uk[2]}-${uk[1]}`;
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/London", year: "numeric", month: "2-digit", day: "2-digit",
  }).format(date) : null;
}

/** Race independent official endpoints. Slow requests remain in flight across
 * short polling windows, so retries can keep checking the responsive endpoint. */
export function createOnsReleaseFetcher(fetchSource: typeof fetch = (...args) => fetch(...args), settings = { pollWindowMs: 750 }) {
  const pending = new Map<string, Flight>();
  return async (uri: string, seriesId: string, options: Options): Promise<RawPoint[]> => {
    const urls = [
      `https://www.ons.gov.uk${uri}/data`,
      `https://www.ons.gov.uk/generator?format=csv&uri=${encodeURIComponent(uri)}`,
    ];
    const keyPrefix = `${options.scheduledAt}:${uri}:`;
    const attempts = urls.map((url, index) => {
      const key = keyPrefix + index;
      let flight = pending.get(key);
      if (!flight) {
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 15_000);
        const promise = (async (): Promise<Snapshot> => {
          const response = await fetchSource(url, { signal: controller.signal, cache: "no-store",
            headers: { Accept: index === 0 ? "application/json" : "text/csv", "User-Agent": "MacroHub/1.0" } });
          if (!response.ok) throw Error(`ONS ${response.status} for ${seriesId}`);
          if (index === 0) {
            const data = await response.json();
            if (String(data.description?.cdid).toUpperCase() !== seriesId.toUpperCase()) throw Error("ONS JSON series mismatch");
            const rows: Array<{ date: string; value: string }> = options.monthlyOnly
              ? data.months ?? [] : data.months?.length ? data.months : data.quarters?.length ? data.quarters : data.years ?? [];
            return { points: parseOnsCsv(rows.map(row => `${row.date},${row.value}`).join("\n"), options.monthlyOnly),
              published: publicationDate(data.description?.releaseDate ?? "") };
          }
          const text = await response.text();
          const cdid = text.match(/^"?CDID"?\s*,\s*"?([^"\r\n,]+)/mi)?.[1];
          if (cdid?.toUpperCase() !== seriesId.toUpperCase()) throw Error("ONS CSV series mismatch");
          return { points: parseOnsCsv(text, options.monthlyOnly),
            published: publicationDate(text.match(/^"?Release date"?\s*,\s*"?([^"\r\n,]+)/mi)?.[1] ?? "") };
        })().finally(() => {
          clearTimeout(timeout);
          if (pending.get(key)?.promise === promise) pending.delete(key);
        });
        flight = { promise, controller };
        pending.set(key, flight);
      }
      return flight.promise.then(snapshot => {
        const latest = snapshot.points.at(-1);
        const current = options.expectedPeriodDate
          ? latest?.date === options.expectedPeriodDate
          : snapshot.published != null && snapshot.published >= options.scheduledAt.slice(0, 10);
        if (!latest || !current) throw Error("ONS publication not current yet");
        return snapshot.points;
      });
    });
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      const result = await Promise.race([
        Promise.any(attempts).catch(() => [] as RawPoint[]),
        new Promise<RawPoint[]>(resolve => { timer = setTimeout(() => resolve([]), settings.pollWindowMs); }),
      ]);
      if (result.length) {
        for (let i = 0; i < urls.length; i++) pending.get(keyPrefix + i)?.controller.abort();
      }
      return result;
    } finally { clearTimeout(timer); }
  };
}

export const fetchOnsReleaseSeries = createOnsReleaseFetcher();
