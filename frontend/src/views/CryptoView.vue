<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { api } from "../api/client";
import AssetEditorDialog from "../components/AssetEditorDialog.vue";
import type { AssetReturnMode } from "../components/AssetReturnToggle.vue";
import CryptoPositionsPanel, {
  type CryptoPerformanceRange,
} from "../components/crypto/CryptoPositionsPanel.vue";
import CryptoMovementsPanel from "../components/crypto/CryptoMovementsPanel.vue";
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
import {
  useCryptoPortfolio,
  type CryptoPositionSortKey as PositionSortKey,
} from "../composables/useCryptoPortfolio";
import { syncAccountUrl } from "../composables/syncAccountUrl";
import { useImporterCatalog } from "../composables/useImporterCatalog";
import { useRequestGuard } from "../composables/useRequestGuard";
import type {
  MovementDeleteHandle,
  MovementEditorHandle,
} from "../components/movementEditor";
import type {
  AssetEditorHandle,
  EditableAsset,
} from "../components/assetEditor";
import { adaptCryptoChart } from "../domain/investments";
import {
  MARKET_CHART_INTERVALS,
  isMarketChartIntervalAvailable,
  marketChartDays,
  marketChartInterval,
  marketChartIntervalForRange,
  type CandleIntervalSelection,
} from "../domain/investments/marketChartInterval";
import { registerMessages, reportingCurrency } from "../i18n";
import { cryptoMessages } from "../i18n/cryptoMessages";
import { investmentSharedMessages } from "../i18n/investmentSharedMessages";
import type {
  CryptoChartResponse,
  CryptoAccount,
  CryptoInstrument,
  CryptoOrder,
  CryptoPosition,
  CryptoPrice,
  InvestmentPerformanceResponse,
  PriceFetchResponse,
  ImporterCatalogItem,
} from "../types/api";
import {
  instrumentById,
  instrumentCurrency,
  instrumentIdentity,
  instrumentName,
  instrumentTicker,
} from "../domain/instruments";

type PerformanceRange = CryptoPerformanceRange;
type CryptoPerformanceMode = "value" | "return";

const CRYPTO_PREFERENCES_STORAGE_KEY = "finanzr:crypto:preferences:v1";

function dateInput(date: Date) {
  return date.toISOString().slice(0, 10);
}

function isIsoDate(value: unknown): value is string {
  const match =
    typeof value === "string" ? /^(\d{4})-(\d{2})-(\d{2})$/.exec(value) : null;
  if (!match) return false;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (year < 1 || year > 9999) return false;
  const candidate = new Date(0);
  candidate.setUTCHours(0, 0, 0, 0);
  candidate.setUTCFullYear(year, month - 1, day);
  return (
    candidate.getUTCFullYear() === year &&
    candidate.getUTCMonth() === month - 1 &&
    candidate.getUTCDate() === day
  );
}

function readStorageItem(key: string) {
  try {
    return globalThis.localStorage?.getItem(key) ?? null;
  } catch {
    return null;
  }
}

function writeStorageItem(key: string, value: string) {
  try {
    globalThis.localStorage?.setItem(key, value);
  } catch {
    // Storage can be unavailable or read-only in privacy mode.
  }
}

function defaultCryptoCustomRange() {
  const end = new Date();
  const start = new Date(end);
  start.setFullYear(start.getFullYear() - 1);
  return { start: dateInput(start), end: dateInput(end) };
}

function readCryptoPreferences() {
  const fallback = defaultCryptoCustomRange();
  let stored: Record<string, unknown> = {};
  const raw = readStorageItem(CRYPTO_PREFERENCES_STORAGE_KEY);
  if (raw) {
    try {
      const parsed: unknown = JSON.parse(raw);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed))
        stored = parsed as Record<string, unknown>;
    } catch {
      // Corrupt preferences are discarded in favor of safe defaults.
    }
  }
  const storedRange = stored.range;
  const requestedRange: PerformanceRange =
    storedRange === "6m" ||
    storedRange === "1y" ||
    storedRange === "2y" ||
    storedRange === "custom"
      ? storedRange
      : "1y";
  const storedMode = stored.mode;
  const mode: CryptoPerformanceMode =
    storedMode === "return" ? "return" : "value";
  const storedStart = isIsoDate(stored.customStart) ? stored.customStart : null;
  const storedEnd = isIsoDate(stored.customEnd) ? stored.customEnd : null;
  const customRangeValid = Boolean(
    storedStart && storedEnd && storedStart <= storedEnd,
  );
  return {
    range:
      requestedRange === "custom" && !customRangeValid ? "1y" : requestedRange,
    mode,
    customStart: customRangeValid ? storedStart! : fallback.start,
    customEnd: customRangeValid ? storedEnd! : fallback.end,
  };
}

function persistCryptoPreferences(preferences: {
  range?: PerformanceRange;
  mode?: CryptoPerformanceMode;
  customStart?: string;
  customEnd?: string;
}) {
  const current = readCryptoPreferences();
  writeStorageItem(
    CRYPTO_PREFERENCES_STORAGE_KEY,
    JSON.stringify({
      range: preferences.range ?? current.range,
      mode: preferences.mode ?? current.mode,
      customStart: preferences.customStart ?? current.customStart,
      customEnd: preferences.customEnd ?? current.customEnd,
    }),
  );
}

const cryptoPreferences = readCryptoPreferences();

registerMessages(cryptoMessages);
registerMessages(investmentSharedMessages);

const { t, n, d, locale } = useI18n();

const positions = ref<CryptoPosition[]>([]);
const orders = ref<CryptoOrder[]>([]);
const instruments = ref<CryptoInstrument[]>([]);
const prices = ref<CryptoPrice[]>([]);
const accounts = ref<CryptoAccount[]>([]);
const performance = ref<InvestmentPerformanceResponse | null>(null);
const chart = ref<CryptoChartResponse | null>(null);
const selectedAccount = ref(
  new URLSearchParams(window.location.search).get("account") ?? "all",
);
const selectedInstrumentId = ref("");
const range = ref<PerformanceRange>(cryptoPreferences.range);
const chartRange = ref<PerformanceRange>("1y");
const candleInterval = ref<CandleIntervalSelection>("auto");
const mode = ref<CryptoPerformanceMode>(cryptoPreferences.mode);
const loading = ref(true);
const performanceLoading = ref(false);
const chartLoading = ref(false);
const refreshingPrices = ref(false);
const error = ref("");
const performanceError = ref("");
const chartError = ref("");
const priceMessage = ref("");
const assetReturnMode = ref<AssetReturnMode>("percent");
const calendarDialog = ref<HTMLDialogElement>();
const accountDialog = ref<InstanceType<typeof InvestmentAccountDialog>>();
const assetEditor = ref<AssetEditorHandle>();
const movementEditor = ref<MovementEditorHandle>();
const movementDelete = ref<MovementDeleteHandle>();
const movementPanel = ref<{
  resetForAccount: (resetType?: boolean) => void;
  resetPage: () => void;
  initializeMovementRange: () => void;
}>();
const chartCalendarDialog = ref<HTMLDialogElement>();
const dashboardGuard = useRequestGuard();
const performanceGuard = useRequestGuard();
const chartGuard = useRequestGuard();

const customStart = ref(cryptoPreferences.customStart);
const customEnd = ref(cryptoPreferences.customEnd);
const draftStart = ref(customStart.value);
const draftEnd = ref(customEnd.value);
const chartCustomStart = ref(customStart.value);
const chartCustomEnd = ref(customEnd.value);
const chartDraftStart = ref(chartCustomStart.value);
const chartDraftEnd = ref(chartCustomEnd.value);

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
  baseAmount,
  basePrice,
  baseFee,
  sortPositions,
  ariaSort,
} = useCryptoPortfolio({
  positions,
  orders,
  instruments,
  selectedInstrumentId,
  locale,
});

const ranges = computed<Array<{ key: PerformanceRange; label: string }>>(() => [
  { key: "6m", label: t("crypto.ranges.sixMonths") },
  { key: "1y", label: t("crypto.ranges.oneYear") },
  { key: "2y", label: t("crypto.ranges.twoYears") },
  { key: "custom", label: t("crypto.ranges.calendar") },
]);
const presetChartDays: Record<Exclude<PerformanceRange, "custom">, number> = {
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
    ? t("crypto.performance.periodPnl")
    : t("crypto.performance.rangePnl", {
        range:
          ranges.value.find((item) => item.key === range.value)?.label ?? "",
      }),
);
const latestUpdate = computed(() => {
  const dates = prices.value
    .map((item) => item.quoted_at.slice(0, 10))
    .filter(Boolean)
    .sort();
  return dates.length
    ? d(new Date(`${dates.at(-1)}T00:00:00`), "short")
    : t("crypto.kpis.neverUpdated");
});
const selectedAccountLabel = computed(() =>
  selectedAccount.value === "all"
    ? t("crypto.accounts.all")
    : (accounts.value.find((item) => String(item.id) === selectedAccount.value)
        ?.name ?? t("crypto.accounts.fallback")),
);
const selectedAccountRow = computed(
  () =>
    accounts.value.find((item) => String(item.id) === selectedAccount.value) ??
    null,
);
const {
  compatibleImporters,
  loading: importerCatalogLoading,
  error: importerCatalogError,
  load: loadImporterCatalog,
} = useImporterCatalog("crypto_orders", () =>
  t("shared.importerCatalog.loadError"),
);
const selectedImporter = computed(
  () =>
    compatibleImporters.value.find(
      (item) => item.slug === selectedAccountRow.value?.importer_slug,
    ) ?? null,
);
const displayedRange = computed(() => {
  const points = performancePoints.value;
  if (points.length) {
    return `${displayDate(points[0].date)} → ${displayDate(points.at(-1)?.date ?? points[0].date)}`;
  }
  if (range.value === "custom") {
    return `${displayDate(customStart.value)} → ${displayDate(customEnd.value)}`;
  }
  return (
    ranges.value.find((item) => item.key === range.value)?.label ??
    t("crypto.ranges.period")
  );
});
const performancePanelModel = computed<
  InvestmentPerformanceModel<PerformanceRange>
>(() => ({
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
}));
const chartRangeLabel = computed(() => {
  const points = chart.value?.data ?? [];
  if (points.length)
    return `${displayDate(points[0].date)} → ${displayDate(points.at(-1)?.date ?? points[0].date)}`;
  if (chartRange.value === "custom")
    return `${displayDate(chartCustomStart.value)} → ${displayDate(chartCustomEnd.value)}`;
  return (
    ranges.value.find((item) => item.key === chartRange.value)?.label ??
    t("crypto.ranges.period")
  );
});
const chartPoints = computed(() =>
  chart.value ? adaptCryptoChart(chart.value) : [],
);
const allocationItems = computed<InvestmentAllocationItem[]>(() => {
  const valued = openPositions.value.flatMap((position) =>
    typeof position.current_value === "number" && position.current_value > 0
      ? [{ position, value: position.current_value }]
      : [],
  );
  const total = valued.reduce((sum, item) => sum + item.value, 0);
  if (!(total > 0)) return [];
  const colors = ["#7967f2", "#55cbef", "#f7931a", "#b18cff", "#56d6a0"];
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
          label: t("crypto.positions.other"),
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
const positionSortColumns = computed(() => [
  { key: "asset" as PositionSortKey, label: t("crypto.positions.asset") },
  { key: "ticker" as PositionSortKey, label: t("crypto.positions.symbol") },
  { key: "cost" as PositionSortKey, label: t("crypto.positions.contributed") },
  { key: "quantity" as PositionSortKey, label: t("crypto.positions.quantity") },
  {
    key: "averagePrice" as PositionSortKey,
    label: t("crypto.positions.averagePrice"),
  },
  {
    key: "currentPrice" as PositionSortKey,
    label: t("crypto.positions.currentPrice"),
  },
  { key: "value" as PositionSortKey, label: t("crypto.positions.value") },
  { key: "pnl" as PositionSortKey, label: t("crypto.positions.pnl") },
  { key: "return" as PositionSortKey, label: t("crypto.positions.return") },
]);
const movementAssets = computed(() =>
  instruments.value.map((item) => ({
    id: instrumentIdentity(item),
    label: instrumentIdentity(item) + " · " + instrumentName(item),
    currency: instrumentCurrency(item),
  })),
);
const accountBarLabels = computed<InvestmentAccountBarLabels>(() => ({
  portfolioView: t("crypto.accounts.portfolioView"),
  accountAria: t("crypto.accounts.aria"),
  allAccounts: t("crypto.accounts.all"),
  importStatement: t("crypto.accounts.importStatement"),
  manage: t("crypto.accounts.manage"),
  add: t("crypto.accounts.add"),
}));
const overviewLabels = computed<InvestmentOverviewLabels>(() => ({
  assets: {
    section: t("crypto.assets.section"),
    title: t("crypto.assets.title"),
    asset: t("crypto.assets.asset"),
    portfolioValue: t("crypto.assets.portfolioValue"),
    contributed: t("crypto.assets.contributed"),
    currentPrice: t("crypto.assets.currentPrice"),
    averagePrice: t("crypto.assets.averagePrice"),
    value: t("crypto.assets.value"),
    return: t("crypto.assets.return"),
    pnl: t("crypto.positions.pnl"),
    pending: t("crypto.positions.pending"),
    emptyTitle: t("crypto.assets.noOpenPositions"),
    emptyDescription: t("crypto.assets.noOpenPositionsHint"),
  },
  kpis: {
    section: t("crypto.kpis.section"),
    title: t("crypto.kpis.title"),
    portfolioValue: t("crypto.kpis.portfolioValue"),
    openAsset: t("crypto.kpis.openAsset"),
    openAssets: t("crypto.kpis.openAssets"),
    unrealizedPnl: t("crypto.kpis.unrealizedPnl"),
    versusCost: t("crypto.kpis.versusCost"),
    realizedPnl: t("crypto.kpis.realizedPnl"),
    recordedSales: t("crypto.kpis.recordedSales"),
    totalPnl: t("crypto.kpis.totalPnl"),
    realizedAndOpen: t("crypto.kpis.realizedPlusOpen"),
    marketData: t("crypto.kpis.marketData"),
    updating: t("crypto.kpis.updating"),
    update: t("crypto.kpis.update"),
  },
}));
const importConfig = computed<InvestmentImportConfig | null>(() =>
  selectedImporter.value
    ? {
        endpoint: `/account-imports/crypto/${selectedAccount.value}`,
        accountsEndpoint: "/crypto-accounts",
        accountId: selectedAccount.value,
        accountLabel: selectedAccountLabel.value,
        importerLabel: selectedImporter.value.display_name,
        compatibility: importerDescription(selectedImporter.value),
        accept: selectedImporter.value.accepted_extensions.join(","),
        fileHint: selectedImporter.value.formats
          .map((item) => item.label)
          .join(" · "),
      }
    : null,
);

function displayDate(value: string) {
  void locale.value;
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

function signedMoney(value: number) {
  return `${value >= 0 ? "+" : "−"}${money(Math.abs(value))}`;
}

function accountQuery() {
  return selectedAccount.value === "all"
    ? ""
    : `?account_id=${encodeURIComponent(selectedAccount.value)}`;
}

function performanceQuery() {
  const params = new URLSearchParams({ account_id: selectedAccount.value });
  if (range.value === "custom") {
    params.set("start", customStart.value);
    params.set("end", customEnd.value);
  } else params.set("range", range.value);
  return params.toString();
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
    const nextAccounts = await api<CryptoAccount[]>("/crypto-accounts");
    if (!isDashboardCurrent()) return;
    accounts.value = nextAccounts;
    if (
      selectedAccount.value !== "all" &&
      !accounts.value.some((item) => String(item.id) === selectedAccount.value)
    ) {
      selectedAccount.value = "all";
      syncAccountUrl(selectedAccount.value);
    }
    const query = accountQuery();
    const [nextPositions, nextOrders, nextInstruments, nextPrices] =
      await Promise.all([
        api<CryptoPosition[]>(`/crypto-analysis${query}`),
        api<CryptoOrder[]>(`/crypto-orders${query}`),
        api<CryptoInstrument[]>("/cryptos"),
        api<CryptoPrice[]>("/crypto-prices"),
      ]);
    if (!isDashboardCurrent()) return;
    positions.value = nextPositions;
    orders.value = nextOrders;
    instruments.value = nextInstruments;
    prices.value = nextPrices;
    movementPanel.value?.initializeMovementRange();
    const available = openPositions.value.map(
      (position) => position.instrument_id,
    );
    if (!available.includes(selectedInstrumentId.value))
      selectedInstrumentId.value = "";
  } catch (reason) {
    if (!isDashboardCurrent()) return;
    error.value =
      reason instanceof Error ? reason.message : t("crypto.errors.load");
  } finally {
    if (showLoading && isDashboardCurrent()) loading.value = false;
  }
  if (isDashboardCurrent() && !error.value) {
    await loadPerformance(isDashboardCurrent);
    if (loadSelectedChart && selectedInstrumentId.value)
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
      `/investment-performance/crypto?${performanceQuery()}`,
    );
    if (!isCurrent()) return;
    performance.value = result;
  } catch (reason) {
    if (!isCurrent()) return;
    performance.value = null;
    performanceError.value =
      reason instanceof Error ? reason.message : t("crypto.errors.performance");
  } finally {
    if (isCurrent()) performanceLoading.value = false;
  }
}

async function changeAccount(account: string) {
  selectedAccount.value = account;
  movementPanel.value?.resetForAccount(true);
  closePosition();
  syncAccountUrl(selectedAccount.value);
  await loadDashboard(false);
}

function applyAccountMutation(account: string) {
  selectedAccount.value = account;
  movementPanel.value?.resetForAccount(false);
  syncAccountUrl(account);
}

function chartQuery() {
  if (chartRange.value === "custom") {
    return `start=${encodeURIComponent(chartCustomStart.value)}&end=${encodeURIComponent(chartCustomEnd.value)}&interval=${resolvedCandleInterval.value}`;
  }
  return `range=${chartRange.value}&interval=${resolvedCandleInterval.value}`;
}

async function loadChart(isDashboardCurrent = dashboardGuard.capture()) {
  if (!isDashboardCurrent() || !selectedInstrumentId.value) return;
  const isCurrent = chartGuard.start(isDashboardCurrent);
  const instrumentId = selectedInstrumentId.value;
  if (!instrumentId) {
    chart.value = null;
    chartLoading.value = false;
    chartError.value = t("crypto.errors.chart");
    return;
  }
  chartLoading.value = true;
  chartError.value = "";
  try {
    const result = await api<CryptoChartResponse>(
      `/crypto-chart/${encodeURIComponent(instrumentId)}?${chartQuery()}`,
    );
    if (!isCurrent()) return;
    chart.value = result;
  } catch (reason) {
    if (!isCurrent()) return;
    chart.value = null;
    chartError.value =
      reason instanceof Error ? reason.message : t("crypto.errors.chart");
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

async function selectRange(value: PerformanceRange) {
  if (value === "custom") {
    draftStart.value = customStart.value;
    draftEnd.value = customEnd.value;
    calendarDialog.value?.showModal();
    return;
  }
  range.value = value;
  persistCryptoPreferences({ range: value });
  await loadPerformance();
}

function selectPerformanceMode(value: CryptoPerformanceMode) {
  mode.value = value;
  persistCryptoPreferences({ mode: value });
}

function closeCalendar() {
  calendarDialog.value?.close();
}

async function applyCustomRange() {
  if (!customRangeValid.value) return;
  customStart.value = draftStart.value;
  customEnd.value = draftEnd.value;
  range.value = "custom";
  persistCryptoPreferences({
    range: "custom",
    customStart: customStart.value,
    customEnd: customEnd.value,
  });
  closeCalendar();
  await loadPerformance();
}

async function selectChartRange(value: PerformanceRange) {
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

function assetTicker(position: CryptoPosition) {
  const instrument = instrumentById(instruments.value, position.instrument_id);
  return instrumentTicker(instrument) || instrumentIdentity(instrument);
}

function positionIdentity(position: CryptoPosition) {
  return instrumentIdentity(
    instrumentById(instruments.value, position.instrument_id),
  );
}

function segmentAria(item: InvestmentAllocationItem) {
  return t("crypto.positions.marketValueSegmentAria", {
    asset: item.label,
    share: percentage(item.share),
  });
}

function detailId(symbol: string) {
  const safe =
    Array.from(symbol)
      .map((character) =>
        /[a-z0-9_-]/i.test(character)
          ? character.toLowerCase()
          : `x${character.codePointAt(0)?.toString(16) ?? "0"}x`,
      )
      .join("") || "crypto";
  return `crypto-price-detail-${safe}`;
}

function sortAria(key: PositionSortKey, label: string) {
  return t(
    positionSortKey.value === key && positionSortDirection.value === "asc"
      ? "crypto.positions.sortDescendingAria"
      : "crypto.positions.sortAscendingAria",
    { column: label },
  );
}

function openNewMovement() {
  movementEditor.value?.openCreate();
}

function openEditMovement(order: CryptoOrder) {
  movementEditor.value?.openEdit(order);
}

function askDeleteMovement(order: CryptoOrder) {
  movementDelete.value?.open(order);
}

function importerDescription(importer: ImporterCatalogItem) {
  return importer.slug === "kraken_spot"
    ? t("crypto.importers.krakenSpotDescription")
    : importer.description;
}

async function refreshPrices() {
  refreshingPrices.value = true;
  priceMessage.value = "";
  try {
    const result = await api<PriceFetchResponse>("/crypto-prices/fetch", {
      method: "POST",
    });
    const failures = result.results.filter((item) => item.error).length;
    priceMessage.value = failures
      ? t(
          failures === 1
            ? "crypto.prices.failedOne"
            : "crypto.prices.failedMany",
          {
            count: failures,
          },
        )
      : t("crypto.prices.updated");
    await loadDashboard();
  } catch (reason) {
    priceMessage.value =
      reason instanceof Error
        ? reason.message
        : t("crypto.errors.refreshPrices");
  } finally {
    refreshingPrices.value = false;
  }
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
  <section class="crypto-page" aria-live="polite">
    <div
      v-if="loading"
      class="crypto-loading"
      :aria-label="t('crypto.loadingAria')"
    >
      <div />
      <div />
      <div />
    </div>

    <div v-else-if="error" class="overview-error" role="alert">
      <span aria-hidden="true">!</span>
      <div>
        <strong>{{ t("crypto.errors.loadTitle") }}</strong>
        <p>{{ error }}</p>
      </div>
      <button type="button" @click="loadView()">
        {{ t("crypto.actions.retry") }}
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
        :currency-label="reportingCurrency"
        :asset-return-mode="assetReturnMode"
        :labels="overviewLabels"
        :format-money="money"
        :format-percentage="percentage"
        :format-signed-money="signedMoney"
        @update:asset-return-mode="assetReturnMode = $event"
        @refresh="refreshPrices"
      />

      <InvestmentPerformanceShell
        variant="crypto"
        :model="performancePanelModel"
        :has-history="performancePoints.length >= 2"
        @update:mode="selectPerformanceMode"
        @select-range="selectRange"
        @retry="loadPerformance()"
      >
        <FundPerformanceChart :points="performancePoints" :mode="mode" />
      </InvestmentPerformanceShell>

      <CryptoPositionsPanel
        :positions="positions"
        :priced-positions="pricedPositions"
        :selected-account-label="selectedAccountLabel"
        :base-currency="reportingCurrency"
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
        :format-quantity="(value) => n(value, 'quantity')"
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
        kind="crypto"
        :accounts="accounts"
        :assets="movementAssets"
        :selected-account="selectedAccount"
        @saved="loadDashboard"
      />
      <AssetEditorDialog
        ref="assetEditor"
        kind="crypto"
        :assets="instruments"
        @saved="handleAssetSaved"
      />
      <MovementDeleteDialog
        ref="movementDelete"
        kind="crypto"
        @deleted="loadDashboard"
      />

      <dialog
        ref="calendarDialog"
        class="calendar-dialog"
        aria-labelledby="calendar-dialog-title"
      >
        <form @submit.prevent="applyCustomRange">
          <header>
            <div>
              <p class="section-label">
                {{ t("crypto.calendar.customPeriod") }}
              </p>
              <h2 id="calendar-dialog-title">
                {{ t("crypto.calendar.selectDates") }}
              </h2>
            </div>
          </header>
          <InvestmentPerformanceDateFields
            v-model:start="draftStart"
            v-model:end="draftEnd"
            class="calendar-fields"
            :from-label="t('crypto.calendar.from')"
            :to-label="t('crypto.calendar.to')"
            show-separator
          />
          <footer class="calendar-dialog-actions">
            <button type="button" @click="closeCalendar">
              {{ t("crypto.actions.cancel") }}
            </button>
            <button class="primary" type="submit" :disabled="!customRangeValid">
              {{ t("crypto.calendar.applyPeriod") }}
            </button>
          </footer>
        </form>
      </dialog>

      <dialog
        ref="chartCalendarDialog"
        class="calendar-dialog"
        aria-labelledby="chart-calendar-dialog-title"
      >
        <form @submit.prevent="applyChartCustomRange">
          <header>
            <div>
              <p class="section-label">
                {{ t("crypto.calendar.customPeriod") }}
              </p>
              <h2 id="chart-calendar-dialog-title">
                {{ t("crypto.calendar.selectDates") }}
              </h2>
            </div>
          </header>
          <div class="calendar-fields">
            <label
              ><span>{{ t("crypto.calendar.from") }}</span
              ><input
                v-model="chartDraftStart"
                type="date"
                :max="chartDraftEnd"
                required /></label
            ><span aria-hidden="true">→</span
            ><label
              ><span>{{ t("crypto.calendar.to") }}</span
              ><input
                v-model="chartDraftEnd"
                type="date"
                :min="chartDraftStart"
                required
            /></label>
          </div>
          <footer class="calendar-dialog-actions">
            <button type="button" @click="closeChartCalendar">
              {{ t("crypto.actions.cancel") }}</button
            ><button
              class="primary"
              type="submit"
              :disabled="!chartCustomRangeValid"
            >
              {{ t("crypto.calendar.applyPeriod") }}
            </button>
          </footer>
        </form>
      </dialog>
    </template>
    <InvestmentAccountDialog
      ref="accountDialog"
      kind="crypto"
      :importers="compatibleImporters"
      :catalog-loading="importerCatalogLoading"
      :catalog-error="importerCatalogError"
      :reload="loadDashboard"
      @account-changed="applyAccountMutation"
      @retry-importers="loadImporterCatalog"
    />
    <CryptoMovementsPanel
      v-show="!loading && !error"
      ref="movementPanel"
      :orders="orders"
      :instruments="instruments"
      :selected-account-label="selectedAccountLabel"
      :base-currency="reportingCurrency"
      :format-money="money"
      :format-quantity="(value) => n(value, 'quantity')"
      :display-date="displayDate"
      :base-price="basePrice"
      :base-amount="baseAmount"
      :base-fee="baseFee"
      @add="openNewMovement"
      @edit="openEditMovement"
      @delete="askDeleteMovement"
    />
  </section>
</template>

<style scoped>
.crypto-page {
  --crypto-accent-deep: #5543c7;
  --crypto-signal: #55cbef;
  --crypto-amber: #f7931a;
  --fz-accent: var(--crypto-accent);
  --fz-accent-soft: color-mix(
    in srgb,
    var(--crypto-accent) 12%,
    var(--fz-surface)
  );
  width: min(100%, 1440px);
  margin: 0 auto;
  padding: 8px 48px 56px;
}
.calendar-fields :deep(input) {
  padding: 8px 28px 8px 10px;
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
  font-size: 11px;
  font-weight: 720;
}
.calendar-dialog {
  width: min(520px, calc(100vw - 32px));
  padding: 0;
  overflow: hidden;
  border: 1px solid var(--fz-line);
  border-radius: 20px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  box-shadow: 0 28px 90px rgba(0, 0, 0, 0.34);
}
.calendar-dialog::backdrop {
  background: rgba(6, 11, 8, 0.68);
  backdrop-filter: blur(5px);
}
.calendar-dialog form {
  padding: 23px;
}
.calendar-dialog header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 18px;
}
.calendar-dialog h2 {
  font-size: 18px;
}
.calendar-fields {
  margin-top: 23px;
  padding: 18px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
  align-items: end;
  gap: 12px;
  border-radius: 14px;
  background: var(--fz-surface-soft);
}
.calendar-fields :deep(label) {
  display: grid;
  gap: 7px;
}
.calendar-fields :deep(label span) {
  color: var(--fz-muted);
  font-size: 9px;
  font-weight: 690;
}
.calendar-fields > :deep(span) {
  padding-bottom: 9px;
  color: var(--fz-muted);
}
.calendar-fields :deep(input) {
  width: 100%;
  min-width: 0;
  padding-right: 10px;
}
.calendar-dialog-actions {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
  gap: 9px;
}
.calendar-dialog-actions button {
  padding: 9px 13px;
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: transparent;
  color: var(--fz-muted);
  font-size: 10px;
  font-weight: 710;
  cursor: pointer;
}
.calendar-dialog-actions .primary {
  border-color: var(--fz-accent);
  background: var(--fz-accent);
  color: #f4fff9;
}
.calendar-dialog-actions button:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}
.crypto-loading {
  display: grid;
  grid-template-columns: 1.35fr 0.72fr;
  gap: 20px;
}
.crypto-loading div {
  min-height: 330px;
  border-radius: 22px;
  background: linear-gradient(
    90deg,
    var(--fz-surface-soft),
    var(--fz-surface),
    var(--fz-surface-soft)
  );
  background-size: 220% 100%;
  animation: skeleton 1.4s ease-in-out infinite;
}
.crypto-loading div:last-child {
  min-height: 430px;
  grid-column: 1 / -1;
}

@media (max-width: 720px) {
  .crypto-page {
    padding: 4px 18px 32px;
  }
  .calendar-fields {
    grid-template-columns: minmax(0, 1fr);
  }
  .calendar-fields > :deep(span) {
    display: none;
  }
  .crypto-loading {
    grid-template-columns: 1fr;
  }
  .crypto-loading div:last-child {
    grid-column: auto;
  }
}

/* Type hierarchy shared with Stocks and Funds. */
.section-label {
  font-size: 10px;
}
.calendar-fields :deep(label span) {
  font-size: 11px;
}
.calendar-dialog-actions button {
  font-size: 12px;
}

@media (prefers-reduced-motion: reduce) {
  .crypto-page *,
  .crypto-page *::before,
  .crypto-page *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    scroll-behavior: auto !important;
    transition-duration: 0.01ms !important;
  }
}
</style>
