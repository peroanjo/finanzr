<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { api } from "../api/client";
import AssetEditorDialog from "../components/AssetEditorDialog.vue";
import type { AssetReturnMode } from "../components/AssetReturnToggle.vue";
import FundPerformanceChart from "../components/FundPerformanceChart.vue";
import InvestmentAccountDialog from "../components/investments/InvestmentAccountDialog.vue";
import InvestmentAccountBar from "../components/investments/InvestmentAccountBar.vue";
import type { InvestmentAllocationItem } from "../components/investments/InvestmentAllocationStrip.vue";
import InvestmentPerformanceShell, {
  type InvestmentPerformanceModel,
} from "../components/investments/InvestmentPerformanceShell.vue";
import InvestmentPerformanceDateFields from "../components/investments/InvestmentPerformanceDateFields.vue";
import InvestmentOverview from "../components/investments/InvestmentOverview.vue";
import type {
  InvestmentAccountBarLabels,
  InvestmentImportConfig,
} from "../components/investments/InvestmentAccountBar.vue";
import type { InvestmentOverviewLabels } from "../components/investments/InvestmentOverview.vue";
import MovementDeleteDialog from "../components/MovementDeleteDialog.vue";
import MovementEditorDialog from "../components/MovementEditorDialog.vue";
import StockPositionsPanel, {
  type StockPerformanceRange,
} from "../components/stocks/StockPositionsPanel.vue";
import StockMovementsPanel from "../components/stocks/StockMovementsPanel.vue";
import type {
  MovementDeleteHandle,
  MovementEditorHandle,
} from "../components/movementEditor";
import type {
  AssetEditorHandle,
  EditableAsset,
} from "../components/assetEditor";
import { adaptStockChart } from "../domain/investments";
import {
  MARKET_CHART_INTERVALS,
  isMarketChartIntervalAvailable,
  marketChartDays,
  marketChartInterval,
  marketChartIntervalForRange,
  type CandleIntervalSelection,
} from "../domain/investments/marketChartInterval";
import {
  useStocksPortfolio,
  type StockPositionSortKey as SortKey,
} from "../composables/useStocksPortfolio";
import { syncAccountUrl } from "../composables/syncAccountUrl";
import { useImporterCatalog } from "../composables/useImporterCatalog";
import { useRequestGuard } from "../composables/useRequestGuard";
import { registerMessages, reportingCurrency } from "../i18n";
import { investmentSharedMessages } from "../i18n/investmentSharedMessages";
import { stocksMessages } from "../i18n/stocksMessages";
import type {
  StockAccount,
  StockChartResponse,
  StockInstrument,
  StockOrder,
  StockPosition,
  StockPrice,
  StockSplit,
  InvestmentPerformanceResponse,
  PriceFetchResponse,
} from "../types/api";
import {
  instrumentById,
  instrumentCurrency,
  instrumentIdentity,
  instrumentName,
  instrumentTicker,
} from "../domain/instruments";

type Range = StockPerformanceRange;
registerMessages(stocksMessages);
registerMessages(investmentSharedMessages);
const { t, n, d, locale } = useI18n();
const accounts = ref<StockAccount[]>([]);
const positions = ref<StockPosition[]>([]);
const orders = ref<StockOrder[]>([]);
const instruments = ref<StockInstrument[]>([]);
const prices = ref<StockPrice[]>([]);
const splits = ref<StockSplit[]>([]);
const performance = ref<InvestmentPerformanceResponse | null>(null);
const chart = ref<StockChartResponse | null>(null);
const selectedAccount = ref(
  new URLSearchParams(window.location.search).get("account") ?? "all",
);
const selectedInstrumentId = ref("");
const range = ref<Range>("1y");
const chartRange = ref<Range>("1y");
const candleInterval = ref<CandleIntervalSelection>("auto");
const mode = ref<"value" | "return">("value");
const loading = ref(true);
const performanceLoading = ref(false);
const chartLoading = ref(false);
const refreshingPrices = ref(false);
const error = ref("");
const performanceError = ref("");
const chartError = ref("");
const priceMessage = ref("");
const assetReturnMode = ref<AssetReturnMode>("percent");
const cashbackAsBenefit = ref(
  localStorage.getItem("finanzr_ignore_savebacks") !== "false",
);
const accountDialog = ref<InstanceType<typeof InvestmentAccountDialog>>();
const calendarDialog = ref<HTMLDialogElement>();
const chartCalendarDialog = ref<HTMLDialogElement>();
const assetEditor = ref<AssetEditorHandle>();
const movementEditor = ref<MovementEditorHandle>();
const movementDelete = ref<MovementDeleteHandle>();
const today = new Date();
const dateInput = (date: Date) => date.toISOString().slice(0, 10);
const yearAgo = new Date(today);
yearAgo.setFullYear(yearAgo.getFullYear() - 1);
const customStart = ref(dateInput(yearAgo));
const customEnd = ref(dateInput(today));
const draftStart = ref(customStart.value);
const draftEnd = ref(customEnd.value);
const chartCustomStart = ref(customStart.value);
const chartCustomEnd = ref(customEnd.value);
const chartDraftStart = ref(chartCustomStart.value);
const chartDraftEnd = ref(chartCustomEnd.value);
const dashboardGuard = useRequestGuard();
const performanceGuard = useRequestGuard();
const chartGuard = useRequestGuard();

const ranges = computed(() => [
  { key: "6m" as Range, label: t("stocks.ranges.sixMonths") },
  { key: "1y" as Range, label: t("stocks.ranges.oneYear") },
  { key: "2y" as Range, label: t("stocks.ranges.twoYears") },
  { key: "custom" as Range, label: t("stocks.ranges.calendar") },
]);
const presetChartDays: Record<Exclude<Range, "custom">, number> = {
  "6m": 183,
  "1y": 366,
  "2y": 731,
};
const chartLookbackDays = computed(() =>
  chartRange.value === "custom"
    ? marketChartDays(chartCustomStart.value, chartCustomEnd.value)
    : presetChartDays[chartRange.value],
);
const candleIntervals = computed(() => [
  {
    key: "auto" as const,
    label: t("shared.candlestick.intervals.auto"),
  },
  ...MARKET_CHART_INTERVALS.map((interval) => ({
    key: interval,
    label: t(`shared.candlestick.intervals.${interval}`),
    disabled: !isMarketChartIntervalAvailable(
      interval,
      chartLookbackDays.value,
    ),
  })),
]);
const resolvedCandleInterval = computed(() => {
  if (candleInterval.value !== "auto") return candleInterval.value;
  return chartRange.value === "custom"
    ? marketChartInterval(chartCustomStart.value, chartCustomEnd.value)
    : marketChartIntervalForRange(chartRange.value);
});
const baseCurrency = computed(() => reportingCurrency.value);
const stockBaseCurrency = computed(() => baseCurrency.value);
const {
  openPositions,
  normalizedTopPositions,
  totalValue,
  totalCost,
  unrealizedPnl,
  realizedPnl,
  totalPnl,
  openReturn,
  pricedPositions,
  selectedChartOrders,
  averagePrice,
  positionSortKey,
  positionSortDirection,
  sortedPositions,
  sortPositions,
  ariaSort,
} = useStocksPortfolio({
  positions,
  orders,
  instruments,
  splits,
  selectedInstrumentId,
  locale,
});
const selectedAccountRow = computed(
  () =>
    accounts.value.find(
      (account) => String(account.id) === selectedAccount.value,
    ) ?? null,
);
const selectedAccountLabel = computed(() =>
  selectedAccount.value === "all"
    ? t("stocks.accounts.all")
    : (selectedAccountRow.value?.name ?? t("stocks.accounts.fallback")),
);
const {
  compatibleImporters,
  loading: importerCatalogLoading,
  error: importerCatalogError,
  load: loadImporterCatalog,
} = useImporterCatalog("stock_orders", () =>
  t("shared.importerCatalog.loadError"),
);
const selectedImporter = computed(
  () =>
    compatibleImporters.value.find(
      (item) => item.slug === selectedAccountRow.value?.importer_slug,
    ) ?? null,
);
const isTradeRepublic = computed(
  () =>
    selectedAccountRow.value?.platform
      .toLowerCase()
      .includes("trade republic") ?? false,
);
const performancePoints = computed(() => performance.value?.data ?? []);
const firstPerformance = computed(() => performancePoints.value[0] ?? null);
const lastPerformance = computed(() => performancePoints.value.at(-1) ?? null);
const periodPnl = computed(() =>
  firstPerformance.value && lastPerformance.value
    ? lastPerformance.value.pnl - firstPerformance.value.pnl
    : 0,
);
const periodPnlPercent = computed(() =>
  firstPerformance.value?.value
    ? periodPnl.value / firstPerformance.value.value
    : 0,
);
const periodLabel = computed(() =>
  range.value === "custom"
    ? t("stocks.performance.periodPnl")
    : t("stocks.performance.rangePnl", {
        range:
          ranges.value.find((item) => item.key === range.value)?.label ?? "",
      }),
);
const displayedRange = computed(() =>
  performancePoints.value.length
    ? `${displayDate(performancePoints.value[0].date)} → ${displayDate(performancePoints.value.at(-1)?.date ?? "")}`
    : range.value === "custom"
      ? `${displayDate(customStart.value)} → ${displayDate(customEnd.value)}`
      : (ranges.value.find((item) => item.key === range.value)?.label ??
        t("stocks.ranges.period")),
);
const performancePanelModel = computed<InvestmentPerformanceModel<Range>>(
  () => ({
    accountLabel: selectedAccountLabel.value,
    displayedRange: displayedRange.value,
    range: range.value,
    mode: mode.value,
    ranges: ranges.value,
    lastPerformance: lastPerformance.value,
    totalValue: totalValue.value,
    totalInvested: totalCost.value,
    realizedPnl: realizedPnl.value,
    periodLabel: periodLabel.value,
    periodPnl: periodPnl.value,
    periodPnlPercent: periodPnlPercent.value,
    loading: performanceLoading.value,
    error: performanceError.value,
    formatters: { money, percentage, signedMoney },
  }),
);
const chartRangeLabel = computed(() =>
  chart.value?.data.length
    ? `${displayDate(chart.value.data[0].date)} → ${displayDate(chart.value.data.at(-1)?.date ?? "")}`
    : chartRange.value === "custom"
      ? `${displayDate(chartCustomStart.value)} → ${displayDate(chartCustomEnd.value)}`
      : (ranges.value.find((item) => item.key === chartRange.value)?.label ??
        t("stocks.ranges.period")),
);
const chartPoints = computed(() =>
  chart.value ? adaptStockChart(chart.value) : [],
);
const operationAssets = computed(() =>
  instruments.value.map((instrument) => ({
    id: instrumentIdentity(instrument),
    label: instrumentName(instrument) + " · " + instrumentIdentity(instrument),
    currency: instrumentCurrency(instrument),
  })),
);
const customRangeValid = computed(() =>
  Boolean(
    draftStart.value &&
    draftEnd.value &&
    Date.parse(draftStart.value) <= Date.parse(draftEnd.value),
  ),
);
const chartCustomRangeValid = computed(() =>
  Boolean(
    chartDraftStart.value &&
    chartDraftEnd.value &&
    Date.parse(chartDraftStart.value) <= Date.parse(chartDraftEnd.value),
  ),
);
const positionSortColumns = computed(() => [
  { key: "asset" as SortKey, label: t("stocks.positions.asset") },
  { key: "ticker" as SortKey, label: t("stocks.positions.ticker") },
  { key: "cost" as SortKey, label: t("stocks.positions.contributed") },
  { key: "quantity" as SortKey, label: t("stocks.positions.shares") },
  { key: "averagePrice" as SortKey, label: t("stocks.positions.averagePrice") },
  { key: "currentPrice" as SortKey, label: t("stocks.positions.currentPrice") },
  { key: "value" as SortKey, label: t("stocks.positions.value") },
  { key: "pnl" as SortKey, label: t("stocks.positions.pnl") },
  { key: "return" as SortKey, label: t("stocks.positions.return") },
]);
const allocationItems = computed<InvestmentAllocationItem[]>(() => {
  const valued = openPositions.value.flatMap((position) =>
    typeof position.current_value === "number" && position.current_value > 0
      ? [{ position, value: position.current_value }]
      : [],
  );
  const total = valued.reduce((sum, item) => sum + item.value, 0);
  if (!(total > 0)) return [];
  const colors = ["#3ddc97", "#5b8def", "#d69b3d", "#9b7be8", "#e67b78"];
  const items = valued.slice(0, 5).map(({ position, value }, index) => ({
    key: position.instrument_id,
    label: position.name,
    value,
    share: value / total,
    color: colors[index],
  }));
  const other = valued.slice(5).reduce((sum, item) => sum + item.value, 0);
  return other > 0
    ? [
        ...items,
        {
          key: "other",
          label: t("stocks.positions.other"),
          value: other,
          share: other / total,
          color: "#78909c",
        },
      ]
    : items;
});
const allocationTotal = computed(() =>
  allocationItems.value.reduce((sum, item) => sum + item.value, 0),
);
const latestUpdate = computed(() => {
  const dates = prices.value
    .map((price) => price.quoted_at.slice(0, 10))
    .filter(Boolean)
    .sort();
  return dates.length
    ? d(new Date(`${dates.at(-1)}T00:00:00`), "short")
    : t("stocks.prices.neverUpdated");
});
const accountBarLabels = computed<InvestmentAccountBarLabels>(() => ({
  portfolioView: t("stocks.accounts.portfolioView"),
  accountAria: t("stocks.accounts.selectAria"),
  allAccounts: t("stocks.accounts.all"),
  importStatement: t("stocks.accounts.importStatement"),
  manage: t("stocks.accounts.manage"),
  add: t("stocks.accounts.add"),
}));
const overviewLabels = computed<InvestmentOverviewLabels>(() => ({
  assets: {
    section: t("stocks.assets.section"),
    title: t("stocks.assets.title"),
    asset: t("stocks.assets.asset"),
    portfolioValue: t("stocks.assets.portfolioValue"),
    contributed: t("stocks.assets.contributed"),
    currentPrice: t("stocks.assets.currentPrice"),
    averagePrice: t("stocks.assets.averagePrice"),
    value: t("stocks.assets.value"),
    return: t("stocks.assets.return"),
    pnl: t("stocks.assets.pnl"),
    pending: t("stocks.positions.pending"),
    emptyTitle: t("stocks.assets.emptyTitle"),
    emptyDescription: t("stocks.assets.emptyDescription"),
  },
  kpis: {
    section: t("stocks.kpis.section"),
    title: t("stocks.kpis.title"),
    portfolioValue: t("stocks.kpis.portfolioValue"),
    openAsset: t("stocks.assets.openAsset"),
    openAssets: t("stocks.assets.openAssets"),
    unrealizedPnl: t("stocks.kpis.unrealizedPnl"),
    versusCost: t("stocks.kpis.versusCost"),
    realizedPnl: t("stocks.kpis.realizedPnl"),
    recordedSales: t("stocks.kpis.recordedSales"),
    totalPnl: t("stocks.kpis.totalPnl"),
    realizedAndOpen: t("stocks.kpis.realizedAndOpen"),
    marketData: t("stocks.kpis.marketData"),
    updating: t("stocks.kpis.updating"),
    update: t("stocks.kpis.update"),
  },
}));
const importConfig = computed<InvestmentImportConfig | null>(() =>
  selectedImporter.value
    ? {
        endpoint: `/account-imports/stocks/${selectedAccount.value}`,
        accountsEndpoint: "/stock-accounts",
        accountId: selectedAccount.value,
        accountLabel: selectedAccountLabel.value,
        importerLabel: selectedImporter.value.display_name,
        compatibility: selectedImporter.value.description,
        accept: selectedImporter.value.accepted_extensions.join(","),
        fileHint: selectedImporter.value.formats
          .map((item) => item.label)
          .join(" · "),
      }
    : null,
);

function displayDate(value: string) {
  const date = new Date(`${value.slice(0, 10)}T00:00:00`);
  return Number.isNaN(date.getTime())
    ? "—"
    : d(date, { year: "numeric", month: "2-digit", day: "2-digit" });
}
function money(value: number) {
  return n(value, "currency");
}
function percentage(value: number) {
  return n(value, "percent");
}
function quantity(value: number) {
  return n(value, { maximumFractionDigits: 8 });
}
function signedMoney(value: number) {
  return `${value >= 0 ? "+" : "−"}${money(Math.abs(value))}`;
}
function assetTicker(position: StockPosition) {
  const instrument = instrumentById(instruments.value, position.instrument_id);
  return instrumentTicker(instrument) || instrumentIdentity(instrument);
}
function positionIdentity(position: StockPosition) {
  return instrumentIdentity(
    instrumentById(instruments.value, position.instrument_id),
  );
}
function segmentAria(item: InvestmentAllocationItem) {
  return t("stocks.positions.marketValueSegmentAria", {
    asset: item.label,
    share: percentage(item.share),
  });
}
function detailId(isin: string) {
  return `stock-price-detail-${
    Array.from(isin)
      .map((character) =>
        /[a-z0-9_-]/i.test(character)
          ? character.toLowerCase()
          : `x${character.codePointAt(0)?.toString(16) ?? "0"}x`,
      )
      .join("") || "stock"
  }`;
}
function sortAria(key: SortKey, label: string) {
  return t(
    positionSortKey.value === key && positionSortDirection.value === "asc"
      ? "stocks.positions.sortDescendingAria"
      : "stocks.positions.sortAscendingAria",
    { column: label },
  );
}
function accountQuery() {
  const params = new URLSearchParams();
  if (selectedAccount.value !== "all")
    params.set("account_id", selectedAccount.value);
  if (cashbackAsBenefit.value) params.set("ignore_savebacks", "true");
  const query = params.toString();
  return query ? `?${query}` : "";
}
function performanceQuery() {
  const params = new URLSearchParams({ account_id: selectedAccount.value });
  if (range.value === "custom") {
    params.set("start", customStart.value);
    params.set("end", customEnd.value);
  } else params.set("range", range.value);
  if (cashbackAsBenefit.value) params.set("ignore_savebacks", "true");
  return params.toString();
}
function chartQuery() {
  if (chartRange.value === "custom") {
    return `start=${encodeURIComponent(chartCustomStart.value)}&end=${encodeURIComponent(chartCustomEnd.value)}&interval=${resolvedCandleInterval.value}`;
  }
  return `range=${chartRange.value}&interval=${resolvedCandleInterval.value}`;
}
async function loadDashboard(showLoading = true, loadSelectedChart = true) {
  const isDashboardCurrent = dashboardGuard.start();
  performance.value = null;
  chart.value = null;
  performanceError.value = "";
  chartError.value = "";
  if (showLoading) loading.value = true;
  error.value = "";
  try {
    const nextAccounts = await api<StockAccount[]>("/stock-accounts");
    if (!isDashboardCurrent()) return;
    accounts.value = nextAccounts;
    if (
      selectedAccount.value !== "all" &&
      !accounts.value.some(
        (account) => String(account.id) === selectedAccount.value,
      )
    ) {
      selectedAccount.value = "all";
      syncAccountUrl(selectedAccount.value);
    }
    const query = accountQuery();
    const [nextPositions, nextOrders, nextInstruments, nextPrices, nextSplits] =
      await Promise.all([
        api<StockPosition[]>(`/stock-analysis${query}`),
        api<StockOrder[]>(
          selectedAccount.value === "all"
            ? "/stock-orders"
            : `/stock-orders?account_id=${selectedAccount.value}`,
        ),
        api<StockInstrument[]>("/stocks"),
        api<StockPrice[]>("/stock-prices"),
        api<StockSplit[]>("/stock-splits"),
      ]);
    if (!isDashboardCurrent()) return;
    positions.value = nextPositions;
    orders.value = nextOrders;
    instruments.value = nextInstruments;
    prices.value = nextPrices;
    splits.value = nextSplits;
    const available = openPositions.value.map(
      (position) => position.instrument_id,
    );
    if (!available.includes(selectedInstrumentId.value))
      selectedInstrumentId.value = "";
  } catch (reason) {
    if (!isDashboardCurrent()) return;
    error.value =
      reason instanceof Error ? reason.message : t("stocks.errors.load");
  } finally {
    if (showLoading && isDashboardCurrent()) loading.value = false;
  }
  if (isDashboardCurrent() && !error.value) {
    await loadPerformance(isDashboardCurrent);
    if (loadSelectedChart && isDashboardCurrent() && selectedInstrumentId.value)
      await loadChart(isDashboardCurrent);
    return isDashboardCurrent;
  }
}
async function loadPerformance(isDashboardCurrent = dashboardGuard.capture()) {
  if (!isDashboardCurrent()) return;
  const isCurrent = performanceGuard.start(isDashboardCurrent);
  performanceLoading.value = true;
  performanceError.value = "";
  try {
    const result = await api<InvestmentPerformanceResponse>(
      `/investment-performance/stock?${performanceQuery()}`,
    );
    if (!isCurrent()) return;
    performance.value = result;
  } catch (reason) {
    if (!isCurrent()) return;
    performance.value = null;
    performanceError.value =
      reason instanceof Error ? reason.message : t("stocks.errors.performance");
  } finally {
    if (isCurrent()) performanceLoading.value = false;
  }
}
async function loadChart(isDashboardCurrent = dashboardGuard.capture()) {
  if (!isDashboardCurrent() || !selectedInstrumentId.value) return;
  const isCurrent = chartGuard.start(isDashboardCurrent);
  const instrumentId = selectedInstrumentId.value;
  if (!instrumentId) {
    chart.value = null;
    chartLoading.value = false;
    chartError.value = t("stocks.errors.chart");
    return;
  }
  chartLoading.value = true;
  chartError.value = "";
  try {
    const result = await api<StockChartResponse>(
      `/stock-chart/${encodeURIComponent(instrumentId)}?${chartQuery()}`,
    );
    if (!isCurrent()) return;
    chart.value = result;
  } catch (reason) {
    if (!isCurrent()) return;
    chart.value = null;
    chartError.value =
      reason instanceof Error ? reason.message : t("stocks.errors.chart");
  } finally {
    if (isCurrent()) chartLoading.value = false;
  }
}
function closePosition() {
  selectedInstrumentId.value = "";
  chartGuard.invalidate();
  chart.value = null;
  chartLoading.value = false;
  chartError.value = "";
}
async function togglePosition(instrumentId: string) {
  if (selectedInstrumentId.value === instrumentId) {
    closePosition();
    return;
  }
  selectedInstrumentId.value = instrumentId;
  await loadChart();
}
async function selectRange(value: Range) {
  if (value === "custom") {
    draftStart.value = customStart.value;
    draftEnd.value = customEnd.value;
    calendarDialog.value?.showModal();
    return;
  }
  range.value = value;
  await loadPerformance();
}
function closeCalendar() {
  calendarDialog.value?.close();
}
async function applyCustomRange() {
  if (!customRangeValid.value) return;
  customStart.value = draftStart.value;
  customEnd.value = draftEnd.value;
  range.value = "custom";
  closeCalendar();
  await loadPerformance();
}
async function selectChartRange(value: Range) {
  if (value === "custom") {
    chartDraftStart.value = chartCustomStart.value;
    chartDraftEnd.value = chartCustomEnd.value;
    chartCalendarDialog.value?.showModal();
    return;
  }
  chartRange.value = value;
  ensureCandleIntervalAvailable();
  await loadChart();
}
function ensureCandleIntervalAvailable() {
  if (
    candleInterval.value !== "auto" &&
    !isMarketChartIntervalAvailable(
      candleInterval.value,
      chartLookbackDays.value,
    )
  ) {
    candleInterval.value = "auto";
  }
}
async function selectCandleInterval(value: CandleIntervalSelection) {
  if (value === candleInterval.value) return;
  candleInterval.value = value;
  await loadChart();
}
function closeChartCalendar() {
  chartCalendarDialog.value?.close();
}
async function applyChartCustomRange() {
  if (!chartCustomRangeValid.value) return;
  chartCustomStart.value = chartDraftStart.value;
  chartCustomEnd.value = chartDraftEnd.value;
  chartRange.value = "custom";
  ensureCandleIntervalAvailable();
  closeChartCalendar();
  await loadChart();
}
async function changeAccount(account: string) {
  selectedAccount.value = account;
  closePosition();
  syncAccountUrl(selectedAccount.value);
  await loadDashboard(false);
}
function applyAccountMutation(account: string) {
  selectedAccount.value = account;
  syncAccountUrl(account);
}
async function refreshPrices() {
  refreshingPrices.value = true;
  try {
    const result = await api<PriceFetchResponse>("/stock-prices/fetch", {
      method: "POST",
    });
    const failed = result.results.filter((item) => item.error).length;
    priceMessage.value = failed
      ? t("stocks.prices.failed", failed)
      : t("stocks.prices.refreshed");
    await loadDashboard();
  } catch (reason) {
    priceMessage.value =
      reason instanceof Error ? reason.message : t("stocks.errors.refresh");
  } finally {
    refreshingPrices.value = false;
  }
}
async function toggleCashback() {
  localStorage.setItem(
    "finanzr_ignore_savebacks",
    String(cashbackAsBenefit.value),
  );
  await loadDashboard(false);
}
function openNewMovement() {
  movementEditor.value?.openCreate();
}
function openEditMovement(order: StockOrder) {
  movementEditor.value?.openEdit(order);
}
function askDeleteOrder(order: StockOrder) {
  movementDelete.value?.open(order);
}
async function handleAssetSaved(asset: EditableAsset) {
  const targetInstrumentId = asset.id;
  if (targetInstrumentId) selectedInstrumentId.value = targetInstrumentId;
  const isDashboardCurrent = await loadDashboard(true, false);
  if (!isDashboardCurrent?.() || !targetInstrumentId) return;
  selectedInstrumentId.value = targetInstrumentId;
  await loadChart();
}
function loadView() {
  void loadImporterCatalog();
  void loadDashboard();
}
onMounted(loadView);
</script>

<template>
  <section class="stocks-page" aria-live="polite">
    <div
      v-if="loading"
      class="stocks-loading"
      role="status"
      :aria-label="t('stocks.loadingAria')"
    >
      <div />
      <div />
    </div>
    <div v-else-if="error" class="overview-error" role="alert">
      <span aria-hidden="true">!</span>
      <div>
        <strong>{{ t("stocks.errors.title") }}</strong>
        <p>{{ error }}</p>
      </div>
      <button type="button" @click="loadView()">
        {{ t("stocks.retry") }}
      </button>
    </div>
    <template v-else>
      <InvestmentAccountBar
        :accounts="accounts"
        :selected-account="selectedAccount"
        :selected-account-label="selectedAccountLabel"
        :labels="accountBarLabels"
        :import-config="importConfig"
        :importer-catalog-loading="importerCatalogLoading"
        :importer-catalog-error="importerCatalogError"
        @change-account="changeAccount"
        @open-account-dialog="accountDialog?.open()"
        @open-account-editor="
          selectedAccountRow && accountDialog?.open(selectedAccountRow)
        "
        @imported="loadDashboard"
        @retry-importers="loadImporterCatalog"
      />
      <InvestmentOverview
        :top-positions="normalizedTopPositions"
        :open-positions-count="openPositions.length"
        :total-value="totalValue"
        :unrealized-pnl="unrealizedPnl"
        :open-return="openReturn"
        :realized-pnl="realizedPnl"
        :total-pnl="totalPnl"
        :latest-update="latestUpdate"
        :price-message="priceMessage"
        :refreshing-prices="refreshingPrices"
        :currency-label="baseCurrency"
        :asset-return-mode="assetReturnMode"
        :labels="overviewLabels"
        :format-money="money"
        :format-percentage="percentage"
        :format-signed-money="signedMoney"
        @update:asset-return-mode="assetReturnMode = $event"
        @refresh="refreshPrices"
      />

      <InvestmentPerformanceShell
        variant="stocks"
        :model="performancePanelModel"
        :has-history="performancePoints.length >= 2"
        @update:mode="mode = $event"
        @select-range="selectRange"
        @retry="loadPerformance()"
      >
        <template #before-chart>
          <label v-if="isTradeRepublic" class="cashback-control"
            ><span
              ><strong>{{ t("stocks.cashback.title") }}</strong
              ><small>{{ t("stocks.cashback.description") }}</small></span
            ><input
              v-model="cashbackAsBenefit"
              type="checkbox"
              @change="toggleCashback"
          /></label>
        </template>
        <FundPerformanceChart :points="performancePoints" :mode="mode" />
      </InvestmentPerformanceShell>

      <StockPositionsPanel
        :positions="positions"
        :priced-positions="pricedPositions"
        :selected-account-label="selectedAccountLabel"
        :base-currency="stockBaseCurrency"
        :allocation-items="allocationItems"
        :allocation-total="allocationTotal"
        :sorted-positions="sortedPositions"
        :position-sort-columns="positionSortColumns"
        :position-sort-key="positionSortKey"
        :position-sort-direction="positionSortDirection"
        :selected-instrument-id="selectedInstrumentId"
        :selected-chart-orders="selectedChartOrders"
        :average-price="averagePrice"
        :chart-points="chartPoints"
        :chart-loading="chartLoading"
        :chart-error="chartError"
        :chart-range-label="chartRangeLabel"
        :ranges="ranges"
        :chart-range="chartRange"
        :candle-interval="candleInterval"
        :candle-intervals="candleIntervals"
        :format-money="money"
        :format-percentage="percentage"
        :format-quantity="quantity"
        :format-signed-money="signedMoney"
        :position-identity="positionIdentity"
        :asset-ticker="assetTicker"
        :market-value-segment-aria="segmentAria"
        :position-aria-sort="ariaSort"
        :position-sort-aria="sortAria"
        :detail-id="detailId"
        @toggle-position="togglePosition"
        @select-chart-range="selectChartRange"
        @select-candle-interval="selectCandleInterval"
        @retry-chart="loadChart"
        @edit-position="
          (position) =>
            assetEditor?.openEdit(
              instrumentById(instruments, position.instrument_id),
            )
        "
        @add-asset="assetEditor?.openCreate()"
        @sort="sortPositions"
      />

      <MovementEditorDialog
        ref="movementEditor"
        kind="stock"
        :accounts="accounts"
        :assets="operationAssets"
        :selected-account="selectedAccount"
        @saved="loadDashboard"
      />
      <MovementDeleteDialog
        ref="movementDelete"
        kind="stock"
        @deleted="loadDashboard"
      />
      <AssetEditorDialog
        ref="assetEditor"
        kind="stock"
        :assets="instruments"
        @saved="handleAssetSaved"
      />
      <dialog
        ref="calendarDialog"
        class="stock-dialog"
        aria-labelledby="stocks-performance-calendar-title"
        @cancel.prevent="closeCalendar"
      >
        <form @submit.prevent="applyCustomRange">
          <header>
            <h2 id="stocks-performance-calendar-title">
              {{ t("stocks.calendar.selectDates") }}
            </h2>
          </header>
          <InvestmentPerformanceDateFields
            v-model:start="draftStart"
            v-model:end="draftEnd"
            class="stock-calendar-fields"
            :from-label="t('stocks.calendar.from')"
            :to-label="t('stocks.calendar.to')"
          />
          <footer>
            <button type="button" @click="closeCalendar">
              {{ t("stocks.calendar.cancel") }}</button
            ><button
              class="primary"
              type="submit"
              :disabled="!customRangeValid"
            >
              {{ t("stocks.calendar.applyPeriod") }}
            </button>
          </footer>
        </form>
      </dialog>
      <dialog
        ref="chartCalendarDialog"
        class="stock-dialog"
        aria-labelledby="stocks-candle-calendar-title"
        @cancel.prevent="closeChartCalendar"
      >
        <form @submit.prevent="applyChartCustomRange">
          <header>
            <h2 id="stocks-candle-calendar-title">
              {{ t("stocks.calendar.selectDates") }}
            </h2>
          </header>
          <div class="stock-calendar-fields">
            <label
              ><span>{{ t("stocks.calendar.from") }}</span
              ><input
                v-model="chartDraftStart"
                type="date"
                :max="chartDraftEnd"
                required /></label
            ><label
              ><span>{{ t("stocks.calendar.to") }}</span
              ><input
                v-model="chartDraftEnd"
                type="date"
                :min="chartDraftStart"
                required
            /></label>
          </div>
          <footer>
            <button type="button" @click="closeChartCalendar">
              {{ t("stocks.calendar.cancel") }}</button
            ><button
              class="primary"
              type="submit"
              :disabled="!chartCustomRangeValid"
            >
              {{ t("stocks.calendar.applyPeriod") }}
            </button>
          </footer>
        </form>
      </dialog>
    </template>
    <InvestmentAccountDialog
      ref="accountDialog"
      kind="stocks"
      :importers="compatibleImporters"
      :catalog-loading="importerCatalogLoading"
      :catalog-error="importerCatalogError"
      :reload="loadDashboard"
      @account-changed="applyAccountMutation"
      @retry-importers="loadImporterCatalog"
    />
    <StockMovementsPanel
      v-show="!loading && !error"
      :orders="orders"
      :positions="positions"
      :selected-account-label="selectedAccountLabel"
      :account-key="selectedAccount"
      :base-currency="stockBaseCurrency"
      :format-money="money"
      :format-quantity="quantity"
      :display-date="displayDate"
      :position-identity="positionIdentity"
      @add="openNewMovement"
      @edit="openEditMovement"
      @delete="askDeleteOrder"
    />
  </section>
</template>

<style scoped>
.stocks-page {
  width: min(100%, 1440px);
  margin: 0 auto;
  padding: 8px 48px 56px;
}
.stocks-loading {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 20px;
}
.stocks-loading div {
  min-height: 320px;
  border-radius: 22px;
  background: var(--fz-surface-soft);
}
.cashback-control {
  margin-bottom: 15px;
  padding: 11px;
  display: flex;
  justify-content: space-between;
  border: 1px solid color-mix(in srgb, var(--fz-accent) 25%, var(--fz-line));
  border-radius: 12px;
  background: color-mix(in srgb, var(--fz-accent) 6%, transparent);
}
.cashback-control span {
  display: grid;
  gap: 3px;
}
.cashback-control strong {
  font-size: 11px;
}
.cashback-control small {
  color: var(--fz-muted);
  font-size: 10px;
}
.cashback-control input {
  accent-color: var(--fz-accent);
}
.stock-dialog {
  width: min(540px, calc(100vw - 32px));
  padding: 0;
  border: 1px solid var(--fz-line);
  border-radius: 20px;
  background: var(--fz-surface);
  color: var(--fz-ink);
}
.stock-dialog form {
  padding: 23px;
}
.stock-dialog header {
  display: flex;
  justify-content: space-between;
}
.stock-dialog h2 {
  margin: 0;
}
.stock-calendar-fields {
  margin-top: 20px;
  padding: 18px;
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
  background: var(--fz-surface-soft);
  border-radius: 14px;
}
.stock-calendar-fields :deep(label) {
  display: grid;
  gap: 7px;
}
.stock-calendar-fields :deep(span) {
  color: var(--fz-muted);
  font-size: 10px;
}
.stock-calendar-fields :deep(input) {
  min-width: 0;
  padding: 10px;
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: var(--fz-surface);
  color: var(--fz-ink);
}
.stock-dialog footer {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
  gap: 9px;
}
.stock-dialog footer button {
  padding: 9px 13px;
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: transparent;
  color: var(--fz-muted);
}
.stock-dialog footer .primary {
  background: var(--fz-accent);
  color: #fff;
}
.positive {
  color: var(--fz-positive);
}
.negative {
  color: var(--fz-negative);
}
@media (max-width: 1050px) {
  .stocks-page {
    padding-inline: 28px;
  }
}
@media (max-width: 720px) {
  .stocks-page {
    padding: 4px 18px 32px;
  }
  .stock-calendar-fields {
    grid-template-columns: 1fr;
  }
}
@media (prefers-reduced-motion: reduce) {
  * {
    scroll-behavior: auto !important;
    transition: none !important;
  }
}
</style>
