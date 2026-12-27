import { computed, ref, type Ref } from "vue";
import { applyStockSplitChartOperations } from "../domain/chartOperations";
import { toInvestmentOverviewPosition } from "../domain/investments";
import type {
  InstrumentKind,
  StockOrder,
  TradedInstrument,
  TradedPosition,
  TradedPrice,
  TradedSplit,
  TradedTransaction,
} from "../types/api";

export type TradedKindFilter = "all" | InstrumentKind;
type Source<T> = Readonly<Ref<T>>;
export type TradedPositionSortKey =
  "name" | "quantity" | "price" | "cost" | "value" | "pnl" | "return";

interface TradedPortfolioOptions {
  positions: Source<TradedPosition[]>;
  transactions: Source<TradedTransaction[]>;
  instruments: Source<TradedInstrument[]>;
  prices: Source<TradedPrice[]>;
  splits: Source<TradedSplit[]>;
  realizedPnl: Source<number>;
  realizedPnlByKind?: Source<Partial<Record<InstrumentKind, number>>>;
  selectedInstrumentId: Source<string>;
  locale: Source<string>;
  kindFilter?: Source<TradedKindFilter>;
}

const sortValue = {
  name: (item: TradedPosition) => item.name,
  quantity: (item: TradedPosition) => item.quantity,
  price: (item: TradedPosition) => item.current_price,
  pnl: (item: TradedPosition) => item.unrealized_pnl,
  cost: (item: TradedPosition) => item.cost,
  value: (item: TradedPosition) => item.current_value,
  return: (item: TradedPosition) => item.return_percent,
};

export function useTradedPortfolio(options: TradedPortfolioOptions) {
  const {
    positions,
    transactions,
    instruments,
    prices,
    splits,
    selectedInstrumentId,
    locale,
  } = options;
  const positionSortKey = ref<TradedPositionSortKey>("value");
  const sortDescending = ref(true);
  const kindFilter = computed(() => options.kindFilter?.value ?? "all");
  const collator = computed(
    () =>
      new Intl.Collator(locale.value, { numeric: true, sensitivity: "base" }),
  );
  const instrumentsById = computed(
    () => new Map(instruments.value.map((item) => [item.id, item])),
  );
  const latestPriceByInstrumentId = computed(
    () => new Map(prices.value.map((item) => [item.instrument_id, item])),
  );
  const filteredPositions = computed(() =>
    positions.value.filter(
      (item) =>
        kindFilter.value === "all" || kindFilter.value === item.instrument_kind,
    ),
  );
  function comparePositions(
    left: TradedPosition,
    right: TradedPosition,
    key: TradedPositionSortKey,
    descending: boolean,
  ) {
    const a = sortValue[key](left);
    const b = sortValue[key](right);
    const byName = collator.value.compare(left.name, right.name);
    if (a == null || b == null) return a === b ? byName : a == null ? 1 : -1;
    const comparison =
      typeof a === "string" && typeof b === "string"
        ? collator.value.compare(a, b)
        : Number(a) - Number(b);
    return comparison ? (descending ? -comparison : comparison) : byName;
  }
  const openPositions = computed(() =>
    filteredPositions.value
      .filter((item) => item.quantity > 0)
      .sort((a, b) => comparePositions(a, b, "value", true)),
  );
  const sortedPositions = computed(() =>
    [...openPositions.value].sort((a, b) =>
      comparePositions(a, b, positionSortKey.value, sortDescending.value),
    ),
  );
  const topPositions = computed(() => openPositions.value.slice(0, 5));
  const normalizedTopPositions = computed(() =>
    topPositions.value.map((position) => {
      const instrument = instrumentsById.value.get(position.instrument_id);
      const normalized = toInvestmentOverviewPosition(
        { ...position, kind: position.instrument_kind },
        instrument,
        position.return_percent,
      );
      return {
        ...normalized,
        displayIdentifier: position.identifier || normalized.displayIdentifier,
      };
    }),
  );
  const pricedOpenPositions = computed(() =>
    openPositions.value.filter(
      (item) =>
        item.current_price != null &&
        item.current_value != null &&
        item.unrealized_pnl != null,
    ),
  );
  const pricedPositions = computed(() => pricedOpenPositions.value.length);
  const unpricedPositionsCount = computed(
    () => openPositions.value.length - pricedPositions.value,
  );
  const hasPricedPositions = computed(() => pricedPositions.value > 0);
  const hasPartialPriceCoverage = computed(
    () =>
      pricedPositions.value > 0 &&
      pricedPositions.value < openPositions.value.length,
  );
  const isEntirelyUnpriced = computed(
    () => openPositions.value.length > 0 && pricedPositions.value === 0,
  );
  const totalCost = computed(() =>
    openPositions.value.reduce((sum, item) => sum + item.cost, 0),
  );
  const pricedCost = computed(() =>
    pricedOpenPositions.value.reduce((sum, item) => sum + item.cost, 0),
  );
  const totalValue = computed<number | null>(() => {
    if (isEntirelyUnpriced.value) return null;
    return pricedOpenPositions.value.reduce(
      (sum, item) => sum + (item.current_value ?? 0),
      0,
    );
  });
  const unrealizedPnl = computed<number | null>(() => {
    if (isEntirelyUnpriced.value) return null;
    return pricedOpenPositions.value.reduce(
      (sum, item) => sum + (item.unrealized_pnl ?? 0),
      0,
    );
  });
  const realizedPnl = computed(() =>
    kindFilter.value === "all"
      ? options.realizedPnl.value
      : (options.realizedPnlByKind?.value[kindFilter.value] ??
        filteredPositions.value.reduce(
          (sum, item) => sum + item.realized_pnl,
          0,
        )),
  );
  const totalPnl = computed<number | null>(() =>
    unrealizedPnl.value == null
      ? null
      : unrealizedPnl.value + realizedPnl.value,
  );
  const openReturn = computed<number | null>(() => {
    if (unrealizedPnl.value == null) return null;
    return pricedCost.value ? unrealizedPnl.value / pricedCost.value : 0;
  });

  const selectedInstrument = computed(
    () => instrumentsById.value.get(selectedInstrumentId.value) ?? null,
  );
  const selectedPosition = computed(
    () =>
      filteredPositions.value.find(
        (item) => item.instrument_id === selectedInstrumentId.value,
      ) ?? null,
  );
  const selectedPrice = computed(
    () =>
      latestPriceByInstrumentId.value.get(selectedInstrumentId.value) ?? null,
  );
  const selectedOrders = computed(() =>
    transactions.value.filter(
      (item) => item.instrument_id === selectedInstrumentId.value,
    ),
  );
  const selectedChartOrders = computed(() => {
    const orders = selectedOrders.value.flatMap((item) => {
      const unitPrice = item.base_unit_price ?? item.unit_price;
      if (
        unitPrice == null ||
        (item.base_unit_price == null && item.currency !== item.base_currency)
      )
        return [];
      return [
        {
          ...item,
          quantity: Number(item.quantity),
          quantity_exact: item.quantity,
          unit_price: unitPrice,
          net_amount: item.base_net_amount ?? item.net_amount,
          fee: item.base_fee ?? item.fee,
          // A line chart also accepts these copies. It checks base_unit_price first.
          base_unit_price: null,
        },
      ];
    });
    const kind =
      selectedInstrument.value?.kind ??
      selectedOrders.value[0]?.instrument_kind;
    if (kind === "crypto")
      return orders.map((item) => ({ ...item, symbol: item.symbol ?? "" }));
    const equityOrders: StockOrder[] = orders.map((item) => ({
      ...item,
      isin: item.isin ?? "",
      is_saveback: item.is_saveback ?? false,
    }));
    return kind === "stock" || kind === "etf"
      ? applyStockSplitChartOperations(
          equityOrders,
          splits.value.filter(
            (item) => item.instrument_id === selectedInstrumentId.value,
          ),
        )
      : equityOrders;
  });
  const averagePrice = computed(
    () => selectedPosition.value?.average_price ?? null,
  );

  const kindBreakdown = computed(() => {
    const totals = new Map<
      InstrumentKind,
      { kind: InstrumentKind; count: number; value: number; cost: number }
    >();
    for (const item of positions.value) {
      if (item.quantity <= 0) continue;
      const kind = item.instrument_kind;
      const total = totals.get(kind) ?? { kind, count: 0, value: 0, cost: 0 };
      total.count += 1;
      total.value += item.current_value ?? 0;
      total.cost += item.cost;
      totals.set(kind, total);
    }
    const value = [...totals.values()].reduce(
      (sum, item) => sum + item.value,
      0,
    );
    return [...totals.values()].map((item) => ({
      ...item,
      share: value ? item.value / value : 0,
    }));
  });

  function sortPositions(key: TradedPositionSortKey) {
    sortDescending.value =
      positionSortKey.value === key ? !sortDescending.value : false;
    positionSortKey.value = key;
  }

  function ariaSort(key: TradedPositionSortKey) {
    if (positionSortKey.value !== key) return "none";
    return sortDescending.value ? "descending" : "ascending";
  }

  return {
    openPositions,
    sortedPositions,
    topPositions,
    normalizedTopPositions,
    totalValue,
    totalCost,
    pricedCost,
    unrealizedPnl,
    realizedPnl,
    totalPnl,
    openReturn,
    pricedPositions,
    unpricedPositionsCount,
    hasPricedPositions,
    hasPartialPriceCoverage,
    selectedInstrument,
    selectedPosition,
    selectedPrice,
    selectedOrders,
    selectedChartOrders,
    averagePrice,
    latestPriceByInstrumentId,
    kindBreakdown,
    sortPositions,
    ariaSort,
  };
}
