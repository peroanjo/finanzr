<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { api, json } from "../api/client";
import AccountMonthlyBars, {
  type AccountMonthlySeries,
} from "../components/accounts/AccountMonthlyBars.vue";
import AccountTrajectoryChart, {
  type AccountCapitalBreakdown,
  type AccountTrajectorySeries,
} from "../components/accounts/AccountTrajectoryChart.vue";
import {
  formatMonthLong,
  formatMonthShort,
  splitCurrencyParts,
} from "../components/overview/overviewPalette";
import { useAccountWorkspaceTags } from "../composables/useAccountWorkspaceTags";
import { registerMessages, reportingCurrency } from "../i18n";
import { balanceChartMessages } from "../i18n/balanceChartMessages";
import { investmentBalancesMessages } from "../i18n/investmentBalancesMessages";
import type { InvestmentAccount, InvestmentSnapshot } from "../types/api";

registerMessages(investmentBalancesMessages);
registerMessages(balanceChartMessages);

type Range = "6m" | "12m" | "24m" | "all";
type ChartMode = "total" | "accounts" | "breakdown";

const sortColumns = [
  { key: "name", label: "common.account" },
  { key: "owner", label: "savings.accounts.columnOwner" },
  { key: "status", label: "investmentBalances.accounts.status" },
  { key: "balance", label: "investmentBalances.accounts.latestBalance" },
] as const;

type SortKey = (typeof sortColumns)[number]["key"];

const { t, n, d, locale } = useI18n();

const palette = [
  "var(--ba-c2)",
  "var(--ba-c4)",
  "var(--ba-c3)",
  "var(--ba-c6)",
  "var(--ba-c5)",
  "var(--ba-c1)",
];

const ranges = computed<Array<{ key: Range; label: string; months?: number }>>(
  () => [
    { key: "6m", label: t("investmentBalances.ranges.sixMonths"), months: 6 },
    { key: "12m", label: t("investmentBalances.ranges.oneYear"), months: 12 },
    { key: "24m", label: t("investmentBalances.ranges.twoYears"), months: 24 },
    { key: "all", label: t("investmentBalances.ranges.all") },
  ],
);

const accounts = ref<InvestmentAccount[]>([]);
const history = ref<InvestmentSnapshot[]>([]);
const loading = ref(true);
const error = ref("");
const range = ref<Range>("12m");
const chartMode = ref<ChartMode>("total");
const hoveredTrajectoryIndex = ref<number | null>(null);
const hoveredAccountId = ref<string | null>(null);
const historyAccount = ref("all");
const expandedAccount = ref<string | null>(null);
const selectedPnlMonth = ref<string | null>(null);
const previewPnlIndex = ref<number | null>(null);
const hiddenPnlAccounts = ref(new Set<string>());
const accountSort = ref<{
  key: SortKey;
  direction: "ascending" | "descending";
}>({
  key: "name",
  direction: "ascending",
});

const accountDialog = ref<HTMLDialogElement>();
const closeDialog = ref<HTMLDialogElement>();
const accountMode = ref<"create" | "edit">("create");
const editingAccountId = ref<string | null>(null);
const accountName = ref("");
const accountPlatform = ref("");
const accountType = ref("Cartera gestionada");
const accountCurrency = ref("EUR");
const accountBusy = ref(false);
const accountError = ref("");
const accountDeleteArmed = ref(false);

const closeMode = ref<"create" | "edit">("create");
const closeOriginal = ref<{ accountId: string; date: string } | null>(null);
const closeAccountId = ref("");
const closeMonth = ref(new Date().toISOString().slice(0, 7));
const closeValue = ref("");
const closeContribution = ref("");
const closePnl = ref("");
const closeBusy = ref(false);
const closeError = ref("");
const closeDeleteArmed = ref(false);

const months = computed(() =>
  [...new Set(history.value.map((item) => item.date.slice(0, 7)))].sort(),
);

const visibleMonths = computed(() => {
  const amount = ranges.value.find((item) => item.key === range.value)?.months;
  return amount ? months.value.slice(-amount) : months.value;
});

watch(visibleMonths, () => {
  hoveredTrajectoryIndex.value = null;
  previewPnlIndex.value = null;
});

const latestMonth = computed(() => months.value.at(-1) ?? "");

function accountTypeLabel(value: string) {
  const labels: Record<string, string> = {
    "Cartera gestionada": t("investmentBalances.accountTypes.managedPortfolio"),
    "Managed portfolio": t("investmentBalances.accountTypes.managedPortfolio"),
    "Plan de pensiones": t("investmentBalances.accountTypes.pensionPlan"),
    "Pension plan": t("investmentBalances.accountTypes.pensionPlan"),
  };
  return labels[value] ?? value;
}

const workspaceTags = useAccountWorkspaceTags(accounts);

const rows = computed(() =>
  accounts.value.map((account, index) => {
    const snapshots = history.value
      .filter((item) => item.account_id === account.id)
      .sort((a, b) => a.date.localeCompare(b.date));
    const latest = snapshots.at(-1) ?? null;
    const previous = snapshots.at(-2) ?? null;
    const returnBase = previous
      ? previous.value + Math.max(latest?.contribution ?? 0, 0)
      : 0;
    const ownerTag = workspaceTags.value.get(account.workspace_id);
    return {
      account,
      color: palette[index % palette.length],
      snapshots,
      latest,
      previous,
      value: latest?.value ?? 0,
      contribution: latest?.contribution ?? 0,
      pnl: latest?.interest ?? 0,
      returnRate: returnBase ? (latest?.interest ?? 0) / returnBase : 0,
      ownerTag,
      ownerName:
        account.workspace_name ||
        (ownerTag
          ? t("savings.accounts.numberedOwner", { number: ownerTag.number })
          : t("savings.accounts.unnamedOwner")),
      pnlTotal: snapshots.reduce((sum, snapshot) => sum + snapshot.interest, 0),
      upToDate: latest?.date.slice(0, 7) === latestMonth.value,
    };
  }),
);

const accountCollator = computed(
  () => new Intl.Collator(locale.value, { numeric: true, sensitivity: "base" }),
);

const sortedAccountRows = computed(() => {
  const { key, direction } = accountSort.value;
  const compare = accountCollator.value.compare;
  const sign = direction === "ascending" ? 1 : -1;
  return [...rows.value].sort((a, b) => {
    let result: number;
    switch (key) {
      case "name":
        result = compare(a.account.name, b.account.name);
        break;
      case "owner":
        result = compare(a.ownerName, b.ownerName);
        break;
      case "status":
        result = Number(a.upToDate) - Number(b.upToDate);
        break;
      case "balance":
        if (Boolean(a.latest) !== Boolean(b.latest)) return a.latest ? -1 : 1;
        result = a.value - b.value;
        break;
    }
    return sign * result || compare(a.account.name, b.account.name);
  });
});

function sortAccounts(key: SortKey) {
  const current = accountSort.value;
  const direction =
    current.key === key
      ? current.direction === "ascending"
        ? "descending"
        : "ascending"
      : key === "balance"
        ? "descending"
        : "ascending";
  accountSort.value = { key, direction };
}

const totalValue = computed(() =>
  rows.value.reduce((sum, item) => sum + item.value, 0),
);

const distributionSegments = computed(() =>
  totalValue.value > 0
    ? [...rows.value]
        .filter((item) => item.value > 0)
        .sort((a, b) => b.value - a.value)
        .map((item) => ({
          id: item.account.id,
          name: item.account.name,
          color: item.color,
          share: item.value / totalValue.value,
        }))
    : [],
);

function accountShare(value: number) {
  return totalValue.value > 0 ? Math.max(value, 0) / totalValue.value : 0;
}

function valueAt(snapshots: InvestmentSnapshot[], month: string) {
  return (
    [...snapshots].reverse().find((item) => item.date.slice(0, 7) <= month)
      ?.value ?? 0
  );
}

function monthValue(month: string) {
  return rows.value.reduce(
    (sum, row) => sum + valueAt(row.snapshots, month),
    0,
  );
}

const monthlyValues = computed(() => visibleMonths.value.map(monthValue));

const monthContribution = computed(() =>
  rows.value
    .filter((item) => item.latest?.date.slice(0, 7) === latestMonth.value)
    .reduce((sum, item) => sum + item.contribution, 0),
);
const monthPnl = computed(() =>
  rows.value
    .filter((item) => item.latest?.date.slice(0, 7) === latestMonth.value)
    .reduce((sum, item) => sum + item.pnl, 0),
);
const previousCapital = computed(() =>
  rows.value.reduce((sum, item) => sum + (item.previous?.value ?? 0), 0),
);
const monthReturn = computed(() => {
  const base = previousCapital.value + Math.max(monthContribution.value, 0);
  return base ? monthPnl.value / base : 0;
});
const periodContributions = computed(() =>
  history.value
    .filter((item) => visibleMonths.value.includes(item.date.slice(0, 7)))
    .reduce((sum, item) => sum + item.contribution, 0),
);
const periodPnl = computed(() =>
  history.value
    .filter((item) => visibleMonths.value.includes(item.date.slice(0, 7)))
    .reduce((sum, item) => sum + item.interest, 0),
);
const accumulatedPnl = computed(() =>
  history.value.reduce((sum, item) => sum + item.interest, 0),
);
const pendingAccounts = computed(
  () => rows.value.filter((item) => !item.upToDate).length,
);
const upToDateCount = computed(() => rows.value.length - pendingAccounts.value);

const chartLabels = computed(() =>
  visibleMonths.value.map((month) => formatMonthShort(month, locale.value)),
);
const activeRangeLabel = computed(
  () => ranges.value.find((item) => item.key === range.value)?.label ?? "",
);
const periodDates = computed(() =>
  visibleMonths.value.length
    ? `${formatMonthShort(visibleMonths.value[0], locale.value)} – ${formatMonthShort(visibleMonths.value.at(-1)!, locale.value)}`
    : "",
);

const startValue = computed(() => monthlyValues.value[0] ?? 0);
const periodChange = computed(() =>
  visibleMonths.value.length > 1 ? totalValue.value - startValue.value : 0,
);
const periodChangePercent = computed(() =>
  visibleMonths.value.length > 1 && startValue.value
    ? periodChange.value / Math.abs(startValue.value)
    : null,
);

const displayedValue = computed(() => {
  const idx = hoveredTrajectoryIndex.value;
  if (idx !== null && monthlyValues.value[idx] !== undefined) {
    return monthlyValues.value[idx];
  }
  return totalValue.value;
});

const displayedValueParts = computed(() =>
  splitCurrencyParts(
    displayedValue.value,
    locale.value,
    reportingCurrency.value,
  ),
);

const displayedDateLabel = computed(() => {
  const idx = hoveredTrajectoryIndex.value;
  if (idx !== null && visibleMonths.value[idx]) {
    return formatMonthLong(visibleMonths.value[idx], locale.value);
  }
  if (!latestMonth.value) return "";
  return t("investmentBalances.hero.latestClose", {
    month: formatMonthShort(latestMonth.value, locale.value),
  });
});

const displayedDelta = computed(() => {
  const idx = hoveredTrajectoryIndex.value;
  if (idx !== null && monthlyValues.value[idx] !== undefined) {
    if (idx === 0) return { amount: 0, percent: null, isStart: true };
    const delta = monthlyValues.value[idx] - startValue.value;
    const pct = startValue.value ? delta / Math.abs(startValue.value) : null;
    return { amount: delta, percent: pct, isStart: false };
  }
  return {
    amount: periodChange.value,
    percent: periodChangePercent.value,
    isStart: false,
  };
});

const valueSeries = computed<AccountTrajectorySeries[]>(() =>
  rows.value.map((item) => ({
    key: item.account.id,
    label: item.account.name,
    color: item.color,
    values: visibleMonths.value.map((month) => valueAt(item.snapshots, month)),
  })),
);

function monthCumulativePnl(month: string) {
  if (!month) return 0;
  return history.value
    .filter((item) => item.date.slice(0, 7) <= month)
    .reduce((sum, item) => sum + item.interest, 0);
}

const valueBreakdown = computed<AccountCapitalBreakdown | null>(() => {
  if (chartMode.value !== "breakdown") return null;
  const gainValues = visibleMonths.value.map(monthCumulativePnl);
  const capitalValues = visibleMonths.value.map(
    (month, index) => monthValue(month) - gainValues[index],
  );
  return {
    capitalLabel: t("shared.balanceChartMode.contributedCapital"),
    capitalColor: "var(--ba-c2)",
    capitalValues,
    gainLabel: t("shared.balanceChartMode.accumulatedPnl"),
    gainColor: "var(--fz-accent)",
    lossColor: "var(--fz-negative)",
    gainValues,
  };
});

const pnlSeries = computed<AccountMonthlySeries[]>(() =>
  rows.value
    .filter((item) => item.latest)
    .map((item) => ({
      key: item.account.id,
      label: item.account.name,
      color: item.color,
      values: visibleMonths.value.map((month) =>
        item.snapshots
          .filter((snapshot) => snapshot.date.startsWith(month))
          .reduce((sum, snapshot) => sum + snapshot.interest, 0),
      ),
    })),
);

const visiblePnlSeries = computed(() =>
  pnlSeries.value.filter(({ key }) => !hiddenPnlAccounts.value.has(key)),
);

const monthlyPnl = computed(() =>
  visibleMonths.value.map((_, index) =>
    visiblePnlSeries.value.reduce(
      (sum, series) => sum + series.values[index],
      0,
    ),
  ),
);

const chartPnlTotal = computed(() =>
  monthlyPnl.value.reduce((sum, value) => sum + value, 0),
);

const selectedPnlIndex = computed(() => {
  const index = visibleMonths.value.indexOf(selectedPnlMonth.value ?? "");
  return index === -1 ? Math.max(0, visibleMonths.value.length - 1) : index;
});

const activePnlIndex = computed(() =>
  previewPnlIndex.value !== null
    ? previewPnlIndex.value
    : selectedPnlIndex.value,
);

const activePnlMonthLabel = computed(() => {
  const month = visibleMonths.value[activePnlIndex.value];
  return month ? formatMonthLong(month, locale.value) : "";
});

const activePnlMonthAmount = computed(
  () => monthlyPnl.value[activePnlIndex.value] ?? 0,
);

function togglePnlAccount(id: string) {
  const next = new Set(hiddenPnlAccounts.value);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  hiddenPnlAccounts.value = next;
}

const displayedHistory = computed(() =>
  [...history.value]
    .filter(
      (item) =>
        historyAccount.value === "all" ||
        item.account_id === historyAccount.value,
    )
    .sort((a, b) => b.date.localeCompare(a.date)),
);

const projectedPnl = computed(() => {
  if (closePnl.value !== "") return Number(closePnl.value);
  const account = rows.value.find(
    (item) => item.account.id === closeAccountId.value,
  );
  const closingDate = monthEndDate(closeMonth.value);
  const previous = account?.snapshots
    .filter((item) => item.date < closingDate)
    .at(-1);
  return (
    Number(closeValue.value || 0) -
    (previous?.value ?? 0) -
    Number(closeContribution.value || 0)
  );
});

const money = (value: number) => n(value, "currency");
const percentage = (value: number) => n(value, "percent");
const signedMoney = (value: number) =>
  `${value >= 0 ? "+" : "−"}${money(Math.abs(value))}`;
const signedPercent = (value: number) =>
  `${value >= 0 ? "+" : "−"}${percentage(Math.abs(value))}`;

function monthEndDate(monthValue: string) {
  const [year, month] = monthValue.split("-").map(Number);
  return `${year}-${String(month).padStart(2, "0")}-${String(new Date(year, month, 0).getDate()).padStart(2, "0")}`;
}

function displayDate(value: string) {
  const [year, month, day] = value.slice(0, 10).split("-");
  return year && month && day
    ? d(new Date(Number(year), Number(month) - 1, Number(day)), "short")
    : "—";
}

function accountNameFor(id: string) {
  return (
    accounts.value.find((item) => item.id === id)?.name ??
    t("investmentBalances.accountFallback", { id })
  );
}

function accountColor(id: string) {
  return rows.value.find((item) => item.account.id === id)?.color ?? palette[0];
}

function openAccountCreate() {
  accountMode.value = "create";
  editingAccountId.value = null;
  accountName.value = "";
  accountPlatform.value = "";
  accountType.value = "Cartera gestionada";
  accountCurrency.value = "EUR";
  accountError.value = "";
  accountDeleteArmed.value = false;
  accountDialog.value?.showModal();
}

function openAccountEdit(account: InvestmentAccount) {
  accountMode.value = "edit";
  editingAccountId.value = account.id;
  accountName.value = account.name;
  accountPlatform.value = account.platform;
  accountType.value = account.type;
  accountCurrency.value = account.currency || "EUR";
  accountError.value = "";
  accountDeleteArmed.value = false;
  accountDialog.value?.showModal();
}

async function saveAccount() {
  accountBusy.value = true;
  accountError.value = "";
  try {
    const path =
      editingAccountId.value === null
        ? "/investments/accounts"
        : `/investments/accounts/${editingAccountId.value}`;
    await api(
      path,
      json(editingAccountId.value === null ? "POST" : "PUT", {
        name: accountName.value,
        platform: accountPlatform.value,
        type: accountType.value,
        currency: accountCurrency.value.trim().toUpperCase(),
      }),
    );
    accountDialog.value?.close();
    await load();
  } catch (reason) {
    accountError.value =
      reason instanceof Error
        ? reason.message
        : t("investmentBalances.errors.saveAccount");
  } finally {
    accountBusy.value = false;
  }
}

async function removeAccount() {
  if (!accountDeleteArmed.value) {
    accountDeleteArmed.value = true;
    return;
  }
  if (editingAccountId.value === null) return;
  accountBusy.value = true;
  try {
    await api(`/investments/accounts/${editingAccountId.value}`, {
      method: "DELETE",
    });
    accountDialog.value?.close();
    await load();
  } catch (reason) {
    accountError.value =
      reason instanceof Error
        ? reason.message
        : t("investmentBalances.errors.deleteAccount");
  } finally {
    accountBusy.value = false;
  }
}

function openCloseCreate(accountId?: string) {
  closeMode.value = "create";
  closeOriginal.value = null;
  closeAccountId.value = String(accountId ?? accounts.value[0]?.id ?? "");
  closeMonth.value = new Date().toISOString().slice(0, 7);
  const account = rows.value.find(
    (item) => item.account.id === closeAccountId.value,
  );
  closeValue.value = account?.latest
    ? String(account.latest.value_original ?? account.latest.value)
    : "";
  closeContribution.value = "";
  closePnl.value = "";
  closeError.value = "";
  closeDeleteArmed.value = false;
  closeDialog.value?.showModal();
}

function seedCloseFromAccount() {
  if (closeMode.value !== "create") return;
  const account = rows.value.find(
    (item) => item.account.id === closeAccountId.value,
  );
  closeValue.value = account?.latest
    ? String(account.latest.value_original ?? account.latest.value)
    : "";
  closeContribution.value = "";
  closePnl.value = "";
}

function openCloseEdit(item: InvestmentSnapshot) {
  closeMode.value = "edit";
  closeOriginal.value = { accountId: item.account_id, date: item.date };
  closeAccountId.value = item.account_id;
  closeMonth.value = item.date.slice(0, 7);
  closeValue.value = String(item.value_original ?? item.value);
  closeContribution.value = item.contribution_original
    ? String(item.contribution_original)
    : "";
  closePnl.value = String(item.interest_original ?? item.interest);
  closeError.value = "";
  closeDeleteArmed.value = false;
  closeDialog.value?.showModal();
}

async function saveClose() {
  closeBusy.value = true;
  closeError.value = "";
  try {
    const date = monthEndDate(closeMonth.value);
    const accountId = closeAccountId.value;
    const payload: Record<string, number | string> = {
      date,
      account_id: accountId,
      value: Number(closeValue.value),
      contribution: Number(closeContribution.value || 0),
    };
    if (closePnl.value !== "") payload.interest = Number(closePnl.value);
    await api("/investments/history", json("POST", payload));
    if (
      closeOriginal.value &&
      (closeOriginal.value.accountId !== accountId ||
        closeOriginal.value.date !== date)
    ) {
      await api(
        `/investments/history/${closeOriginal.value.accountId}/${closeOriginal.value.date}`,
        { method: "DELETE" },
      );
    }
    closeDialog.value?.close();
    await load();
  } catch (reason) {
    closeError.value =
      reason instanceof Error
        ? reason.message
        : t("investmentBalances.errors.saveClose");
  } finally {
    closeBusy.value = false;
  }
}

async function removeClose() {
  if (!closeDeleteArmed.value) {
    closeDeleteArmed.value = true;
    return;
  }
  if (!closeOriginal.value) return;
  closeBusy.value = true;
  try {
    await api(
      `/investments/history/${closeOriginal.value.accountId}/${closeOriginal.value.date}`,
      { method: "DELETE" },
    );
    closeDialog.value?.close();
    await load();
  } catch (reason) {
    closeError.value =
      reason instanceof Error
        ? reason.message
        : t("investmentBalances.errors.deleteClose");
  } finally {
    closeBusy.value = false;
  }
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    [accounts.value, history.value] = await Promise.all([
      api<InvestmentAccount[]>("/investments/accounts"),
      api<InvestmentSnapshot[]>("/investments/history"),
    ]);
  } catch (reason) {
    error.value =
      reason instanceof Error
        ? reason.message
        : t("investmentBalances.errors.load");
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>

<template>
  <section class="ba-shell" aria-live="polite">
    <div
      v-if="loading"
      class="ba-loading"
      :aria-label="t('investmentBalances.loading')"
    >
      <div class="ba-skeleton ba-skeleton-hero" />
      <div class="ba-skeleton ba-skeleton-table" />
      <div class="ba-skeleton-row">
        <div class="ba-skeleton ba-skeleton-card" />
        <div class="ba-skeleton ba-skeleton-card" />
      </div>
    </div>

    <article v-else-if="error" class="ba-error" role="alert">
      <span class="ba-error-mark" aria-hidden="true">!</span>
      <div>
        <strong>{{ t("investmentBalances.errors.title") }}</strong>
        <p>{{ error }}</p>
      </div>
      <button type="button" @click="load">{{ t("common.retry") }}</button>
    </article>

    <template v-else>
      <Teleport to="#app-topbar-page-actions">
        <div class="ba-topbar-actions">
          <button type="button" @click="openAccountCreate">
            + {{ t("investmentBalances.actions.newAccount") }}
          </button>
          <button
            class="primary"
            type="button"
            :disabled="!accounts.length"
            @click="openCloseCreate()"
          >
            + {{ t("investmentBalances.actions.registerClose") }}
          </button>
        </div>
      </Teleport>

      <!-- Top command bar -->
      <div class="ba-toolbar">
        <span class="ba-status-pill">
          <i
            class="ba-status-dot"
            :class="{ 'is-warn': pendingAccounts > 0 }"
            aria-hidden="true"
          />
          {{
            t("investmentBalances.accounts.pendingCount", {
              count: pendingAccounts,
            })
          }}
        </span>

        <div
          class="ba-period-group"
          role="group"
          :aria-label="t('overview.periodAria')"
        >
          <button
            v-for="item in ranges"
            :key="item.key"
            type="button"
            :class="{ active: range === item.key }"
            :aria-pressed="range === item.key"
            @click="range = item.key"
          >
            {{ item.label }}
          </button>
        </div>
      </div>

      <!-- Zone 1: Consolidated Investment Balance + Trajectory + 4-column Attribution Rail -->
      <article class="ba-hero" aria-labelledby="investment-total-title">
        <header class="ba-hero-top">
          <div class="ba-hero-statement">
            <div class="ba-hero-eyebrow">
              <h2 id="investment-total-title">
                {{ t("investmentBalances.hero.consolidatedValue") }}
              </h2>
              <span
                v-if="displayedDateLabel"
                class="ba-date-pill"
                :class="{ 'is-scrubbing': hoveredTrajectoryIndex !== null }"
              >
                {{ displayedDateLabel }}
              </span>
            </div>

            <p class="ba-total">
              <span v-if="displayedValueParts.prefix">{{
                displayedValueParts.prefix
              }}</span
              ><span>{{ displayedValueParts.integer }}</span
              ><span v-if="displayedValueParts.decimal" class="ba-total-frac">{{
                displayedValueParts.decimal
              }}</span
              ><span v-if="displayedValueParts.suffix" class="ba-total-frac">{{
                displayedValueParts.suffix
              }}</span>
            </p>

            <div class="ba-delta-row">
              <template v-if="visibleMonths.length > 1">
                <template v-if="displayedDelta.isStart">
                  <span class="ba-delta-badge is-neutral">
                    {{ t("investmentBalances.hero.startOfPeriod") }}
                  </span>
                </template>
                <template v-else>
                  <span
                    class="ba-delta-badge"
                    :class="{
                      'is-negative': displayedDelta.amount < 0,
                      'is-neutral': displayedDelta.amount === 0,
                    }"
                  >
                    {{ signedMoney(displayedDelta.amount)
                    }}<template v-if="displayedDelta.percent !== null">
                      ({{ signedPercent(displayedDelta.percent) }})</template
                    >
                  </span>
                  <span class="ba-delta-context">{{ periodDates }}</span>
                </template>
              </template>
              <span v-else class="ba-delta-context">
                {{ t("investmentBalances.charts.needHistory") }}
              </span>
            </div>
          </div>

          <div
            v-if="visibleMonths.length"
            class="ba-mode-toggle"
            role="group"
            :aria-label="t('shared.balanceChartMode.aria')"
          >
            <button
              type="button"
              :class="{ active: chartMode === 'total' }"
              :aria-pressed="chartMode === 'total'"
              @click="chartMode = 'total'"
            >
              {{ t("investmentBalances.chartModes.total") }}
            </button>
            <button
              type="button"
              :class="{ active: chartMode === 'accounts' }"
              :aria-pressed="chartMode === 'accounts'"
              @click="chartMode = 'accounts'"
            >
              {{ t("investmentBalances.chartModes.accounts") }}
            </button>
            <button
              type="button"
              :class="{ active: chartMode === 'breakdown' }"
              :aria-pressed="chartMode === 'breakdown'"
              @click="chartMode = 'breakdown'"
            >
              {{ t("investmentBalances.chartModes.breakdown") }}
            </button>
          </div>
        </header>

        <div class="ba-hero-chart">
          <AccountTrajectoryChart
            v-if="visibleMonths.length"
            :labels="chartLabels"
            :values="monthlyValues"
            :series="valueSeries"
            :breakdown="valueBreakdown"
            :mode="chartMode"
            :total-label="t('investmentBalances.hero.consolidatedValue')"
            :chart-label="t('investmentBalances.charts.valueTitle')"
            @hover="hoveredTrajectoryIndex = $event"
          />
          <p v-else class="ba-empty-chart">
            {{ t("investmentBalances.charts.noValue") }}
          </p>

          <ul
            v-if="chartMode === 'accounts' && rows.length"
            class="ba-chart-legend"
          >
            <li v-for="item in rows" :key="item.account.id">
              <i :style="{ background: item.color }" aria-hidden="true" />
              <span>{{ item.account.name }}</span>
            </li>
          </ul>
          <ul
            v-else-if="chartMode === 'breakdown' && valueBreakdown"
            class="ba-chart-legend"
          >
            <li>
              <i
                class="is-dashed"
                :style="{ background: valueBreakdown.capitalColor }"
                aria-hidden="true"
              />
              <span>{{ valueBreakdown.capitalLabel }}</span>
            </li>
            <li>
              <i
                :style="{ background: valueBreakdown.gainColor }"
                aria-hidden="true"
              />
              <span>{{ valueBreakdown.gainLabel }}</span>
            </li>
          </ul>
        </div>

        <!-- Integrated 4-column Key Metrics Rail -->
        <dl class="ba-metrics-rail" :aria-label="t('overview.essentials')">
          <div class="ba-metric-cell">
            <dt>{{ t("investmentBalances.metrics.periodContributions") }}</dt>
            <dd class="ba-metric-value">
              {{ signedMoney(periodContributions) }}
            </dd>
            <dd v-if="latestMonth" class="ba-metric-sub">
              {{
                t("investmentBalances.metrics.lastMonthFlow", {
                  amount: signedMoney(monthContribution),
                })
              }}
            </dd>
          </div>

          <div class="ba-metric-cell">
            <dt>{{ t("investmentBalances.metrics.periodPnl") }}</dt>
            <dd
              class="ba-metric-value"
              :class="{ positive: periodPnl > 0, negative: periodPnl < 0 }"
            >
              {{ signedMoney(periodPnl) }}
            </dd>
            <dd class="ba-metric-sub">
              {{
                t("investmentBalances.metrics.allTimePnl", {
                  amount: signedMoney(accumulatedPnl),
                })
              }}
            </dd>
          </div>

          <div class="ba-metric-cell">
            <dt>{{ t("investmentBalances.metrics.latestReturn") }}</dt>
            <dd
              class="ba-metric-value"
              :class="{
                positive: monthReturn > 0,
                negative: monthReturn < 0,
              }"
            >
              {{ latestMonth ? signedPercent(monthReturn) : "—" }}
            </dd>
            <dd v-if="latestMonth" class="ba-metric-sub">
              {{ formatMonthShort(latestMonth, locale) }} ·
              {{ signedMoney(monthPnl) }}
            </dd>
          </div>

          <div class="ba-metric-cell">
            <dt>{{ t("investmentBalances.metrics.closeStatus") }}</dt>
            <dd class="ba-metric-value">
              {{
                t("investmentBalances.metrics.upToDateSummary", {
                  current: upToDateCount,
                  total: rows.length,
                })
              }}
            </dd>
            <dd class="ba-metric-sub">
              {{
                t("investmentBalances.accounts.pendingCount", {
                  count: pendingAccounts,
                })
              }}
            </dd>
          </div>
        </dl>
      </article>

      <!-- Zone 2: Investment Accounts Ledger -->
      <section aria-labelledby="investment-accounts-title">
        <article v-if="!rows.length" class="ba-panel ba-empty-accounts">
          <h2 id="investment-accounts-title" class="ba-sr-only">
            {{ t("investmentBalances.accounts.title") }}
          </h2>
          <h3>{{ t("investmentBalances.accounts.emptyTitle") }}</h3>
          <p>{{ t("investmentBalances.accounts.emptyDescription") }}</p>
          <button type="button" @click="openAccountCreate">
            + {{ t("investmentBalances.actions.newAccount") }}
          </button>
        </article>

        <template v-else>
          <article class="ba-panel">
            <header class="ba-panel-header">
              <div class="ba-panel-title">
                <h2 id="investment-accounts-title">
                  {{ t("investmentBalances.accounts.title") }}
                </h2>
                <span class="ba-count-badge">{{ accounts.length }}</span>
              </div>
            </header>

            <div
              v-if="distributionSegments.length"
              class="ba-dist-bar"
              role="img"
              :aria-label="t('investmentBalances.accounts.distributionAria')"
            >
              <span
                v-for="segment in distributionSegments"
                :key="segment.id"
                class="ba-dist-segment"
                :class="{
                  'is-dimmed':
                    hoveredAccountId !== null &&
                    hoveredAccountId !== segment.id,
                }"
                :style="{
                  flexGrow: segment.share,
                  background: segment.color,
                }"
                :title="`${segment.name} · ${percentage(segment.share)}`"
                @mouseenter="hoveredAccountId = segment.id"
                @mouseleave="hoveredAccountId = null"
              />
            </div>

            <div
              class="ba-table"
              role="table"
              aria-labelledby="investment-accounts-title"
            >
              <div class="ba-table-head" role="row">
                <div
                  v-for="column in sortColumns"
                  :key="column.key"
                  :class="`ba-col-${column.key}`"
                  role="columnheader"
                  :aria-sort="
                    accountSort.key === column.key
                      ? accountSort.direction
                      : undefined
                  "
                >
                  <button type="button" @click="sortAccounts(column.key)">
                    {{ t(column.label) }}
                    <span aria-hidden="true">
                      {{
                        accountSort.key === column.key
                          ? accountSort.direction === "ascending"
                            ? "↑"
                            : "↓"
                          : "↕"
                      }}
                    </span>
                  </button>
                </div>
                <div class="ba-col-actions" role="columnheader">
                  {{ t("savings.accounts.columnActions") }}
                </div>
              </div>

              <div
                v-for="item in sortedAccountRows"
                :key="item.account.id"
                class="ba-account-group"
                :class="{
                  'is-expanded': expandedAccount === item.account.id,
                  'is-active': hoveredAccountId === item.account.id,
                  'is-dimmed':
                    hoveredAccountId !== null &&
                    hoveredAccountId !== item.account.id,
                }"
                :style="{ '--account-accent': item.color }"
                role="rowgroup"
                @mouseenter="hoveredAccountId = item.account.id"
                @mouseleave="hoveredAccountId = null"
              >
                <div class="ba-account-row" role="row">
                  <div class="ba-col-name" role="cell">
                    <button
                      class="ba-account-trigger"
                      type="button"
                      :aria-expanded="expandedAccount === item.account.id"
                      :aria-controls="`account-detail-${item.account.id}`"
                      @click="
                        expandedAccount =
                          expandedAccount === item.account.id
                            ? null
                            : item.account.id
                      "
                    >
                      <i class="ba-account-dot" aria-hidden="true" />
                      <span class="ba-account-copy">
                        <strong>{{ item.account.name }}</strong>
                        <small v-if="item.account.platform">{{
                          item.account.platform
                        }}</small>
                      </span>
                      <svg
                        class="ba-chevron"
                        viewBox="0 0 16 16"
                        aria-hidden="true"
                      >
                        <path d="M4.25 6.25L8 10l3.75-3.75" />
                      </svg>
                    </button>
                  </div>

                  <div class="ba-col-owner" role="cell">
                    <span
                      class="ba-tag ba-tag-owner"
                      :style="{ '--tag-accent': item.ownerTag?.color }"
                    >
                      {{ item.ownerName }}
                    </span>
                  </div>

                  <div class="ba-col-status" role="cell">
                    <span
                      class="ba-tag"
                      :class="item.upToDate ? 'is-positive' : 'is-pending'"
                    >
                      <i class="ba-tag-status-dot" aria-hidden="true" />
                      {{
                        t(
                          item.upToDate
                            ? "investmentBalances.accounts.current"
                            : "investmentBalances.accounts.pending",
                        )
                      }}
                    </span>
                  </div>

                  <div class="ba-col-balance ba-balance-cell" role="cell">
                    <strong>{{ item.latest ? money(item.value) : "—" }}</strong>
                    <span
                      v-if="item.latest && totalValue > 0"
                      class="ba-balance-meta"
                    >
                      <span
                        v-if="item.pnl !== 0"
                        class="ba-balance-delta"
                        :class="{
                          positive: item.pnl > 0,
                          negative: item.pnl < 0,
                        }"
                      >
                        {{ signedMoney(item.pnl) }}
                      </span>
                      <span>{{ percentage(accountShare(item.value)) }}</span>
                    </span>
                  </div>

                  <div class="ba-col-actions ba-row-actions" role="cell">
                    <button
                      class="ba-row-action"
                      type="button"
                      @click="openCloseCreate(item.account.id)"
                    >
                      {{ t("investmentBalances.actions.registerClose") }}
                    </button>
                    <button
                      class="ba-row-action ba-row-action-icon"
                      type="button"
                      :aria-label="
                        t('investmentBalances.actions.editNamed', {
                          name: item.account.name,
                        })
                      "
                      @click="openAccountEdit(item.account)"
                    >
                      ⋯
                    </button>
                  </div>
                </div>

                <div v-if="expandedAccount === item.account.id" role="row">
                  <div
                    :id="`account-detail-${item.account.id}`"
                    class="ba-detail-drawer"
                    role="cell"
                    :aria-colspan="sortColumns.length + 1"
                  >
                    <dl class="ba-detail-facts">
                      <div v-if="item.account.type">
                        <dt>{{ t("common.type") }}</dt>
                        <dd>{{ accountTypeLabel(item.account.type) }}</dd>
                      </div>
                      <template v-if="item.latest">
                        <div>
                          <dt>{{ t("investmentBalances.contribution") }}</dt>
                          <dd>{{ signedMoney(item.contribution) }}</dd>
                        </div>
                        <div>
                          <dt>{{ t("investmentBalances.monthlyPnl") }}</dt>
                          <dd
                            :class="{
                              positive: item.pnl > 0,
                              negative: item.pnl < 0,
                            }"
                          >
                            {{ signedMoney(item.pnl) }}
                          </dd>
                        </div>
                        <div>
                          <dt>{{ t("investmentBalances.return") }}</dt>
                          <dd
                            :class="{
                              positive: item.returnRate > 0,
                              negative: item.returnRate < 0,
                            }"
                          >
                            {{ percentage(item.returnRate) }}
                          </dd>
                        </div>
                      </template>
                      <div>
                        <dt>
                          {{
                            t("investmentBalances.accounts.historicalResult")
                          }}
                        </dt>
                        <dd
                          :class="{
                            positive: item.pnlTotal > 0,
                            negative: item.pnlTotal < 0,
                          }"
                        >
                          {{ signedMoney(item.pnlTotal) }}
                        </dd>
                      </div>
                      <div>
                        <dt>
                          {{ t("investmentBalances.accounts.latestClose") }}
                        </dt>
                        <dd>
                          {{
                            item.latest
                              ? displayDate(item.latest.date)
                              : t("common.noData")
                          }}
                        </dd>
                      </div>
                    </dl>

                    <div class="ba-detail-chart-head">
                      <h3>{{ t("investmentBalances.charts.valueTitle") }}</h3>
                      <span>{{ activeRangeLabel }}</span>
                    </div>

                    <AccountTrajectoryChart
                      v-if="item.snapshots.length"
                      compact
                      mode="total"
                      :labels="chartLabels"
                      :values="
                        visibleMonths.map((month) =>
                          valueAt(item.snapshots, month),
                        )
                      "
                      :total-label="item.account.name"
                      :chart-label="t('investmentBalances.charts.valueTitle')"
                    />
                    <p v-else class="ba-empty-chart">
                      {{ t("investmentBalances.charts.noValue") }}
                    </p>

                    <div v-if="item.snapshots.length" class="ba-detail-history">
                      <button
                        v-for="entry in [...item.snapshots].reverse()"
                        :key="entry.date"
                        type="button"
                        @click="openCloseEdit(entry)"
                      >
                        <span>{{ displayDate(entry.date) }}</span>
                        <span>
                          {{ t("investmentBalances.history.balance") }}
                          <strong>{{ money(entry.value) }}</strong>
                        </span>
                        <span>
                          {{ t("investmentBalances.contribution") }}
                          <strong>{{ money(entry.contribution) }}</strong>
                        </span>
                        <span>
                          {{ t("investmentBalances.pnl") }}
                          <strong>{{ signedMoney(entry.interest) }}</strong>
                        </span>
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </article>
          <p class="ba-accounting-note">
            {{ t("investmentBalances.hero.disclaimer") }}
          </p>
        </template>
      </section>

      <!-- Zone 3: Monthly P&L Bars + Chronological History Ledger -->
      <div class="ba-lower-grid">
        <article
          class="ba-panel ba-bars-card"
          aria-labelledby="investment-pnl-title"
        >
          <header class="ba-bars-header">
            <div>
              <h2 id="investment-pnl-title">
                {{ t("investmentBalances.charts.pnlTitle") }}
              </h2>
              <p
                v-if="visiblePnlSeries.length && activePnlMonthLabel"
                class="ba-bars-sub"
              >
                {{ activePnlMonthLabel }} ·
                {{ signedMoney(activePnlMonthAmount) }}
              </p>
            </div>
            <span
              class="ba-bars-total"
              :class="{
                positive: chartPnlTotal > 0,
                negative: chartPnlTotal < 0,
              }"
            >
              {{ signedMoney(chartPnlTotal) }}
            </span>
          </header>

          <ul
            v-if="pnlSeries.length && chartLabels.length"
            class="ba-filter-chips"
          >
            <li v-for="series in pnlSeries" :key="series.key">
              <button
                type="button"
                :aria-pressed="!hiddenPnlAccounts.has(series.key)"
                @click="togglePnlAccount(series.key)"
              >
                <i :style="{ background: series.color }" aria-hidden="true" />
                <span>{{ series.label }}</span>
              </button>
            </li>
          </ul>

          <AccountMonthlyBars
            v-if="visiblePnlSeries.length && chartLabels.length"
            :labels="chartLabels"
            :values="monthlyPnl"
            :series="visiblePnlSeries"
            :selected-index="selectedPnlIndex"
            :selected-month="activePnlMonthLabel"
            :chart-label="t('investmentBalances.charts.pnlTitle')"
            :average-prefix="t('investmentBalances.metrics.averagePrefix')"
            @select="selectedPnlMonth = visibleMonths[$event]"
            @preview="previewPnlIndex = $event"
          />
          <div v-else class="ba-bars-empty">
            {{
              t(
                pnlSeries.length && chartLabels.length
                  ? "overview.monthly.selectSeries"
                  : "investmentBalances.charts.noPnl",
              )
            }}
          </div>
        </article>

        <article class="ba-panel ba-history-card">
          <header class="ba-panel-header">
            <div class="ba-panel-title">
              <h2>{{ t("investmentBalances.history.title") }}</h2>
              <span class="ba-count-badge">{{ displayedHistory.length }}</span>
            </div>
            <select
              v-model="historyAccount"
              class="ba-history-select"
              :aria-label="t('investmentBalances.history.filterAria')"
            >
              <option value="all">
                {{ t("investmentBalances.history.allAccounts") }}
              </option>
              <option
                v-for="item in accounts"
                :key="item.id"
                :value="String(item.id)"
              >
                {{ item.name }}
              </option>
            </select>
          </header>

          <div class="ba-history-list">
            <p v-if="!displayedHistory.length" class="ba-empty-chart">
              {{ t("investmentBalances.charts.noValue") }}
            </p>
            <button
              v-for="item in displayedHistory"
              :key="`${item.account_id}:${item.date}`"
              class="ba-history-row"
              type="button"
              @click="openCloseEdit(item)"
            >
              <i
                class="ba-history-dot"
                :style="{ background: accountColor(item.account_id) }"
                aria-hidden="true"
              />
              <span class="ba-history-col">
                <strong>{{ accountNameFor(item.account_id) }}</strong>
                <small>{{ displayDate(item.date) }}</small>
              </span>
              <span class="ba-history-col is-num">
                <small>{{ t("investmentBalances.history.balance") }}</small>
                <strong>{{ money(item.value) }}</strong>
              </span>
              <span class="ba-history-col is-num">
                <small>{{ t("investmentBalances.contribution") }}</small>
                <strong
                  :class="{
                    positive: item.contribution > 0,
                    negative: item.contribution < 0,
                  }"
                >
                  {{ item.contribution ? signedMoney(item.contribution) : "—" }}
                </strong>
              </span>
              <span class="ba-history-col is-num">
                <small>{{ t("investmentBalances.pnl") }}</small>
                <strong
                  :class="{
                    positive: item.interest > 0,
                    negative: item.interest < 0,
                  }"
                >
                  {{ item.interest ? signedMoney(item.interest) : "—" }}
                </strong>
              </span>
            </button>
          </div>
        </article>
      </div>
    </template>

    <!-- Create / Edit Account Dialog -->
    <dialog ref="accountDialog" class="ba-dialog">
      <form @submit.prevent="saveAccount">
        <header>
          <p>{{ t("investmentBalances.accountDialog.eyebrow") }}</p>
          <h2>
            {{
              accountMode === "create"
                ? t("investmentBalances.accountDialog.createTitle")
                : t("investmentBalances.accountDialog.editTitle")
            }}
          </h2>
        </header>
        <div class="ba-dialog-fields">
          <label>
            <span>{{ t("common.name") }}</span>
            <input v-model="accountName" required />
          </label>
          <label>
            <span>{{ t("investmentBalances.platforms") }}</span>
            <input v-model="accountPlatform" />
          </label>
          <label>
            <span>{{ t("investmentBalances.accountDialog.currency") }}</span>
            <input
              v-model="accountCurrency"
              maxlength="3"
              minlength="3"
              pattern="[A-Za-z]{3}"
              required
            />
          </label>
          <label class="wide">
            <span>{{ t("common.type") }}</span>
            <input
              v-model="accountType"
              :placeholder="
                t('investmentBalances.accountDialog.typePlaceholder')
              "
            />
          </label>
        </div>
        <p v-if="accountError" class="ba-dialog-error">{{ accountError }}</p>
        <footer>
          <button
            v-if="accountMode === 'edit'"
            class="danger"
            type="button"
            @click="removeAccount"
          >
            {{
              accountDeleteArmed
                ? t("common.confirmDeletion")
                : t("investmentBalances.actions.deleteAccount")
            }}
          </button>
          <i />
          <button type="button" @click="accountDialog?.close()">
            {{ t("common.cancel") }}
          </button>
          <button class="primary" type="submit">
            {{
              accountBusy
                ? t("common.saving")
                : t("investmentBalances.actions.saveAccount")
            }}
          </button>
        </footer>
      </form>
    </dialog>

    <!-- Create / Edit Monthly Close Dialog -->
    <dialog ref="closeDialog" class="ba-dialog">
      <form @submit.prevent="saveClose">
        <header>
          <p>{{ t("investmentBalances.closeDialog.eyebrow") }}</p>
          <h2>
            {{
              closeMode === "create"
                ? t("investmentBalances.closeDialog.createTitle")
                : t("investmentBalances.closeDialog.editTitle")
            }}
          </h2>
        </header>
        <div class="ba-dialog-fields">
          <label>
            <span>{{ t("common.account") }}</span>
            <select
              v-model="closeAccountId"
              required
              @change="seedCloseFromAccount"
            >
              <option
                v-for="item in accounts"
                :key="item.id"
                :value="String(item.id)"
              >
                {{ item.name }}
              </option>
            </select>
          </label>
          <label>
            <span>{{ t("common.month") }}</span>
            <input v-model="closeMonth" type="month" required />
          </label>
          <label>
            <span>{{ t("investmentBalances.closeDialog.finalBalance") }}</span>
            <input v-model="closeValue" type="number" step="0.01" required />
          </label>
          <label>
            <span>{{ t("investmentBalances.closeDialog.contribution") }}</span>
            <input v-model="closeContribution" type="number" step="0.01" />
          </label>
          <label class="wide">
            <span>{{ t("investmentBalances.closeDialog.explicitPnl") }}</span>
            <input v-model="closePnl" type="number" step="0.01" />
            <small>{{
              t("investmentBalances.closeDialog.calculationHelp")
            }}</small>
          </label>
        </div>
        <div class="ba-calculated-result">
          <span>
            {{
              closePnl === ""
                ? t("investmentBalances.closeDialog.calculatedPnl")
                : t("investmentBalances.closeDialog.providedPnl")
            }}
          </span>
          <strong
            :class="{
              positive: projectedPnl >= 0,
              negative: projectedPnl < 0,
            }"
          >
            {{ signedMoney(projectedPnl) }}
          </strong>
        </div>
        <p v-if="closeError" class="ba-dialog-error">{{ closeError }}</p>
        <footer>
          <button
            v-if="closeMode === 'edit'"
            class="danger"
            type="button"
            @click="removeClose"
          >
            {{
              closeDeleteArmed
                ? t("common.confirmDeletion")
                : t("investmentBalances.actions.deleteClose")
            }}
          </button>
          <i />
          <button type="button" @click="closeDialog?.close()">
            {{ t("common.cancel") }}
          </button>
          <button class="primary" type="submit">
            {{
              closeBusy
                ? t("common.saving")
                : t("investmentBalances.actions.saveClose")
            }}
          </button>
        </footer>
      </form>
    </dialog>
  </section>
</template>

<style src="../components/accounts/accountsNext.css"></style>
