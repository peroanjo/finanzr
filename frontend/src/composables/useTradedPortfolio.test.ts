import { ref } from "vue";
import { describe, expect, it } from "vitest";
import type {
  InstrumentKind,
  TradedInstrument,
  TradedPosition,
  TradedPrice,
  TradedSplit,
  TradedTransaction,
} from "../types/api";
import {
  useTradedPortfolio,
  type TradedKindFilter,
} from "./useTradedPortfolio";

function position(
  kind: InstrumentKind,
  overrides: Partial<TradedPosition> = {},
): TradedPosition {
  return {
    instrument_id: kind,
    instrument_kind: kind,
    name: `Synthetic ${kind}`,
    identifier: `ID-${kind}`,
    ticker: "",
    quantity: 2,
    cost: 100,
    average_price: 50,
    current_price: 60,
    current_value: 120,
    unrealized_pnl: 20,
    realized_pnl: 5,
    return_percent: 0.2,
    currency: "EUR",
    quote_currency: "EUR",
    base_currency: "EUR",
    asset_class: null,
    subtype: null,
    ...overrides,
  };
}

function transaction(
  kind: InstrumentKind,
  overrides: Partial<TradedTransaction> = {},
): TradedTransaction {
  return {
    id: `trade-${kind}`,
    account_id: "example",
    account_name: "Synthetic account",
    platform: "",
    asset_name: `Synthetic ${kind}`,
    instrument_id: kind,
    instrument_kind: kind,
    trade_date: "2025-01-02",
    settlement_date: null,
    operation_type: "buy",
    cash_flow_type: "contribution",
    quantity: "2.000000000000000000",
    unit_price: 60,
    net_amount: 120,
    fee: 0,
    currency: "USD",
    base_currency: "EUR",
    base_unit_price: 50,
    base_net_amount: 100,
    base_fee: 0,
    fx_rate_to_base: 0.8333,
    fx_rate_date: "2025-01-02",
    fx_source: "synthetic",
    market: "",
    provider_operation_type: "",
    isin: "SYNTHETIC",
    ...overrides,
  };
}

function setup(items: TradedPosition[], trades: TradedTransaction[] = []) {
  const sources = {
    positions: ref(items),
    transactions: ref(trades),
    instruments: ref<TradedInstrument[]>(
      items.map((item) => ({
        id: item.instrument_id,
        kind: item.instrument_kind,
        name: item.name,
        quote_currency: "EUR",
        identifiers: [],
        isin: item.identifier,
        symbol: "",
        ticker: "",
        asset_class: null,
        subtype: null,
        is_active: true,
        provider: null,
      })),
    ),
    prices: ref<TradedPrice[]>([]),
    splits: ref<TradedSplit[]>([]),
    realizedPnl: ref(13),
    realizedPnlByKind: ref({ fund: 7, stock: 3, etf: 2, crypto: 1 }),
    selectedInstrumentId: ref(items[0]?.instrument_id ?? ""),
    kindFilter: ref<TradedKindFilter>("all"),
    locale: ref("en"),
  };
  return { ...sources, portfolio: useTradedPortfolio(sources) };
}

describe("useTradedPortfolio", () => {
  it.each<InstrumentKind>(["fund", "stock", "etf", "crypto"])(
    "computes %s KPIs and normalizes overview positions",
    (kind) => {
      const { portfolio } = setup([
        position(kind),
        position(kind, {
          instrument_id: "closed",
          quantity: 0,
          cost: 0,
          current_value: null,
          current_price: null,
        }),
      ]);
      expect(
        portfolio.openPositions.value.map((item) => item.instrument_id),
      ).toEqual([kind]);
      expect(portfolio.totalValue.value).toBe(120);
      expect(portfolio.totalCost.value).toBe(100);
      expect(portfolio.unrealizedPnl.value).toBe(20);
      expect(portfolio.realizedPnl.value).toBe(13);
      expect(portfolio.totalPnl.value).toBe(33);
      expect(portfolio.openReturn.value).toBe(0.2);
      expect(portfolio.pricedPositions.value).toBe(1);
      expect(portfolio.averagePrice.value).toBe(50);
      expect(portfolio.normalizedTopPositions.value).toEqual([
        expect.objectContaining({
          assetKey: `${kind}:${kind}`,
          displayIdentifier: `ID-${kind}`,
          returnPercent: 0.2,
        }),
      ]);
    },
  );

  it("uses the mixed breakdown across all kinds while filtering KPIs and ranking by value", () => {
    const { portfolio, kindFilter } = setup([
      position("fund", { name: "Synthetic 10" }),
      position("stock", { name: "Synthetic 2", current_value: 360 }),
      position("crypto", {
        current_price: null,
        current_value: null,
        unrealized_pnl: null,
      }),
      position("etf", { quantity: 0, current_value: 0 }),
    ]);
    expect(
      portfolio.sortedPositions.value.map((item) => item.instrument_id),
    ).toEqual(["stock", "fund", "crypto"]);
    portfolio.sortPositions("name");
    expect(portfolio.ariaSort("name")).toBe("ascending");
    expect(
      portfolio.sortedPositions.value.map((item) => item.instrument_id),
    ).toEqual(["stock", "fund", "crypto"]);
    portfolio.sortPositions("name");
    expect(portfolio.ariaSort("name")).toBe("descending");
    expect(
      portfolio.sortedPositions.value.map((item) => item.instrument_id),
    ).toEqual(["crypto", "fund", "stock"]);
    expect(
      portfolio.topPositions.value.map((item) => item.instrument_id),
    ).toEqual(["stock", "fund", "crypto"]);
    expect(portfolio.kindBreakdown.value).toEqual([
      { kind: "fund", count: 1, cost: 100, value: 120, share: 0.25 },
      { kind: "stock", count: 1, cost: 100, value: 360, share: 0.75 },
      { kind: "crypto", count: 1, cost: 100, value: 0, share: 0 },
    ]);
    kindFilter.value = "fund";
    expect(portfolio.totalValue.value).toBe(120);
    expect(portfolio.totalPnl.value).toBe(27);
    expect(portfolio.kindBreakdown.value).toHaveLength(3);
    kindFilter.value = "etf";
    expect(portfolio.sortedPositions.value).toEqual([]);
    expect(portfolio.realizedPnl.value).toBe(2);
  });

  it("applies only the selected ETF's splits to earlier chart operations in base currency", () => {
    const sharedIdentityTrade = transaction("stock");
    const etfTrade = transaction("etf");
    const sameDay = transaction("etf", {
      id: "same-day",
      trade_date: "2025-02-01",
    });
    const { portfolio, selectedInstrumentId, splits, prices } = setup(
      [position("etf"), position("stock")],
      [etfTrade, sameDay, sharedIdentityTrade],
    );
    splits.value = [
      {
        id: "etf-split",
        instrument_id: "etf",
        effective_date: "2025-02-01",
        ratio: 4,
        source: "manual",
      },
      {
        id: "other-split",
        instrument_id: "stock",
        effective_date: "2025-02-01",
        ratio: 2,
        source: "manual",
      },
    ];
    prices.value = [
      {
        id: "quote",
        instrument_id: "etf",
        quoted_at: "2025-02-05",
        close: 15,
        currency: "USD",
        base_close: 12.5,
        base_currency: "EUR",
        fx_rate_to_base: 0.8333,
        fx_rate_date: "2025-02-05",
        fx_source: "synthetic",
        source: "manual",
      },
    ];
    expect(portfolio.selectedOrders.value).toEqual([etfTrade, sameDay]);
    expect(etfTrade.quantity).toBe("2.000000000000000000");
    expect(portfolio.selectedChartOrders.value).toEqual([
      expect.objectContaining({
        quantity: 8,
        unit_price: 12.5,
        net_amount: 100,
        chartAdjustment: {
          id: "stock-splits:etf-split",
          kind: "stock_splits",
          splits: [{ id: "etf-split", ratio: 4, effective_date: "2025-02-01" }],
        },
      }),
      expect.objectContaining({ quantity: 2, unit_price: 50, id: "same-day" }),
    ]);
    expect(portfolio.selectedPrice.value?.id).toBe("quote");
    selectedInstrumentId.value = "stock";
    expect(portfolio.selectedChartOrders.value[0]).toMatchObject({
      quantity: 4,
      unit_price: 25,
    });
    expect(portfolio.selectedPrice.value).toBeNull();
  });

  it("computes openReturn only over priced open holdings and marks entirely unpriced portfolios unavailable", () => {
    const priced = position("stock", {
      cost: 100,
      current_price: 60,
      current_value: 120,
      unrealized_pnl: 20,
      return_percent: 0.2,
    });
    const unpriced = position("crypto", {
      cost: 100,
      current_price: null,
      current_value: null,
      unrealized_pnl: null,
      return_percent: null,
    });

    const partial = setup([priced, unpriced]);
    expect(partial.portfolio.pricedPositions.value).toBe(1);
    expect(partial.portfolio.unpricedPositionsCount.value).toBe(1);
    expect(partial.portfolio.hasPartialPriceCoverage.value).toBe(true);
    expect(partial.portfolio.pricedCost.value).toBe(100);
    expect(partial.portfolio.totalCost.value).toBe(200);
    expect(partial.portfolio.totalValue.value).toBe(120);
    expect(partial.portfolio.unrealizedPnl.value).toBe(20);
    expect(partial.portfolio.openReturn.value).toBeCloseTo(0.2, 10);

    const allUnpriced = setup([unpriced]);
    expect(allUnpriced.portfolio.pricedPositions.value).toBe(0);
    expect(allUnpriced.portfolio.hasPricedPositions.value).toBe(false);
    expect(allUnpriced.portfolio.hasPartialPriceCoverage.value).toBe(false);
    expect(allUnpriced.portfolio.totalValue.value).toBeNull();
    expect(allUnpriced.portfolio.unrealizedPnl.value).toBeNull();
    expect(allUnpriced.portfolio.openReturn.value).toBeNull();
    expect(allUnpriced.portfolio.totalPnl.value).toBeNull();
    expect(allUnpriced.portfolio.realizedPnl.value).toBe(13);
  });

  it("preserves quantity_exact on crypto chart operations", () => {
    const cryptoTrade = transaction("crypto", {
      quantity: "0.000000123456789012",
      symbol: "SYN",
      unit_price: 0.00042,
      base_unit_price: 0.00042,
      currency: "EUR",
      base_currency: "EUR",
    });
    const { portfolio } = setup([position("crypto")], [cryptoTrade]);
    expect(portfolio.selectedChartOrders.value[0]).toMatchObject({
      quantity_exact: "0.000000123456789012",
      unit_price: 0.00042,
    });
  });
});
