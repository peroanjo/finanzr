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
import { savingsMessages } from "../i18n/savingsMessages";
import type { SavingsAccount, SavingsSnapshot } from "../types/api";

registerMessages(savingsMessages);
registerMessages(balanceChartMessages);

type Range = "6m" | "12m" | "24m" | "all";
type ChartMode = "total" | "accounts" | "breakdown";

const sortColumns = [
  { key: "name", label: "savings.accounts.columnAccount" },
  { key: "owner", label: "savings.accounts.columnOwner" },
  { key: "interest", label: "savings.accounts.columnInterest" },
  { key: "balance", label: "savings.accounts.currentBalance" },
] as const;

type AccountSortKey = (typeof sortColumns)[number]["key"];

const { t, n, d, locale } = useI18n();

const palette = [
  "var(--ba-c1)",
  "var(--ba-c2)",
  "var(--ba-c3)",
  "var(--ba-c4)",
  "var(--ba-c5)",
  "var(--ba-c6)",
];

const ranges = computed<Array<{ key: Range; label: string; months?: number }>>(
  () => [
    { key: "6m", label: t("savings.ranges.sixMonths"), months: 6 },
    { key: "12m", label: t("savings.ranges.oneYear"), months: 12 },
    { key: "24m", label: t("savings.ranges.twoYears"), months: 24 },
    { key: "all", label: t("savings.ranges.all") },
  ],
);

const accounts = ref<SavingsAccount[]>([]);
const workspaceTags = useAccountWorkspaceTags(accounts);
const history = ref<SavingsSnapshot[]>([]);
const loading = ref(true);
const error = ref("");
const range = ref<Range>("12m");
const chartMode = ref<ChartMode>("total");
const hoveredTrajectoryIndex = ref<number | null>(null);
const hoveredAccountId = ref<string | null>(null);
const selectedInterestMonth = ref<string | null>(null);
const previewInterestIndex = ref<number | null>(null);
const hiddenInterestAccounts = ref(new Set<string>());
const historyAccount = ref("all");
const accountSort = ref<{
  key: AccountSortKey;
  direction: "ascending" | "descending";
}>({ key: "name", direction: "ascending" });
const expandedAccount = ref<string | null>(null);

const accountDialog = ref<HTMLDialogElement>();
const snapshotDialog = ref<HTMLDialogElement>();
const accountMode = ref<"create" | "edit">("create");
const editingAccountId = ref<string | null>(null);
const accountName = ref("");
const accountBank = ref("");
const accountType = ref("Cuenta corriente");
const accountCurrency = ref("EUR");
const accountBusy = ref(false);
const accountError = ref("");
const accountDeleteArmed = ref(false);

const snapshotMode = ref<"create" | "edit">("create");
const snapshotOriginal = ref<{ accountId: string; date: string } | null>(null);
const snapshotAccountId = ref("");
const snapshotDate = ref(new Date().toISOString().slice(0, 7));
const snapshotBalance = ref("");
const snapshotContribution = ref("");
const snapshotInterest = ref("");
const snapshotBusy = ref(false);
const snapshotError = ref("");
const snapshotDeleteArmed = ref(false);

const allMonths = computed(() =>
  [...new Set(history.value.map((item) => item.date.slice(0, 7)))].sort(),
);

const visibleMonths = computed(() => {
  const months = ranges.value.find((item) => item.key === range.value)?.months;
  const latest = allMonths.value.at(-1);
  if (!months || !latest) return allMonths.value;
  const [year, month] = latest.split("-").map(Number);
  const cutoff = new Date(year, month - months, 1);
  const cutoffMonth = `${cutoff.getFullYear()}-${String(cutoff.getMonth() + 1).padStart(2, "0")}`;
  return allMonths.value.filter((value) => value >= cutoffMonth);
});

watch(visibleMonths, () => {
  hoveredTrajectoryIndex.value = null;
  previewInterestIndex.value = null;
});

const accountRows = computed(() =>
  accounts.value.map((account, index) => {
    const rows = history.value
      .filter((item) => item.account_id === account.id)
      .sort((a, b) => a.date.localeCompare(b.date));
    const latest = rows.at(-1) ?? null;
    const previous = rows.at(-2) ?? null;
    const totalInterest = rows.reduce((sum, item) => sum + item.interest, 0);
    const kind = account.type.toLowerCase();
    const ownerTag = workspaceTags.value.get(account.workspace_id);
    const ownerName =
      account.workspace_name ||
      (ownerTag
        ? t("savings.accounts.numberedOwner", { number: ownerTag.number })
        : t("savings.accounts.unnamedOwner"));
    return {
      account,
      ownerName,
      color: palette[index % palette.length],
      ownerTag,
      rows,
      latest,
      hasPrevious: Boolean(latest && previous),
      balance: latest?.balance ?? 0,
      change: latest && previous ? latest.balance - previous.balance : 0,
      contribution: latest?.contribution ?? 0,
      lastInterest: latest?.interest ?? 0,
      totalInterest,
      periodInterest: rows
        .filter((item) => visibleMonths.value.includes(item.date.slice(0, 7)))
        .reduce((sum, item) => sum + item.interest, 0),
      remunerated:
        totalInterest > 0 ||
        (kind.includes("remunerada") && !kind.includes("no remunerada")) ||
        (kind.includes("interest") && !kind.includes("non-interest")),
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
  return [...accountRows.value].sort((a, b) => {
    let result: number;
    switch (key) {
      case "name":
        result = compare(a.account.name, b.account.name);
        break;
      case "owner":
        result = compare(a.ownerName, b.ownerName);
        break;
      case "interest":
        result = Number(a.remunerated) - Number(b.remunerated);
        break;
      case "balance":
        if (Boolean(a.latest) !== Boolean(b.latest)) return a.latest ? -1 : 1;
        result = a.balance - b.balance;
        break;
    }
    return sign * result || compare(a.account.name, b.account.name);
  });
});

function sortAccounts(key: AccountSortKey) {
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

const totalBalance = computed(() =>
  accountRows.value.reduce((sum, item) => sum + item.balance, 0),
);

const distributionSegments = computed(() =>
  totalBalance.value > 0
    ? [...accountRows.value]
        .filter((item) => item.balance > 0)
        .sort((a, b) => b.balance - a.balance)
        .map((item) => ({
          id: item.account.id,
          name: item.account.name,
          color: item.color,
          share: item.balance / totalBalance.value,
        }))
    : [],
);

function accountShare(balance: number) {
  return totalBalance.value > 0 ? Math.max(balance, 0) / totalBalance.value : 0;
}

const totalInterest = computed(() =>
  history.value.reduce((sum, item) => sum + item.interest, 0),
);
const remuneratedCount = computed(
  () => accountRows.value.filter((item) => item.remunerated).length,
);
const remuneratedBalance = computed(() =>
  accountRows.value
    .filter((item) => item.remunerated)
    .reduce((sum, item) => sum + item.balance, 0),
);
const remuneratedShare = computed(() =>
  totalBalance.value ? remuneratedBalance.value / totalBalance.value : 0,
);

function accountTypeLabel(value: string) {
  const labels: Record<string, string> = {
    "Cuenta corriente": t("savings.accountTypes.current"),
    "Current account": t("savings.accountTypes.current"),
    "Cuenta remunerada": t("savings.accountTypes.interestBearing"),
    "Interest-bearing account": t("savings.accountTypes.interestBearing"),
    "Cuenta de ahorro": t("savings.accountTypes.savings"),
    "Savings account": t("savings.accountTypes.savings"),
    Efectivo: t("savings.accountTypes.cash"),
    Cash: t("savings.accountTypes.cash"),
  };
  return labels[value] ?? value;
}

function balanceAt(rows: SavingsSnapshot[], month: string) {
  return (
    [...rows].reverse().find((item) => item.date.slice(0, 7) <= month)
      ?.balance ?? 0
  );
}

function monthTotal(month: string) {
  if (!month) return 0;
  return accountRows.value.reduce(
    (sum, row) => sum + balanceAt(row.rows, month),
    0,
  );
}

const monthlyTotals = computed(() => visibleMonths.value.map(monthTotal));
const visibleInterest = computed(() =>
  history.value
    .filter((item) => visibleMonths.value.includes(item.date.slice(0, 7)))
    .reduce((sum, item) => sum + item.interest, 0),
);
const transitionInterest = computed(() => {
  const monthsAfterStart = visibleMonths.value.slice(1);
  return history.value
    .filter((item) => monthsAfterStart.includes(item.date.slice(0, 7)))
    .reduce((sum, item) => sum + item.interest, 0);
});

const activeRangeLabel = computed(
  () => ranges.value.find((item) => item.key === range.value)?.label ?? "",
);
const startBalance = computed(() => monthlyTotals.value[0] ?? 0);
const latestMonthTotal = computed(() => monthlyTotals.value.at(-1) ?? 0);
const periodChange = computed(() =>
  visibleMonths.value.length > 1
    ? latestMonthTotal.value - startBalance.value
    : 0,
);
const periodChangePercent = computed(() =>
  visibleMonths.value.length > 1 && startBalance.value
    ? periodChange.value / Math.abs(startBalance.value)
    : null,
);
const periodNetFlow = computed(() =>
  visibleMonths.value.length > 1
    ? periodChange.value - transitionInterest.value
    : 0,
);
const monthlyPace = computed(() =>
  visibleMonths.value.length > 1
    ? periodChange.value / (visibleMonths.value.length - 1)
    : 0,
);
const avgMonthlyInterest = computed(() =>
  visibleMonths.value.length
    ? visibleInterest.value / visibleMonths.value.length
    : 0,
);

const periodDates = computed(() =>
  visibleMonths.value.length
    ? `${formatMonthShort(visibleMonths.value[0], locale.value)} – ${formatMonthShort(visibleMonths.value.at(-1)!, locale.value)}`
    : "",
);

const displayedBalance = computed(() => {
  const idx = hoveredTrajectoryIndex.value;
  if (idx !== null && monthlyTotals.value[idx] !== undefined) {
    return monthlyTotals.value[idx];
  }
  return totalBalance.value;
});

const displayedBalanceParts = computed(() =>
  splitCurrencyParts(
    displayedBalance.value,
    locale.value,
    reportingCurrency.value,
  ),
);

const displayedDateLabel = computed(() => {
  const idx = hoveredTrajectoryIndex.value;
  if (idx !== null && visibleMonths.value[idx]) {
    return formatMonthLong(visibleMonths.value[idx], locale.value);
  }
  const latest = visibleMonths.value.at(-1);
  if (!latest) return "";
  return t("savings.redesign.latestClose", {
    month: formatMonthShort(latest, locale.value),
  });
});

const displayedDelta = computed(() => {
  const idx = hoveredTrajectoryIndex.value;
  if (idx !== null && monthlyTotals.value[idx] !== undefined) {
    if (idx === 0) return { amount: 0, percent: null, isStart: true };
    const delta = monthlyTotals.value[idx] - startBalance.value;
    const pct = startBalance.value
      ? delta / Math.abs(startBalance.value)
      : null;
    return { amount: delta, percent: pct, isStart: false };
  }
  return {
    amount: periodChange.value,
    percent: periodChangePercent.value,
    isStart: false,
  };
});

const chartLabels = computed(() =>
  visibleMonths.value.map((month) => formatMonthShort(month, locale.value)),
);

const balanceSeries = computed<AccountTrajectorySeries[]>(() =>
  accountRows.value.map((row) => ({
    key: row.account.id,
    label: row.account.name,
    color: row.color,
    values: visibleMonths.value.map((month) => balanceAt(row.rows, month)),
  })),
);

function monthCumulativeInterest(month: string) {
  if (!month) return 0;
  return history.value
    .filter((item) => item.date.slice(0, 7) <= month)
    .reduce((sum, item) => sum + item.interest, 0);
}

const balanceBreakdown = computed<AccountCapitalBreakdown | null>(() => {
  if (chartMode.value !== "breakdown") return null;
  const gainValues = visibleMonths.value.map(monthCumulativeInterest);
  const capitalValues = visibleMonths.value.map(
    (month, index) => monthTotal(month) - gainValues[index],
  );
  return {
    capitalLabel: t("shared.balanceChartMode.contributedCapital"),
    capitalColor: "var(--ba-c2)",
    capitalValues,
    gainLabel: t("shared.balanceChartMode.accumulatedInterest"),
    gainColor: "var(--fz-accent)",
    lossColor: "var(--fz-negative)",
    gainValues,
  };
});

const interestSeries = computed<AccountMonthlySeries[]>(() =>
  accountRows.value
    .filter((row) => row.remunerated)
    .map((row) => ({
      key: row.account.id,
      label: row.account.name,
      color: row.color,
      values: visibleMonths.value.map((month) =>
        row.rows
          .filter((item) => item.date.startsWith(month))
          .reduce((sum, item) => sum + item.interest, 0),
      ),
    })),
);

const visibleInterestSeries = computed(() =>
  interestSeries.value.filter(
    ({ key }) => !hiddenInterestAccounts.value.has(key),
  ),
);

const monthlyInterest = computed(() =>
  visibleMonths.value.map((_, index) =>
    visibleInterestSeries.value.reduce(
      (sum, series) => sum + series.values[index],
      0,
    ),
  ),
);

const chartInterestTotal = computed(() =>
  monthlyInterest.value.reduce((sum, value) => sum + value, 0),
);

function toggleInterestAccount(id: string) {
  const next = new Set(hiddenInterestAccounts.value);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  hiddenInterestAccounts.value = next;
}

const selectedInterestIndex = computed(() => {
  const index = visibleMonths.value.findIndex(
    (month) => month === selectedInterestMonth.value,
  );
  return index === -1 ? Math.max(0, visibleMonths.value.length - 1) : index;
});

const activeInterestIndex = computed(() =>
  previewInterestIndex.value !== null
    ? previewInterestIndex.value
    : selectedInterestIndex.value,
);

const activeInterestMonthLabel = computed(() => {
  const month = visibleMonths.value[activeInterestIndex.value];
  return month ? formatMonthLong(month, locale.value) : "";
});

const activeInterestMonthAmount = computed(
  () => monthlyInterest.value[activeInterestIndex.value] ?? 0,
);

const displayedHistory = computed(() =>
  [...history.value]
    .filter(
      (item) =>
        historyAccount.value === "all" ||
        item.account_id === historyAccount.value,
    )
    .sort((a, b) => b.date.localeCompare(a.date)),
);

const money = (value: number) => n(value, "currency");
const percentage = (value: number) => n(value, "percent");
const signedMoney = (value: number) =>
  `${value >= 0 ? "+" : "−"}${money(Math.abs(value))}`;
const signedPercent = (value: number) =>
  `${value >= 0 ? "+" : "−"}${percentage(Math.abs(value))}`;

function displayDate(value: string) {
  const [year, month, day] = value.slice(0, 10).split("-");
  return year && month && day
    ? d(new Date(Number(year), Number(month) - 1, Number(day)), "short")
    : "—";
}

function monthEndDate(monthValue: string) {
  const [year, month] = monthValue.split("-").map(Number);
  const day = new Date(year, month, 0).getDate();
  return `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

function accountNameFor(id: string) {
  return (
    accounts.value.find((item) => item.id === id)?.name ??
    t("savings.accountFallback", { id })
  );
}

function accountColor(id: string) {
  return (
    accountRows.value.find((item) => item.account.id === id)?.color ??
    palette[0]
  );
}

function openAccountCreate() {
  accountMode.value = "create";
  editingAccountId.value = null;
  accountName.value = "";
  accountBank.value = "";
  accountType.value = "Cuenta corriente";
  accountCurrency.value = "EUR";
  accountError.value = "";
  accountDeleteArmed.value = false;
  accountDialog.value?.showModal();
}

function openAccountEdit(account: SavingsAccount) {
  accountMode.value = "edit";
  editingAccountId.value = account.id;
  accountName.value = account.name;
  accountBank.value = account.bank;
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
        ? "/savings/accounts"
        : `/savings/accounts/${editingAccountId.value}`;
    const method = editingAccountId.value === null ? "POST" : "PUT";
    await api(
      path,
      json(method, {
        name: accountName.value,
        bank: accountBank.value,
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
        : t("savings.errors.saveAccount");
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
    await api(`/savings/accounts/${editingAccountId.value}`, {
      method: "DELETE",
    });
    accountDialog.value?.close();
    await load();
  } catch (reason) {
    accountError.value =
      reason instanceof Error
        ? reason.message
        : t("savings.errors.deleteAccount");
  } finally {
    accountBusy.value = false;
  }
}

function openSnapshotCreate(accountId?: string) {
  snapshotMode.value = "create";
  snapshotOriginal.value = null;
  snapshotAccountId.value = String(accountId ?? accounts.value[0]?.id ?? "");
  snapshotDate.value = new Date().toISOString().slice(0, 7);
  const selected = accountRows.value.find(
    (item) => item.account.id === snapshotAccountId.value,
  );
  snapshotBalance.value = selected?.latest
    ? String(selected.latest.balance_original ?? selected.latest.balance)
    : "";
  snapshotContribution.value = "";
  snapshotInterest.value = "";
  snapshotError.value = "";
  snapshotDeleteArmed.value = false;
  snapshotDialog.value?.showModal();
}

function openSnapshotEdit(item: SavingsSnapshot) {
  snapshotMode.value = "edit";
  snapshotOriginal.value = { accountId: item.account_id, date: item.date };
  snapshotAccountId.value = item.account_id;
  snapshotDate.value = item.date.slice(0, 7);
  snapshotBalance.value = String(item.balance_original ?? item.balance);
  snapshotContribution.value = item.contribution_original
    ? String(item.contribution_original)
    : "";
  snapshotInterest.value = item.interest_original
    ? String(item.interest_original)
    : "";
  snapshotError.value = "";
  snapshotDeleteArmed.value = false;
  snapshotDialog.value?.showModal();
}

async function saveSnapshot() {
  snapshotBusy.value = true;
  snapshotError.value = "";
  try {
    const newDate = monthEndDate(snapshotDate.value);
    const newAccountId = snapshotAccountId.value;
    await api(
      "/savings/history",
      json("POST", {
        date: newDate,
        account_id: newAccountId,
        balance: Number(snapshotBalance.value),
        contribution: Number(snapshotContribution.value || 0),
        interest: Number(snapshotInterest.value || 0),
      }),
    );
    if (
      snapshotOriginal.value &&
      (snapshotOriginal.value.accountId !== newAccountId ||
        snapshotOriginal.value.date !== newDate)
    ) {
      await api(
        `/savings/history/${snapshotOriginal.value.accountId}/${snapshotOriginal.value.date}`,
        { method: "DELETE" },
      );
    }
    snapshotDialog.value?.close();
    await load();
  } catch (reason) {
    snapshotError.value =
      reason instanceof Error
        ? reason.message
        : t("savings.errors.saveSnapshot");
  } finally {
    snapshotBusy.value = false;
  }
}

async function removeSnapshot() {
  if (!snapshotDeleteArmed.value) {
    snapshotDeleteArmed.value = true;
    return;
  }
  if (!snapshotOriginal.value) return;
  snapshotBusy.value = true;
  try {
    await api(
      `/savings/history/${snapshotOriginal.value.accountId}/${snapshotOriginal.value.date}`,
      { method: "DELETE" },
    );
    snapshotDialog.value?.close();
    await load();
  } catch (reason) {
    snapshotError.value =
      reason instanceof Error
        ? reason.message
        : t("savings.errors.deleteSnapshot");
  } finally {
    snapshotBusy.value = false;
  }
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    [accounts.value, history.value] = await Promise.all([
      api<SavingsAccount[]>("/savings/accounts"),
      api<SavingsSnapshot[]>("/savings/history"),
    ]);
  } catch (reason) {
    error.value =
      reason instanceof Error ? reason.message : t("savings.errors.load");
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>

<template>
  <section class="ba-shell" aria-live="polite">
    <div v-if="loading" class="ba-loading" :aria-label="t('savings.loading')">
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
        <strong>{{ t("savings.errors.title") }}</strong>
        <p>{{ error }}</p>
      </div>
      <button type="button" @click="load">{{ t("common.retry") }}</button>
    </article>

    <template v-else>
      <Teleport to="#app-topbar-page-actions">
        <div class="ba-topbar-actions">
          <button type="button" @click="openAccountCreate">
            + {{ t("savings.actions.newAccount") }}
          </button>
          <button
            class="primary"
            type="button"
            :disabled="!accounts.length"
            @click="openSnapshotCreate()"
          >
            + {{ t("savings.redesign.recordBalance") }}
          </button>
        </div>
      </Teleport>

      <!-- Top command bar -->
      <div class="ba-toolbar">
        <span class="ba-status-pill">
          <i class="ba-status-dot" aria-hidden="true" />
          {{
            t("savings.redesign.statusSummary", {
              count: accounts.length,
              remunerated: remuneratedCount,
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

      <!-- Zone 1: Editorial Cash Statement + Trajectory + 4-column Attribution Rail -->
      <article class="ba-hero" aria-labelledby="savings-total-title">
        <header class="ba-hero-top">
          <div class="ba-hero-statement">
            <div class="ba-hero-eyebrow">
              <h2 id="savings-total-title">
                {{ t("savings.redesign.recordedBalance") }}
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
              <span v-if="displayedBalanceParts.prefix">{{
                displayedBalanceParts.prefix
              }}</span
              ><span>{{ displayedBalanceParts.integer }}</span
              ><span
                v-if="displayedBalanceParts.decimal"
                class="ba-total-frac"
                >{{ displayedBalanceParts.decimal }}</span
              ><span
                v-if="displayedBalanceParts.suffix"
                class="ba-total-frac"
                >{{ displayedBalanceParts.suffix }}</span
              >
            </p>

            <div class="ba-delta-row">
              <template v-if="visibleMonths.length > 1">
                <template v-if="displayedDelta.isStart">
                  <span class="ba-delta-badge is-neutral">
                    {{ t("savings.redesign.startOfPeriod") }}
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
                {{ t("savings.redesign.needHistory") }}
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
              {{ t("savings.chartModes.total") }}
            </button>
            <button
              type="button"
              :class="{ active: chartMode === 'accounts' }"
              :aria-pressed="chartMode === 'accounts'"
              @click="chartMode = 'accounts'"
            >
              {{ t("savings.chartModes.accounts") }}
            </button>
            <button
              type="button"
              :class="{ active: chartMode === 'breakdown' }"
              :aria-pressed="chartMode === 'breakdown'"
              @click="chartMode = 'breakdown'"
            >
              {{ t("savings.chartModes.breakdown") }}
            </button>
          </div>
        </header>

        <div class="ba-hero-chart">
          <AccountTrajectoryChart
            v-if="visibleMonths.length"
            :labels="chartLabels"
            :values="monthlyTotals"
            :series="balanceSeries"
            :breakdown="balanceBreakdown"
            :mode="chartMode"
            :total-label="t('savings.redesign.recordedBalance')"
            :chart-label="t('savings.charts.balanceTitle')"
            @hover="hoveredTrajectoryIndex = $event"
          />
          <p v-else class="ba-empty-chart">
            {{ t("savings.redesign.noHistory") }}
          </p>

          <ul
            v-if="chartMode === 'accounts' && accountRows.length"
            class="ba-chart-legend"
          >
            <li v-for="item in accountRows" :key="item.account.id">
              <i :style="{ background: item.color }" aria-hidden="true" />
              <span>{{ item.account.name }}</span>
            </li>
          </ul>
          <ul
            v-else-if="chartMode === 'breakdown' && balanceBreakdown"
            class="ba-chart-legend"
          >
            <li>
              <i
                class="is-dashed"
                :style="{ background: balanceBreakdown.capitalColor }"
                aria-hidden="true"
              />
              <span>{{ balanceBreakdown.capitalLabel }}</span>
            </li>
            <li>
              <i
                :style="{ background: balanceBreakdown.gainColor }"
                aria-hidden="true"
              />
              <span>{{ balanceBreakdown.gainLabel }}</span>
            </li>
          </ul>
        </div>

        <!-- Integrated 4-column Key Metrics Rail -->
        <dl class="ba-metrics-rail" :aria-label="t('overview.essentials')">
          <div class="ba-metric-cell">
            <dt>{{ t("savings.hero.interestBearingBalance") }}</dt>
            <dd class="ba-metric-value">{{ money(remuneratedBalance) }}</dd>
            <dd class="ba-metric-sub">
              {{
                t("savings.hero.ofCash", {
                  share: percentage(remuneratedShare),
                })
              }}
            </dd>
          </div>

          <div class="ba-metric-cell">
            <dt>{{ t("savings.metrics.netFlow") }}</dt>
            <dd class="ba-metric-value">
              {{ visibleMonths.length > 1 ? signedMoney(periodNetFlow) : "—" }}
            </dd>
            <dd class="ba-metric-sub">
              {{ t("savings.metrics.netFlowHint") }}
            </dd>
          </div>

          <div class="ba-metric-cell">
            <dt>{{ t("savings.redesign.periodInterest") }}</dt>
            <dd
              class="ba-metric-value"
              :class="{ positive: visibleInterest > 0 }"
            >
              {{ signedMoney(visibleInterest) }}
            </dd>
            <dd class="ba-metric-sub">
              {{
                t("savings.hero.sinceStart", { total: money(totalInterest) })
              }}
            </dd>
          </div>

          <div class="ba-metric-cell">
            <dt>{{ t("savings.metrics.monthlyPace") }}</dt>
            <dd
              class="ba-metric-value"
              :class="{
                positive: visibleMonths.length > 1 && monthlyPace > 0,
                negative: visibleMonths.length > 1 && monthlyPace < 0,
              }"
            >
              {{ visibleMonths.length > 1 ? signedMoney(monthlyPace) : "—" }}
            </dd>
            <dd class="ba-metric-sub">
              <template v-if="avgMonthlyInterest > 0">
                {{
                  t("savings.metrics.avgInterestPerMonth", {
                    amount: money(avgMonthlyInterest),
                  })
                }}
              </template>
              <template v-else>
                {{
                  t("savings.hero.earningInterest", {
                    count: remuneratedCount,
                  })
                }}
              </template>
            </dd>
          </div>
        </dl>
      </article>

      <!-- Zone 2: Accounts Ledger -->
      <section aria-labelledby="savings-accounts-title">
        <article v-if="!accountRows.length" class="ba-panel ba-empty-accounts">
          <h2 id="savings-accounts-title" class="ba-sr-only">
            {{ t("savings.redesign.yourAccounts") }}
          </h2>
          <h3>{{ t("savings.redesign.noAccounts") }}</h3>
          <p>{{ t("savings.redesign.createFirst") }}</p>
          <button type="button" @click="openAccountCreate">
            + {{ t("savings.actions.newAccount") }}
          </button>
        </article>

        <article v-else class="ba-panel">
          <header class="ba-panel-header">
            <div class="ba-panel-title">
              <h2 id="savings-accounts-title">
                {{ t("savings.redesign.yourAccounts") }}
              </h2>
              <span class="ba-count-badge">{{ accounts.length }}</span>
            </div>
          </header>

          <div
            v-if="distributionSegments.length"
            class="ba-dist-bar"
            role="img"
            :aria-label="t('savings.cashDistributionAria')"
          >
            <span
              v-for="segment in distributionSegments"
              :key="segment.id"
              class="ba-dist-segment"
              :class="{
                'is-dimmed':
                  hoveredAccountId !== null && hoveredAccountId !== segment.id,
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
            aria-labelledby="savings-accounts-title"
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
                      <small v-if="item.account.bank">{{
                        item.account.bank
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
                    :class="{ 'is-positive': item.remunerated }"
                  >
                    <i class="ba-tag-status-dot" aria-hidden="true" />
                    {{
                      t(
                        item.remunerated
                          ? "savings.accounts.interestBearing"
                          : "savings.accounts.nonInterestBearing",
                      )
                    }}
                  </span>
                </div>

                <div class="ba-col-balance ba-balance-cell" role="cell">
                  <strong>{{ item.latest ? money(item.balance) : "—" }}</strong>
                  <span
                    v-if="item.latest && totalBalance > 0"
                    class="ba-balance-meta"
                  >
                    <span
                      v-if="item.hasPrevious && item.change !== 0"
                      class="ba-balance-delta"
                      :class="{
                        positive: item.change > 0,
                        negative: item.change < 0,
                      }"
                    >
                      {{ signedMoney(item.change) }}
                    </span>
                    <span>{{ percentage(accountShare(item.balance)) }}</span>
                  </span>
                </div>

                <div class="ba-col-actions ba-row-actions" role="cell">
                  <button
                    class="ba-row-action"
                    type="button"
                    @click="openSnapshotCreate(item.account.id)"
                  >
                    {{ t("savings.actions.updateBalance") }}
                  </button>
                  <button
                    class="ba-row-action ba-row-action-icon"
                    type="button"
                    :aria-label="
                      t('savings.actions.editNamed', {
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
                    <div>
                      <dt>{{ t("savings.redesign.periodInterest") }}</dt>
                      <dd :class="{ positive: item.periodInterest > 0 }">
                        {{ money(item.periodInterest) }}
                      </dd>
                    </div>
                    <div>
                      <dt>{{ t("savings.redesign.lastRecord") }}</dt>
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
                    <h3>{{ t("savings.charts.balanceTitle") }}</h3>
                    <span>{{ activeRangeLabel }}</span>
                  </div>

                  <AccountTrajectoryChart
                    v-if="item.rows.length"
                    compact
                    mode="total"
                    :labels="chartLabels"
                    :values="
                      visibleMonths.map((month) => balanceAt(item.rows, month))
                    "
                    :total-label="item.account.name"
                    :chart-label="t('savings.charts.balanceTitle')"
                  />
                  <p v-else class="ba-empty-chart">
                    {{ t("savings.redesign.noHistory") }}
                  </p>

                  <div v-if="item.rows.length" class="ba-detail-history">
                    <button
                      v-for="entry in [...item.rows].reverse()"
                      :key="entry.date"
                      type="button"
                      @click="openSnapshotEdit(entry)"
                    >
                      <span>{{ displayDate(entry.date) }}</span>
                      <span>
                        {{ t("savings.history.balance") }}
                        <strong>{{ money(entry.balance) }}</strong>
                      </span>
                      <span>
                        {{ t("savings.redesign.contribution") }}
                        <strong>{{ money(entry.contribution) }}</strong>
                      </span>
                      <span>
                        {{ t("savings.history.interest") }}
                        <strong>{{ money(entry.interest) }}</strong>
                      </span>
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </article>
      </section>

      <!-- Zone 3: Monthly Interest Bars + Chronological History Ledger -->
      <div class="ba-lower-grid">
        <article
          class="ba-panel ba-bars-card"
          aria-labelledby="savings-interest-title"
        >
          <header class="ba-bars-header">
            <div>
              <h2 id="savings-interest-title">
                {{ t("savings.charts.interestTitle") }}
              </h2>
              <p
                v-if="visibleInterestSeries.length && activeInterestMonthLabel"
                class="ba-bars-sub"
              >
                {{ activeInterestMonthLabel }} ·
                {{ signedMoney(activeInterestMonthAmount) }}
              </p>
            </div>
            <span
              class="ba-bars-total"
              :class="{ positive: chartInterestTotal > 0 }"
            >
              {{ money(chartInterestTotal) }}
            </span>
          </header>

          <ul
            v-if="interestSeries.length && chartLabels.length"
            class="ba-filter-chips"
          >
            <li v-for="series in interestSeries" :key="series.key">
              <button
                type="button"
                :aria-pressed="!hiddenInterestAccounts.has(series.key)"
                @click="toggleInterestAccount(series.key)"
              >
                <i :style="{ background: series.color }" aria-hidden="true" />
                <span>{{ series.label }}</span>
              </button>
            </li>
          </ul>

          <AccountMonthlyBars
            v-if="visibleInterestSeries.length && chartLabels.length"
            :labels="chartLabels"
            :values="monthlyInterest"
            :series="visibleInterestSeries"
            :selected-index="selectedInterestIndex"
            :selected-month="activeInterestMonthLabel"
            :chart-label="t('savings.charts.interestTitle')"
            :average-prefix="t('savings.metrics.averagePrefix')"
            @select="selectedInterestMonth = visibleMonths[$event]"
            @preview="previewInterestIndex = $event"
          />
          <div v-else class="ba-bars-empty">
            {{
              t(
                interestSeries.length && chartLabels.length
                  ? "overview.monthly.selectSeries"
                  : "savings.charts.noInterest",
              )
            }}
          </div>
        </article>

        <article class="ba-panel ba-history-card">
          <header class="ba-panel-header">
            <div class="ba-panel-title">
              <h2>{{ t("savings.history.title") }}</h2>
              <span class="ba-count-badge">{{ displayedHistory.length }}</span>
            </div>
            <select
              v-model="historyAccount"
              class="ba-history-select"
              :aria-label="t('savings.history.filterAria')"
            >
              <option value="all">
                {{ t("savings.history.allAccounts") }}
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
              {{ t("savings.redesign.noHistory") }}
            </p>
            <button
              v-for="item in displayedHistory"
              :key="`${item.account_id}:${item.date}`"
              class="ba-history-row"
              type="button"
              @click="openSnapshotEdit(item)"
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
                <small>{{ t("savings.history.balance") }}</small>
                <strong>{{ money(item.balance) }}</strong>
              </span>
              <span class="ba-history-col is-num">
                <small>{{ t("savings.redesign.contribution") }}</small>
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
                <small>{{ t("savings.history.interest") }}</small>
                <strong :class="{ positive: item.interest > 0 }">
                  {{ item.interest ? money(item.interest) : "—" }}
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
          <p>{{ t("savings.accountDialog.eyebrow") }}</p>
          <h2>
            {{
              accountMode === "create"
                ? t("savings.accountDialog.createTitle")
                : t("savings.accountDialog.editTitle")
            }}
          </h2>
        </header>
        <div class="ba-dialog-fields">
          <label>
            <span>{{ t("common.name") }}</span>
            <input v-model="accountName" required />
          </label>
          <label>
            <span>{{ t("savings.accountDialog.bank") }}</span>
            <input v-model="accountBank" />
          </label>
          <label>
            <span>{{ t("savings.accountDialog.currency") }}</span>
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
            <select v-model="accountType">
              <option value="Cuenta corriente">
                {{ t("savings.accountTypes.current") }}
              </option>
              <option value="Cuenta remunerada">
                {{ t("savings.accountTypes.interestBearing") }}
              </option>
              <option value="Cuenta de ahorro">
                {{ t("savings.accountTypes.savings") }}
              </option>
              <option value="Efectivo">
                {{ t("savings.accountTypes.cash") }}
              </option>
            </select>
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
                : t("savings.actions.deleteAccount")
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
                : t("savings.actions.saveAccount")
            }}
          </button>
        </footer>
      </form>
    </dialog>

    <!-- Create / Edit Snapshot Dialog -->
    <dialog ref="snapshotDialog" class="ba-dialog">
      <form @submit.prevent="saveSnapshot">
        <header>
          <p>{{ t("savings.snapshotDialog.eyebrow") }}</p>
          <h2>
            {{
              snapshotMode === "create"
                ? t("savings.snapshotDialog.createTitle")
                : t("savings.snapshotDialog.editTitle")
            }}
          </h2>
        </header>
        <div class="ba-dialog-fields">
          <label>
            <span>{{ t("common.account") }}</span>
            <select v-model="snapshotAccountId" required>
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
            <input v-model="snapshotDate" type="month" required />
          </label>
          <label>
            <span>{{ t("savings.snapshotDialog.closingBalance") }}</span>
            <input
              v-model="snapshotBalance"
              type="number"
              step="0.01"
              required
            />
          </label>
          <label>
            <span>{{ t("savings.snapshotDialog.contribution") }}</span>
            <input v-model="snapshotContribution" type="number" step="0.01" />
          </label>
          <label class="wide">
            <span>{{ t("savings.snapshotDialog.interest") }}</span>
            <input
              v-model="snapshotInterest"
              type="number"
              min="0"
              step="0.01"
            />
          </label>
        </div>
        <p v-if="snapshotError" class="ba-dialog-error">{{ snapshotError }}</p>
        <footer>
          <button
            v-if="snapshotMode === 'edit'"
            class="danger"
            type="button"
            @click="removeSnapshot"
          >
            {{
              snapshotDeleteArmed
                ? t("common.confirmDeletion")
                : t("savings.actions.deleteSnapshot")
            }}
          </button>
          <i />
          <button type="button" @click="snapshotDialog?.close()">
            {{ t("common.cancel") }}
          </button>
          <button class="primary" type="submit">
            {{
              snapshotBusy
                ? t("common.saving")
                : t("savings.actions.saveSnapshot")
            }}
          </button>
        </footer>
      </form>
    </dialog>
  </section>
</template>

<style src="../components/accounts/accountsNext.css"></style>
