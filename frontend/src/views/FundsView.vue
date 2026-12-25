<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { api, json } from "../api/client";
import {
  fetchChartWithCache,
  getCachedChart,
  invalidateChartCache,
  prefetchChart,
} from "../api/chartCache";
import FundPerformanceChart from "../components/FundPerformanceChart.vue";
import InvestmentPerformanceDateFields from "../components/investments/InvestmentPerformanceDateFields.vue";
import type {
  PerformanceMode,
  PerformanceRange,
} from "../components/funds/FundPerformancePanel.vue";
import FundMovementsPanel from "../components/funds/FundMovementsPanel.vue";
import FundPositionsPanel from "../components/funds/FundPositionsPanel.vue";
import InvestmentAccountDialog from "../components/investments/InvestmentAccountDialog.vue";
import InvestmentAccountBar from "../components/investments/InvestmentAccountBar.vue";
import type { InvestmentAllocationItem } from "../components/investments/InvestmentAllocationStrip.vue";
import InvestmentHeroCard from "../components/investments/InvestmentHeroCard.vue";
import type {
  InvestmentAccountBarLabels,
  InvestmentImportConfig,
} from "../components/investments/InvestmentAccountBar.vue";
import { registerMessages } from "../i18n";
import { fundsMessages } from "../i18n/fundsMessages";
import { investmentSharedMessages } from "../i18n/investmentSharedMessages";
import MovementDeleteDialog from "../components/MovementDeleteDialog.vue";
import MovementEditorDialog from "../components/MovementEditorDialog.vue";
import type {
  MovementDeleteHandle,
  MovementEditorHandle,
} from "../components/movementEditor";
import type {
  FundAccount,
  FundAnalysisResponse,
  FundChartResponse,
  FundInstrument,
  FundOrder,
  FundPosition,
  FundPrice,
  InvestmentPerformanceResponse,
  PriceFetchResponse,
} from "../types/api";
import { adaptFundChart } from "../domain/investments";
import {
  useFundsPortfolio,
  type FundPositionSortKey,
} from "../composables/useFundsPortfolio";
import { syncAccountUrl } from "../composables/syncAccountUrl";
import { useImporterCatalog } from "../composables/useImporterCatalog";
import { useRequestGuard } from "../composables/useRequestGuard";
import {
  instrumentById,
  instrumentCurrency,
  instrumentIdentity,
  instrumentName,
  instrumentTicker,
  primaryIdentifier,
} from "../domain/instruments";

registerMessages(fundsMessages);
registerMessages(investmentSharedMessages);

const { t, n, d, locale } = useI18n();

const accounts = ref<FundAccount[]>([]);
const positions = ref<FundPosition[]>([]);
const orders = ref<FundOrder[]>([]);
const reportedRealizedPnl = ref(0);
const instruments = ref<FundInstrument[]>([]);
const prices = ref<FundPrice[]>([]);
const performance = ref<InvestmentPerformanceResponse | null>(null);
const fundChart = ref<FundChartResponse | null>(null);
const selectedAccount = ref(
  new URLSearchParams(window.location.search).get("account") ?? "all",
);
const selectedFund = ref("");
const activeTab = ref<"positions" | "movements">("positions");
const allocationMode = ref<"asset" | "category">("asset");
const hasTopbarTarget = ref(false);
const range = ref<PerformanceRange>("1y");
const fundRange = ref<PerformanceRange>("1y");
const mode = ref<PerformanceMode>("value");
const loading = ref(true);
const performanceLoading = ref(false);
const fundChartLoading = ref(false);
const error = ref("");
const performanceError = ref("");
const fundChartError = ref("");
const dashboardGuard = useRequestGuard();
const performanceGuard = useRequestGuard();
const chartGuard = useRequestGuard();
const accountDialog = ref<InstanceType<typeof InvestmentAccountDialog>>();
const calendarDialog = ref<HTMLDialogElement>();
const fundPriceCalendarDialog = ref<HTMLDialogElement>();
const fundEditDialog = ref<HTMLDialogElement>();
const movementEditor = ref<MovementEditorHandle>();
const movementDelete = ref<MovementDeleteHandle>();
const refreshingPrices = ref(false);
const priceMessage = ref("");
const editingFund = ref<FundInstrument | null>(null);
const editFundName = ref("");
const editFundType = ref("");
const editFundSubtype = ref("");
const editFundTicker = ref("");
const editFundPrice = ref("");
const editFundPriceCurrency = ref("EUR");
const fundEditBusy = ref(false);
const fundEditError = ref("");

const {
  openPositions,
  totalInvested,
  totalValue,
  unrealizedPnl,
  openReturn,
  realizedPnl,
  totalPnl,
  selectedFundPosition,
  selectedFundOrders,
  latestPriceByInstrumentId,
  pricedPositions,
  positionSortKey,
  positionSortDirection,
  sortedPositions,
  sortPositions,
  positionAriaSort,
} = useFundsPortfolio({
  positions,
  orders,
  realizedPnl: reportedRealizedPnl,
  instruments,
  prices,
  selectedFund,
  locale,
});

const today = new Date();
const yearAgo = new Date(today);
yearAgo.setFullYear(yearAgo.getFullYear() - 1);
const dateInput = (date: Date) => date.toISOString().slice(0, 10);
const customStart = ref(dateInput(yearAgo));
const customEnd = ref(dateInput(today));
const draftStart = ref(customStart.value);
const draftEnd = ref(customEnd.value);
const fundCustomStart = ref(customStart.value);
const fundCustomEnd = ref(customEnd.value);
const fundDraftStart = ref(fundCustomStart.value);
const fundDraftEnd = ref(fundCustomEnd.value);

const ranges = computed<Array<{ key: PerformanceRange; label: string }>>(() => [
  { key: "6m", label: t("funds.ranges.sixMonths") },
  { key: "1y", label: t("funds.ranges.oneYear") },
  { key: "2y", label: t("funds.ranges.twoYears") },
  { key: "custom", label: t("funds.ranges.calendar") },
]);
const customRangeValid = computed(() =>
  Boolean(
    draftStart.value &&
    draftEnd.value &&
    Date.parse(draftStart.value) <= Date.parse(draftEnd.value),
  ),
);
const fundCustomRangeValid = computed(() =>
  Boolean(
    fundDraftStart.value &&
    fundDraftEnd.value &&
    Date.parse(fundDraftStart.value) <= Date.parse(fundDraftEnd.value),
  ),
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
} = useImporterCatalog("fund_orders", () =>
  t("shared.importerCatalog.loadError"),
);
const selectedImporter = computed(
  () =>
    compatibleImporters.value.find(
      (item) => item.slug === selectedAccountRow.value?.importer_slug,
    ) ?? null,
);
const selectedAccountLabel = computed(() =>
  selectedAccount.value === "all"
    ? t("funds.accounts.all")
    : (selectedAccountRow.value?.name ?? t("funds.accounts.fallback")),
);
const accountBarLabels = computed<InvestmentAccountBarLabels>(() => ({
  portfolioView: t("funds.accounts.portfolioView"),
  accountAria: t("funds.accounts.aria"),
  allAccounts: t("funds.accounts.all"),
  importStatement: t("funds.accounts.importStatement"),
  manage: t("funds.accounts.manage"),
  add: t("funds.accounts.add"),
}));
const importConfig = computed<InvestmentImportConfig | null>(() =>
  selectedImporter.value
    ? {
        endpoint: `/account-imports/funds/${selectedAccount.value}`,
        accountsEndpoint: "/fund-accounts",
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
const latestUpdate = computed(() => {
  const dates = prices.value
    .map((item) => item.quoted_at.slice(0, 10))
    .filter(Boolean)
    .sort();
  return dates.length
    ? d(new Date(`${dates.at(-1)}T00:00:00`), "short")
    : t("funds.kpis.neverUpdated");
});
const performancePoints = computed(() => performance.value?.data ?? []);
const firstPerformance = computed(() => performancePoints.value[0] ?? null);
const lastPerformance = computed(() => performancePoints.value.at(-1) ?? null);
const periodPnl = computed(() => {
  if (!firstPerformance.value || !lastPerformance.value) return 0;
  return lastPerformance.value.pnl - firstPerformance.value.pnl;
});
const periodPnlPercent = computed(() =>
  firstPerformance.value?.value
    ? periodPnl.value / firstPerformance.value.value
    : 0,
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
    t("funds.ranges.period")
  );
});
const periodLabel = computed(() =>
  range.value === "custom"
    ? t("funds.performance.periodPnl")
    : t("funds.performance.rangePnl", {
        range:
          ranges.value.find((item) => item.key === range.value)?.label ?? "",
      }),
);
const fundChartPoints = computed(() =>
  fundChart.value ? adaptFundChart(fundChart.value) : [],
);

const marketValuePalette = [
  "#148a62",
  "#3b679e",
  "#c6822c",
  "#7a66b8",
  "#b96b54",
];
const otherMarketValueColor = "#7a8c84";

function isPositiveFinite(value: number | null | undefined): value is number {
  return typeof value === "number" && Number.isFinite(value) && value > 0;
}

const hasDistinctCategories = computed(() => {
  const cats = new Set(
    openPositions.value
      .filter((item) => isPositiveFinite(item.current_value))
      .map(
        (item) =>
          item.asset_class ||
          t("shared.investmentNext.allocation.uncategorized"),
      ),
  );
  return cats.size > 1;
});

const marketValueAllocationItems = computed<InvestmentAllocationItem[]>(() => {
  const valuedPositions = openPositions.value
    .flatMap((item) => {
      const value = item.current_value;
      return isPositiveFinite(value) ? [{ item, value }] : [];
    })
    .sort(
      (left, right) =>
        right.value - left.value ||
        positionIdentity(left.item).localeCompare(positionIdentity(right.item)),
    );
  const total = valuedPositions.reduce((sum, item) => sum + item.value, 0);
  if (!isPositiveFinite(total)) return [];

  if (allocationMode.value === "category") {
    const byCat = new Map<string, number>();
    for (const { item, value } of valuedPositions) {
      const cat =
        item.asset_class || t("shared.investmentNext.allocation.uncategorized");
      byCat.set(cat, (byCat.get(cat) ?? 0) + value);
    }
    return [...byCat.entries()]
      .sort((a, b) => b[1] - a[1])
      .map(([cat, value], index) => ({
        key: cat,
        label: cat,
        value,
        share: value / total,
        color: marketValuePalette[index % marketValuePalette.length],
      }));
  }

  const largestPositions = valuedPositions
    .slice(0, 5)
    .map(({ item, value }, index) => ({
      key: item.instrument_id,
      label: item.name,
      value,
      share: value / total,
      color: marketValuePalette[index],
    }));
  const otherValue = valuedPositions
    .slice(5)
    .reduce((sum, item) => sum + item.value, 0);
  if (!isPositiveFinite(otherValue)) return largestPositions;
  return [
    ...largestPositions,
    {
      key: "other",
      label: t("funds.positions.other"),
      value: otherValue,
      share: otherValue / total,
      color: otherMarketValueColor,
    },
  ];
});

const marketValueAllocationTotal = computed(() =>
  marketValueAllocationItems.value.reduce((sum, item) => sum + item.value, 0),
);
const fundChartRangeLabel = computed(() => {
  const points = fundChart.value?.data ?? [];
  if (points.length) {
    return `${displayDate(points[0].date)} → ${displayDate(points.at(-1)?.date ?? points[0].date)}`;
  }
  if (fundRange.value === "custom") {
    return `${displayDate(fundCustomStart.value)} → ${displayDate(fundCustomEnd.value)}`;
  }
  return (
    ranges.value.find((item) => item.key === fundRange.value)?.label ??
    t("funds.ranges.period")
  );
});
const positionSortColumns = computed<
  Array<{ key: FundPositionSortKey; label: string }>
>(() => [
  { key: "fund", label: t("funds.positions.fund") },
  { key: "shares", label: t("funds.positions.shares") },
  { key: "currentPrice", label: t("funds.positions.currentPrice") },
  { key: "contributed", label: t("funds.positions.contributed") },
  { key: "value", label: t("funds.positions.value") },
  { key: "pnl", label: "P&L" },
  { key: "return", label: t("funds.positions.return") },
]);
const movementAssets = computed(() =>
  instruments.value.map((item) => ({
    id: instrumentIdentity(item),
    label: instrumentName(item) + " · " + instrumentIdentity(item),
    currency: instrumentCurrency(item),
  })),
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

function marketValueSegmentAria(item: InvestmentAllocationItem) {
  return t("funds.positions.marketValueSegmentAria", {
    fund: item.label,
    share: percentage(item.share),
  });
}

function quantity(value: number, maximumFractionDigits: number) {
  return n(value, { maximumFractionDigits });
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
  const account = `account_id=${encodeURIComponent(selectedAccount.value)}`;
  if (range.value === "custom") {
    return `${account}&start=${encodeURIComponent(customStart.value)}&end=${encodeURIComponent(customEnd.value)}`;
  }
  return `${account}&range=${range.value}`;
}

const FUND_CHART_CACHE_PREFIXES = [
  "/investment-performance/fund",
  "/fund-chart/",
] as const;

function invalidateFundCharts() {
  invalidateChartCache(FUND_CHART_CACHE_PREFIXES);
}

async function reloadAfterMutation(showLoading = true) {
  invalidateFundCharts();
  await loadDashboard(showLoading);
}

async function loadDashboard(showLoading = true) {
  const isDashboardCurrent = dashboardGuard.start();
  if (showLoading || performance.value !== null) {
    performanceLoading.value = false;
  }
  fundChartLoading.value = false;
  performanceError.value = "";
  fundChartError.value = "";
  if (showLoading) loading.value = true;
  error.value = "";
  let parallelPerformance: Promise<void> | null = null;
  try {
    const nextAccounts = await api<FundAccount[]>("/fund-accounts");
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
    if (selectedAccount.value === "all") {
      parallelPerformance = loadPerformance(isDashboardCurrent);
    }
    const [nextAnalysis, nextOrders, nextInstruments, nextPrices] =
      await Promise.all([
        api<FundAnalysisResponse>(`/fund-analysis${query}`),
        api<FundOrder[]>(`/orders${query}`),
        api<FundInstrument[]>("/funds"),
        api<FundPrice[]>("/fund-prices"),
      ]);
    if (!isDashboardCurrent()) return;
    positions.value = nextAnalysis.positions;
    reportedRealizedPnl.value = nextAnalysis.realized_pnl;
    orders.value = nextOrders;
    instruments.value = nextInstruments;
    prices.value = nextPrices;
    const available = positions.value.map((item) => item.instrument_id);
    if (selectedFund.value && !available.includes(selectedFund.value))
      closeFundDetail();
  } catch (reason) {
    if (!isDashboardCurrent()) return;
    performanceLoading.value = false;
    error.value =
      reason instanceof Error ? reason.message : t("funds.errors.load");
  } finally {
    if (showLoading && isDashboardCurrent()) loading.value = false;
  }
  if (!isDashboardCurrent() || error.value) return;
  const chartRequest = selectedFund.value
    ? loadFundChart(isDashboardCurrent)
    : Promise.resolve();
  await Promise.all([
    parallelPerformance ?? loadPerformance(isDashboardCurrent),
    chartRequest,
  ]);
}

async function loadPerformance(
  isDashboardCurrent = dashboardGuard.capture(),
  bypassCache = false,
) {
  if (!isDashboardCurrent()) return;
  const isCurrent = performanceGuard.start(isDashboardCurrent);
  const path = `/investment-performance/fund?${performanceQuery()}`;
  const cached = bypassCache
    ? null
    : getCachedChart<InvestmentPerformanceResponse>(path);
  if (cached) {
    performance.value = cached.data;
    performanceError.value = "";
    if (cached.fresh) {
      performanceLoading.value = false;
      return;
    }
  }
  performanceLoading.value = true;
  performanceError.value = "";
  try {
    const nextPerformance = await fetchChartWithCache(
      path,
      () => api<InvestmentPerformanceResponse>(path),
      { bypassCache },
    );
    if (!isCurrent()) return;
    performance.value = nextPerformance;
  } catch (reason) {
    if (!isCurrent()) return;
    if (!cached) {
      performance.value = null;
      performanceError.value =
        reason instanceof Error
          ? reason.message
          : t("funds.errors.performance");
    }
  } finally {
    if (isCurrent()) performanceLoading.value = false;
  }
}

function fundChartQuery() {
  if (fundRange.value === "custom") {
    return `start=${encodeURIComponent(fundCustomStart.value)}&end=${encodeURIComponent(fundCustomEnd.value)}`;
  }
  const interval = fundRange.value === "2y" ? "1wk" : "1d";
  return `range=${fundRange.value}&interval=${interval}`;
}

function prefetchFundChart(instrumentId: string) {
  if (!instrumentId || selectedFund.value === instrumentId) return;
  const path = `/fund-chart/${encodeURIComponent(instrumentId)}?${fundChartQuery()}`;
  prefetchChart(path, () => api<FundChartResponse>(path));
}

async function loadFundChart(
  isDashboardCurrent = dashboardGuard.capture(),
  bypassCache = false,
) {
  if (!isDashboardCurrent()) return;
  const isCurrent = chartGuard.start(isDashboardCurrent);
  if (!selectedFund.value) {
    fundChart.value = null;
    fundChartLoading.value = false;
    fundChartError.value = "";
    return;
  }
  const instrumentId = selectedFund.value;
  if (!instrumentId) {
    fundChart.value = null;
    fundChartLoading.value = false;
    fundChartError.value = t("funds.errors.chart");
    return;
  }
  if (fundChart.value?.instrument_id !== instrumentId) {
    fundChart.value = null;
  }
  const path = `/fund-chart/${encodeURIComponent(instrumentId)}?${fundChartQuery()}`;
  const cached = bypassCache ? null : getCachedChart<FundChartResponse>(path);
  if (cached) {
    fundChart.value = cached.data;
    fundChartError.value = "";
    if (cached.fresh) {
      fundChartLoading.value = false;
      return;
    }
  }
  fundChartLoading.value = true;
  fundChartError.value = "";
  try {
    const nextFundChart = await fetchChartWithCache(
      path,
      () => api<FundChartResponse>(path),
      { bypassCache },
    );
    if (!isCurrent()) return;
    fundChart.value = nextFundChart;
  } catch (reason) {
    if (!isCurrent()) return;
    if (!cached) {
      fundChart.value = null;
      fundChartError.value =
        reason instanceof Error ? reason.message : t("funds.errors.chart");
    }
  } finally {
    if (isCurrent()) fundChartLoading.value = false;
  }
}

async function selectFund(instrumentId: string) {
  selectedFund.value = instrumentId;
  await loadFundChart();
}

function closeFundDetail() {
  selectedFund.value = "";
  chartGuard.invalidate();
  fundChart.value = null;
  fundChartLoading.value = false;
  fundChartError.value = "";
}

async function toggleFund(instrumentId: string) {
  if (selectedFund.value === instrumentId) {
    closeFundDetail();
    return;
  }
  await selectFund(instrumentId);
}

function fundDetailId(instrumentId: string) {
  const safeIsin =
    Array.from(instrumentId)
      .map((character) =>
        /[a-z0-9_-]/i.test(character)
          ? character.toLowerCase()
          : `x${character.codePointAt(0)?.toString(16) ?? "0"}x`,
      )
      .join("") || "fund";
  return `fund-price-detail-${safeIsin}`;
}

async function selectFundRange(value: PerformanceRange) {
  if (value === "custom") {
    fundDraftStart.value = fundCustomStart.value;
    fundDraftEnd.value = fundCustomEnd.value;
    fundPriceCalendarDialog.value?.showModal();
    return;
  }
  fundRange.value = value;
  await loadFundChart();
}

function closeFundPriceCalendar() {
  fundPriceCalendarDialog.value?.close();
}

async function applyFundCustomRange() {
  if (!fundCustomRangeValid.value) return;
  fundCustomStart.value = fundDraftStart.value;
  fundCustomEnd.value = fundDraftEnd.value;
  fundRange.value = "custom";
  closeFundPriceCalendar();
  await loadFundChart();
}

async function changeAccount(account: string) {
  selectedAccount.value = account;
  performance.value = null;
  performanceLoading.value = true;
  closeFundDetail();
  syncAccountUrl(selectedAccount.value);
  await loadDashboard(false);
}

async function selectRange(value: PerformanceRange) {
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

function applyAccountMutation(account: string) {
  selectedAccount.value = account;
  syncAccountUrl(account);
}

async function refreshFundPrices() {
  refreshingPrices.value = true;
  priceMessage.value = "";
  try {
    const response = await api<PriceFetchResponse>("/fund-prices/fetch", {
      method: "POST",
    });
    const failures = response.results.filter((item) => item.error).length;
    priceMessage.value = failures
      ? t("funds.prices.updatedWithErrors", {
          updated: response.results.length - failures,
          failed: failures,
        })
      : t("funds.prices.updated", { count: response.results.length });
    await reloadAfterMutation(false);
  } catch (reason) {
    priceMessage.value =
      reason instanceof Error
        ? reason.message
        : t("funds.errors.refreshPrices");
  } finally {
    refreshingPrices.value = false;
  }
}

function openFundEditor(position: FundPosition) {
  editingFund.value =
    instrumentById(instruments.value, position.instrument_id) ?? null;
  if (!editingFund.value) return;
  editFundName.value = editingFund.value.name;
  editFundType.value = editingFund.value.asset_class ?? "";
  editFundSubtype.value = editingFund.value.subtype ?? "";
  editFundTicker.value = instrumentTicker(editingFund.value);
  const nativePrice = latestPriceByInstrumentId.value.get(editingFund.value.id);
  editFundPrice.value = nativePrice == null ? "" : String(nativePrice.close);
  editFundPriceCurrency.value =
    nativePrice?.currency ?? editingFund.value.quote_currency;
  fundEditError.value = "";
  fundEditDialog.value?.showModal();
}

function positionIdentity(position: FundPosition) {
  return instrumentIdentity(
    instrumentById(instruments.value, position.instrument_id),
  );
}

async function saveFundEditor() {
  if (!editingFund.value || !editFundName.value.trim()) return;
  fundEditBusy.value = true;
  fundEditError.value = "";
  try {
    const identifiers = (editingFund.value.identifiers ?? []).map((item) => ({
      ...item,
    }));
    const yahooIdentifier = primaryIdentifier(editingFund.value, "yahoo");
    const tickerIndex = yahooIdentifier
      ? identifiers.findIndex(
          (item) =>
            item.scheme === "yahoo" &&
            item.value === yahooIdentifier.value &&
            item.venue === yahooIdentifier.venue &&
            item.is_primary === yahooIdentifier.is_primary,
        )
      : -1;
    const tickerRow = yahooIdentifier
      ? {
          ...yahooIdentifier,
          value: editFundTicker.value.trim(),
        }
      : {
          scheme: "yahoo" as const,
          value: editFundTicker.value.trim(),
          venue: "",
          is_primary: true,
        };
    if (tickerIndex >= 0) identifiers[tickerIndex] = tickerRow;
    else identifiers.push(tickerRow);
    await api(
      "/funds/" + editingFund.value.id,
      json("PUT", {
        name: editFundName.value.trim(),
        quote_currency: editingFund.value.quote_currency,
        identifiers,
        asset_class: editFundType.value.trim() || null,
        subtype: editFundSubtype.value.trim() || null,
      }),
    );
    invalidateFundCharts();
    if (editFundPrice.value !== "") {
      await api(
        "/fund-prices/" + editingFund.value.id,
        json("PUT", {
          close: Number(editFundPrice.value),
          currency: editFundPriceCurrency.value,
        }),
      );
    }
    fundEditDialog.value?.close();
    await reloadAfterMutation();
  } catch (reason) {
    fundEditError.value =
      reason instanceof Error ? reason.message : t("funds.errors.saveFund");
  } finally {
    fundEditBusy.value = false;
  }
}

function positionSortAria(key: FundPositionSortKey, label: string) {
  const nextDirection =
    positionSortKey.value === key && positionSortDirection.value === "asc"
      ? "funds.positions.sortDescendingAria"
      : "funds.positions.sortAscendingAria";
  return t(nextDirection, { column: label });
}

function askDeleteOrder(order: FundOrder) {
  movementDelete.value?.open(order);
}

function openNewMovement() {
  movementEditor.value?.openCreate();
}

function openEditMovement(order: FundOrder) {
  movementEditor.value?.openEdit(order);
}

function loadView() {
  hasTopbarTarget.value = Boolean(
    typeof document !== "undefined" &&
    document.getElementById("app-topbar-page-actions"),
  );
  void loadImporterCatalog();
  void loadDashboard();
}
onMounted(loadView);
</script>

<template>
  <section class="inv-shell" aria-live="polite">
    <div
      v-if="loading"
      class="inv-loading"
      :aria-label="t('funds.loadingAria')"
    >
      <div class="inv-skeleton inv-skeleton-bar" />
      <div class="inv-skeleton inv-skeleton-hero" />
      <div class="inv-skeleton inv-skeleton-ledger" />
    </div>

    <div v-else-if="error" class="inv-error overview-error" role="alert">
      <span class="inv-error-mark" aria-hidden="true">!</span>
      <div>
        <strong>{{ t("funds.errors.load") }}</strong>
        <p>{{ error }}</p>
      </div>
      <button type="button" @click="loadView()">
        {{ t("funds.actions.retry") }}
      </button>
    </div>

    <template v-else>
      <Teleport v-if="hasTopbarTarget" to="#app-topbar-page-actions">
        <button
          class="inv-topbar-action"
          type="button"
          @click="openNewMovement"
        >
          + {{ t("funds.movements.add") }}
        </button>
      </Teleport>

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
        @imported="reloadAfterMutation()"
        @retry-importers="loadImporterCatalog"
      />

      <InvestmentHeroCard
        variant="funds"
        :account-label="selectedAccountLabel"
        :open-positions-count="openPositions.length"
        :total-value="totalValue"
        :total-invested="totalInvested"
        :unrealized-pnl="unrealizedPnl"
        :open-return="openReturn"
        :realized-pnl="realizedPnl"
        :total-pnl="totalPnl"
        :period-pnl="periodPnl"
        :period-pnl-percent="periodPnlPercent"
        :period-label="periodLabel"
        :displayed-range="displayedRange"
        :latest-update="latestUpdate"
        :price-message="priceMessage"
        :refreshing-prices="refreshingPrices"
        :mode="mode"
        :range="range"
        :ranges="ranges"
        :has-history="performancePoints.length >= 2"
        :performance-loading="performanceLoading"
        :performance-error="performanceError"
        :format-money="money"
        :format-percentage="percentage"
        :format-signed-money="signedMoney"
        @update:mode="mode = $event"
        @select-range="selectRange"
        @retry="loadPerformance(dashboardGuard.capture(), true)"
        @refresh="refreshFundPrices"
      >
        <template #chart>
          <FundPerformanceChart :points="performancePoints" :mode="mode" />
        </template>
      </InvestmentHeroCard>

      <!-- Zone 2: Unified Tabbed Workspace (Positions | Transactions) -->
      <section class="inv-workspace">
        <header class="inv-tabs-bar">
          <div
            class="inv-tabs-list"
            role="tablist"
            :aria-label="t('shared.investmentNext.tabs.aria')"
          >
            <button
              type="button"
              role="tab"
              class="inv-tab-btn"
              :class="{ active: activeTab === 'positions' }"
              :aria-selected="activeTab === 'positions'"
              @click="activeTab = 'positions'"
            >
              <span>{{ t("shared.investmentNext.tabs.positions") }}</span>
              <span class="inv-tab-count">{{ positions.length }}</span>
            </button>
            <button
              type="button"
              role="tab"
              class="inv-tab-btn"
              :class="{ active: activeTab === 'movements' }"
              :aria-selected="activeTab === 'movements'"
              @click="activeTab = 'movements'"
            >
              <span>{{ t("shared.investmentNext.tabs.movements") }}</span>
              <span class="inv-tab-count">{{ orders.length }}</span>
            </button>
          </div>
        </header>

        <div class="inv-tab-body">
          <div v-show="activeTab === 'positions'" role="tabpanel">
            <FundPositionsPanel
              embedded
              :allocation-mode="allocationMode"
              :positions="positions"
              :priced-positions="pricedPositions"
              :price-message="priceMessage"
              :selected-account-label="selectedAccountLabel"
              :allocation-items="marketValueAllocationItems"
              :allocation-total="marketValueAllocationTotal"
              :sorted-positions="sortedPositions"
              :position-sort-columns="positionSortColumns"
              :position-sort-key="positionSortKey"
              :position-sort-direction="positionSortDirection"
              :selected-fund="selectedFund"
              :selected-fund-position="selectedFundPosition"
              :selected-fund-orders="selectedFundOrders"
              :fund-chart-points="fundChartPoints"
              :fund-chart-loading="fundChartLoading"
              :fund-chart-error="fundChartError"
              :fund-chart-range-label="fundChartRangeLabel"
              :ranges="ranges"
              :fund-range="fundRange"
              :format-money="money"
              :format-percentage="percentage"
              :format-quantity="quantity"
              :format-signed-money="signedMoney"
              :position-identity="positionIdentity"
              :market-value-segment-aria="marketValueSegmentAria"
              :position-aria-sort="positionAriaSort"
              :position-sort-aria="positionSortAria"
              :fund-detail-id="fundDetailId"
              @toggle-fund="toggleFund"
              @prefetch-fund="prefetchFundChart"
              @select-range="selectFundRange"
              @retry-chart="loadFundChart(dashboardGuard.capture(), true)"
              @edit-fund="openFundEditor"
              @sort="sortPositions"
            >
              <template v-if="hasDistinctCategories" #allocation-controls>
                <div
                  class="inv-segmented"
                  role="group"
                  :aria-label="t('shared.investmentNext.allocation.modeAria')"
                >
                  <button
                    type="button"
                    :class="{ active: allocationMode === 'asset' }"
                    :aria-pressed="allocationMode === 'asset'"
                    @click="allocationMode = 'asset'"
                  >
                    {{ t("shared.investmentNext.allocation.byAsset") }}
                  </button>
                  <button
                    type="button"
                    :class="{ active: allocationMode === 'category' }"
                    :aria-pressed="allocationMode === 'category'"
                    @click="allocationMode = 'category'"
                  >
                    {{ t("shared.investmentNext.allocation.byCategory") }}
                  </button>
                </div>
              </template>
            </FundPositionsPanel>
          </div>

          <div v-show="activeTab === 'movements'" role="tabpanel">
            <FundMovementsPanel
              embedded
              :orders="orders"
              :positions="positions"
              :selected-account-label="selectedAccountLabel"
              :account-key="selectedAccount"
              :format-money="money"
              :format-quantity="quantity"
              :display-date="displayDate"
              :position-identity="positionIdentity"
              @add="openNewMovement"
              @edit="openEditMovement"
              @delete="askDeleteOrder"
            />
          </div>
        </div>
      </section>
    </template>

    <MovementEditorDialog
      ref="movementEditor"
      kind="fund"
      :accounts="accounts"
      :assets="movementAssets"
      :selected-account="selectedAccount"
      @saved="reloadAfterMutation()"
    />
    <MovementDeleteDialog
      ref="movementDelete"
      kind="fund"
      @deleted="reloadAfterMutation()"
    />

    <template v-if="!loading && !error">
      <dialog
        ref="calendarDialog"
        class="inv-dialog fund-dialog"
        aria-labelledby="fund-calendar-title"
        @cancel.prevent="closeCalendar"
      >
        <form @submit.prevent="applyCustomRange">
          <header>
            <p>{{ t("funds.calendar.customPeriod") }}</p>
            <h2 id="fund-calendar-title">
              {{ t("funds.calendar.selectDates") }}
            </h2>
          </header>
          <InvestmentPerformanceDateFields
            v-model:start="draftStart"
            v-model:end="draftEnd"
            class="inv-dialog-fields inv-dialog-fields--dates fund-calendar-fields"
            :from-label="t('funds.calendar.from')"
            :to-label="t('funds.calendar.to')"
            show-separator
          />
          <footer>
            <button type="button" @click="closeCalendar">
              {{ t("funds.actions.cancel") }}
            </button>
            <button class="primary" type="submit" :disabled="!customRangeValid">
              {{ t("funds.calendar.applyPeriod") }}
            </button>
          </footer>
        </form>
      </dialog>

      <dialog
        ref="fundPriceCalendarDialog"
        class="inv-dialog fund-dialog"
        aria-labelledby="fund-price-calendar-title"
        @cancel.prevent="closeFundPriceCalendar"
      >
        <form @submit.prevent="applyFundCustomRange">
          <header>
            <p>{{ t("funds.priceChart.historySection") }}</p>
            <h2 id="fund-price-calendar-title">
              {{ t("funds.calendar.selectDates") }}
            </h2>
          </header>
          <div
            class="inv-dialog-fields inv-dialog-fields--dates fund-calendar-fields"
          >
            <label>
              <span>{{ t("funds.calendar.from") }}</span>
              <input
                v-model="fundDraftStart"
                type="date"
                :max="fundDraftEnd"
                required
              />
            </label>
            <span aria-hidden="true">→</span>
            <label>
              <span>{{ t("funds.calendar.to") }}</span>
              <input
                v-model="fundDraftEnd"
                type="date"
                :min="fundDraftStart"
                required
              />
            </label>
          </div>
          <footer>
            <button type="button" @click="closeFundPriceCalendar">
              {{ t("funds.actions.cancel") }}
            </button>
            <button
              class="primary"
              type="submit"
              :disabled="!fundCustomRangeValid"
            >
              {{ t("funds.calendar.applyPeriod") }}
            </button>
          </footer>
        </form>
      </dialog>

      <dialog
        ref="fundEditDialog"
        class="inv-dialog fund-dialog"
        aria-labelledby="fund-editor-title"
      >
        <form @submit.prevent="saveFundEditor">
          <header>
            <p>{{ t("funds.editor.marketData") }}</p>
            <h2 id="fund-editor-title">{{ t("funds.editor.title") }}</h2>
          </header>
          <div class="inv-dialog-fields fund-account-fields">
            <label>
              <span>{{ t("funds.editor.name") }}</span>
              <input v-model="editFundName" type="text" required />
            </label>
            <label>
              <span>{{ t("funds.editor.yahooTicker") }}</span>
              <input
                v-model="editFundTicker"
                type="text"
                :placeholder="t('funds.editor.tickerPlaceholder')"
              />
            </label>
            <label>
              <span>{{ t("funds.editor.type") }}</span>
              <input v-model="editFundType" type="text" />
            </label>
            <label>
              <span>{{ t("funds.editor.subtype") }}</span>
              <input v-model="editFundSubtype" type="text" />
            </label>
            <label class="full">
              <span>{{
                t("funds.editor.manualPrice", {
                  currency:
                    editFundPriceCurrency ||
                    editingFund?.quote_currency ||
                    "EUR",
                })
              }}</span>
              <input v-model="editFundPrice" type="number" min="0" step="any" />
            </label>
          </div>
          <p v-if="fundEditError" class="inv-dialog-error" role="alert">
            {{ fundEditError }}
          </p>
          <footer>
            <button
              type="button"
              :disabled="fundEditBusy"
              @click="fundEditDialog?.close()"
            >
              {{ t("funds.actions.cancel") }}
            </button>
            <button
              class="primary"
              type="submit"
              :disabled="fundEditBusy || !editFundName.trim()"
            >
              {{
                fundEditBusy
                  ? t("funds.editor.saving")
                  : t("funds.editor.saveChanges")
              }}
            </button>
          </footer>
        </form>
      </dialog>
    </template>

    <InvestmentAccountDialog
      ref="accountDialog"
      kind="funds"
      :importers="compatibleImporters"
      :catalog-loading="importerCatalogLoading"
      :catalog-error="importerCatalogError"
      :reload="reloadAfterMutation"
      @account-changed="applyAccountMutation"
      @retry-importers="loadImporterCatalog"
    />
  </section>
</template>

<style src="../components/investments/investmentsNext.css"></style>
