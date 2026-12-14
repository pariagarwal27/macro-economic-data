import { AsyncLocalStorage } from "node:async_hooks";

const context = new AsyncLocalStorage();

/** @template T @param {() => T} load @param {{scheduledAt?: string, expectedPeriodDate?: string, signal?: AbortSignal}} [options] @returns {T} */
export function withFreshReleaseFetch(load, options = {}) {
  return context.run(options, load);
}

export function isFreshReleaseFetch() {
  return context.getStore() !== undefined;
}

export function getReleaseFetchContext() { return context.getStore(); }
