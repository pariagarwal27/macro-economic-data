import { getReleaseFetchContext } from "./release-fetch-context.js";

/** Bound each release request, including its response body. Routine history
 * ingestion retains the provider's existing request policy. */
export function createReleaseHttp(
  fetchSource: typeof fetch = (...args) => globalThis.fetch(...args),
  budgets = { regularMs: 8_000, documentMs: 30_000 },
): typeof fetch {
  return (input, init) => {
    const context = getReleaseFetchContext();
    if (!context) return fetchSource(input, init);
    const url = String(input instanceof Request ? input.url : input);
    const document = /\.(?:xlsx?|pdf|zip)(?:[?#]|$)|(?:format|type|extension)=(?:xlsx?|pdf|zip)/i.test(url);
    const caller = init?.signal ?? (input instanceof Request ? input.signal : undefined);
    const signals = [caller, context.signal, AbortSignal.timeout(document ? budgets.documentMs : budgets.regularMs)]
      .filter((signal): signal is AbortSignal => Boolean(signal));
    return fetchSource(input, {
      ...init,
      cache: "no-store",
      signal: AbortSignal.any(signals),
    });
  };
}

export const releaseHttp = createReleaseHttp();
