import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { clearChartCache } from "../api/chartCache";
import FundsView from "./FundsView.vue";
import StocksView from "./StocksView.vue";
import CryptoView from "./CryptoView.vue";

vi.mock("../api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/client")>()),
  api: vi.fn(),
}));
vi.mock("../components/FundPerformanceChart.vue", () => ({
  default: {
    name: "FundPerformanceChart",
    props: ["points", "mode"],
    template:
      '<div data-testid="perf-chart">{{ points.length }}-{{ mode }}</div>',
  },
}));
vi.mock("../components/FundPriceChart.vue", () => ({
  default: {
    name: "FundPriceChart",
    props: ["points", "orders", "averagePrice"],
    template: '<div data-testid="price-chart">{{ points.length }}</div>',
  },
}));
vi.mock("../components/CryptoCandlestickChart.vue", () => ({
  default: {
    name: "CryptoCandlestickChart",
    props: ["points", "operations", "averagePrice"],
    template: '<div data-testid="candle-chart">{{ points.length }}</div>',
  },
}));

const apiMock = vi.mocked(api);

const ACCOUNT_ID = "00000000-0000-0000-0000-000000000001";
const INST_ID = "00000000-0000-0000-0000-000000000020";

const perfPayload = (value = 1200) => ({
  range: "1y",
  account_id: "all",
  base_currency: "EUR",
  data: [
    { date: "2026-01-01", value: 1000, invested: 1000, pnl: 0, pnl_percent: 0 },
    {
      date: "2026-07-01",
      value,
      invested: 1000,
      pnl: value - 1000,
      pnl_percent: (value - 1000) / 10,
    },
  ],
});

const fundChartPayload = (close = 120) => ({
  instrument_id: INST_ID,
  ticker: "FUND.DE",
  currency: "EUR",
  base_currency: "EUR",
  range: "1y",
  data: [
    { date: "2026-01-01", close: 100 },
    { date: "2026-07-01", close },
  ],
});

const ohlcChartPayload = (close = 120) => ({
  instrument_id: INST_ID,
  ticker: "ASSET.DE",
  currency: "EUR",
  base_currency: "EUR",
  range: "1y",
  data: [
    { date: "2026-01-01", open: 99, high: 101, low: 98, close: 100 },
    { date: "2026-07-01", open: 119, high: 121, low: 118, close },
  ],
});

function installDefaultMocks(
  options: {
    holdAnalysis?: Promise<unknown>;
    holdRange6m?: Promise<unknown>;
    holdChart6m?: Promise<unknown>;
  } = {},
) {
  apiMock.mockImplementation(async (path, init) => {
    const method = (init?.method ?? "GET").toUpperCase();
    if (path === "/importers") return [];
    if (
      path === "/fund-accounts" ||
      path === "/stock-accounts" ||
      path === "/crypto-accounts"
    ) {
      return [
        {
          id: ACCOUNT_ID,
          name: "Main",
          platform: "Broker",
          type: "",
          currency: "EUR",
          importer_slug: null,
          importer_name: null,
        },
      ];
    }
    if (path.startsWith("/fund-analysis")) {
      if (options.holdAnalysis) await options.holdAnalysis;
      return {
        positions: [
          {
            instrument_id: INST_ID,
            kind: "fund",
            name: "Synth Fund",
            asset_class: "Equity",
            subtype: "Global",
            quantity: 10,
            cost: 1000,
            average_price: 100,
            current_price: 120,
            current_value: 1200,
            unrealized_pnl: 200,
            realized_pnl: null,
            currency: "EUR",
            base_currency: "EUR",
            return_percent: 0.2,
          },
        ],
        realized_pnl: 0,
        base_currency: "EUR",
      };
    }
    if (
      path.startsWith("/stock-analysis") ||
      path.startsWith("/crypto-analysis")
    ) {
      if (options.holdAnalysis) await options.holdAnalysis;
      const kind = path.startsWith("/stock") ? "stock" : "crypto";
      return [
        {
          instrument_id: INST_ID,
          kind,
          name: kind === "stock" ? "Synth Stock" : "Synth Coin",
          quantity: 10,
          cost: 1000,
          current_price: 120,
          current_value: 1200,
          unrealized_pnl: 200,
          realized_pnl: 0,
          currency: "EUR",
          base_currency: "EUR",
        },
      ];
    }
    if (
      path.startsWith("/orders") ||
      path.startsWith("/stock-orders") ||
      path.startsWith("/crypto-orders")
    ) {
      return [];
    }
    if (path === "/funds" || path === "/stocks" || path === "/cryptos") {
      const kind =
        path === "/funds" ? "fund" : path === "/stocks" ? "stock" : "crypto";
      const scheme = kind === "crypto" ? "crypto_symbol" : "isin";
      return [
        {
          id: INST_ID,
          kind,
          name: "Synth Asset",
          quote_currency: "EUR",
          identifiers: [
            { scheme, value: "SYNTH1", venue: "", is_primary: true },
            {
              scheme: "yahoo",
              value: "SYNTH1.DE",
              venue: "",
              is_primary: true,
            },
          ],
          asset_class: null,
          subtype: null,
          is_active: true,
        },
      ];
    }
    if (
      path === "/fund-prices" ||
      path === "/stock-prices" ||
      path === "/crypto-prices"
    ) {
      return [];
    }
    if (path === "/stock-splits") return [];
    if (method === "POST" && path.endsWith("-prices/fetch")) {
      return { results: [{ instrument_id: INST_ID, error: null }] };
    }
    if (path.startsWith("/investment-performance/")) {
      if (options.holdRange6m && path.includes("range=6m")) {
        await options.holdRange6m;
      }
      return perfPayload(path.includes("range=6m") ? 1150 : 1200);
    }
    if (path.startsWith("/fund-chart/")) {
      if (options.holdChart6m && path.includes("range=6m")) {
        await options.holdChart6m;
      }
      return fundChartPayload(path.includes("range=6m") ? 115 : 120);
    }
    if (path.startsWith("/stock-chart/") || path.startsWith("/crypto-chart/")) {
      if (options.holdChart6m && path.includes("range=6m")) {
        await options.holdChart6m;
      }
      return ohlcChartPayload(path.includes("range=6m") ? 115 : 120);
    }
    throw new Error(`Unexpected path: ${path}`);
  });
}

describe("Phase 2 investment chart performance and UX", () => {
  const storage = new Map<string, string>();

  beforeEach(() => {
    clearChartCache();
    storage.clear();
    vi.stubGlobal("localStorage", {
      clear: () => storage.clear(),
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => storage.set(key, value),
      removeItem: (key: string) => storage.delete(key),
    });
    apiMock.mockReset();
    window.history.replaceState({}, "", "/app/fondos");
  });

  afterEach(() => {
    vi.useRealTimers();
    clearChartCache();
  });

  it.each([
    ["FundsView", FundsView, "/investment-performance/fund?"],
    ["StocksView", StocksView, "/investment-performance/stock?"],
    ["CryptoView", CryptoView, "/investment-performance/crypto?"],
  ] as const)(
    "%s starts performance loading in parallel with analysis on initial all-accounts load",
    async (_name, View, perfPrefix) => {
      let releaseAnalysis!: () => void;
      const holdAnalysis = new Promise<void>((resolve) => {
        releaseAnalysis = resolve;
      });
      installDefaultMocks({ holdAnalysis });

      const wrapper = mount(View);
      await flushPromises();

      // Even while analysis is still pending, performance MUST already have been requested!
      expect(
        apiMock.mock.calls.some(([path]) =>
          String(path).startsWith(perfPrefix),
        ),
      ).toBe(true);

      releaseAnalysis();
      await flushPromises();
      expect(wrapper.get('[data-testid="perf-chart"]').text()).toBe("2-value");
      wrapper.unmount();
    },
  );

  it.each([
    ["FundsView", FundsView, "/fund-chart/", '[data-testid="price-chart"]'],
    ["StocksView", StocksView, "/stock-chart/", '[data-testid="candle-chart"]'],
    [
      "CryptoView",
      CryptoView,
      "/crypto-chart/",
      '[data-testid="candle-chart"]',
    ],
  ] as const)(
    "%s caches performance and asset charts across reopen, range toggles, and remounts, and invalidates on price refresh",
    async (_name, View, chartPrefix, chartTestId) => {
      installDefaultMocks();
      const first = mount(View);
      await flushPromises();

      const row = first.get(".fund-position-row");
      await row.trigger("click");
      await flushPromises();
      expect(first.get(chartTestId).text()).toBe("2");
      expect(
        apiMock.mock.calls.filter(([p]) => String(p).startsWith(chartPrefix)),
      ).toHaveLength(1);

      // Close and reopen the same asset -> 0 extra API calls!
      await row.trigger("click");
      await row.trigger("click");
      await flushPromises();
      expect(first.get(chartTestId).text()).toBe("2");
      expect(
        apiMock.mock.calls.filter(([p]) => String(p).startsWith(chartPrefix)),
      ).toHaveLength(1);

      // Unmount and remount view (simulating section navigation) -> 0 extra performance calls!
      const perfCallsBeforeRemount = apiMock.mock.calls.filter(([p]) =>
        String(p).startsWith("/investment-performance/"),
      ).length;
      first.unmount();

      const second = mount(View);
      await flushPromises();
      expect(second.get('[data-testid="perf-chart"]').text()).toBe("2-value");
      expect(
        apiMock.mock.calls.filter(([p]) =>
          String(p).startsWith("/investment-performance/"),
        ),
      ).toHaveLength(perfCallsBeforeRemount);

      // Refreshing prices invalidates the chart cache and re-fetches performance.
      await second.get(".inv-refresh-btn").trigger("click");
      await flushPromises();
      expect(
        apiMock.mock.calls.filter(([p]) =>
          String(p).startsWith("/investment-performance/"),
        ),
      ).toHaveLength(perfCallsBeforeRemount + 1);
      second.unmount();
    },
  );

  it("keeps hero and inline asset charts mounted while switching ranges (no canvas unmount flicker)", async () => {
    let releasePerf6m!: () => void;
    let releaseChart6m!: () => void;
    const holdRange6m = new Promise<void>((resolve) => {
      releasePerf6m = resolve;
    });
    const holdChart6m = new Promise<void>((resolve) => {
      releaseChart6m = resolve;
    });
    installDefaultMocks({ holdRange6m, holdChart6m });

    const wrapper = mount(FundsView);
    await flushPromises();

    // Open inline asset chart first so both hero and inline charts are rendered.
    await wrapper.get(".fund-position-row").trigger("click");
    await flushPromises();
    expect(wrapper.find('[data-testid="perf-chart"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="price-chart"]').exists()).toBe(true);

    // Switch hero range to 6M while 6M is pending -> chart stays mounted with .is-refreshing!
    const hero6m = wrapper
      .findAll(".inv-hero .fund-range-control button")
      .find((b) => b.text() === "6M")!;
    await hero6m.trigger("click");
    expect(wrapper.find('[data-testid="perf-chart"]').exists()).toBe(true);
    expect(wrapper.get(".inv-chart-stage").classes()).toContain(
      "is-refreshing",
    );
    expect(
      wrapper.find(".inv-chart-stage .inv-chart-refresh-pill").exists(),
    ).toBe(true);

    // Switch inline asset chart range to 6M while pending -> inline chart stays mounted too!
    const inline6m = wrapper
      .findAll(".fund-inline-price-panel .fund-range-control button")
      .find((b) => b.text() === "6M")!;
    await inline6m.trigger("click");
    expect(wrapper.find('[data-testid="price-chart"]').exists()).toBe(true);
    expect(wrapper.get(".inv-drawer-body").classes()).toContain(
      "is-refreshing",
    );

    releasePerf6m();
    releaseChart6m();
    await flushPromises();
    expect(wrapper.get(".inv-chart-stage").classes()).not.toContain(
      "is-refreshing",
    );
    expect(wrapper.get(".inv-drawer-body").classes()).not.toContain(
      "is-refreshing",
    );
    wrapper.unmount();
  });

  it("prefetches an asset chart after 180ms hover so clicking opens with zero extra requests", async () => {
    vi.useFakeTimers();
    installDefaultMocks();
    const wrapper = mount(StocksView);
    await flushPromises();

    const row = wrapper.get(".fund-position-row");
    // Brief hover (< 180ms) cancels cleanly without firing any chart request.
    await row.trigger("pointerenter");
    vi.advanceTimersByTime(100);
    await row.trigger("pointerleave");
    vi.advanceTimersByTime(200);
    expect(
      apiMock.mock.calls.filter(([p]) => String(p).startsWith("/stock-chart/")),
    ).toHaveLength(0);

    // Sustained hover (>= 180ms) prefetches once.
    await row.trigger("pointerenter");
    vi.advanceTimersByTime(180);
    await flushPromises();
    expect(
      apiMock.mock.calls.filter(([p]) => String(p).startsWith("/stock-chart/")),
    ).toHaveLength(1);

    // Clicking the row opens instantly from cache with 0 extra requests.
    await row.trigger("click");
    await flushPromises();
    expect(wrapper.get('[data-testid="candle-chart"]').text()).toBe("2");
    expect(
      apiMock.mock.calls.filter(([p]) => String(p).startsWith("/stock-chart/")),
    ).toHaveLength(1);
    wrapper.unmount();
  });

  it("shows loading skeleton instead of flashing insufficient history during account switches", async () => {
    installDefaultMocks();
    const wrapper = mount(FundsView);
    await flushPromises();

    let releaseAccountAnalysis!: () => void;
    const holdAccountAnalysis = new Promise<void>((resolve) => {
      releaseAccountAnalysis = resolve;
    });
    installDefaultMocks({ holdAnalysis: holdAccountAnalysis });

    await wrapper.get(".fund-account-actions select").setValue(ACCOUNT_ID);
    await Promise.resolve();

    // While the selected account's analysis is pending, the hero shows the loading skeleton
    // rather than flashing the "insufficient history" empty state.
    expect(wrapper.find(".inv-chart-skeleton").exists()).toBe(true);
    expect(wrapper.text()).not.toContain("Histórico insuficiente");

    releaseAccountAnalysis();
    await flushPromises();
    expect(wrapper.get('[data-testid="perf-chart"]').text()).toBe("2-value");
    wrapper.unmount();
  });
});
