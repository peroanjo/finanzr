import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { applyReportingCurrency } from "../i18n";
import { setWorkspaceContext } from "./client";
import {
  clearChartCache,
  fetchChartWithCache,
  getCachedChart,
  invalidateChartCache,
  prefetchChart,
} from "./chartCache";

describe("chartCache", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-06-01T12:00:00Z"));
    applyReportingCurrency("EUR");
    setWorkspaceContext("ws-alpha");
    clearChartCache();
  });

  afterEach(() => {
    vi.useRealTimers();
    applyReportingCurrency("EUR");
    clearChartCache();
  });

  it("serves fresh cached entries without re-fetching and transitions to stale after 2 minutes", async () => {
    const fetcher = vi.fn(async () => ({ value: 1 }));

    const first = await fetchChartWithCache("/fund-chart/a?range=1y", fetcher);
    const second = await fetchChartWithCache("/fund-chart/a?range=1y", fetcher);

    expect(first).toEqual({ value: 1 });
    expect(second).toEqual({ value: 1 });
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(getCachedChart("/fund-chart/a?range=1y")).toEqual({
      data: { value: 1 },
      fresh: true,
    });

    // After 2 minutes, entry is stale-while-revalidate (still readable, fresh=false)
    vi.advanceTimersByTime(2 * 60 * 1000 + 1);
    expect(getCachedChart("/fund-chart/a?range=1y")).toEqual({
      data: { value: 1 },
      fresh: false,
    });

    // After 10 minutes, entry expires completely
    vi.advanceTimersByTime(8 * 60 * 1000 + 1);
    expect(getCachedChart("/fund-chart/a?range=1y")).toBeNull();
  });

  it("clears cache on workspace switch and ignores late responses from the old workspace", async () => {
    let resolveOld!: (value: { secret: string }) => void;
    const oldPromise = fetchChartWithCache(
      "/stock-chart/1?range=1y",
      () =>
        new Promise<{ secret: string }>((resolve) => {
          resolveOld = resolve;
        }),
    );

    await fetchChartWithCache("/fund-chart/1?range=1y", async () => ({
      owner: "ws-alpha",
    }));
    expect(getCachedChart("/fund-chart/1?range=1y")).not.toBeNull();

    setWorkspaceContext("ws-beta");
    expect(getCachedChart("/fund-chart/1?range=1y")).toBeNull();

    resolveOld({ secret: "alpha-only" });
    await oldPromise;
    expect(getCachedChart("/stock-chart/1?range=1y")).toBeNull();
  });

  it("deduplicates concurrent in-flight requests (singleflight) and never caches errors", async () => {
    let resolveFetch!: (value: { ok: boolean }) => void;
    const fetcher = vi.fn(
      () =>
        new Promise<{ ok: boolean }>((resolve) => {
          resolveFetch = resolve;
        }),
    );

    prefetchChart("/crypto-chart/btc?range=1y", fetcher);
    const second = fetchChartWithCache("/crypto-chart/btc?range=1y", fetcher);
    expect(fetcher).toHaveBeenCalledTimes(1);

    resolveFetch({ ok: true });
    expect(await second).toEqual({ ok: true });

    const failing = vi.fn(async () => {
      throw new Error("boom");
    });
    await expect(
      fetchChartWithCache("/crypto-chart/eth?range=1y", failing),
    ).rejects.toThrow("boom");
    expect(getCachedChart("/crypto-chart/eth?range=1y")).toBeNull();
  });

  it("invalidates only matching prefixes and prevents pre-invalidation in-flight writes", async () => {
    await fetchChartWithCache("/fund-chart/1?range=1y", async () => ({
      kind: "fund",
    }));
    await fetchChartWithCache("/stock-chart/1?range=1y", async () => ({
      kind: "stock",
    }));

    let resolveInFlight!: (value: { version: number }) => void;
    const inFlight = fetchChartWithCache(
      "/fund-chart/2?range=1y",
      () =>
        new Promise<{ version: number }>((resolve) => {
          resolveInFlight = resolve;
        }),
    );

    invalidateChartCache(["/fund-chart/", "/investment-performance/fund"]);
    expect(getCachedChart("/fund-chart/1?range=1y")).toBeNull();
    expect(getCachedChart("/stock-chart/1?range=1y")).not.toBeNull();

    resolveInFlight({ version: 1 });
    await inFlight;
    expect(getCachedChart("/fund-chart/2?range=1y")).toBeNull();
  });

  it("bypasses cache on explicit retry and refreshes stored value", async () => {
    const fetcher = vi
      .fn<() => Promise<{ n: number }>>()
      .mockResolvedValueOnce({ n: 1 })
      .mockResolvedValueOnce({ n: 2 });

    expect(await fetchChartWithCache("/fund-chart/x", fetcher)).toEqual({
      n: 1,
    });
    expect(
      await fetchChartWithCache("/fund-chart/x", fetcher, {
        bypassCache: true,
      }),
    ).toEqual({ n: 2 });
    expect(fetcher).toHaveBeenCalledTimes(2);
    expect(getCachedChart("/fund-chart/x")?.data).toEqual({ n: 2 });
  });

  it("isolates cached entries across reporting currency changes without changing workspace", async () => {
    await fetchChartWithCache("/fund-chart/fx", async () => ({ ccy: "EUR" }));
    expect(getCachedChart("/fund-chart/fx")?.data).toEqual({ ccy: "EUR" });

    applyReportingCurrency("USD");
    expect(getCachedChart("/fund-chart/fx")).toBeNull();
  });

  it("prevents an older slow in-flight request from overwriting a newer bypassCache retry", async () => {
    let resolveSlow!: (value: { version: string }) => void;
    const slow = fetchChartWithCache(
      "/fund-chart/race",
      () =>
        new Promise<{ version: string }>((resolve) => {
          resolveSlow = resolve;
        }),
    );

    const retry = await fetchChartWithCache(
      "/fund-chart/race",
      async () => ({ version: "fresh-retry" }),
      { bypassCache: true },
    );
    expect(retry).toEqual({ version: "fresh-retry" });
    expect(getCachedChart("/fund-chart/race")?.data).toEqual({
      version: "fresh-retry",
    });

    // When the superseded slow request finally settles, it must NOT clobber the fresher retry.
    resolveSlow({ version: "stale-slow" });
    await slow;
    expect(getCachedChart("/fund-chart/race")?.data).toEqual({
      version: "fresh-retry",
    });
  });
});
