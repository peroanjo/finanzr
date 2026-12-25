import { reportingCurrency } from "../i18n";
import { getWorkspaceGeneration, onWorkspaceContextChange } from "./client";

const FRESH_TTL_MS = 2 * 60 * 1000;
const STALE_TTL_MS = 10 * 60 * 1000;
const MAX_CACHE_ENTRIES = 128;

interface CacheEntry<T = unknown> {
  data: T;
  storedAt: number;
  workspaceGeneration: number;
  currency: string;
}

interface InFlightEntry<T = unknown> {
  promise: Promise<T>;
  workspaceGeneration: number;
  currency: string;
  epoch: number;
}

const cache = new Map<string, CacheEntry>();
const inFlight = new Map<string, InFlightEntry>();
let invalidationEpoch = 0;

function matchesPrefixes(path: string, prefixes: readonly string[]): boolean {
  return prefixes.some((prefix) => path.startsWith(prefix));
}

function storeEntry<T>(
  path: string,
  data: T,
  workspaceGeneration: number,
  currency: string,
) {
  if (cache.has(path)) cache.delete(path);
  cache.set(path, {
    data,
    storedAt: Date.now(),
    workspaceGeneration,
    currency,
  });
  while (cache.size > MAX_CACHE_ENTRIES) {
    const oldestKey = cache.keys().next().value;
    if (oldestKey === undefined) break;
    cache.delete(oldestKey);
  }
}

export function clearChartCache() {
  invalidationEpoch += 1;
  cache.clear();
  inFlight.clear();
}

export function invalidateChartCache(prefixes?: string | readonly string[]) {
  if (!prefixes) {
    clearChartCache();
    return;
  }
  const list = typeof prefixes === "string" ? [prefixes] : prefixes;
  if (!list.length) return;
  invalidationEpoch += 1;
  for (const key of Array.from(cache.keys())) {
    if (matchesPrefixes(key, list)) cache.delete(key);
  }
  for (const key of Array.from(inFlight.keys())) {
    if (matchesPrefixes(key, list)) inFlight.delete(key);
  }
}

export function getCachedChart<T>(
  path: string,
): { data: T; fresh: boolean } | null {
  const entry = cache.get(path);
  if (!entry) return null;
  const currentGeneration = getWorkspaceGeneration();
  const currentCurrency = reportingCurrency.value;
  if (
    entry.workspaceGeneration !== currentGeneration ||
    entry.currency !== currentCurrency
  ) {
    cache.delete(path);
    return null;
  }
  const age = Date.now() - entry.storedAt;
  if (age > STALE_TTL_MS) {
    cache.delete(path);
    return null;
  }
  // Refresh LRU recency.
  cache.delete(path);
  cache.set(path, entry);
  return {
    data: entry.data as T,
    fresh: age < FRESH_TTL_MS,
  };
}

export function fetchChartWithCache<T>(
  path: string,
  fetcher: () => Promise<T>,
  options: { bypassCache?: boolean } = {},
): Promise<T> {
  const { bypassCache = false } = options;
  const currentGeneration = getWorkspaceGeneration();
  const currentCurrency = reportingCurrency.value;

  if (!bypassCache) {
    const cached = getCachedChart<T>(path);
    if (cached?.fresh) return Promise.resolve(cached.data);
    const active = inFlight.get(path);
    if (
      active &&
      active.workspaceGeneration === currentGeneration &&
      active.currency === currentCurrency
    ) {
      return active.promise as Promise<T>;
    }
  }

  const startEpoch = invalidationEpoch;
  const entry: InFlightEntry<T> = {
    promise: undefined as unknown as Promise<T>,
    workspaceGeneration: currentGeneration,
    currency: currentCurrency,
    epoch: startEpoch,
  };
  const promise = fetcher().then((data) => {
    if (
      inFlight.get(path) === entry &&
      getWorkspaceGeneration() === currentGeneration &&
      reportingCurrency.value === currentCurrency &&
      invalidationEpoch === startEpoch
    ) {
      storeEntry(path, data, currentGeneration, currentCurrency);
    }
    return data;
  });
  entry.promise = promise;
  // Always supersede any older in-flight entry for this path so an earlier slow
  // request cannot overwrite a newer bypassCache retry once both settle.
  inFlight.set(path, entry);

  const cleanup = () => {
    if (inFlight.get(path) === entry) {
      inFlight.delete(path);
    }
  };
  promise.then(cleanup, cleanup);
  return promise;
}

export function prefetchChart<T>(path: string, fetcher: () => Promise<T>) {
  const cached = getCachedChart<T>(path);
  if (cached?.fresh) return;
  void fetchChartWithCache(path, fetcher).catch(() => {
    // Prefetch errors are silent; explicit user interaction handles errors.
  });
}

onWorkspaceContextChange(clearChartCache);
