<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import { useI18n } from "vue-i18n";
import {
  fetchChartWithCache,
  getCachedChart,
  invalidateChartCache,
  prefetchChart,
} from "../api/chartCache";
import { api, json } from "../api/client";
import FundPerformanceChart from "../components/FundPerformanceChart.vue";
import ImportStatementDialog, {
  type ImportStatementDialogHandle,
} from "../components/ImportStatementDialog.vue";
import InvestmentAccountBar from "../components/investments/InvestmentAccountBar.vue";
import InvestmentAddAssetButton from "../components/investments/InvestmentAddAssetButton.vue";
import InvestmentMovementActions from "../components/investments/InvestmentMovementActions.vue";
import InvestmentAllocationStrip, {
  type InvestmentAllocationItem,
} from "../components/investments/InvestmentAllocationStrip.vue";
import InvestmentHeroCard, {
  type HeroPerformanceMode,
} from "../components/investments/InvestmentHeroCard.vue";
import InvestmentPerformanceDateFields from "../components/investments/InvestmentPerformanceDateFields.vue";
import TradedPositionDetail, {
  type PriceChartRange,
} from "../components/traded/TradedPositionDetail.vue";
import TradedPortfolioEditor, {
  type TradedEditorTarget,
} from "../components/traded/TradedPortfolioEditor.vue";
import { useRequestGuard } from "../composables/useRequestGuard";
import {
  useTradedPortfolio,
  type TradedKindFilter,
  type TradedPositionSortKey,
} from "../composables/useTradedPortfolio";
import {
  isMarketChartIntervalAvailable,
  MARKET_CHART_INTERVALS,
  marketChartDays,
  marketChartInterval,
  marketChartIntervalForRange,
  type CandleIntervalSelection,
} from "../domain/investments/marketChartInterval";
import { registerMessages, reportingCurrency } from "../i18n";
import { tradedSectionMessages } from "../i18n/catalog";
import { investmentSharedMessages } from "../i18n/investmentSharedMessages";
import { useSessionStore } from "../stores/session";
import type {
  InstrumentKind,
  PriceFetchResponse,
  TradedAccount,
  TradedAnalysisResponse,
  TradedChartResponse,
  TradedInstrument,
  TradedPerformanceResponse,
  TradedPrice,
  TradedSectionConfig,
  TradedSectionImporter,
  TradedSplit,
  TradedTransaction,
  WorkspaceSection,
} from "../types/api";
import "../components/investments/investmentsNext.css";

registerMessages(investmentSharedMessages);
registerMessages(tradedSectionMessages);

const props = defineProps<{ section: WorkspaceSection; readOnly?: boolean }>();
const { t, locale } = useI18n();
const session = useSessionStore();
const config = computed<TradedSectionConfig>(() =>
  props.section.engine === "traded_portfolio"
    ? props.section.config
    : {
        terminology_preset: "mixed",
        allowed_instrument_kinds: [],
        enable_transfers: false,
        enable_savebacks: false,
        exclude_savebacks: false,
        enable_splits: false,
        enable_candlesticks: false,
      },
);
const allowedKinds = computed(() => config.value.allowed_instrument_kinds);
const mixed = computed(() => allowedKinds.value.length > 1);
const preset = computed(
  () => `tradedSection.presets.${config.value.terminology_preset}`,
);
const readOnly = computed(() =>
  Boolean(
    props.readOnly ||
    props.section.archived_at ||
    session.user?.role === "demo" ||
    session.user?.workspaces.find(
      (item) => item.id === props.section.workspace_id,
    )?.role === "viewer",
  ),
);
const path = computed(() => `/sections/${props.section.id}`);
const sectionGuard = useRequestGuard();
const resourcesGuard = useRequestGuard();
const analysisGuard = useRequestGuard();
const performanceGuard = useRequestGuard();
const chartGuard = useRequestGuard();

type Tab = "positions" | "movements" | "splits";
const chartRangeKeys = ["6m", "1y", "2y"] as const;
type PerformanceRange = PriceChartRange | "all";
type DateRange = { start: string; end: string };
type DateDialogTarget = "performance" | "chart";
const sectionTabs: Tab[] = ["positions", "movements", "splits"];
const operationTypes = ["buy", "sell", "transfer_in", "transfer_out"] as const;
const pageSize = 15;
const positionColumns: TradedPositionSortKey[] = [
  "name",
  "quantity",
  "price",
  "cost",
  "value",
  "pnl",
];

const accounts = ref<TradedAccount[]>([]);
const instruments = ref<TradedInstrument[]>([]);
const transactions = ref<TradedTransaction[]>([]);
const prices = ref<TradedPrice[]>([]);
const splits = ref<TradedSplit[]>([]);
const importers = ref<TradedSectionImporter[]>([]);
const analysis = ref<TradedAnalysisResponse | null>(null);
const performance = ref<TradedPerformanceResponse | null>(null);
const chart = ref<TradedChartResponse | null>(null);
const ready = ref(false);
const error = ref("");
const pricesError = ref("");
const importersError = ref("");
const importersLoading = ref(false);
const splitsError = ref("");
const splitsLoaded = ref(false);
const analysisLoading = ref(false);
const analysisError = ref("");
const performanceLoading = ref(false);
const performanceError = ref("");
const chartLoading = ref(false);
const chartError = ref("");
let prefetchTimer: ReturnType<typeof setTimeout> | undefined;
const editor = ref<TradedEditorTarget | null>(null);
const busy = ref(false);
const editorError = ref("");
const importAccountId = ref("");
const importDialog = ref<ImportStatementDialogHandle>();
const refreshingPrices = ref(false);
const priceMessage = ref("");
const quoteErrors = ref<string[]>([]);

const tab = ref<Tab>("positions");
const accountId = ref("all");
const kindFilter = ref<TradedKindFilter>("all");
const selectedInstrumentId = ref("");
const movementPage = ref(1);
const movementSearch = ref("");
const movementType = ref<"all" | (typeof operationTypes)[number]>("all");
const performanceRange = ref<PerformanceRange>("1y");
const performanceMode = ref<HeroPerformanceMode>("value");
const performanceDates = ref<DateRange>();
const chartRange = ref<PriceChartRange>("1y");
const chartDates = ref<DateRange>();
const candleInterval = ref<CandleIntervalSelection>("auto");
const hasTopbarTarget = ref(false);
const hoveredAllocationKey = ref<string | null>(null);
const hoveredPositionKey = ref<string | null>(null);
const activeAllocationHoverKey = computed(
  () => hoveredAllocationKey.value ?? hoveredPositionKey.value,
);
const datesDialog = ref<HTMLDialogElement>();
const dateDialogTarget = ref<DateDialogTarget>("performance");
const draftStart = ref("");
const draftEnd = ref("");
const datesValid = computed(() =>
  Boolean(
    draftStart.value && draftEnd.value && draftStart.value <= draftEnd.value,
  ),
);

onMounted(() => {
  hasTopbarTarget.value = Boolean(
    document.getElementById("app-topbar-page-actions"),
  );
});

onBeforeUnmount(cancelPositionPrefetch);

const selectedAccount = computed(() =>
  accounts.value.find((item) => item.id === accountId.value),
);
const selectedAccountLabel = computed(
  () => selectedAccount.value?.name ?? t("tradedSection.labels.allAccounts"),
);
const editableAccounts = computed(() => accounts.value.filter(canEditAccount));
const accountsById = computed(
  () => new Map(accounts.value.map((item) => [item.id, item])),
);
const editorAccounts = computed(() => {
  const target = editor.value;
  if (target?.kind !== "transaction" || !target.item)
    return editableAccounts.value;
  const ownerId = accountsById.value.get(target.item.account_id)?.workspace_id;
  return editableAccounts.value.filter((item) => item.workspace_id === ownerId);
});
const sectionInstruments = computed(() =>
  instruments.value.filter((item) => allowedKinds.value.includes(item.kind)),
);
const visibleInstruments = computed(() =>
  sectionInstruments.value.filter((item) => matchesKind(item.kind)),
);
const instrumentsById = computed(
  () => new Map(instruments.value.map((item) => [item.id, item])),
);
const instrumentNames = computed(
  () => new Map(instruments.value.map((item) => [item.id, item.name])),
);
const sharedInstruments = computed(() => {
  const sharedAccounts = new Set(
    accounts.value.filter((item) => item.is_shared).map((item) => item.id),
  );
  return new Set(
    transactions.value
      .filter((item) => sharedAccounts.has(item.account_id))
      .map((item) => item.instrument_id),
  );
});
const hasEquityKinds = computed(() =>
  allowedKinds.value.some(supportsEquityActions),
);
const canManageSplits = computed(
  () => config.value.enable_splits && hasEquityKinds.value,
);
const canWriteSplits = computed(
  () => canManageSplits.value && splitsLoaded.value && !splitsError.value,
);
const canAddMovement = computed(() => {
  if (readOnly.value) return false;
  const candidateAccounts = selectedAccount.value
    ? canEditAccount(selectedAccount.value)
      ? [selectedAccount.value]
      : []
    : editableAccounts.value;
  return candidateAccounts.some((item) => {
    const allowed = new Set(
      item.allowed_instrument_kinds ?? allowedKinds.value,
    );
    return visibleInstruments.value.some((inst) => allowed.has(inst.kind));
  });
});
const splitInstruments = computed(() =>
  sectionInstruments.value.filter(
    (item) => supportsEquityActions(item.kind) && canManageInstrument(item.id),
  ),
);
const visibleSplits = computed(() =>
  splits.value
    .filter((item) =>
      visibleInstruments.value.some(
        (instrument) => instrument.id === item.instrument_id,
      ),
    )
    .sort((a, b) => b.effective_date.localeCompare(a.effective_date)),
);
const scopedTransactions = computed(() =>
  transactions.value.filter(
    (item) => accountId.value === "all" || item.account_id === accountId.value,
  ),
);
const visibleTransactions = computed(() =>
  scopedTransactions.value
    .filter((item) => matchesKind(item.instrument_kind))
    .sort((a, b) => b.trade_date.localeCompare(a.trade_date)),
);
const filteredTransactions = computed(() => {
  const search = movementSearch.value.trim().toLocaleLowerCase(locale.value);
  return visibleTransactions.value.filter((item) => {
    if (
      movementType.value !== "all" &&
      movementType.value !== item.operation_type
    )
      return false;
    return (
      !search ||
      [
        item.asset_name,
        item.symbol,
        item.isin,
        accountsById.value.get(item.account_id)?.name ?? item.account_name,
      ].some((value) => value?.toLocaleLowerCase(locale.value).includes(search))
    );
  });
});
const movementPages = computed(() =>
  Math.max(1, Math.ceil(filteredTransactions.value.length / pageSize)),
);
const pageTransactions = computed(() =>
  filteredTransactions.value.slice(
    (movementPage.value - 1) * pageSize,
    movementPage.value * pageSize,
  ),
);
const effectiveIgnoreSavebacks = computed(() =>
  Boolean(config.value.enable_savebacks && config.value.exclude_savebacks),
);
const chartTransactions = computed(() =>
  scopedTransactions.value.filter(
    (item) => !effectiveIgnoreSavebacks.value || !item.is_saveback,
  ),
);
const scopeQuery = computed(() => {
  const params = new URLSearchParams({ account_id: accountId.value });
  if (effectiveIgnoreSavebacks.value) params.set("ignore_savebacks", "true");
  return params.toString();
});

const {
  openPositions,
  sortedPositions,
  totalCost,
  totalValue,
  unrealizedPnl,
  realizedPnl,
  totalPnl,
  openReturn,
  pricedPositions,
  hasPartialPriceCoverage,
  selectedInstrument,
  selectedOrders,
  selectedChartOrders,
  averagePrice,
  latestPriceByInstrumentId,
  kindBreakdown,
  sortPositions,
  ariaSort,
} = useTradedPortfolio({
  positions: computed(() => analysis.value?.positions ?? []),
  transactions: chartTransactions,
  instruments,
  prices,
  splits,
  realizedPnl: computed(() => analysis.value?.realized_pnl ?? 0),
  realizedPnlByKind: computed(() => analysis.value?.realized_pnl_by_kind ?? {}),
  selectedInstrumentId,
  locale,
  kindFilter,
});

const presentKinds = computed<InstrumentKind[]>(() => {
  const kinds = new Set<InstrumentKind>();
  for (const item of sectionInstruments.value) kinds.add(item.kind);
  for (const item of analysis.value?.positions ?? [])
    kinds.add(item.instrument_kind);
  return allowedKinds.value.filter((kind) => kinds.has(kind));
});
const showKindControls = computed(
  () => mixed.value && presentKinds.value.length > 1,
);

const baseCurrency = computed(
  () => analysis.value?.base_currency ?? reportingCurrency.value,
);
const latestQuote = computed(() =>
  prices.value.reduce(
    (latest, item) => (item.quoted_at > latest ? item.quoted_at : latest),
    "",
  ),
);
const coverageNotice = computed(() => {
  if (!openPositions.value.length) return "";
  if (pricedPositions.value === 0)
    return t("tradedSection.labels.unpricedPositions");
  if (hasPartialPriceCoverage.value)
    return t("tradedSection.labels.partialPriceCoverage", {
      priced: pricedPositions.value,
      total: openPositions.value.length,
    });
  return "";
});
const allocationColors = [
  "var(--inv-c1)",
  "var(--inv-c2)",
  "var(--inv-c3)",
  "var(--inv-c4)",
  "var(--inv-c5)",
  "var(--inv-c6)",
];
const allocationItems = computed<InvestmentAllocationItem[]>(() => {
  const valued = openPositions.value.flatMap((item) =>
    item.current_value != null && item.current_value > 0
      ? [{ item, value: item.current_value }]
      : [],
  );
  const total = valued.reduce((sum, item) => sum + item.value, 0);
  const items = valued
    .slice(0, allocationColors.length)
    .map(({ item, value }, i) => ({
      key: item.instrument_id,
      label: item.name,
      value,
      share: value / total,
      color: allocationColors[i],
    }));
  const other = valued
    .slice(allocationColors.length)
    .reduce((sum, item) => sum + item.value, 0);
  if (other > 0) {
    items.push({
      key: "other",
      label: t("tradedSection.labels.allocationOther"),
      value: other,
      share: other / total,
      color: "var(--inv-c-other)",
    });
  }
  return items;
});
const allocationTotal = computed(() =>
  allocationItems.value.reduce((sum, item) => sum + item.value, 0),
);
const allocationById = computed(
  () => new Map(allocationItems.value.map((item) => [item.key, item])),
);

function positionAllocationKey(item: {
  instrument_id: string;
  current_value: number | null;
}) {
  if (allocationById.value.has(item.instrument_id)) return item.instrument_id;
  if (
    item.current_value != null &&
    item.current_value > 0 &&
    allocationById.value.has("other")
  ) {
    return "other";
  }
  return null;
}

function positionDotColor(item: {
  instrument_id: string;
  current_value: number | null;
}) {
  const key = positionAllocationKey(item);
  return key ? allocationById.value.get(key)?.color : undefined;
}

function positionShare(item: { current_value: number | null }) {
  return item.current_value != null &&
    item.current_value > 0 &&
    allocationTotal.value > 0
    ? item.current_value / allocationTotal.value
    : null;
}

const points = computed(() => performance.value?.data ?? []);
const performanceRanges = computed(() =>
  ([...chartRangeKeys, "custom"] as const).map((key) => ({
    key,
    label: rangeLabel(key),
  })),
);
const performanceQuery = computed(
  () =>
    `${scopeQuery.value}&${rangeQuery(performanceRange.value, performanceDates.value)}`,
);
const displayedPerformanceRange = computed(() => {
  const first = points.value[0];
  const last = points.value.at(-1);
  return first && last
    ? formatDateRange({ start: first.date, end: last.date })
    : displayedRange(performanceRange.value, performanceDates.value);
});
const periodPnl = computed(
  () => (points.value.at(-1)?.pnl ?? 0) - (points.value[0]?.pnl ?? 0),
);
const periodPnlPercent = computed(() =>
  points.value[0]?.value ? periodPnl.value / points.value[0].value : 0,
);

const candlesticks = computed(() =>
  hasCandlesticks(selectedInstrument.value?.kind),
);
const chartDays = computed(() => {
  const range = chartRange.value;
  if (range === "custom" && chartDates.value)
    return marketChartDays(chartDates.value.start, chartDates.value.end);
  return { "6m": 183, "1y": 366, "2y": 730, custom: 366 }[range];
});
const intervalOptions = computed(() =>
  ["auto" as const, ...MARKET_CHART_INTERVALS].map((key) => ({
    key,
    disabled:
      key !== "auto" && !isMarketChartIntervalAvailable(key, chartDays.value),
  })),
);
const selectedChartPath = computed(() =>
  selectedInstrument.value ? chartPathFor(selectedInstrument.value) : "",
);
const recentTransactions = computed(() =>
  [...selectedOrders.value]
    .sort((a, b) => b.trade_date.localeCompare(a.trade_date))
    .slice(0, 5),
);
const chartPriceFormatter = computed(() => {
  const kind = selectedInstrument.value?.kind;
  return (value: number) => formatChartUnitPrice(value, kind);
});
const chartQuantityFormatter = computed(() => {
  const kind = selectedInstrument.value?.kind ?? "stock";
  return (value: number | string) => formatQuantity(value, kind);
});
const openPositionIds = computed(
  () => new Set(openPositions.value.map((item) => item.instrument_id)),
);
const inactiveInstruments = computed(() =>
  visibleInstruments.value.filter(
    (item) => !openPositionIds.value.has(item.id),
  ),
);

const positionDetail = computed(
  () =>
    selectedInstrument.value && {
      assetName: selectedInstrument.value.name,
      range: chartRange.value,
      displayedRange: displayedRange(chartRange.value, chartDates.value),
      chart: chart.value,
      loading: chartLoading.value,
      error: chartError.value,
      candlesticks: candlesticks.value,
      intervals: intervalOptions.value,
      operations: selectedChartOrders.value,
      recentTransactions: recentTransactions.value,
      averagePrice: averagePrice.value,
      canEdit: canManageInstrument(selectedInstrument.value.id),
      hasManualPrice:
        latestPriceByInstrumentId.value.get(selectedInstrument.value.id)
          ?.source === "manual",
      formatUnitPrice: chartPriceFormatter.value,
      formatQuantity: chartQuantityFormatter.value,
      formatAmount: formatMoney,
      formatDate,
      operationLabel,
    },
);
const importAccount = computed(() =>
  editableAccounts.value.find(
    (item) => item.id === importAccountId.value && canImport(item),
  ),
);
const activeImporter = computed(() =>
  importers.value.find(
    (item) => item.slug === importAccount.value?.importer_slug,
  ),
);

function supportsEquityActions(kind: InstrumentKind) {
  return kind === "stock" || kind === "etf";
}

function matchesKind(kind: InstrumentKind) {
  return kindFilter.value === "all" || kindFilter.value === kind;
}

function canEditAccount(account: TradedAccount) {
  return !readOnly.value && account.can_edit;
}

function canEditTransaction(item: TradedTransaction) {
  return editableAccounts.value.some(
    (account) => account.id === item.account_id,
  );
}

function canManageInstrument(id: string) {
  return !readOnly.value && !sharedInstruments.value.has(id);
}

function hasTrades(id: string) {
  return transactions.value.some((item) => item.instrument_id === id);
}

function canImport(item: TradedAccount) {
  return (
    canEditAccount(item) &&
    Boolean(item.importer_slug) &&
    (!item.allowed_importer_slugs ||
      item.allowed_importer_slugs.includes(item.importer_slug)) &&
    importers.value.some((importer) => importer.slug === item.importer_slug)
  );
}

async function openImport(item: TradedAccount) {
  if (!canImport(item)) return;
  const isCurrent = sectionGuard.capture();
  importAccountId.value = item.id;
  await nextTick();
  if (isCurrent()) importDialog.value?.open();
}

function formatDateRange(dates: DateRange) {
  return `${formatDate(dates.start)} – ${formatDate(dates.end)}`;
}

function displayedRange(range: PerformanceRange, dates?: DateRange) {
  return range === "custom" && dates
    ? formatDateRange(dates)
    : rangeLabel(range);
}

function rangeQuery(range: PerformanceRange, dates?: DateRange) {
  const params = new URLSearchParams({ range });
  if (range === "custom" && dates) {
    params.set("start", dates.start);
    params.set("end", dates.end);
  }
  return params.toString();
}

function hasCandlesticks(kind?: InstrumentKind) {
  return config.value.enable_candlesticks && kind != null && kind !== "fund";
}

function chartPathFor(instrument: TradedInstrument) {
  const range = chartRange.value;
  const dates = chartDates.value;
  let interval = "1d";
  if (hasCandlesticks(instrument.kind)) {
    const selection = candleInterval.value;
    if (
      selection !== "auto" &&
      isMarketChartIntervalAvailable(selection, chartDays.value)
    )
      interval = selection;
    else if (range === "custom" && dates)
      interval = marketChartInterval(dates.start, dates.end);
    else
      interval = marketChartIntervalForRange(range === "custom" ? "1y" : range);
  }
  return `${path.value}/chart/${encodeURIComponent(instrument.id)}?${rangeQuery(range, dates)}&interval=${interval}`;
}

function cancelPositionPrefetch() {
  clearTimeout(prefetchTimer);
}

function schedulePositionPrefetch(instrumentId: string) {
  cancelPositionPrefetch();
  if (selectedInstrumentId.value !== instrumentId)
    prefetchTimer = setTimeout(() => prefetchPosition(instrumentId), 180);
}

function prefetchPosition(instrumentId: string) {
  const instrument = sectionInstruments.value.find(
    (item) => item.id === instrumentId,
  );
  if (!instrument || selectedInstrumentId.value === instrumentId) return;
  const endpoint = chartPathFor(instrument);
  prefetchChart(endpoint, () => api<TradedChartResponse>(endpoint));
}

function selectPerformanceRange(range: PerformanceRange) {
  if (range === "custom") openDatesDialog("performance");
  else performanceRange.value = range;
}

function selectChartRange(range: PriceChartRange) {
  if (range === "custom") openDatesDialog("chart");
  else chartRange.value = range;
}

function openDatesDialog(target: DateDialogTarget) {
  dateDialogTarget.value = target;
  const previous =
    target === "performance" ? performanceDates.value : chartDates.value;
  const end = new Date();
  const start = new Date(end);
  start.setUTCFullYear(end.getUTCFullYear() - 1);
  draftStart.value = previous?.start ?? start.toISOString().slice(0, 10);
  draftEnd.value = previous?.end ?? end.toISOString().slice(0, 10);
  datesDialog.value?.showModal();
}

function closeDatesDialog() {
  if (datesDialog.value?.open) datesDialog.value.close();
}

function applyDates() {
  if (!datesValid.value) return;
  const dates = { start: draftStart.value, end: draftEnd.value };
  if (dateDialogTarget.value === "performance") {
    performanceDates.value = dates;
    performanceRange.value = "custom";
  } else {
    chartDates.value = dates;
    chartRange.value = "custom";
  }
  closeDatesDialog();
}

function showAllPerformance() {
  performanceRange.value = "all";
  closeDatesDialog();
}

function openManualPrice(instrument: TradedInstrument) {
  openEditor({
    kind: "price",
    instrument,
    price: latestPriceByInstrumentId.value.get(instrument.id),
  });
}

function selectTab(next: Tab) {
  cancelPositionPrefetch();
  tab.value = next;
}

function rangeLabel(key: string) {
  return t(`tradedSection.ranges.${key}`);
}

function formatMoney(value: number, currency = baseCurrency.value, digits = 2) {
  if (currency === "GBp")
    return `${new Intl.NumberFormat(locale.value, { maximumFractionDigits: digits }).format(value)} GBp`;
  return new Intl.NumberFormat(locale.value, {
    style: "currency",
    currency,
    maximumFractionDigits: digits,
  }).format(value);
}

function formatSignedMoney(value: number) {
  return new Intl.NumberFormat(locale.value, {
    style: "currency",
    currency: baseCurrency.value,
    signDisplay: "exceptZero",
  }).format(value);
}

function formatPercent(value: number) {
  return new Intl.NumberFormat(locale.value, {
    style: "percent",
    maximumFractionDigits: 2,
  }).format(value);
}

function formatSignedPercent(value: number) {
  return new Intl.NumberFormat(locale.value, {
    style: "percent",
    maximumFractionDigits: 2,
    signDisplay: "exceptZero",
  }).format(value);
}

function formatQuantity(value: number | string, kind: InstrumentKind) {
  const numeric = Number(value);
  const abs = Math.abs(numeric);
  const maxDigits = kind === "crypto" ? (abs > 0 && abs < 1 ? 18 : 6) : 4;
  return new Intl.NumberFormat(locale.value, {
    maximumFractionDigits: maxDigits,
  }).format(value as number | `${number}`);
}

function formatChartUnitPrice(value: number, kind?: InstrumentKind) {
  const abs = Math.abs(value);
  let maxDigits = 2;
  if (abs > 0 && abs < 1) {
    const leadingZeros = Math.max(0, -Math.floor(Math.log10(abs)) - 1);
    maxDigits = Math.min(
      10,
      Math.max(kind === "crypto" ? 6 : 4, leadingZeros + 4),
    );
  } else if (abs > 0 && abs < 1000) {
    maxDigits = kind === "crypto" ? 4 : 2;
  }
  const currency = baseCurrency.value;
  if (currency === "GBp") {
    return `${new Intl.NumberFormat(locale.value, {
      minimumFractionDigits: Math.min(2, maxDigits),
      maximumFractionDigits: maxDigits,
    }).format(value)} GBp`;
  }
  return new Intl.NumberFormat(locale.value, {
    style: "currency",
    currency,
    minimumFractionDigits: Math.min(2, maxDigits),
    maximumFractionDigits: maxDigits,
  }).format(value);
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat(locale.value, {
    dateStyle: "medium",
    timeZone: "UTC",
  }).format(new Date(value));
}

function operationLabel(item: TradedTransaction) {
  if (item.instrument_kind === "fund" && item.operation_type === "buy")
    return t("tradedSection.operation.fundBuy");
  if (item.instrument_kind === "fund" && item.operation_type === "sell")
    return t("tradedSection.operation.fundSell");
  return t(`tradedSection.operation.${item.operation_type}`);
}

function tabLabel(item: Tab) {
  if (item === "positions") return t(`${preset.value}.positions`);
  return t(`tradedSection.labels.${item}`);
}

function positionColumnLabel(key: TradedPositionSortKey) {
  if (key === "name") return t(`${preset.value}.asset`);
  if (key === "quantity") return t(`${preset.value}.quantity`);
  return t(`tradedSection.labels.${key}`);
}

function signClass(value: number | null) {
  return {
    positive: value != null && value > 0,
    negative: value != null && value < 0,
  };
}

function message(reason: unknown, key: string) {
  return reason instanceof Error ? reason.message : t(key);
}

async function loadResources() {
  const isCurrent = resourcesGuard.start(sectionGuard.capture());
  const endpoint = path.value;
  const loadSplits = hasEquityKinds.value;
  error.value = "";
  pricesError.value = "";
  importersError.value = "";
  importersLoading.value = true;
  splitsError.value = "";
  splitsLoaded.value = false;
  try {
    const [
      nextAccounts,
      nextInstruments,
      nextTransactions,
      nextPrices,
      nextSplits,
      nextImporters,
    ] = await Promise.all([
      api<TradedAccount[]>(`${endpoint}/accounts`),
      api<TradedInstrument[]>(`${endpoint}/instruments`),
      api<TradedTransaction[]>(`${endpoint}/transactions`),
      api<TradedPrice[]>(`${endpoint}/prices`).catch((reason: unknown) => {
        if (isCurrent())
          pricesError.value = message(reason, "tradedSection.errors.load");
        return [];
      }),
      loadSplits
        ? api<TradedSplit[]>(`${endpoint}/splits`)
            .then((items) => ({ ok: true as const, items }))
            .catch((reason: unknown) => {
              if (isCurrent())
                splitsError.value = message(
                  reason,
                  "tradedSection.errors.splits",
                );
              return { ok: false as const, items: [] as TradedSplit[] };
            })
        : Promise.resolve({ ok: true as const, items: [] as TradedSplit[] }),
      api<TradedSectionImporter[]>(`${endpoint}/importers`).catch(
        (reason: unknown) => {
          if (isCurrent())
            importersError.value = message(
              reason,
              "tradedSection.errors.importers",
            );
          return [];
        },
      ),
    ]);
    if (!isCurrent()) return false;
    accounts.value = nextAccounts;
    instruments.value = nextInstruments;
    transactions.value = nextTransactions;
    prices.value = nextPrices;
    splits.value = loadSplits && nextSplits.ok ? nextSplits.items : [];
    splitsLoaded.value = !loadSplits || nextSplits.ok;
    // The catalog endpoint returns only compatible importers.
    importers.value = nextImporters;
    if (
      accountId.value !== "all" &&
      !nextAccounts.some((item) => item.id === accountId.value)
    )
      accountId.value = "all";
    if (!nextInstruments.some((item) => item.id === selectedInstrumentId.value))
      selectedInstrumentId.value = "";
    ready.value = true;
    return true;
  } catch (reason) {
    if (isCurrent()) error.value = message(reason, "tradedSection.errors.load");
    return false;
  } finally {
    if (isCurrent()) importersLoading.value = false;
  }
}

async function loadAnalysis() {
  const isCurrent = analysisGuard.start(sectionGuard.capture());
  analysisLoading.value = true;
  analysisError.value = "";
  try {
    const next = await api<TradedAnalysisResponse>(
      `${path.value}/analysis?${scopeQuery.value}`,
    );
    if (isCurrent()) analysis.value = next;
  } catch (reason) {
    if (isCurrent())
      analysisError.value = message(reason, "tradedSection.errors.load");
  } finally {
    if (isCurrent()) analysisLoading.value = false;
  }
}

async function loadPerformance() {
  const isCurrent = performanceGuard.start(sectionGuard.capture());
  performanceLoading.value = true;
  performanceError.value = "";
  try {
    const next = await api<TradedPerformanceResponse>(
      `${path.value}/performance?${performanceQuery.value}`,
    );
    if (isCurrent()) performance.value = next;
  } catch (reason) {
    if (isCurrent())
      performanceError.value = message(
        reason,
        "tradedSection.errors.performance",
      );
  } finally {
    if (isCurrent()) performanceLoading.value = false;
  }
}

async function loadChart(bypassCache = false) {
  const isCurrent = chartGuard.start(sectionGuard.capture());
  const endpoint = selectedChartPath.value;
  const cached =
    endpoint && !bypassCache
      ? getCachedChart<TradedChartResponse>(endpoint)
      : null;
  chart.value = cached?.data ?? null;
  chartError.value = "";
  chartLoading.value = Boolean(endpoint && !cached?.fresh);
  if (!endpoint || cached?.fresh) return;
  try {
    const next = await fetchChartWithCache(
      endpoint,
      () => api<TradedChartResponse>(endpoint),
      { bypassCache },
    );
    if (isCurrent()) chart.value = next;
  } catch (reason) {
    if (isCurrent() && !cached)
      chartError.value = message(reason, "tradedSection.errors.chart");
  } finally {
    if (isCurrent()) chartLoading.value = false;
  }
}

function invalidateSectionCharts() {
  invalidateChartCache(`${path.value}/chart/`);
}

async function reload(refreshChart = false) {
  const isCurrent = sectionGuard.capture();
  if (refreshChart) invalidateSectionCharts();
  const wasReady = ready.value;
  const previousScope = scopeQuery.value;
  const loaded = await loadResources();
  if (!isCurrent() || !loaded || !wasReady) return;
  const refreshScope =
    previousScope === scopeQuery.value
      ? [loadAnalysis(), loadPerformance()]
      : [];
  await Promise.all([
    ...refreshScope,
    ...(refreshChart && selectedInstrumentId.value ? [loadChart()] : []),
  ]);
}

async function refreshPrices() {
  if (readOnly.value || refreshingPrices.value) return;
  const isCurrent = sectionGuard.capture();
  refreshingPrices.value = true;
  priceMessage.value = "";
  quoteErrors.value = [];
  try {
    const result = await api<PriceFetchResponse>(`${path.value}/prices/fetch`, {
      method: "POST",
    });
    if (!isCurrent()) return;
    const failed = result.results.filter((item) => item.error);
    priceMessage.value = result.results.length
      ? t("tradedSection.quotes.result", {
          success: result.results.length - failed.length,
          failed: failed.length,
        })
      : t("tradedSection.state.noResults");
    quoteErrors.value = failed.map((item) =>
      t("tradedSection.quotes.error", {
        name:
          instrumentNames.value.get(item.instrument_id) ??
          item.ticker ??
          item.instrument_id,
        message: item.error,
      }),
    );
    await reload(true);
  } catch (reason) {
    if (isCurrent())
      quoteErrors.value = [message(reason, "tradedSection.errors.fetch")];
  } finally {
    if (isCurrent()) refreshingPrices.value = false;
  }
}

function openEditor(target: TradedEditorTarget) {
  if (readOnly.value || busy.value) return;
  if (target.kind === "split" && !canWriteSplits.value) return;
  editorError.value = "";
  editor.value = target;
}

function closeEditor() {
  if (!busy.value) editor.value = null;
}

function confirmDelete(path: string, title: string, key: string) {
  openEditor({
    kind: "delete",
    path,
    title,
    description: t(`tradedSection.dialog.${key}`),
  });
}

function canCommitTarget(
  target: TradedEditorTarget,
  payload?: Record<string, unknown>,
): boolean {
  if (readOnly.value) return false;
  switch (target.kind) {
    case "account": {
      if (!target.item) return true;
      const latest = accountsById.value.get(target.item.id);
      return Boolean(latest && canEditAccount(latest));
    }
    case "instrument":
      return !target.item || canManageInstrument(target.item.id);
    case "price":
      return canManageInstrument(target.instrument.id);
    case "split": {
      const instrumentId = String(payload?.instrument_id ?? "");
      return (
        canWriteSplits.value &&
        Boolean(instrumentId) &&
        canManageInstrument(instrumentId)
      );
    }
    case "transaction": {
      const destinationId = String(
        payload?.account_id ?? target.item?.account_id ?? "",
      );
      const destination = accountsById.value.get(destinationId);
      if (!destination || !canEditAccount(destination)) return false;
      if (!target.item) return true;
      const source = accountsById.value.get(target.item.account_id);
      return Boolean(
        source &&
        canEditAccount(source) &&
        source.workspace_id === destination.workspace_id,
      );
    }
    case "delete": {
      const [resource, id] = target.path.split("/");
      if (!id) return false;
      switch (resource) {
        case "accounts":
          return Boolean(accountsById.value.get(id)?.can_delete);
        case "transactions": {
          const tx = transactions.value.find((item) => item.id === id);
          const source = tx ? accountsById.value.get(tx.account_id) : undefined;
          return Boolean(source && canEditAccount(source));
        }
        case "instruments":
          return canManageInstrument(id) && !hasTrades(id);
        case "prices":
          return canManageInstrument(id);
        case "splits": {
          const split = splits.value.find((item) => item.id === id);
          return Boolean(
            canWriteSplits.value &&
            split &&
            canManageInstrument(split.instrument_id),
          );
        }
        default:
          return false;
      }
    }
  }
}

const editorPaths = {
  account: "accounts",
  instrument: "instruments",
  transaction: "transactions",
  split: "splits",
  price: "prices",
};

async function mutate(payload?: Record<string, unknown>) {
  const target = editor.value;
  if (!target || busy.value || readOnly.value) return;
  if (!canCommitTarget(target, payload)) {
    editorError.value = t("tradedSection.errors.permissionRevoked");
    return;
  }
  const isCurrent = sectionGuard.capture();
  const deleting = target.kind === "delete";
  const item = "item" in target ? target.item : undefined;
  const route = deleting ? target.path : editorPaths[target.kind];
  const endpoint = `${path.value}/${route}${item ? `/${item.id}` : ""}`;
  busy.value = true;
  editorError.value = "";
  try {
    await api(
      endpoint,
      deleting ? { method: "DELETE" } : json(item ? "PATCH" : "POST", payload),
    );
    if (!isCurrent()) return;
    editor.value = null;
    await reload(true);
  } catch (reason) {
    if (isCurrent())
      editorError.value = message(
        reason,
        deleting ? "tradedSection.errors.delete" : "tradedSection.errors.save",
      );
  } finally {
    if (isCurrent()) busy.value = false;
  }
}

function selectInstrument(id: string) {
  selectedInstrumentId.value = selectedInstrumentId.value === id ? "" : id;
}

watch([ready, scopeQuery], ([loaded]) => {
  if (loaded) {
    analysis.value = null;
    void loadAnalysis();
  }
});
watch([ready, performanceQuery], ([loaded]) => {
  if (loaded) {
    performance.value = null;
    void loadPerformance();
  }
});
watch(
  [() => props.section.id, () => config.value.enable_candlesticks],
  ([id], [previousId]) => {
    if (id !== previousId) return;
    invalidateSectionCharts();
    if (selectedChartPath.value) void loadChart();
  },
);
watch(selectedChartPath, () => void loadChart());
watch(allowedKinds, (kinds) => {
  if (kindFilter.value !== "all" && !kinds.includes(kindFilter.value))
    kindFilter.value = "all";
});
watch([movementSearch, movementType, kindFilter, accountId], () => {
  movementPage.value = 1;
});
watch([kindFilter, accountId], () => {
  cancelPositionPrefetch();
  hoveredAllocationKey.value = null;
  hoveredPositionKey.value = null;
  if (selectedInstrument.value && !matchesKind(selectedInstrument.value.kind))
    selectedInstrumentId.value = "";
});
watch(
  accountId,
  () => {
    selectedInstrumentId.value = "";
  },
  { flush: "sync" },
);
watch(movementPages, (pages) => {
  movementPage.value = Math.min(movementPage.value, pages);
});
watch(
  [() => props.section.id, hasEquityKinds, canManageSplits],
  ([id, , enabled], [previousId]) => {
    if (id !== previousId) return;
    if (!enabled && tab.value === "splits") tab.value = "positions";
    void reload();
  },
);
watch(readOnly, (value) => {
  if (!value) return;
  editor.value = null;
  importAccountId.value = "";
});
watch(
  () => props.section.id,
  () => {
    sectionGuard.invalidate();
    cancelPositionPrefetch();
    closeDatesDialog();
    ready.value = false;
    accounts.value = [];
    instruments.value = [];
    transactions.value = [];
    prices.value = [];
    splits.value = [];
    splitsError.value = "";
    splitsLoaded.value = false;
    importers.value = [];
    analysis.value = null;
    performance.value = null;
    chart.value = null;
    chartLoading.value = false;
    chartError.value = "";
    analysisLoading.value = false;
    analysisError.value = "";
    performanceLoading.value = false;
    performanceError.value = "";
    tab.value = "positions";
    accountId.value = "all";
    kindFilter.value = "all";
    selectedInstrumentId.value = "";
    movementPage.value = 1;
    movementSearch.value = "";
    movementType.value = "all";
    hoveredAllocationKey.value = null;
    hoveredPositionKey.value = null;
    performanceRange.value = "1y";
    performanceDates.value = undefined;
    performanceMode.value = "value";
    chartRange.value = "1y";
    chartDates.value = undefined;
    candleInterval.value = "auto";
    editor.value = null;
    importAccountId.value = "";
    refreshingPrices.value = false;
    priceMessage.value = "";
    quoteErrors.value = [];
    busy.value = false;
    void loadResources();
  },
  { immediate: true, flush: "sync" },
);
</script>

<template>
  <section
    class="inv-shell traded-section"
    :class="{ 'inv-shell--crypto': config.terminology_preset === 'crypto' }"
    :aria-label="section.name"
  >
    <div
      v-if="!ready && !error"
      class="inv-loading"
      role="status"
      :aria-label="t('tradedSection.state.loading')"
    >
      <div class="inv-skeleton inv-skeleton-bar" />
      <div class="inv-skeleton inv-skeleton-hero" />
      <div class="inv-skeleton inv-skeleton-ledger" />
    </div>

    <template v-else>
      <div v-if="error" class="inv-error" role="alert">
        <p>{{ error }}</p>
        <button type="button" @click="reload()">
          {{ t("tradedSection.action.retry") }}
        </button>
      </div>

      <template v-if="ready">
        <Teleport v-if="hasTopbarTarget" to="#app-topbar-page-actions">
          <button
            v-if="!readOnly && editableAccounts.length"
            class="inv-topbar-action"
            :class="{
              'inv-topbar-action--crypto':
                config.terminology_preset === 'crypto',
            }"
            type="button"
            :aria-label="t('tradedSection.action.addMovement')"
            :disabled="!canAddMovement"
            @click="openEditor({ kind: 'transaction' })"
          >
            <span aria-hidden="true">+</span>
            {{ t("tradedSection.action.addMovement") }}
          </button>
        </Teleport>
        <header v-else class="traded-header">
          <h1>{{ section.name }}</h1>
          <button
            v-if="!readOnly && editableAccounts.length"
            class="inv-topbar-action"
            type="button"
            :aria-label="t('tradedSection.action.addMovement')"
            :disabled="!canAddMovement"
            @click="openEditor({ kind: 'transaction' })"
          >
            <span aria-hidden="true">+</span>
            {{ t("tradedSection.action.addMovement") }}
          </button>
        </header>

        <InvestmentAccountBar
          :accounts="accounts"
          :selected-account-id="accountId"
          :selected-account="selectedAccount"
          :read-only="readOnly"
          :can-import="Boolean(selectedAccount && canImport(selectedAccount))"
          :importer-catalog-loading="importersLoading"
          :importer-catalog-error="importersError"
          @change-account="accountId = $event"
          @add-account="openEditor({ kind: 'account' })"
          @edit-account="openEditor({ kind: 'account', item: $event })"
          @open-import="openImport"
          @retry-importers="reload()"
        />
        <p v-if="readOnly" class="traded-muted">
          {{ t("tradedSection.labels.readOnly") }}
        </p>

        <div
          v-if="showKindControls"
          class="traded-kind-filters inv-segmented"
          role="group"
          :aria-label="t('tradedSection.labels.kindFilter')"
        >
          <button
            v-for="kind in ['all', ...presentKinds] as TradedKindFilter[]"
            :key="kind"
            type="button"
            :class="{ active: kindFilter === kind }"
            :aria-pressed="kindFilter === kind"
            @click="kindFilter = kind"
          >
            {{
              t(
                kind === "all"
                  ? "tradedSection.labels.allKinds"
                  : `tradedSection.kind.${kind}`,
              )
            }}
          </button>
        </div>

        <p
          v-if="analysisLoading && !analysis"
          role="status"
          class="traded-muted"
        >
          {{ t("tradedSection.state.loading") }}
        </p>
        <div v-if="analysisError" class="inv-error" role="alert">
          <p>{{ analysisError }}</p>
          <button type="button" @click="loadAnalysis">
            {{ t("tradedSection.action.retry") }}
          </button>
        </div>

        <InvestmentHeroCard
          :variant="config.terminology_preset"
          :currency="baseCurrency"
          :account-label="selectedAccountLabel"
          :open-positions-count="openPositions.length"
          :total-value="analysis ? totalValue : null"
          :total-invested="analysis ? totalCost : null"
          :unrealized-pnl="analysis ? unrealizedPnl : null"
          :open-return="analysis ? openReturn : null"
          :realized-pnl="analysis ? realizedPnl : null"
          :total-pnl="analysis ? totalPnl : null"
          :period-pnl="periodPnl"
          :period-pnl-percent="periodPnlPercent"
          :period-label="t('tradedSection.performance.periodPnl')"
          :displayed-range="displayedPerformanceRange"
          :coverage-notice="coverageNotice"
          :can-refresh="!readOnly && instruments.length > 0"
          :latest-update="latestQuote ? formatDate(latestQuote) : ''"
          :price-message="priceMessage"
          :refreshing-prices="refreshingPrices"
          :mode="performanceMode"
          :range="performanceRange === 'all' ? 'custom' : performanceRange"
          :ranges="performanceRanges"
          :has-history="points.length > 1"
          :performance-loading="performanceLoading"
          :performance-error="performanceError"
          :format-money="formatMoney"
          :format-percentage="formatPercent"
          :format-signed-money="formatSignedMoney"
          @update:mode="performanceMode = $event"
          @select-range="selectPerformanceRange"
          @retry="loadPerformance"
          @refresh="refreshPrices"
        >
          <template #chart>
            <FundPerformanceChart :points="points" :mode="performanceMode" />
          </template>
        </InvestmentHeroCard>

        <p v-if="pricesError" role="alert">{{ pricesError }}</p>
        <div
          v-if="splitsError && tab !== 'splits'"
          class="inv-error"
          role="alert"
        >
          <p>{{ splitsError }}</p>
          <button type="button" @click="reload()">
            {{ t("tradedSection.action.retry") }}
          </button>
        </div>
        <ul v-if="quoteErrors.length" class="traded-quote-errors" role="status">
          <li v-for="(item, index) in quoteErrors" :key="index">{{ item }}</li>
        </ul>

        <section
          class="inv-workspace"
          :aria-label="t('tradedSection.labels.summary')"
        >
          <header class="inv-tabs-bar traded-tabs">
            <div
              class="inv-tabs-list"
              role="group"
              :aria-label="t('shared.investmentNext.tabs.aria')"
            >
              <button
                v-for="item in sectionTabs.filter(
                  (key) => key !== 'splits' || canManageSplits,
                )"
                :key="item"
                class="inv-tab-btn"
                :class="{ active: tab === item }"
                type="button"
                :aria-label="tabLabel(item)"
                :aria-description="
                  item === 'positions'
                    ? t('shared.investmentNext.hero.openPositions', {
                        count: openPositions.length,
                      })
                    : item === 'movements'
                      ? t(
                          'tradedSection.labels.movementCount',
                          visibleTransactions.length,
                        )
                      : undefined
                "
                :aria-pressed="tab === item"
                @click="selectTab(item)"
              >
                <span>{{ tabLabel(item) }}</span>
                <span
                  v-if="item === 'positions'"
                  class="inv-tab-count"
                  :title="
                    t('tradedSection.labels.openPositions', {
                      count: openPositions.length,
                    })
                  "
                  >{{ openPositions.length }}</span
                >
                <span
                  v-if="item === 'movements'"
                  class="inv-tab-count"
                  :title="
                    t(
                      'tradedSection.labels.movementCount',
                      visibleTransactions.length,
                    )
                  "
                  >{{ visibleTransactions.length }}</span
                >
                <span v-if="item === 'splits'" class="inv-tab-count">{{
                  visibleSplits.length
                }}</span>
              </button>
            </div>
            <div class="inv-tabs-actions">
              <InvestmentAddAssetButton
                v-if="!readOnly && tab === 'positions'"
                :label="t(`${preset}.add`)"
                @add="openEditor({ kind: 'instrument' })"
              />
              <InvestmentAddAssetButton
                v-if="!readOnly && tab === 'splits' && splitInstruments.length"
                :label="t('tradedSection.action.addSplit')"
                :disabled="!canWriteSplits"
                @add="
                  openEditor({ kind: 'split', instruments: splitInstruments })
                "
              />
            </div>
          </header>

          <div class="inv-tab-body">
            <template v-if="tab === 'positions'">
              <InvestmentAllocationStrip
                v-if="analysis"
                :items="allocationItems"
                :total="allocationTotal"
                :account-label="selectedAccountLabel"
                :title="t('tradedSection.labels.allocation')"
                :bar-label="t('tradedSection.labels.allocationBar')"
                :empty-label="t('tradedSection.labels.allocationEmpty')"
                :format-value="formatMoney"
                :format-share="formatPercent"
                :segment-aria="
                  (item) =>
                    `${item.label} · ${formatMoney(item.value)} · ${formatPercent(item.share)}`
                "
                :hovered-key="activeAllocationHoverKey"
                @hover="hoveredAllocationKey = $event"
              />
              <dl
                v-if="showKindControls && kindBreakdown.length > 1"
                class="traded-kind-breakdown"
                :aria-label="t('tradedSection.labels.breakdown')"
              >
                <div v-for="item in kindBreakdown" :key="item.kind">
                  <dt>
                    <span class="traded-kind" :data-kind="item.kind">{{
                      t(`tradedSection.kind.${item.kind}`)
                    }}</span>
                  </dt>
                  <dd>
                    {{ formatMoney(item.value) }}
                    <small>{{ formatPercent(item.share) }}</small>
                  </dd>
                </div>
              </dl>
              <div
                v-if="analysis && !sortedPositions.length"
                class="inv-empty-box"
              >
                <strong>{{ t("tradedSection.state.noPositions") }}</strong>
                <p>{{ t("tradedSection.state.noPositionsDetail") }}</p>
              </div>
              <template v-else-if="sortedPositions.length">
                <div class="inv-table-wrap">
                  <table class="inv-table inv-ledger">
                    <colgroup>
                      <col class="inv-col-asset" />
                      <col class="inv-col-position" />
                      <col class="inv-col-price" />
                      <col class="inv-col-cost" />
                      <col class="inv-col-value" />
                      <col class="inv-col-result" />
                    </colgroup>
                    <thead>
                      <tr>
                        <th
                          v-for="key in positionColumns"
                          :key="key"
                          scope="col"
                          :aria-sort="ariaSort(key)"
                        >
                          <button
                            class="inv-sort-btn"
                            type="button"
                            @click="sortPositions(key)"
                          >
                            {{ positionColumnLabel(key) }}
                            <span
                              v-if="ariaSort(key) !== 'none'"
                              class="inv-sort-arrow active"
                              aria-hidden="true"
                              >{{
                                ariaSort(key) === "descending" ? "↓" : "↑"
                              }}</span
                            >
                          </button>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      <template
                        v-for="item in sortedPositions"
                        :key="item.instrument_id"
                      >
                        <tr
                          class="inv-row-main fund-position-row"
                          :class="{
                            active: selectedInstrumentId === item.instrument_id,
                            'is-highlighted':
                              hoveredAllocationKey !== null &&
                              positionAllocationKey(item) ===
                                hoveredAllocationKey,
                            'is-dimmed':
                              hoveredAllocationKey !== null &&
                              positionAllocationKey(item) !==
                                hoveredAllocationKey,
                          }"
                          @click="selectInstrument(item.instrument_id)"
                          @mouseenter="
                            hoveredPositionKey = positionAllocationKey(item)
                          "
                          @mouseleave="hoveredPositionKey = null"
                          @pointerenter="
                            schedulePositionPrefetch(item.instrument_id)
                          "
                          @pointerleave="cancelPositionPrefetch"
                        >
                          <td>
                            <div class="inv-asset-cell">
                              <i
                                class="inv-asset-dot"
                                :style="{
                                  background: positionDotColor(item),
                                }"
                                aria-hidden="true"
                              />
                              <div class="inv-asset-text">
                                <button
                                  class="inv-asset-toggle"
                                  type="button"
                                  :aria-expanded="
                                    selectedInstrumentId === item.instrument_id
                                  "
                                  :aria-controls="
                                    selectedInstrumentId === item.instrument_id
                                      ? `traded-detail-${section.id}-${item.instrument_id}`
                                      : undefined
                                  "
                                  @click.stop="
                                    selectInstrument(item.instrument_id)
                                  "
                                  @focus="prefetchPosition(item.instrument_id)"
                                >
                                  <span>{{ item.name }}</span>
                                  <svg
                                    class="inv-asset-chevron"
                                    viewBox="0 0 16 16"
                                    aria-hidden="true"
                                  >
                                    <path d="M4.25 6.25L8 10l3.75-3.75" />
                                  </svg>
                                </button>
                                <div class="traded-row-meta">
                                  <small class="inv-asset-sub">{{
                                    item.ticker || item.identifier
                                  }}</small>
                                  <span
                                    v-if="showKindControls"
                                    class="traded-kind"
                                    :data-kind="item.instrument_kind"
                                  >
                                    {{
                                      t(
                                        `tradedSection.kind.${item.instrument_kind}`,
                                      )
                                    }}
                                  </span>
                                </div>
                              </div>
                            </div>
                          </td>
                          <td class="inv-cell-quantity">
                            <span
                              :title="
                                String(item.quantity_exact ?? item.quantity)
                              "
                              >{{
                                formatQuantity(
                                  item.quantity_exact ?? item.quantity,
                                  item.instrument_kind,
                                )
                              }}</span
                            >
                          </td>
                          <td>
                            <div class="inv-cell-stack inv-cell-stack--price">
                              <strong>{{
                                item.current_price == null
                                  ? "—"
                                  : formatChartUnitPrice(
                                      item.current_price,
                                      item.instrument_kind,
                                    )
                              }}</strong>
                              <small v-if="item.average_price != null">{{
                                t("shared.investmentNext.positions.avgShort", {
                                  price: formatChartUnitPrice(
                                    item.average_price,
                                    item.instrument_kind,
                                  ),
                                })
                              }}</small>
                            </div>
                          </td>
                          <td class="inv-cell-muted">
                            {{ formatMoney(item.cost) }}
                          </td>
                          <td>
                            <div class="inv-cell-stack inv-cell-stack--primary">
                              <strong>{{
                                item.current_value == null
                                  ? "—"
                                  : formatMoney(item.current_value)
                              }}</strong>
                              <small
                                v-if="positionShare(item) != null"
                                class="is-mono"
                                >{{
                                  formatPercent(positionShare(item)!)
                                }}</small
                              >
                            </div>
                          </td>
                          <td>
                            <div class="inv-cell-stack inv-cell-stack--result">
                              <strong :class="signClass(item.unrealized_pnl)">{{
                                item.unrealized_pnl == null
                                  ? "—"
                                  : formatSignedMoney(item.unrealized_pnl)
                              }}</strong>
                              <small
                                v-if="item.return_percent != null"
                                class="is-mono"
                                :class="signClass(item.return_percent)"
                                >{{
                                  formatSignedPercent(item.return_percent)
                                }}</small
                              >
                            </div>
                          </td>
                        </tr>
                        <tr
                          v-if="
                            selectedInstrumentId === item.instrument_id &&
                            positionDetail
                          "
                          class="inv-detail-row"
                        >
                          <td :colspan="positionColumns.length">
                            <TradedPositionDetail
                              :id="`traded-detail-${section.id}-${item.instrument_id}`"
                              v-bind="positionDetail"
                              v-model:interval="candleInterval"
                              @select-range="selectChartRange"
                              @retry="loadChart(true)"
                              @edit="
                                selectedInstrument &&
                                openEditor({
                                  kind: 'instrument',
                                  item: selectedInstrument,
                                })
                              "
                              @set-price="
                                selectedInstrument &&
                                openManualPrice(selectedInstrument)
                              "
                              @remove-price="
                                selectedInstrument &&
                                confirmDelete(
                                  `prices/${selectedInstrument.id}`,
                                  selectedInstrument.name,
                                  'deletePrice',
                                )
                              "
                            />
                          </td>
                        </tr>
                      </template>
                    </tbody>
                  </table>
                </div>
              </template>

              <details
                v-if="inactiveInstruments.length"
                class="inv-inactive"
                :open="!sortedPositions.length || undefined"
              >
                <summary class="inv-inactive-summary">
                  <span class="inv-inactive-summary-left">
                    <svg
                      class="inv-inactive-chevron"
                      viewBox="0 0 16 16"
                      aria-hidden="true"
                    >
                      <path d="M6 3.75 10.25 8 6 12.25" />
                    </svg>
                    <span>{{ t("tradedSection.labels.inactiveAssets") }}</span>
                  </span>
                  <small class="inv-tab-count">{{
                    inactiveInstruments.length
                  }}</small>
                </summary>
                <div class="inv-inactive-body">
                  <ul class="inv-inactive-list">
                    <li
                      v-for="item in inactiveInstruments"
                      :key="item.id"
                      class="inv-inactive-item"
                      :class="{ active: selectedInstrumentId === item.id }"
                    >
                      <div class="inv-inactive-row">
                        <div class="inv-inactive-main">
                          <button
                            class="inv-asset-toggle inv-inactive-toggle"
                            type="button"
                            :aria-expanded="selectedInstrumentId === item.id"
                            :aria-controls="
                              selectedInstrumentId === item.id
                                ? `traded-detail-${section.id}-${item.id}`
                                : undefined
                            "
                            @click="selectInstrument(item.id)"
                            @pointerenter="schedulePositionPrefetch(item.id)"
                            @pointerleave="cancelPositionPrefetch"
                            @focus="prefetchPosition(item.id)"
                          >
                            <span>{{ item.name }}</span>
                            <svg
                              class="inv-asset-chevron"
                              viewBox="0 0 16 16"
                              aria-hidden="true"
                            >
                              <path d="M4.25 6.25L8 10l3.75-3.75" />
                            </svg>
                          </button>
                          <div class="traded-row-meta">
                            <small class="inv-asset-sub">{{
                              [
                                item.isin || item.symbol,
                                item.ticker || item.quote_currency,
                              ]
                                .filter(Boolean)
                                .join(" · ")
                            }}</small>
                            <span
                              v-if="showKindControls"
                              class="traded-kind"
                              :data-kind="item.kind"
                            >
                              {{ t(`tradedSection.kind.${item.kind}`) }}
                            </span>
                            <span class="inv-inactive-status">
                              {{
                                t(
                                  hasTrades(item.id)
                                    ? "tradedSection.labels.closedPosition"
                                    : "tradedSection.labels.noMovementsYet",
                                )
                              }}
                            </span>
                          </div>
                        </div>
                        <div class="inv-inactive-actions">
                          <span
                            v-if="latestPriceByInstrumentId.has(item.id)"
                            class="inv-inactive-price"
                          >
                            {{
                              formatMoney(
                                latestPriceByInstrumentId.get(item.id)!.close,
                                latestPriceByInstrumentId.get(item.id)!
                                  .currency,
                                10,
                              )
                            }}
                          </span>
                          <template v-if="canManageInstrument(item.id)">
                            <button
                              class="inv-secondary-btn"
                              type="button"
                              @click="openManualPrice(item)"
                            >
                              {{ t("tradedSection.action.setPrice") }}
                            </button>
                            <button
                              v-if="
                                latestPriceByInstrumentId.get(item.id)
                                  ?.source === 'manual'
                              "
                              class="inv-secondary-btn inv-secondary-btn--danger"
                              type="button"
                              @click="
                                confirmDelete(
                                  `prices/${item.id}`,
                                  item.name,
                                  'deletePrice',
                                )
                              "
                            >
                              {{ t("tradedSection.action.removePrice") }}
                            </button>
                            <button
                              class="inv-secondary-btn"
                              type="button"
                              @click="openEditor({ kind: 'instrument', item })"
                            >
                              {{ t("tradedSection.action.edit") }}
                            </button>
                            <button
                              v-if="!hasTrades(item.id)"
                              class="inv-secondary-btn inv-secondary-btn--danger"
                              type="button"
                              @click="
                                confirmDelete(
                                  `instruments/${item.id}`,
                                  item.name,
                                  'deleteAsset',
                                )
                              "
                            >
                              {{ t("tradedSection.action.delete") }}
                            </button>
                          </template>
                        </div>
                      </div>
                      <div
                        v-if="
                          selectedInstrumentId === item.id && positionDetail
                        "
                        class="inv-inactive-detail"
                      >
                        <TradedPositionDetail
                          :id="`traded-detail-${section.id}-${item.id}`"
                          v-bind="positionDetail"
                          v-model:interval="candleInterval"
                          @select-range="selectChartRange"
                          @retry="loadChart(true)"
                          @edit="
                            selectedInstrument &&
                            openEditor({
                              kind: 'instrument',
                              item: selectedInstrument,
                            })
                          "
                          @set-price="
                            selectedInstrument &&
                            openManualPrice(selectedInstrument)
                          "
                          @remove-price="
                            selectedInstrument &&
                            confirmDelete(
                              `prices/${selectedInstrument.id}`,
                              selectedInstrument.name,
                              'deletePrice',
                            )
                          "
                        />
                      </div>
                    </li>
                  </ul>
                </div>
              </details>
            </template>

            <template v-if="tab === 'movements'">
              <div class="inv-mov-toolbar">
                <span class="inv-mov-meta">{{
                  t(
                    "tradedSection.labels.movementCount",
                    filteredTransactions.length,
                  )
                }}</span>
                <div class="inv-mov-filters">
                  <input
                    v-model="movementSearch"
                    type="search"
                    :aria-label="t('tradedSection.labels.searchMovements')"
                    :placeholder="t('tradedSection.labels.searchMovements')"
                  />
                  <select
                    v-model="movementType"
                    :aria-label="t('tradedSection.labels.movementTypes')"
                  >
                    <option value="all">
                      {{ t("tradedSection.labels.allMovements") }}
                    </option>
                    <option
                      v-for="operation in operationTypes"
                      :key="operation"
                      :value="operation"
                    >
                      {{ t(`tradedSection.operation.${operation}`) }}
                    </option>
                  </select>
                </div>
              </div>
              <p v-if="!pageTransactions.length" class="inv-empty-box">
                {{ t("tradedSection.state.noMovements") }}
              </p>
              <div v-else class="inv-table-wrap">
                <table class="inv-mov-table">
                  <colgroup>
                    <col class="inv-mov-col-date" />
                    <col class="inv-mov-col-op" />
                    <col class="inv-mov-col-asset" />
                    <col class="inv-mov-col-exec" />
                    <col class="inv-mov-col-amount" />
                    <col v-if="!readOnly" class="inv-mov-col-actions" />
                  </colgroup>
                  <thead>
                    <tr>
                      <th scope="col">{{ t("tradedSection.labels.date") }}</th>
                      <th scope="col">
                        {{ t("tradedSection.labels.operation") }}
                      </th>
                      <th scope="col">
                        {{
                          t("shared.investmentNext.movements.assetAccountCol")
                        }}
                      </th>
                      <th scope="col" class="is-right">
                        {{ t("shared.investmentNext.movements.executionCol") }}
                      </th>
                      <th scope="col" class="is-right">
                        {{ t("tradedSection.labels.netAmount") }}
                      </th>
                      <th
                        v-if="!readOnly"
                        scope="col"
                        class="is-right"
                        :aria-label="t('tradedSection.labels.movementActions')"
                      />
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="item in pageTransactions" :key="item.id">
                      <td>
                        <div class="inv-mov-date-stack">
                          <time :datetime="item.trade_date">{{
                            formatDate(item.trade_date)
                          }}</time>
                          <small
                            v-if="
                              item.settlement_date &&
                              item.settlement_date !== item.trade_date
                            "
                            :title="t('tradedSection.labels.settlementDate')"
                            >{{ formatDate(item.settlement_date) }}</small
                          >
                        </div>
                      </td>
                      <td>
                        <div class="inv-mov-op-cell">
                          <span
                            class="inv-op-pill"
                            :class="
                              item.operation_type === 'buy' ||
                              item.operation_type === 'transfer_in'
                                ? 'in'
                                : 'out'
                            "
                          >
                            <i class="inv-op-dot" aria-hidden="true" />
                            <span>{{ operationLabel(item) }}</span>
                          </span>
                          <small
                            v-if="item.is_saveback"
                            class="inv-mov-saveback"
                          >
                            {{ t("tradedSection.labels.saveback") }}
                          </small>
                        </div>
                      </td>
                      <td>
                        <div class="inv-mov-asset-stack">
                          <strong>{{ item.asset_name }}</strong>
                          <div class="inv-mov-asset-meta">
                            <small>{{
                              accountsById.get(item.account_id)?.name ||
                              item.account_name
                            }}</small>
                            <span
                              v-if="mixed"
                              class="traded-kind"
                              :data-kind="item.instrument_kind"
                            >
                              {{
                                t(`tradedSection.kind.${item.instrument_kind}`)
                              }}
                            </span>
                          </div>
                        </div>
                      </td>
                      <td class="is-right">
                        <div class="inv-cell-stack inv-mov-exec">
                          <strong>{{
                            formatQuantity(item.quantity, item.instrument_kind)
                          }}</strong>
                          <small v-if="item.unit_price != null" class="is-mono"
                            >×
                            {{
                              formatMoney(item.unit_price, item.currency, 10)
                            }}</small
                          >
                        </div>
                      </td>
                      <td class="is-right">
                        <div class="inv-cell-stack inv-mov-amount">
                          <strong>{{
                            formatMoney(item.net_amount, item.currency)
                          }}</strong>
                          <small v-if="item.fee" class="is-mono">
                            {{
                              t("shared.investmentNext.movements.feeShort", {
                                amount: formatMoney(item.fee, item.currency),
                              })
                            }}
                          </small>
                        </div>
                      </td>
                      <td v-if="!readOnly" class="is-right inv-mov-actions">
                        <InvestmentMovementActions
                          v-if="canEditTransaction(item)"
                          :edit-label="t('tradedSection.action.edit')"
                          :delete-label="t('tradedSection.action.delete')"
                          @edit="openEditor({ kind: 'transaction', item })"
                          @delete="
                            confirmDelete(
                              `transactions/${item.id}`,
                              item.asset_name,
                              'deleteMovement',
                            )
                          "
                        />
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <nav
                v-if="movementPages > 1"
                class="inv-mov-pagination"
                :aria-label="t('tradedSection.labels.movements')"
              >
                <span>{{
                  t("tradedSection.state.page", {
                    page: movementPage,
                    pages: movementPages,
                  })
                }}</span>
                <div class="inv-mov-pagination-controls">
                  <button
                    type="button"
                    :disabled="movementPage <= 1"
                    @click="movementPage--"
                  >
                    {{ t("tradedSection.action.previous") }}
                  </button>
                  <button
                    type="button"
                    :disabled="movementPage >= movementPages"
                    @click="movementPage++"
                  >
                    {{ t("tradedSection.action.next") }}
                  </button>
                </div>
              </nav>
            </template>

            <template v-if="tab === 'splits' && canManageSplits">
              <div v-if="splitsError" class="inv-error" role="alert">
                <span class="inv-error-mark" aria-hidden="true">!</span>
                <p>{{ splitsError }}</p>
                <button type="button" @click="reload()">
                  {{ t("tradedSection.action.retry") }}
                </button>
              </div>
              <div v-else-if="!visibleSplits.length" class="inv-empty-box">
                <strong>{{ t("tradedSection.state.noSplits") }}</strong>
                <p>{{ t("tradedSection.labels.ratioHelp") }}</p>
              </div>
              <div v-else class="inv-table-wrap">
                <table class="inv-splits-table">
                  <colgroup>
                    <col class="inv-splits-col-date" />
                    <col class="inv-splits-col-asset" />
                    <col class="inv-splits-col-ratio" />
                    <col v-if="!readOnly" class="inv-splits-col-actions" />
                  </colgroup>
                  <thead>
                    <tr>
                      <th scope="col">{{ t("tradedSection.labels.date") }}</th>
                      <th scope="col">{{ positionColumnLabel("name") }}</th>
                      <th scope="col" class="is-right">
                        {{ t("tradedSection.labels.ratio") }}
                      </th>
                      <th
                        v-if="!readOnly"
                        scope="col"
                        class="is-right"
                        :aria-label="t('tradedSection.labels.movementActions')"
                      />
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="item in visibleSplits" :key="item.id">
                      <td>
                        <time
                          class="inv-split-date"
                          :datetime="item.effective_date"
                          >{{ formatDate(item.effective_date) }}</time
                        >
                      </td>
                      <td>
                        <div class="inv-mov-asset-stack">
                          <strong>{{
                            instrumentNames.get(item.instrument_id)
                          }}</strong>
                          <div
                            v-if="
                              instrumentsById.get(item.instrument_id)?.ticker ||
                              instrumentsById.get(item.instrument_id)?.isin ||
                              showKindControls
                            "
                            class="inv-mov-asset-meta"
                          >
                            <small
                              v-if="
                                instrumentsById.get(item.instrument_id)
                                  ?.ticker ||
                                instrumentsById.get(item.instrument_id)?.isin
                              "
                              class="inv-asset-sub"
                            >
                              {{
                                instrumentsById.get(item.instrument_id)
                                  ?.ticker ||
                                instrumentsById.get(item.instrument_id)?.isin
                              }}
                            </small>
                            <span
                              v-if="
                                showKindControls &&
                                instrumentsById.get(item.instrument_id)
                              "
                              class="traded-kind"
                              :data-kind="
                                instrumentsById.get(item.instrument_id)!.kind
                              "
                            >
                              {{
                                t(
                                  `tradedSection.kind.${instrumentsById.get(item.instrument_id)!.kind}`,
                                )
                              }}
                            </span>
                          </div>
                        </div>
                      </td>
                      <td class="is-right">
                        <span
                          class="inv-split-ratio"
                          :class="{ 'is-reverse': item.ratio < 1 }"
                        >
                          {{ item.ratio }}:1
                        </span>
                      </td>
                      <td v-if="!readOnly" class="is-right inv-mov-actions">
                        <button
                          v-if="canManageInstrument(item.instrument_id)"
                          type="button"
                          class="inv-split-delete"
                          :aria-label="t('tradedSection.action.delete')"
                          :title="t('tradedSection.action.delete')"
                          :disabled="!canWriteSplits"
                          @click="
                            confirmDelete(
                              `splits/${item.id}`,
                              instrumentNames.get(item.instrument_id) ?? '',
                              'deleteSplit',
                            )
                          "
                        >
                          <svg aria-hidden="true" viewBox="0 0 20 20">
                            <path d="M4 6h12M8 3h4l1 3H7l1-3Z" />
                            <path d="m6 6 .7 11h6.6L14 6M8.5 9v5M11.5 9v5" />
                          </svg>
                        </button>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </template>
          </div>
        </section>
      </template>
    </template>

    <dialog
      ref="datesDialog"
      class="inv-dialog"
      :aria-labelledby="`traded-date-title-${section.id}`"
      @cancel.prevent="closeDatesDialog"
    >
      <form @submit.prevent="applyDates">
        <header>
          <p>
            {{
              t(
                dateDialogTarget === "performance"
                  ? "tradedSection.performance.rangeAria"
                  : "tradedSection.labels.pricePeriod",
              )
            }}
          </p>
          <h2 :id="`traded-date-title-${section.id}`">
            {{ t("tradedSection.performance.customDates") }}
          </h2>
        </header>
        <InvestmentPerformanceDateFields
          v-model:start="draftStart"
          v-model:end="draftEnd"
          class="inv-dialog-fields inv-dialog-fields--dates"
          :from-label="t('tradedSection.performance.dateFrom')"
          :to-label="t('tradedSection.performance.dateTo')"
        />
        <footer>
          <button
            v-if="dateDialogTarget === 'performance'"
            type="button"
            @click="showAllPerformance"
          >
            {{ t("tradedSection.ranges.all") }}
          </button>
          <button type="button" @click="closeDatesDialog">
            {{ t("tradedSection.action.cancel") }}
          </button>
          <button type="submit" class="primary" :disabled="!datesValid">
            {{ t("tradedSection.action.applyPeriod") }}
          </button>
        </footer>
      </form>
    </dialog>

    <TradedPortfolioEditor
      v-if="editor && !readOnly"
      :key="editor.kind === 'delete' ? `delete:${editor.path}` : editor.kind"
      :target="editor"
      :section-name="section.name"
      :config="config"
      :accounts="editorAccounts"
      :instruments="sectionInstruments"
      :importers="importers"
      :account-id="accountId"
      :instrument-id="selectedInstrumentId || visibleInstruments[0]?.id || ''"
      :currency="baseCurrency"
      :busy="busy"
      :error="editorError"
      @close="closeEditor"
      @save="mutate"
      @remove="mutate()"
      @request-delete="
        editor.kind === 'account' &&
        editor.item &&
        confirmDelete(
          `accounts/${editor.item.id}`,
          editor.item.name,
          'deleteAccount',
        )
      "
    />

    <ImportStatementDialog
      v-if="importAccount && activeImporter"
      :key="`${section.id}:${importAccount.id}:${activeImporter.slug}`"
      ref="importDialog"
      :endpoint="`${path}/imports/${importAccount.id}`"
      :accounts-endpoint="`${path}/accounts`"
      :account-id="importAccount.id"
      :account-label="importAccount.name"
      :importer-label="activeImporter.display_name"
      :compatibility="
        t('tradedSection.importer.compatibility', {
          name: activeImporter.display_name,
        })
      "
      :accept="activeImporter.accepted_extensions.join(',')"
      :file-hint="
        t('tradedSection.importer.formats', {
          formats: activeImporter.accepted_extensions.join(', '),
        })
      "
      @imported="reload(true)"
    />
  </section>
</template>

<style scoped>
.traded-header,
.traded-row-meta,
.traded-kind-breakdown {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 14px;
}

.traded-header {
  justify-content: space-between;
}

.traded-header h1 {
  margin: 0;
}

.inv-topbar-action:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.traded-kind-filters {
  align-self: flex-start;
  flex-wrap: wrap;
}

.traded-kind-breakdown {
  margin: 0 0 16px;
  gap: 8px 16px;
}

.traded-kind-breakdown div {
  display: inline-flex;
  align-items: center;
  gap: 7px;
}

.traded-kind-breakdown dd {
  margin: 0;
  font-size: 12px;
  font-weight: 600;
  color: var(--fz-ink);
  font-variant-numeric: tabular-nums;
}

.traded-kind-breakdown small,
.traded-row-meta,
.traded-muted {
  color: var(--fz-muted);
  font-size: 11.5px;
}

.traded-kind {
  align-self: flex-start;
  display: inline-flex;
  align-items: center;
  padding: 1px 7px;
  border: 1px solid var(--fz-line);
  border-radius: 999px;
  background: color-mix(in srgb, var(--fz-surface-soft) 50%, var(--fz-surface));
  color: var(--fz-muted);
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.4;
  white-space: nowrap;
}

.traded-kind[data-kind="crypto"] {
  border-color: color-mix(in srgb, #6c5ce7 28%, var(--fz-line));
  background: color-mix(in srgb, #6c5ce7 10%, var(--fz-surface));
  color: var(--fz-ink);
}

.traded-tabs,
.traded-tabs .inv-tabs-list,
.traded-tabs .inv-tabs-actions {
  flex-wrap: wrap;
}

.traded-tabs .inv-secondary-btn[aria-pressed="true"] {
  color: var(--inv-accent);
  border-color: var(--inv-accent);
}

.inv-ledger {
  min-width: 700px;
  font-size: 13px;
}

.inv-ledger td.positive {
  color: var(--inv-positive);
}

.inv-ledger td.negative {
  color: var(--fz-negative);
}

.inv-mov-table {
  min-width: 680px;
}

.inv-mov-filters {
  flex-wrap: wrap;
}

.inv-mov-filters input {
  height: 32px;
  min-width: 190px;
  max-width: 100%;
  padding: 0 11px;
  border: 1px solid var(--fz-line);
  border-radius: 8px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  font: inherit;
  font-size: 12px;
  transition: border-color 0.14s ease;
}

.inv-mov-filters input:focus {
  border-color: var(--inv-accent);
  outline: 2px solid color-mix(in srgb, var(--inv-accent) 24%, transparent);
  outline-offset: 0;
}

.traded-row-meta {
  margin-top: 2px;
  gap: 4px 8px;
}

.traded-quote-errors {
  margin: 0;
  color: var(--fz-negative);
}
</style>
