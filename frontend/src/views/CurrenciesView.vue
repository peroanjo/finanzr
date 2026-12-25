<script setup lang="ts">
import { getActivePinia } from "pinia";
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { api, json } from "../api/client";
import { clearChartCache } from "../api/chartCache";
import CurrencyRateChart from "../components/CurrencyRateChart.vue";
import { registerMessages, reportingCurrency } from "../i18n";
import { currenciesMessages } from "../i18n/currenciesMessages";
import { useSessionStore } from "../stores/session";
import type {
  FetchFxRatesResult,
  FxConvertResult,
  FxExposureCurrency,
  FxExposureResponse,
  FxRateChartResponse,
  FxRateItem,
  FxRatePayload,
} from "../types/api";
import "./currenciesNext.css";

registerMessages(currenciesMessages);

const { t, d, n, locale } = useI18n();

const hasTopbarTarget = ref(false);
const canEdit = computed(() => {
  if (!getActivePinia()) return true;
  const session = useSessionStore();
  const active = session.user?.workspaces.find(
    (item) => item.id === session.user?.active_workspace_id,
  );
  return active ? active.role !== "viewer" : true;
});

const baseCurrency = computed(() =>
  (reportingCurrency.value || "EUR").toUpperCase(),
);

const rates = ref<FxRateItem[]>([]);
const exposure = ref<FxExposureResponse | null>(null);
const exposureError = ref(false);
const loading = ref(true);
const error = ref("");
const actionMessage = ref("");
const updatingYahoo = ref(false);

type FxChartRange = "1m" | "6m" | "1y" | "2y" | "custom";
const fxChartRange = ref<FxChartRange>("1y");
const fxChartRanges: FxChartRange[] = ["1m", "6m", "1y", "2y", "custom"];
const fxChart = ref<FxRateChartResponse | null>(null);
const fxChartLoading = ref(false);
const fxChartError = ref("");
let fxChartRequest = 0;

const todayDate = new Date();
const yearAgoDate = new Date(todayDate);
yearAgoDate.setFullYear(yearAgoDate.getFullYear() - 1);
const dateInput = (value: Date) => value.toISOString().slice(0, 10);
const todayIso = dateInput(todayDate);

const fxCustomStart = ref(dateInput(yearAgoDate));
const fxCustomEnd = ref(todayIso);
const fxDraftStart = ref(fxCustomStart.value);
const fxDraftEnd = ref(fxCustomEnd.value);

// Active pair selection + invert toggle
const selectedCanonicalKey = ref<string>("");
const invertedPair = ref(false);
const activeTab = ref<"quotes" | "manual">("quotes");

// Live Converter State (always defaults to today)
const calcAmount = ref<number>(1000);
const calcFrom = ref("USD");
const calcTo = ref(baseCurrency.value);
const calcDate = ref(todayIso);
const calcResult = ref<FxConvertResult | null>(null);
const calcLoading = ref(false);
const calcError = ref("");
const copiedResult = ref(false);
const quickAmounts = [100, 500, 1000, 5000];

// Dialog States
const rateDialog = ref<HTMLDialogElement>();
const deleteDialog = ref<HTMLDialogElement>();
const fxCalendarDialog = ref<HTMLDialogElement>();
const dialogMode = ref<"create" | "edit">("create");
const dialogId = ref<string | null>(null);
const formQuoteCurrency = ref("USD");
const formBaseCurrency = ref(baseCurrency.value);
const formRateDate = ref(todayIso);
const formRate = ref<number | "">("");
const dialogBusy = ref(false);
const dialogError = ref("");

const targetDeleteRate = ref<FxRateItem | null>(null);
const deleteBusy = ref(false);
const deleteError = ref("");

interface CanonicalPair {
  key: string;
  from: string;
  to: string;
  rate: number;
  inverse: number;
  rateDate: string;
  source: string;
  scope: "provider" | "workspace";
  ageDays: number;
  isStale: boolean;
  latestItem: FxRateItem;
}

const MAJOR_CURRENCIES = [
  "EUR",
  "USD",
  "GBP",
  "CHF",
  "JPY",
  "CAD",
  "AUD",
  "SEK",
  "NOK",
  "MXN",
  "BRL",
];

const EXPOSURE_PALETTE = [
  "#2563a6",
  "#148a62",
  "#d97706",
  "#7c5ce0",
  "#c46a4a",
  "#0e8a8a",
];

function currencyName(code: string): string {
  try {
    const names = new Intl.DisplayNames([locale.value], { type: "currency" });
    const resolved = names.of(code);
    if (!resolved) return code;
    return resolved.charAt(0).toUpperCase() + resolved.slice(1);
  } catch {
    return code;
  }
}

function daysBetween(isoDate: string): number {
  const parsed = Date.parse(`${isoDate.slice(0, 10)}T00:00:00Z`);
  const now = Date.parse(`${todayIso}T00:00:00Z`);
  if (Number.isNaN(parsed) || Number.isNaN(now)) return 0;
  return Math.max(0, Math.round((now - parsed) / 86_400_000));
}

function canonicalOrientation(
  a: string,
  b: string,
  base: string,
): [string, string] {
  if (b === base) return [a, b];
  if (a === base) return [b, a];
  return a < b ? [a, b] : [b, a];
}

const canonicalPairs = computed<CanonicalPair[]>(() => {
  const base = baseCurrency.value;
  const groups = new Map<string, FxRateItem[]>();

  for (const item of rates.value) {
    const [from, to] = canonicalOrientation(
      item.quote_currency.toUpperCase(),
      item.base_currency.toUpperCase(),
      base,
    );
    const key = `${from}/${to}`;
    const list = groups.get(key) ?? [];
    list.push(item);
    groups.set(key, list);
  }

  const scopeWeight = (scope?: string) => (scope === "workspace" ? 1 : 0);
  const result: CanonicalPair[] = [];

  for (const [key, items] of groups.entries()) {
    const [from, to] = key.split("/");
    const sorted = [...items].sort((a, b) => {
      const byDate = b.rate_date.localeCompare(a.rate_date);
      if (byDate !== 0) return byDate;
      return scopeWeight(b.scope) - scopeWeight(a.scope);
    });
    const winner = sorted[0];
    if (!winner || winner.rate <= 0) continue;

    const isDirect =
      winner.quote_currency.toUpperCase() === from &&
      winner.base_currency.toUpperCase() === to;
    const directRate = isDirect ? winner.rate : 1 / winner.rate;
    const ageDays = daysBetween(winner.rate_date);

    result.push({
      key,
      from,
      to,
      rate: directRate,
      inverse: directRate > 0 ? 1 / directRate : 0,
      rateDate: winner.rate_date,
      source: winner.source,
      scope: winner.scope ?? "provider",
      ageDays,
      isStale: ageDays > 7,
      latestItem: winner,
    });
  }

  const priorityOrder = ["USD", "GBP", "CHF", "JPY"];
  return result.sort((a, b) => {
    const aBase = a.to === base ? 0 : 1;
    const bBase = b.to === base ? 0 : 1;
    if (aBase !== bBase) return aBase - bBase;
    const aPrio = priorityOrder.indexOf(a.from);
    const bPrio = priorityOrder.indexOf(b.from);
    if (aPrio !== -1 || bPrio !== -1) {
      if (aPrio === -1) return 1;
      if (bPrio === -1) return -1;
      return aPrio - bPrio;
    }
    return a.key.localeCompare(b.key);
  });
});

const workspaceOverrides = computed<FxRateItem[]>(() =>
  rates.value
    .filter((item) => item.scope === "workspace")
    .sort((a, b) => {
      const byDate = b.rate_date.localeCompare(a.rate_date);
      if (byDate !== 0) return byDate;
      return `${a.quote_currency}/${a.base_currency}`.localeCompare(
        `${b.quote_currency}/${b.base_currency}`,
      );
    }),
);

const availableCurrencies = computed<string[]>(() => {
  const set = new Set<string>([baseCurrency.value]);
  for (const pair of canonicalPairs.value) {
    set.add(pair.from);
    set.add(pair.to);
  }
  if (exposure.value) {
    for (const row of exposure.value.currencies) {
      set.add(row.currency);
    }
  }
  for (const code of MAJOR_CURRENCIES) set.add(code);
  return Array.from(set);
});

const activeCanonicalPair = computed<CanonicalPair | null>(() => {
  if (!canonicalPairs.value.length) return null;
  return (
    canonicalPairs.value.find(
      (item) => item.key === selectedCanonicalKey.value,
    ) ?? canonicalPairs.value[0]
  );
});

const heroFrom = computed(() => {
  const pair = activeCanonicalPair.value;
  if (!pair) return "USD";
  return invertedPair.value ? pair.to : pair.from;
});

const heroTo = computed(() => {
  const pair = activeCanonicalPair.value;
  if (!pair) return baseCurrency.value;
  return invertedPair.value ? pair.from : pair.to;
});

const heroStoredRate = computed(() => {
  const pair = activeCanonicalPair.value;
  if (!pair) return null;
  return invertedPair.value ? pair.inverse : pair.rate;
});

const periodStats = computed(() => {
  if (
    !fxChart.value ||
    fxChart.value.from_currency !== heroFrom.value ||
    fxChart.value.to_currency !== heroTo.value
  ) {
    return null;
  }
  const pts = fxChart.value.data ?? [];
  if (!pts.length) return null;

  const first = pts[0];
  const latest = pts[pts.length - 1];
  let minPt = first;
  let maxPt = first;
  let sum = 0;

  for (const pt of pts) {
    sum += pt.rate;
    if (pt.rate < minPt.rate) minPt = pt;
    if (pt.rate > maxPt.rate) maxPt = pt;
  }

  const average = sum / pts.length;
  const changePct =
    first.rate > 0 ? ((latest.rate - first.rate) / first.rate) * 100 : 0;
  const span = maxPt.rate - minPt.rate;
  const rangePct =
    span > 0
      ? Math.min(100, Math.max(0, ((latest.rate - minPt.rate) / span) * 100))
      : 50;

  return {
    first,
    latest,
    min: minPt,
    max: maxPt,
    average,
    changePct,
    rangePct,
  };
});

const heroCurrentRate = computed<number | null>(
  () => periodStats.value?.latest.rate ?? heroStoredRate.value,
);

const heroCurrentDate = computed<string>(
  () =>
    periodStats.value?.latest.fecha ??
    activeCanonicalPair.value?.rateDate ??
    "",
);

const heroHasMarketClose = computed(() => Boolean(periodStats.value?.latest));

const heroRateParts = computed(() => {
  const value = heroCurrentRate.value;
  if (value == null || value <= 0) return { main: "—", tail: "" };
  const decimals = Math.abs(value) < 0.1 ? 6 : 4;
  const formatted = new Intl.NumberFormat(locale.value, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(value);
  const sepIndex = Math.max(
    formatted.lastIndexOf(","),
    formatted.lastIndexOf("."),
  );
  if (sepIndex === -1 || formatted.length - sepIndex <= 3) {
    return { main: formatted, tail: "" };
  }
  const splitAt = Math.abs(value) < 0.1 ? sepIndex + 5 : sepIndex + 3;
  return {
    main: formatted.slice(0, splitAt),
    tail: formatted.slice(splitAt),
  };
});

const fxCustomRangeValid = computed(() =>
  Boolean(
    fxDraftStart.value &&
    fxDraftEnd.value &&
    Date.parse(fxDraftStart.value) <= Date.parse(fxDraftEnd.value),
  ),
);

const isHistoricalConverterDate = computed(
  () => Boolean(calcDate.value) && calcDate.value !== todayIso,
);

// Cross-rate map to workspace base currency for instant multi-currency equivalents
const rateToBaseMap = computed<Record<string, number>>(() => {
  const base = baseCurrency.value;
  const map: Record<string, number> = { [base]: 1 };

  for (const pair of canonicalPairs.value) {
    if (pair.to === base && pair.rate > 0) {
      map[pair.from] = pair.rate;
    } else if (pair.from === base && pair.rate > 0) {
      map[pair.to] = 1 / pair.rate;
    }
  }

  // Keep Equivalents aligned with the live converter's active conversion rate
  if (calcResult.value && calcResult.value.rate > 0) {
    const {
      from_currency: fromCode,
      to_currency: toCode,
      rate,
    } = calcResult.value;
    if (toCode === base) {
      map[fromCode] = rate;
    } else if (fromCode === base) {
      map[toCode] = 1 / rate;
    }
  }

  return map;
});

const equivalentRows = computed(() => {
  const amount = Number(calcAmount.value);
  const fromCode = calcFrom.value.toUpperCase();
  const map = rateToBaseMap.value;
  const fromToBase = map[fromCode];
  if (!Number.isFinite(amount) || amount <= 0 || !fromToBase) return [];

  const targetCodes = new Set<string>([baseCurrency.value]);
  for (const pair of canonicalPairs.value) {
    targetCodes.add(pair.from);
    targetCodes.add(pair.to);
  }
  targetCodes.delete(fromCode);

  const rows: Array<{
    code: string;
    name: string;
    unitRate: number;
    converted: number;
    canonicalKey: string | null;
    isActive: boolean;
  }> = [];

  for (const code of targetCodes) {
    const codeToBase = map[code];
    if (!codeToBase || codeToBase <= 0) continue;
    const unitRate = fromToBase / codeToBase;
    const [cFrom, cTo] = canonicalOrientation(
      code,
      baseCurrency.value,
      baseCurrency.value,
    );
    const matchedPair = canonicalPairs.value.find(
      (p) =>
        p.key === `${cFrom}/${cTo}` ||
        (p.from === fromCode && p.to === code) ||
        (p.from === code && p.to === fromCode),
    );
    rows.push({
      code,
      name: currencyName(code),
      unitRate,
      converted: amount * unitRate,
      canonicalKey: matchedPair?.key ?? null,
      isActive:
        activeCanonicalPair.value !== null &&
        matchedPair?.key === activeCanonicalPair.value.key,
    });
  }

  return rows;
});

const exposurePaletteByCode = computed<Record<string, string>>(() => {
  const out: Record<string, string> = {};
  const list = exposure.value?.currencies ?? [];
  list.forEach((row, idx) => {
    out[row.currency] = EXPOSURE_PALETTE[idx % EXPOSURE_PALETTE.length];
  });
  return out;
});

function formatRate(value: number, maxDecimals = 4): string {
  const decimals =
    Math.abs(value) < 0.1 ? Math.max(maxDecimals, 6) : maxDecimals;
  return new Intl.NumberFormat(locale.value, {
    minimumFractionDigits: Math.min(2, decimals),
    maximumFractionDigits: decimals,
  }).format(value);
}

function formatConvertedAmount(value: number, currencyCode: string): string {
  const decimals =
    currencyCode === "JPY"
      ? 0
      : Math.abs(value) > 0 && Math.abs(value) < 1
        ? 4
        : 2;
  return new Intl.NumberFormat(locale.value, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(value);
}

function formatShortDate(isoDate: string): string {
  void locale.value;
  if (!isoDate) return "";
  const dt = new Date(`${isoDate.slice(0, 10)}T00:00:00`);
  return Number.isNaN(dt.getTime())
    ? isoDate
    : new Intl.DateTimeFormat(locale.value, {
        day: "2-digit",
        month: "short",
        year: "numeric",
      })
        .format(dt)
        .replace(".", "");
}

function formatNumericDate(isoDate: string): string {
  void locale.value;
  const dt = new Date(`${isoDate.slice(0, 10)}T00:00:00`);
  return Number.isNaN(dt.getTime())
    ? isoDate
    : d(dt, { year: "numeric", month: "2-digit", day: "2-digit" });
}

function formatPercent(value: number, signed = true): string {
  const abs = new Intl.NumberFormat(locale.value, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Math.abs(value));
  if (!signed) return `${abs} %`;
  return `${value >= 0 ? "+" : "−"}${abs} %`;
}

function selectPairByKey(key: string, syncConverter = true) {
  const pair = canonicalPairs.value.find((item) => item.key === key);
  if (!pair) return;
  selectedCanonicalKey.value = pair.key;
  invertedPair.value = false;
  if (syncConverter) {
    calcFrom.value = pair.from;
    calcTo.value = pair.to;
  }
}

function toggleInvertPair() {
  invertedPair.value = !invertedPair.value;
  calcFrom.value = heroFrom.value;
  calcTo.value = heroTo.value;
}

function selectExposureCurrency(row: FxExposureCurrency) {
  if (row.is_base) return;
  const [from, to] = canonicalOrientation(
    row.currency,
    baseCurrency.value,
    baseCurrency.value,
  );
  const key = `${from}/${to}`;
  if (canonicalPairs.value.some((pair) => pair.key === key)) {
    selectPairByKey(key, true);
  } else {
    calcFrom.value = row.currency;
    calcTo.value = baseCurrency.value;
  }
}

function selectEquivalentRow(row: {
  code: string;
  canonicalKey: string | null;
}) {
  if (row.canonicalKey) {
    selectPairByKey(row.canonicalKey, true);
  } else {
    calcTo.value = row.code;
  }
}

async function copyConvertedResult() {
  if (!calcResult.value) return;
  const text = `${formatConvertedAmount(calcResult.value.converted_amount, calcResult.value.to_currency)} ${calcResult.value.to_currency}`;
  try {
    await navigator.clipboard?.writeText(text);
    copiedResult.value = true;
    window.setTimeout(() => {
      copiedResult.value = false;
    }, 1500);
  } catch {
    copiedResult.value = false;
  }
}

async function loadFxChart() {
  const from = heroFrom.value;
  const to = heroTo.value;
  const request = ++fxChartRequest;
  if (!activeCanonicalPair.value || !from || !to) {
    fxChart.value = null;
    fxChartError.value = "";
    fxChartLoading.value = false;
    return;
  }
  fxChart.value = null;
  fxChartLoading.value = true;
  fxChartError.value = "";
  try {
    const query = new URLSearchParams({ from, to });
    if (fxChartRange.value === "custom") {
      query.set("start", fxCustomStart.value);
      query.set("end", fxCustomEnd.value);
    } else {
      query.set("range", fxChartRange.value);
    }
    const result = await api<FxRateChartResponse>(`/fx-rates/chart?${query}`);
    if (request !== fxChartRequest) return;
    fxChart.value = result;
  } catch (reason) {
    if (request !== fxChartRequest) return;
    fxChart.value = null;
    fxChartError.value =
      reason instanceof Error
        ? reason.message
        : t("currencies.chart.unavailable");
  } finally {
    if (request === fxChartRequest) fxChartLoading.value = false;
  }
}

function selectFxChartRange(value: FxChartRange) {
  if (value !== "custom") {
    fxChartRange.value = value;
    return;
  }
  fxDraftStart.value = fxCustomStart.value;
  fxDraftEnd.value = fxCustomEnd.value;
  fxCalendarDialog.value?.showModal();
}

function closeFxCalendar() {
  fxCalendarDialog.value?.close();
}

function applyFxCustomRange() {
  if (!fxCustomRangeValid.value) return;
  fxCustomStart.value = fxDraftStart.value;
  fxCustomEnd.value = fxDraftEnd.value;
  const alreadyCustom = fxChartRange.value === "custom";
  fxChartRange.value = "custom";
  fxCalendarDialog.value?.close();
  if (alreadyCustom) void loadFxChart();
}

async function loadRates(showSpinner = true) {
  if (showSpinner) loading.value = true;
  error.value = "";
  try {
    const [ratesData, exposureData] = await Promise.all([
      api<FxRateItem[]>("/fx-rates"),
      api<FxExposureResponse>("/fx-rates/exposure").catch(() => {
        exposureError.value = true;
        return null;
      }),
    ]);
    rates.value = Array.isArray(ratesData) ? ratesData : [];
    if (exposureData && Array.isArray(exposureData.currencies)) {
      exposure.value = exposureData;
      exposureError.value = false;
    } else {
      exposure.value = null;
    }

    const keys = canonicalPairs.value.map((item) => item.key);
    if (!keys.includes(selectedCanonicalKey.value)) {
      const first = canonicalPairs.value[0];
      if (first) {
        selectedCanonicalKey.value = first.key;
        invertedPair.value = false;
        calcFrom.value = first.from;
        calcTo.value = first.to;
      } else {
        selectedCanonicalKey.value = "";
      }
    }
  } catch (reason) {
    error.value =
      reason instanceof Error ? reason.message : t("currencies.errors.load");
  } finally {
    loading.value = false;
  }
}

async function runLiveConversion() {
  if (
    !calcAmount.value ||
    calcAmount.value <= 0 ||
    !calcFrom.value ||
    !calcTo.value
  )
    return;
  calcLoading.value = true;
  calcError.value = "";
  try {
    const query = `amount=${encodeURIComponent(calcAmount.value)}&from=${encodeURIComponent(calcFrom.value)}&to=${encodeURIComponent(calcTo.value)}&date=${encodeURIComponent(calcDate.value || todayIso)}`;
    calcResult.value = await api<FxConvertResult>(`/fx-rates/convert?${query}`);
  } catch (reason) {
    calcResult.value = null;
    calcError.value =
      reason instanceof Error
        ? reason.message
        : t("currencies.converter.error");
  } finally {
    calcLoading.value = false;
  }
}

async function fetchFromYahoo() {
  updatingYahoo.value = true;
  actionMessage.value = "";
  try {
    const result = await api<FetchFxRatesResult>("/fx-rates/fetch", {
      method: "POST",
    });
    clearChartCache();
    actionMessage.value = t("currencies.notifications.updatedYahoo", {
      count: result.updated_count,
    });
    await loadRates(false);
    await Promise.all([loadFxChart(), runLiveConversion()]);
  } catch (reason) {
    actionMessage.value =
      reason instanceof Error
        ? reason.message
        : t("currencies.errors.updateYahoo");
  } finally {
    updatingYahoo.value = false;
  }
}

function openCreateDialog(prefill?: {
  from: string;
  to: string;
  rate?: number;
}) {
  dialogMode.value = "create";
  dialogId.value = null;
  formQuoteCurrency.value = prefill?.from ?? heroFrom.value ?? "USD";
  formBaseCurrency.value = prefill?.to ?? heroTo.value ?? baseCurrency.value;
  formRateDate.value = todayIso;
  formRate.value = prefill?.rate ? Number(prefill.rate.toFixed(6)) : "";
  dialogError.value = "";
  rateDialog.value?.showModal();
}

function openEditDialog(item: FxRateItem) {
  dialogMode.value = "edit";
  dialogId.value = item.id;
  formQuoteCurrency.value = item.quote_currency;
  formBaseCurrency.value = item.base_currency;
  formRateDate.value = item.rate_date;
  formRate.value = item.rate;
  dialogError.value = "";
  rateDialog.value?.showModal();
}

function closeRateDialog() {
  if (!dialogBusy.value) rateDialog.value?.close();
}

async function saveRate() {
  if (
    !formQuoteCurrency.value ||
    !formBaseCurrency.value ||
    !formRateDate.value ||
    !formRate.value
  )
    return;
  dialogBusy.value = true;
  dialogError.value = "";
  try {
    const payloadData: FxRatePayload = {
      quote_currency: formQuoteCurrency.value.trim().toUpperCase(),
      base_currency: formBaseCurrency.value.trim().toUpperCase(),
      rate_date: formRateDate.value,
      rate: Number(formRate.value),
      source: "manual",
    };
    if (dialogMode.value === "edit" && dialogId.value) {
      await api(`/fx-rates/${dialogId.value}`, json("PUT", payloadData));
    } else {
      await api("/fx-rates", json("POST", payloadData));
    }
    clearChartCache();
    rateDialog.value?.close();
    actionMessage.value = t("currencies.notifications.saveSuccess");
    await loadRates(false);
    await runLiveConversion();
  } catch (reason) {
    dialogError.value =
      reason instanceof Error ? reason.message : t("currencies.errors.save");
  } finally {
    dialogBusy.value = false;
  }
}

function openDeleteDialog(item: FxRateItem) {
  targetDeleteRate.value = item;
  deleteError.value = "";
  deleteDialog.value?.showModal();
}

function closeDeleteDialog() {
  if (!deleteBusy.value) {
    deleteError.value = "";
    deleteDialog.value?.close();
    targetDeleteRate.value = null;
  }
}

async function confirmDeleteRate() {
  if (!targetDeleteRate.value) return;
  deleteBusy.value = true;
  deleteError.value = "";
  try {
    await api(`/fx-rates/${targetDeleteRate.value.id}`, {
      method: "DELETE",
    });
    clearChartCache();
    deleteDialog.value?.close();
    targetDeleteRate.value = null;
    actionMessage.value = t("currencies.notifications.deleteSuccess");
    await loadRates(false);
    await runLiveConversion();
  } catch (reason) {
    deleteError.value =
      reason instanceof Error ? reason.message : t("currencies.errors.delete");
  } finally {
    deleteBusy.value = false;
  }
}

function swapConverterCurrencies() {
  const temp = calcFrom.value;
  calcFrom.value = calcTo.value;
  calcTo.value = temp;
}

watch([calcAmount, calcFrom, calcTo, calcDate], () => {
  void runLiveConversion();
});

watch([heroFrom, heroTo, fxChartRange], () => {
  void loadFxChart();
});

onMounted(async () => {
  hasTopbarTarget.value = Boolean(
    typeof document !== "undefined" &&
    document.getElementById("app-topbar-page-actions"),
  );
  await loadRates(true);
  await Promise.all([loadFxChart(), runLiveConversion()]);
});
</script>

<template>
  <section class="fx-shell" aria-live="polite">
    <Teleport v-if="hasTopbarTarget && canEdit" to="#app-topbar-page-actions">
      <button
        type="button"
        class="fx-topbar-btn fx-topbar-btn--ghost"
        :disabled="updatingYahoo || loading"
        @click="fetchFromYahoo"
      >
        <span aria-hidden="true">↻</span>
        {{
          updatingYahoo
            ? t("currencies.topbar.updating")
            : t("currencies.topbar.updateYahoo")
        }}
      </button>
      <button
        type="button"
        class="fx-topbar-btn fx-topbar-btn--primary"
        @click="openCreateDialog()"
      >
        <span aria-hidden="true">+</span>
        {{ t("currencies.topbar.addManual") }}
      </button>
    </Teleport>

    <div
      v-if="loading"
      class="fx-loading"
      :aria-label="t('currencies.loadingAria')"
    >
      <div class="fx-skeleton fx-skeleton--hero" />
      <div class="fx-skeleton fx-skeleton--grid" />
    </div>

    <div v-else-if="error" class="fx-error-card" role="alert">
      <div>
        <strong>{{ t("currencies.errors.loadTitle") }}</strong>
        <p>{{ error }}</p>
      </div>
      <button type="button" class="fx-btn-secondary" @click="loadRates(true)">
        {{ t("currencies.actions.retry") }}
      </button>
    </div>

    <template v-else>
      <div v-if="actionMessage" class="fx-banner" role="status">
        <span>{{ actionMessage }}</span>
        <button
          type="button"
          class="fx-banner-close"
          @click="actionMessage = ''"
        >
          {{ t("currencies.actions.dismiss") }}
        </button>
      </div>

      <!-- Context Bar: Workspace Base Currency + Deduplicated Quick Pair Selector -->
      <div class="fx-context-bar">
        <div class="fx-context-left">
          <span class="fx-base-pill">
            <span>{{ t("currencies.context.baseCurrency") }}</span>
            <strong>{{ baseCurrency }}</strong>
          </span>

          <div
            v-if="canonicalPairs.length"
            class="fx-pair-pills"
            role="tablist"
            :aria-label="t('currencies.rates.listTitle')"
          >
            <button
              v-for="pair in canonicalPairs"
              :key="pair.key"
              type="button"
              role="tab"
              class="fx-pair-pill"
              :class="{ 'is-active': activeCanonicalPair?.key === pair.key }"
              :aria-selected="activeCanonicalPair?.key === pair.key"
              @click="selectPairByKey(pair.key)"
            >
              <span>{{ pair.from }}/{{ pair.to }}</span>
              <span class="fx-pair-pill-rate">{{
                formatRate(pair.rate, 4)
              }}</span>
            </button>
          </div>
        </div>

        <div v-if="!hasTopbarTarget && canEdit" class="fx-hero-controls">
          <button
            type="button"
            class="fx-row-btn"
            :disabled="updatingYahoo"
            @click="fetchFromYahoo"
          >
            ↻
            {{
              updatingYahoo
                ? t("currencies.topbar.updating")
                : t("currencies.topbar.updateYahoo")
            }}
          </button>
          <button
            type="button"
            class="fx-btn-primary"
            @click="openCreateDialog()"
          >
            + {{ t("currencies.topbar.addManual") }}
          </button>
        </div>
      </div>

      <!-- 1. Hero Card: Active Currency Pair Rate + Market History Chart + 4 KPIs -->
      <article v-if="activeCanonicalPair" class="fx-card">
        <header class="fx-hero-top">
          <div class="fx-hero-identity">
            <div class="fx-hero-eyebrow-row">
              <span class="fx-hero-eyebrow">
                {{
                  t("currencies.hero.pairEyebrow", {
                    from: heroFrom,
                    to: heroTo,
                  })
                }}
                · {{ currencyName(heroFrom) }}
              </span>
              <span v-if="heroCurrentDate" class="fx-hero-chip">
                {{
                  heroHasMarketClose
                    ? t("currencies.hero.latestClose", {
                        date: formatShortDate(heroCurrentDate),
                      })
                    : t("currencies.hero.savedRate", {
                        date: formatShortDate(heroCurrentDate),
                      })
                }}
              </span>
            </div>

            <div class="fx-hero-value-line">
              <strong class="fx-hero-rate">
                {{ heroRateParts.main
                }}<span v-if="heroRateParts.tail" class="fx-hero-rate-tail">{{
                  heroRateParts.tail
                }}</span>
              </strong>
              <span class="fx-hero-rate-unit">{{ heroTo }}</span>
            </div>

            <div v-if="periodStats" class="fx-hero-delta-row">
              <span
                class="fx-delta-pill"
                :class="{
                  'is-positive': periodStats.changePct > 0.005,
                  'is-negative': periodStats.changePct < -0.005,
                }"
              >
                {{ formatPercent(periodStats.changePct) }}
              </span>
              <span class="fx-hero-span">
                {{ formatShortDate(periodStats.first.fecha) }} →
                {{ formatShortDate(periodStats.latest.fecha) }}
              </span>
            </div>
          </div>

          <div class="fx-hero-controls">
            <button
              type="button"
              class="fx-invert-btn"
              :aria-label="
                t('currencies.context.invertPairAria', {
                  from: heroFrom,
                  to: heroTo,
                })
              "
              @click="toggleInvertPair"
            >
              <span aria-hidden="true">⇄</span>
              {{ t("currencies.context.invertPair") }}
            </button>

            <div
              class="fx-segmented"
              role="group"
              :aria-label="t('currencies.chart.rangeAria')"
            >
              <button
                v-for="rangeOption in fxChartRanges"
                :key="rangeOption"
                type="button"
                :class="{ 'is-active': fxChartRange === rangeOption }"
                :aria-pressed="fxChartRange === rangeOption"
                @click="selectFxChartRange(rangeOption)"
              >
                {{
                  rangeOption === "custom"
                    ? t("currencies.chart.rangeCustom")
                    : t(`currencies.chart.range${rangeOption}`)
                }}
              </button>
            </div>
          </div>
        </header>

        <div class="fx-chart-body">
          <div v-if="fxChartLoading" class="fx-chart-state">
            {{ t("currencies.chart.loading") }}
          </div>
          <div v-else-if="fxChartError" class="fx-chart-state" role="alert">
            <strong>{{ t("currencies.chart.unavailable") }}</strong>
            <span>{{ fxChartError }}</span>
            <button type="button" class="fx-btn-secondary" @click="loadFxChart">
              {{ t("currencies.actions.retry") }}
            </button>
          </div>
          <CurrencyRateChart
            v-else-if="fxChart?.data.length"
            :points="fxChart.data"
            :from-currency="heroFrom"
            :to-currency="heroTo"
            :average-rate="periodStats?.average ?? null"
            :average-label="t('currencies.hero.average')"
            :change-label="t('currencies.hero.periodChange')"
          />
          <div v-else class="fx-chart-state">
            {{ t("currencies.chart.empty") }}
          </div>
        </div>

        <footer class="fx-hero-kpis">
          <div class="fx-kpi">
            <span class="fx-kpi-label">{{ t("currencies.hero.inverse") }}</span>
            <strong class="fx-kpi-value">
              {{
                heroCurrentRate && heroCurrentRate > 0
                  ? `${formatRate(1 / heroCurrentRate, 4)} ${heroFrom}`
                  : "—"
              }}
            </strong>
            <span class="fx-kpi-sub">
              {{
                t("currencies.hero.inverseMeta", {
                  from: heroFrom,
                  to: heroTo,
                })
              }}
            </span>
          </div>

          <div class="fx-kpi">
            <span class="fx-kpi-label">{{
              t("currencies.hero.periodLow")
            }}</span>
            <strong class="fx-kpi-value">
              {{
                periodStats
                  ? `${formatRate(periodStats.min.rate, 4)} ${heroTo}`
                  : "—"
              }}
            </strong>
            <span class="fx-kpi-sub">
              {{ periodStats ? formatShortDate(periodStats.min.fecha) : "—" }}
            </span>
          </div>

          <div class="fx-kpi">
            <span class="fx-kpi-label">{{
              t("currencies.hero.periodHigh")
            }}</span>
            <strong class="fx-kpi-value">
              {{
                periodStats
                  ? `${formatRate(periodStats.max.rate, 4)} ${heroTo}`
                  : "—"
              }}
            </strong>
            <span class="fx-kpi-sub">
              {{ periodStats ? formatShortDate(periodStats.max.fecha) : "—" }}
            </span>
          </div>

          <div class="fx-kpi">
            <span class="fx-kpi-label">{{ t("currencies.hero.average") }}</span>
            <strong class="fx-kpi-value">
              {{
                periodStats
                  ? `${formatRate(periodStats.average, 4)} ${heroTo}`
                  : "—"
              }}
            </strong>
            <template v-if="periodStats">
              <div class="fx-range-meter" aria-hidden="true">
                <span
                  class="fx-range-meter-fill"
                  :style="{ width: `${periodStats.rangePct}%` }"
                />
                <span
                  class="fx-range-meter-dot"
                  :style="{ left: `${periodStats.rangePct}%` }"
                />
              </div>
              <span class="fx-kpi-sub">
                {{
                  t("currencies.hero.rangePosition", {
                    percent: Math.round(periodStats.rangePct),
                  })
                }}
              </span>
            </template>
          </div>
        </footer>
      </article>

      <!-- 2. Interactive FX Desk: Converter + Multi-Currency Equivalents -->
      <div class="fx-desk-grid">
        <article class="fx-card">
          <header class="fx-card-head">
            <div>
              <h2 class="fx-card-title">
                {{ t("currencies.converter.title") }}
              </h2>
              <p class="fx-card-sub">
                {{
                  calcResult
                    ? t("currencies.converter.rateUsed", {
                        from: calcResult.from_currency,
                        rate: formatRate(calcResult.rate, 6),
                        to: calcResult.to_currency,
                      })
                    : t("currencies.converter.section")
                }}
              </p>
            </div>
            <span
              class="fx-status-pill"
              :class="{ 'is-historical': isHistoricalConverterDate }"
            >
              <i aria-hidden="true" />
              {{
                isHistoricalConverterDate
                  ? t("currencies.converter.historical", {
                      date: formatShortDate(calcDate),
                    })
                  : t("currencies.converter.live")
              }}
            </span>
          </header>

          <form class="fx-converter-body" @submit.prevent="runLiveConversion">
            <div
              class="fx-preset-row"
              role="group"
              :aria-label="t('currencies.converter.quickAmountsAria')"
            >
              <button
                v-for="preset in quickAmounts"
                :key="preset"
                type="button"
                class="fx-preset-btn"
                :class="{ 'is-active': calcAmount === preset }"
                @click="calcAmount = preset"
              >
                {{ new Intl.NumberFormat(locale).format(preset) }}
              </button>
            </div>

            <div class="fx-conv-box">
              <span class="fx-conv-label">{{
                t("currencies.converter.amount")
              }}</span>
              <input
                v-model.number="calcAmount"
                type="number"
                step="any"
                min="0"
                required
                class="fx-conv-input"
                :aria-label="t('currencies.converter.amount')"
              />
              <select
                v-model="calcFrom"
                class="fx-currency-select"
                :aria-label="t('currencies.converter.from')"
              >
                <option
                  v-for="code in availableCurrencies"
                  :key="`from-${code}`"
                  :value="code"
                >
                  {{ code }}
                </option>
              </select>
            </div>

            <div class="fx-swap-row">
              <button
                type="button"
                class="fx-swap-btn"
                :title="t('currencies.converter.swapCurrencies')"
                :aria-label="t('currencies.converter.swapCurrencies')"
                @click="swapConverterCurrencies"
              >
                ⇄
              </button>
              <span v-if="calcResult" class="fx-rate-caption">
                1 {{ calcResult.to_currency }} =
                {{
                  calcResult.rate > 0 ? formatRate(1 / calcResult.rate, 4) : "—"
                }}
                {{ calcResult.from_currency }}
              </span>
              <button
                v-if="calcResult && !calcLoading && !calcError"
                type="button"
                class="fx-copy-btn"
                @click="copyConvertedResult"
              >
                {{
                  copiedResult
                    ? t("currencies.converter.copied")
                    : t("currencies.converter.copy")
                }}
              </button>
            </div>

            <div class="fx-conv-box is-result">
              <span class="fx-conv-label">{{
                t("currencies.converter.result")
              }}</span>
              <div v-if="calcLoading" class="fx-conv-output is-muted">
                {{ t("currencies.converter.calculating") }}
              </div>
              <div v-else-if="calcError" class="fx-conv-output is-error">
                {{ calcError }}
              </div>
              <div v-else class="fx-conv-output">
                {{
                  calcResult
                    ? formatConvertedAmount(
                        calcResult.converted_amount,
                        calcResult.to_currency,
                      )
                    : "0,00"
                }}
              </div>
              <select
                v-model="calcTo"
                class="fx-currency-select"
                :aria-label="t('currencies.converter.to')"
              >
                <option
                  v-for="code in availableCurrencies"
                  :key="`to-${code}`"
                  :value="code"
                >
                  {{ code }}
                </option>
              </select>
            </div>

            <div class="fx-converter-foot">
              <div class="fx-date-field">
                <label>
                  <span>{{ t("currencies.converter.date") }}</span>
                  <input v-model="calcDate" type="date" required />
                </label>
                <button
                  v-if="isHistoricalConverterDate"
                  type="button"
                  class="fx-today-link"
                  @click="calcDate = todayIso"
                >
                  {{ t("currencies.converter.backToToday") }}
                </button>
              </div>
              <span
                v-if="calcResult"
                class="fx-source-badge"
                :class="{ 'is-manual': calcResult.source === 'manual' }"
              >
                {{
                  calcResult.source === "manual"
                    ? t("currencies.rates.sourceManual")
                    : t("currencies.rates.sourceYahoo")
                }}
              </span>
            </div>
          </form>
        </article>

        <article class="fx-card">
          <header class="fx-card-head">
            <div>
              <h2 class="fx-card-title">
                {{ t("currencies.converter.equivalentsTitle") }}
              </h2>
              <p class="fx-card-sub">
                {{
                  t("currencies.converter.equivalentsSubtitle", {
                    amount: new Intl.NumberFormat(locale).format(
                      Number(calcAmount) || 0,
                    ),
                    currency: calcFrom,
                  })
                }}
              </p>
            </div>
          </header>

          <div v-if="equivalentRows.length" class="fx-equiv-list">
            <button
              v-for="row in equivalentRows"
              :key="row.code"
              type="button"
              class="fx-equiv-row"
              :class="{ 'is-active': row.isActive }"
              @click="selectEquivalentRow(row)"
            >
              <span class="fx-code-badge">{{ row.code }}</span>
              <span class="fx-equiv-meta">
                <span class="fx-equiv-name">{{ row.name }}</span>
                <span class="fx-equiv-unit">
                  1 {{ calcFrom }} = {{ formatRate(row.unitRate, 4) }}
                  {{ row.code }}
                </span>
              </span>
              <strong class="fx-equiv-val">
                {{ formatConvertedAmount(row.converted, row.code) }}
                {{ row.code }}
              </strong>
            </button>
          </div>
          <div v-else class="fx-empty-inline">
            {{ t("currencies.converter.equivalentsEmpty") }}
          </div>
        </article>
      </div>

      <!-- 3. Portfolio FX Exposure Card (Option B) -->
      <article class="fx-card">
        <header class="fx-exposure-head">
          <div>
            <h2 class="fx-card-title">{{ t("currencies.exposure.title") }}</h2>
            <p class="fx-card-sub">{{ t("currencies.exposure.subtitle") }}</p>
          </div>

          <div
            v-if="exposure && exposure.total_value > 0"
            class="fx-exposure-summary"
          >
            <span class="fx-exposure-summary-label">
              {{ t("currencies.exposure.foreignExposure") }}
            </span>
            <strong class="fx-exposure-summary-val">
              <template v-if="exposure.foreign_value > 0">
                {{ formatPercent(exposure.foreign_share * 100, false) }} ·
                {{ n(exposure.foreign_value, "currency") }}
              </template>
              <template v-else>
                {{
                  t("currencies.exposure.allBase", {
                    currency: exposure.base_currency,
                  })
                }}
              </template>
            </strong>
          </div>
        </header>

        <div v-if="exposureError" class="fx-empty-inline">
          {{ t("currencies.exposure.error") }}
        </div>
        <template v-else-if="exposure && exposure.currencies.length">
          <div class="fx-exposure-strip-wrap">
            <div class="fx-exposure-strip" aria-hidden="true">
              <span
                v-for="row in exposure.currencies"
                :key="`seg-${row.currency}`"
                class="fx-exposure-seg"
                :style="{
                  flexGrow: Math.max(row.share, 0.008),
                  background: exposurePaletteByCode[row.currency],
                }"
              />
            </div>
          </div>

          <div class="fx-table-scroll">
            <table class="fx-table">
              <thead>
                <tr>
                  <th>{{ t("currencies.exposure.currencyCol") }}</th>
                  <th>{{ t("currencies.exposure.sourcesCol") }}</th>
                  <th class="is-num">
                    {{ t("currencies.exposure.weightCol") }}
                  </th>
                  <th class="is-num">
                    {{
                      t("currencies.exposure.valueCol", {
                        currency: exposure.base_currency,
                      })
                    }}
                  </th>
                  <th class="is-num">
                    {{ t("currencies.exposure.impactCol") }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="row in exposure.currencies"
                  :key="row.currency"
                  :class="{ 'is-clickable': !row.is_base }"
                  @click="selectExposureCurrency(row)"
                >
                  <td>
                    <div class="fx-curr-cell">
                      <span
                        class="fx-curr-dot"
                        :style="{
                          background: exposurePaletteByCode[row.currency],
                        }"
                        aria-hidden="true"
                      />
                      <div class="fx-curr-text">
                        <div class="fx-curr-head">
                          <strong class="fx-curr-code">{{
                            row.currency
                          }}</strong>
                          <span v-if="row.is_base" class="fx-base-tag">
                            {{ t("currencies.exposure.baseBadge") }}
                          </span>
                        </div>
                        <span class="fx-curr-name">{{
                          currencyName(row.currency)
                        }}</span>
                      </div>
                    </div>
                  </td>
                  <td>
                    <div class="fx-sources-list">
                      <span
                        v-for="src in row.sources"
                        :key="`${row.currency}-${src.source}`"
                        class="fx-source-chip"
                      >
                        {{ t(`currencies.exposure.sources.${src.source}`) }}
                        ({{ src.count }})
                      </span>
                    </div>
                  </td>
                  <td class="is-num">
                    <span class="fx-weight-cell">
                      <span class="fx-weight-bar" aria-hidden="true">
                        <i
                          :style="{
                            width: `${Math.max(row.share * 100, 2)}%`,
                            background: exposurePaletteByCode[row.currency],
                          }"
                        />
                      </span>
                      <span class="fx-mono">
                        {{ formatPercent(row.share * 100, false) }}
                      </span>
                    </span>
                  </td>
                  <td class="is-num fx-strong-mono">
                    {{ n(row.value, "currency") }}
                  </td>
                  <td class="is-num">
                    <span v-if="row.is_base" class="fx-muted">
                      {{ t("currencies.exposure.noFxRisk") }}
                    </span>
                    <span v-else class="fx-mono">
                      ±{{ n(row.impact_5pct, "currency") }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
        <div v-else class="fx-empty-state">
          <strong>{{ t("currencies.exposure.emptyTitle") }}</strong>
          <p>{{ t("currencies.exposure.emptyHint") }}</p>
        </div>
      </article>

      <!-- 4. Bottom Tabbed Ledger: Quotes vs. Manual Overrides -->
      <article class="fx-card">
        <div class="fx-tabs-bar">
          <div class="fx-tabs-nav" role="tablist">
            <button
              type="button"
              role="tab"
              class="fx-tab-btn"
              :class="{ 'is-active': activeTab === 'quotes' }"
              :aria-selected="activeTab === 'quotes'"
              @click="activeTab = 'quotes'"
            >
              <span>{{ t("currencies.tabs.quotes") }}</span>
              <span class="fx-tab-count">{{ canonicalPairs.length }}</span>
            </button>
            <button
              type="button"
              role="tab"
              class="fx-tab-btn"
              :class="{ 'is-active': activeTab === 'manual' }"
              :aria-selected="activeTab === 'manual'"
              @click="activeTab = 'manual'"
            >
              <span>{{ t("currencies.tabs.manualOverrides") }}</span>
              <span class="fx-tab-count">{{ workspaceOverrides.length }}</span>
            </button>
          </div>
        </div>

        <!-- Tab 1: Deduplicated Active Pairs -->
        <template v-if="activeTab === 'quotes'">
          <div v-if="canonicalPairs.length" class="fx-table-scroll">
            <table class="fx-table">
              <thead>
                <tr>
                  <th>{{ t("currencies.rates.pair") }}</th>
                  <th class="is-num">{{ t("currencies.rates.rate") }}</th>
                  <th class="is-num">{{ t("currencies.rates.inverse") }}</th>
                  <th>{{ t("currencies.rates.date") }}</th>
                  <th>{{ t("currencies.rates.source") }}</th>
                  <th v-if="canEdit" class="is-num">
                    {{ t("currencies.rates.actions") }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="pair in canonicalPairs"
                  :key="pair.key"
                  class="is-clickable"
                  :class="{
                    'is-selected': activeCanonicalPair?.key === pair.key,
                  }"
                  @click="selectPairByKey(pair.key)"
                >
                  <td>
                    <div class="fx-curr-text">
                      <strong class="fx-curr-code">
                        {{ pair.from }} / {{ pair.to }}
                      </strong>
                      <span class="fx-curr-name">{{
                        currencyName(pair.from)
                      }}</span>
                    </div>
                  </td>
                  <td class="is-num fx-strong-mono">
                    {{ formatRate(pair.rate, 6) }}
                  </td>
                  <td class="is-num fx-mono fx-muted">
                    {{ formatRate(pair.inverse, 6) }}
                  </td>
                  <td>
                    <div class="fx-curr-head">
                      <span class="fx-mono">{{
                        formatNumericDate(pair.rateDate)
                      }}</span>
                      <span
                        class="fx-fresh-pill"
                        :class="pair.isStale ? 'is-stale' : 'is-fresh'"
                      >
                        {{
                          pair.isStale
                            ? t("currencies.rates.stale", {
                                days: pair.ageDays,
                              })
                            : t("currencies.rates.fresh")
                        }}
                      </span>
                    </div>
                  </td>
                  <td>
                    <span
                      class="fx-source-badge"
                      :class="{ 'is-manual': pair.scope === 'workspace' }"
                    >
                      {{
                        pair.scope === "workspace"
                          ? t("currencies.rates.sourceManual")
                          : t("currencies.rates.sourceYahoo")
                      }}
                    </span>
                  </td>
                  <td v-if="canEdit" class="is-num" @click.stop>
                    <button
                      type="button"
                      class="fx-row-btn"
                      @click="
                        openCreateDialog({
                          from: pair.from,
                          to: pair.to,
                          rate: pair.rate,
                        })
                      "
                    >
                      {{ t("currencies.rates.setManual") }}
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="fx-empty-state">
            <strong>{{ t("currencies.rates.noRates") }}</strong>
            <p>{{ t("currencies.rates.noRatesHint") }}</p>
          </div>
        </template>

        <!-- Tab 2: Manual Workspace Overrides -->
        <template v-else>
          <div v-if="workspaceOverrides.length" class="fx-table-scroll">
            <table class="fx-table">
              <thead>
                <tr>
                  <th>{{ t("currencies.rates.pair") }}</th>
                  <th>{{ t("currencies.rates.date") }}</th>
                  <th class="is-num">{{ t("currencies.rates.rate") }}</th>
                  <th class="is-num">{{ t("currencies.rates.inverse") }}</th>
                  <th v-if="canEdit" class="is-num">
                    {{ t("currencies.rates.actions") }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in workspaceOverrides" :key="item.id">
                  <td>
                    <strong class="fx-curr-code">
                      {{ item.quote_currency }} / {{ item.base_currency }}
                    </strong>
                  </td>
                  <td class="fx-mono">
                    {{ formatNumericDate(item.rate_date) }}
                  </td>
                  <td class="is-num fx-strong-mono">
                    {{ formatRate(item.rate, 6) }}
                  </td>
                  <td class="is-num fx-mono fx-muted">
                    {{ item.rate > 0 ? formatRate(1 / item.rate, 6) : "—" }}
                  </td>
                  <td v-if="canEdit" class="is-num">
                    <div class="fx-row-actions">
                      <button
                        type="button"
                        class="fx-row-btn"
                        @click="openEditDialog(item)"
                      >
                        {{ t("currencies.rates.edit") }}
                      </button>
                      <button
                        type="button"
                        class="fx-row-btn fx-row-btn--danger"
                        @click="openDeleteDialog(item)"
                      >
                        {{ t("currencies.rates.delete") }}
                      </button>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="fx-empty-state">
            <strong>{{ t("currencies.rates.noOverridesTitle") }}</strong>
            <p>{{ t("currencies.rates.noOverridesHint") }}</p>
            <button
              v-if="canEdit"
              type="button"
              class="fx-btn-primary"
              @click="openCreateDialog()"
            >
              + {{ t("currencies.topbar.addManual") }}
            </button>
          </div>
        </template>
      </article>
    </template>

    <!-- Custom Date Range Dialog -->
    <dialog
      ref="fxCalendarDialog"
      class="fx-dialog"
      aria-labelledby="fx-calendar-title"
      @cancel.prevent="closeFxCalendar"
    >
      <form class="fx-dialog-form" @submit.prevent="applyFxCustomRange">
        <header class="fx-dialog-head">
          <p class="fx-dialog-eyebrow">
            {{ t("currencies.chart.customPeriod") }}
          </p>
          <h2 id="fx-calendar-title">
            {{ t("currencies.chart.selectDates") }}
          </h2>
        </header>
        <div class="fx-dialog-body">
          <div class="fx-dialog-row-2">
            <label class="fx-field">
              <span>{{ t("currencies.chart.fromDate") }}</span>
              <input
                v-model="fxDraftStart"
                type="date"
                :max="fxDraftEnd"
                required
              />
            </label>
            <label class="fx-field">
              <span>{{ t("currencies.chart.toDate") }}</span>
              <input
                v-model="fxDraftEnd"
                type="date"
                :min="fxDraftStart"
                required
              />
            </label>
          </div>
        </div>
        <footer class="fx-dialog-foot">
          <button
            type="button"
            class="fx-btn-secondary"
            @click="closeFxCalendar"
          >
            {{ t("currencies.chart.cancel") }}
          </button>
          <button
            type="submit"
            class="fx-btn-primary"
            :disabled="!fxCustomRangeValid"
          >
            {{ t("currencies.chart.applyPeriod") }}
          </button>
        </footer>
      </form>
    </dialog>

    <!-- Create / Edit Manual Rate Dialog -->
    <dialog
      ref="rateDialog"
      class="fx-dialog"
      aria-labelledby="fx-rate-dialog-title"
      @cancel.prevent="closeRateDialog"
    >
      <form class="fx-dialog-form" @submit.prevent="saveRate">
        <header class="fx-dialog-head">
          <p class="fx-dialog-eyebrow">{{ t("currencies.rates.section") }}</p>
          <h2 id="fx-rate-dialog-title">
            {{
              dialogMode === "edit"
                ? t("currencies.dialog.editTitle")
                : t("currencies.dialog.addTitle")
            }}
          </h2>
        </header>

        <div class="fx-dialog-body">
          <div class="fx-dialog-row-2">
            <label class="fx-field">
              <span>{{ t("currencies.dialog.quoteCurrency") }}</span>
              <input
                v-model="formQuoteCurrency"
                maxlength="3"
                minlength="3"
                pattern="[A-Za-z]{3}"
                required
              />
            </label>
            <label class="fx-field">
              <span>{{ t("currencies.dialog.baseCurrency") }}</span>
              <input
                v-model="formBaseCurrency"
                maxlength="3"
                minlength="3"
                pattern="[A-Za-z]{3}"
                required
              />
            </label>
          </div>

          <div class="fx-dialog-row-2">
            <label class="fx-field">
              <span>{{ t("currencies.dialog.rate") }}</span>
              <input
                v-model.number="formRate"
                type="number"
                step="any"
                min="0.000001"
                required
              />
            </label>
            <label class="fx-field">
              <span>{{ t("currencies.dialog.date") }}</span>
              <input v-model="formRateDate" type="date" required />
            </label>
          </div>

          <p v-if="dialogError" class="fx-dialog-error" role="alert">
            {{ dialogError }}
          </p>
        </div>

        <footer class="fx-dialog-foot">
          <button
            type="button"
            class="fx-btn-secondary"
            :disabled="dialogBusy"
            @click="closeRateDialog"
          >
            {{ t("currencies.dialog.cancel") }}
          </button>
          <button type="submit" class="fx-btn-primary" :disabled="dialogBusy">
            {{
              dialogBusy
                ? t("currencies.dialog.saving")
                : t("currencies.dialog.save")
            }}
          </button>
        </footer>
      </form>
    </dialog>

    <!-- Delete Manual Rate Dialog -->
    <dialog
      ref="deleteDialog"
      class="fx-dialog"
      aria-labelledby="fx-delete-dialog-title"
      @cancel.prevent="closeDeleteDialog"
    >
      <div class="fx-dialog-form">
        <header class="fx-dialog-head">
          <p class="fx-dialog-eyebrow">{{ t("currencies.rates.section") }}</p>
          <h2 id="fx-delete-dialog-title">
            {{ t("currencies.deleteDialog.title") }}
          </h2>
        </header>
        <div class="fx-dialog-body">
          <p v-if="targetDeleteRate" class="fx-dialog-copy">
            {{
              t("currencies.deleteDialog.confirmText", {
                pair: `${targetDeleteRate.quote_currency}/${targetDeleteRate.base_currency}`,
                date: formatNumericDate(targetDeleteRate.rate_date),
              })
            }}
          </p>
          <p v-if="deleteError" class="fx-dialog-error" role="alert">
            {{ deleteError }}
          </p>
        </div>
        <footer class="fx-dialog-foot">
          <button
            type="button"
            class="fx-btn-secondary"
            :disabled="deleteBusy"
            @click="closeDeleteDialog"
          >
            {{ t("currencies.deleteDialog.cancel") }}
          </button>
          <button
            type="button"
            class="fx-btn-danger"
            :disabled="deleteBusy"
            @click="confirmDeleteRate"
          >
            {{
              deleteBusy
                ? t("currencies.deleteDialog.deleting")
                : t("currencies.deleteDialog.delete")
            }}
          </button>
        </footer>
      </div>
    </dialog>
  </section>
</template>
