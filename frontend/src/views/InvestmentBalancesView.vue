<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { api, json } from "../api/client";
import { useAccountWorkspaceTags } from "../composables/useAccountWorkspaceTags";
import LineChart from "../components/LineChart.vue";
import MonthlyVariationChart, {
  type MonthlyVariationSeries,
} from "../components/MonthlyVariationChart.vue";
import NavIcon from "../components/NavIcon.vue";
import type { InvestmentAccount, InvestmentSnapshot } from "../types/api";
import { registerMessages } from "../i18n";
import { balanceChartMessages } from "../i18n/balanceChartMessages";
import { investmentBalancesMessages } from "../i18n/investmentBalancesMessages";

registerMessages(investmentBalancesMessages);
registerMessages(balanceChartMessages);

type Range = "6m" | "12m" | "24m" | "all";

const sortColumns = [
  { key: "name", label: "common.account" },
  { key: "owner", label: "savings.accounts.columnOwner" },
  { key: "status", label: "investmentBalances.accounts.status" },
  { key: "balance", label: "investmentBalances.accounts.latestBalance" },
] as const;
type SortKey = (typeof sortColumns)[number]["key"];

const { t, n, d, locale } = useI18n();

const colors = [
  "var(--fz-source-manual-investments)",
  "var(--fz-source-crypto)",
  "var(--fz-source-stocks)",
  "var(--fz-source-crowdfunding)",
  "var(--fz-source-funds)",
  "var(--fz-source-manual-assets)",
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
const historyAccount = ref("all");
const expandedAccount = ref<string | null>(null);
const selectedPnlMonth = ref<string | null>(null);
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
      color: colors[index % colors.length],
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
  rows.value.reduce((total, item) => total + item.value, 0),
);
const monthContribution = computed(() =>
  rows.value
    .filter((item) => item.latest?.date.slice(0, 7) === latestMonth.value)
    .reduce((total, item) => total + item.contribution, 0),
);
const monthPnl = computed(() =>
  rows.value
    .filter((item) => item.latest?.date.slice(0, 7) === latestMonth.value)
    .reduce((total, item) => total + item.pnl, 0),
);
const previousCapital = computed(() =>
  rows.value.reduce((total, item) => total + (item.previous?.value ?? 0), 0),
);
const monthReturn = computed(() => {
  const base = previousCapital.value + Math.max(monthContribution.value, 0);
  return base ? monthPnl.value / base : 0;
});
const accumulatedPnl = computed(() =>
  history.value.reduce((total, item) => total + item.interest, 0),
);
const pendingAccounts = computed(
  () => rows.value.filter((item) => !item.upToDate).length,
);
const chartLabels = computed(() => visibleMonths.value.map(monthLabel));
const activeRangeLabel = computed(
  () => ranges.value.find((item) => item.key === range.value)?.label ?? "",
);
const periodDates = computed(() =>
  visibleMonths.value.length
    ? `${monthLabel(visibleMonths.value[0])} – ${monthLabel(visibleMonths.value.at(-1)!)}`
    : "",
);
function monthValue(month: string) {
  return rows.value.reduce(
    (sum, row) => sum + valueAt(row.snapshots, month),
    0,
  );
}
const periodChange = computed(
  () => totalValue.value - monthValue(visibleMonths.value[0] ?? ""),
);
const periodChangePercent = computed(() => {
  const start = monthValue(visibleMonths.value[0] ?? "");
  return start ? periodChange.value / Math.abs(start) : null;
});
const valueSeries = computed(() =>
  rows.value.map((item) => ({
    key: item.account.id,
    label: item.account.name,
    color: item.color,
    values: visibleMonths.value.map((month) => valueAt(item.snapshots, month)),
  })),
);
const pnlSeries = computed<MonthlyVariationSeries[]>(() =>
  rows.value
    .filter((item) => item.latest)
    .map((item) => ({
      key: item.account.id,
      label: item.account.name,
      color: item.color.slice(4, -1),
      values: visibleMonths.value.map((month) =>
        item.snapshots
          .filter((snapshot) => snapshot.date.startsWith(month))
          .reduce((total, snapshot) => total + snapshot.interest, 0),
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
  return index === -1 ? visibleMonths.value.length - 1 : index;
});
function togglePnlAccount(id: string) {
  const hidden = hiddenPnlAccounts.value;
  if (hidden.has(id)) hidden.delete(id);
  else hidden.add(id);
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

function valueAt(snapshots: InvestmentSnapshot[], month: string) {
  return (
    [...snapshots].reverse().find((item) => item.date.slice(0, 7) <= month)
      ?.value ?? 0
  );
}

function monthLabel(month: string) {
  const [year, value] = month.split("-").map(Number);
  return new Intl.DateTimeFormat(locale.value, {
    month: "short",
    year: "2-digit",
  })
    .format(new Date(year, value - 1, 1))
    .replace(".", "");
}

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

function signedMoney(value: number) {
  return `${value >= 0 ? "+" : "−"}${money(Math.abs(value))}`;
}

function accountNameFor(id: string) {
  return (
    accounts.value.find((item) => item.id === id)?.name ??
    t("investmentBalances.accountFallback", { id })
  );
}

function accountColor(id: string) {
  return rows.value.find((item) => item.account.id === id)?.color ?? colors[0];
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
  <section
    class="investment-accounts-page balance-accounts-page dashboard-page"
  >
    <div
      v-if="loading"
      class="savings-loading"
      :aria-label="t('investmentBalances.loading')"
    >
      <div />
      <div />
      <div />
    </div>
    <article v-else-if="error" class="savings-error" role="alert">
      <strong>{{ t("investmentBalances.errors.title") }}</strong>
      <p>{{ error }}</p>
      <button type="button" @click="load">{{ t("common.retry") }}</button>
    </article>

    <template v-else>
      <Teleport to="#app-topbar-page-actions">
        <div class="savings-topbar-actions">
          <button type="button" @click="openAccountCreate">
            ＋ {{ t("investmentBalances.actions.newAccount") }}
          </button>
          <button
            class="primary"
            type="button"
            :disabled="!accounts.length"
            @click="openCloseCreate()"
          >
            ＋ {{ t("investmentBalances.actions.registerClose") }}
          </button>
        </div>
      </Teleport>
      <div class="dashboard-lead">
        <article
          class="liquidity-hero"
          aria-labelledby="investment-total-title"
        >
          <header>
            <h2 id="investment-total-title">
              {{ t("investmentBalances.hero.consolidatedValue") }}
            </h2>
            <div
              class="range-control"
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
          </header>
          <div class="cash-total">
            <strong>{{ money(totalValue) }}</strong>
            <div class="savings-delta" :class="{ negative: periodChange < 0 }">
              <template v-if="visibleMonths.length > 1">
                <strong
                  >{{ signedMoney(periodChange)
                  }}<template v-if="periodChangePercent !== null">
                    · {{ percentage(periodChangePercent) }}</template
                  ></strong
                >
                <small>{{
                  t("investmentBalances.charts.valueChangePeriod", {
                    period: periodDates,
                  })
                }}</small>
              </template>
              <small v-else>{{
                t("investmentBalances.charts.needHistory")
              }}</small>
            </div>
          </div>
          <div class="savings-trend dashboard-trend">
            <LineChart
              v-if="visibleMonths.length"
              :labels="chartLabels"
              :values="visibleMonths.map(monthValue)"
              :series="valueSeries"
              featured
              :total-label="t('investmentBalances.hero.consolidatedValue')"
              :aria-label="t('investmentBalances.charts.valueTitle')"
            />
            <p v-else class="empty-chart">
              {{ t("investmentBalances.charts.noValue") }}
            </p>
          </div>
          <div class="liquidity-legend">
            <span
              ><i class="total-marker" />{{
                t("investmentBalances.hero.consolidatedValue")
              }}</span
            >
            <span v-for="item in rows" :key="item.account.id"
              ><i :style="{ background: item.color }" />{{
                item.account.name
              }}</span
            >
          </div>
        </article>
        <section
          class="savings-essentials"
          :aria-label="t('overview.essentials')"
        >
          <dl class="insight-grid savings-kpis">
            <div class="insight-card">
              <dt>
                <NavIcon name="wallet" class="insight-icon" />{{
                  t("investmentBalances.contributions")
                }}
              </dt>
              <dd class="insight-value">
                {{ signedMoney(monthContribution) }}
              </dd>
              <dd v-if="latestMonth" class="insight-detail">
                {{
                  t("investmentBalances.hero.closeOf", {
                    month: monthLabel(latestMonth),
                  })
                }}
              </dd>
            </div>
            <div class="insight-card interest-insight">
              <dt>
                <NavIcon name="trend" class="insight-icon" />{{
                  t("investmentBalances.monthlyPnl")
                }}
              </dt>
              <dd class="insight-value" :class="{ negative: monthPnl < 0 }">
                {{ signedMoney(monthPnl) }}
              </dd>
              <dd v-if="latestMonth" class="insight-detail">
                {{ t("investmentBalances.return") }} ·
                {{ percentage(monthReturn) }}
              </dd>
            </div>
            <div class="insight-card accounts-insight">
              <dt>
                <NavIcon name="building" class="insight-icon" />{{
                  t("investmentBalances.hero.accumulatedPnl")
                }}
              </dt>
              <dd
                class="insight-value"
                :class="{ negative: accumulatedPnl < 0 }"
              >
                {{ signedMoney(accumulatedPnl) }}
              </dd>
              <dd class="insight-detail">
                {{
                  t("investmentBalances.accounts.pendingCount", {
                    count: pendingAccounts,
                  })
                }}
              </dd>
            </div>
          </dl>
        </section>
      </div>

      <div class="lower-grid">
        <section
          class="accounts-section"
          aria-labelledby="investment-accounts-title"
        >
          <div class="accounts-heading">
            <h2 id="investment-accounts-title">
              {{ t("investmentBalances.accounts.title") }}
            </h2>
          </div>
          <div v-if="!rows.length" class="savings-panel empty-accounts">
            <h3>{{ t("investmentBalances.accounts.emptyTitle") }}</h3>
            <p>{{ t("investmentBalances.accounts.emptyDescription") }}</p>
            <button type="button" @click="openAccountCreate">
              ＋ {{ t("investmentBalances.actions.newAccount") }}
            </button>
          </div>
          <div
            v-else
            class="account-grid"
            role="table"
            aria-labelledby="investment-accounts-title"
          >
            <div class="account-columns" role="row">
              <div
                v-for="column in sortColumns"
                :key="column.key"
                :class="`account-column-${column.key}`"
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
              <div class="account-column-actions" role="columnheader">
                {{ t("savings.accounts.columnActions") }}
              </div>
            </div>
            <div
              v-for="item in sortedAccountRows"
              :key="item.account.id"
              class="cash-account"
              role="rowgroup"
            >
              <div class="account-row" role="row">
                <div class="account-column-name" role="cell">
                  <button
                    class="account-identity"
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
                    <span class="account-expand" aria-hidden="true">{{
                      expandedAccount === item.account.id ? "⌃" : "⌄"
                    }}</span>
                    <span
                      ><strong>{{ item.account.name }}</strong
                      ><small v-if="item.account.platform">{{
                        item.account.platform
                      }}</small></span
                    >
                  </button>
                </div>
                <div class="account-column-owner" role="cell">
                  <span
                    class="account-tag account-owner"
                    :style="{ '--tag-accent': item.ownerTag?.color }"
                  >
                    {{ item.ownerName }}
                  </span>
                </div>
                <div class="account-column-status" role="cell">
                  <span
                    class="account-tag"
                    :class="{ 'account-close-status': item.upToDate }"
                  >
                    {{
                      t(
                        item.upToDate
                          ? "investmentBalances.accounts.current"
                          : "investmentBalances.accounts.pending",
                      )
                    }}
                  </span>
                </div>
                <div class="account-balance account-column-balance" role="cell">
                  <strong>{{ item.latest ? money(item.value) : "—" }}</strong>
                </div>
                <div class="account-actions account-column-actions" role="cell">
                  <button
                    class="update-balance"
                    type="button"
                    @click="openCloseCreate(item.account.id)"
                  >
                    {{ t("investmentBalances.actions.registerClose") }}
                  </button>
                  <button
                    class="edit-account"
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
                  class="account-detail"
                  role="cell"
                  :aria-colspan="sortColumns.length + 1"
                >
                  <dl class="account-facts">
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
                        <dd :class="{ negative: item.pnl < 0 }">
                          {{ signedMoney(item.pnl) }}
                        </dd>
                      </div>
                      <div>
                        <dt>{{ t("investmentBalances.return") }}</dt>
                        <dd :class="{ negative: item.returnRate < 0 }">
                          {{ percentage(item.returnRate) }}
                        </dd>
                      </div>
                    </template>
                    <div>
                      <dt>
                        {{ t("investmentBalances.accounts.historicalResult") }}
                      </dt>
                      <dd :class="{ negative: item.pnlTotal < 0 }">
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
                  <div class="account-detail-heading">
                    <h3>{{ t("investmentBalances.charts.valueTitle") }}</h3>
                    <span>{{ activeRangeLabel }}</span>
                  </div>
                  <div class="account-detail-chart">
                    <LineChart
                      v-if="item.snapshots.length"
                      :labels="chartLabels"
                      :values="
                        visibleMonths.map((month) =>
                          valueAt(item.snapshots, month),
                        )
                      "
                      :total-label="item.account.name"
                      :aria-label="t('investmentBalances.charts.valueTitle')"
                    />
                    <p v-else>{{ t("investmentBalances.charts.noValue") }}</p>
                  </div>
                  <div class="account-detail-history">
                    <button
                      v-for="entry in [...item.snapshots].reverse()"
                      :key="entry.date"
                      type="button"
                      @click="openCloseEdit(entry)"
                    >
                      <span>{{ displayDate(entry.date) }}</span>
                      <span
                        >{{ t("investmentBalances.history.balance") }}
                        <strong>{{ money(entry.value) }}</strong></span
                      >
                      <span
                        >{{ t("investmentBalances.contribution") }}
                        <strong>{{ money(entry.contribution) }}</strong></span
                      >
                      <span
                        >{{ t("investmentBalances.pnl") }}
                        <strong>{{ signedMoney(entry.interest) }}</strong></span
                      >
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
          <p class="accounting-note">
            {{ t("investmentBalances.hero.disclaimer") }}
          </p>
        </section>

        <article
          class="savings-panel interest-panel monthly-chart-surface"
          aria-labelledby="investment-interest-title"
        >
          <header>
            <h2 id="investment-interest-title">
              {{ t("investmentBalances.charts.pnlTitle") }}
            </h2>
            <span
              >{{ signedMoney(chartPnlTotal) }} · {{ activeRangeLabel }}</span
            >
          </header>
          <MonthlyVariationChart
            v-if="visiblePnlSeries.length && chartLabels.length"
            class="interest-chart"
            :labels="chartLabels"
            :values="monthlyPnl"
            :series="visiblePnlSeries"
            :label="t('investmentBalances.charts.pnlTitle')"
            :selected-index="selectedPnlIndex"
            :selected-month="chartLabels[selectedPnlIndex]"
            show-tooltip
            @select="selectedPnlMonth = visibleMonths[$event]"
          />
          <div v-else class="chart-empty interest-chart">
            {{
              t(
                pnlSeries.length && chartLabels.length
                  ? "overview.monthly.selectSeries"
                  : "investmentBalances.charts.noPnl",
              )
            }}
          </div>
          <ul
            v-if="pnlSeries.length && chartLabels.length"
            class="liquidity-legend interest-legend"
          >
            <li v-for="series in pnlSeries" :key="series.key">
              <button
                type="button"
                :aria-pressed="!hiddenPnlAccounts.has(series.key)"
                @click="togglePnlAccount(series.key)"
              >
                <i
                  :style="{ background: `var(${series.color})` }"
                  aria-hidden="true"
                />
                <span>{{ series.label }}</span>
              </button>
            </li>
          </ul>
        </article>

        <article class="savings-panel history-panel">
          <header>
            <h2>
              {{ t("investmentBalances.history.title") }}
              <span>{{ displayedHistory.length }}</span>
            </h2>
            <select
              v-model="historyAccount"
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
          <div class="history-list">
            <p v-if="!displayedHistory.length" class="empty-chart">
              {{ t("investmentBalances.charts.noValue") }}
            </p>
            <button
              v-for="item in displayedHistory"
              :key="`${item.account_id}:${item.date}`"
              type="button"
              @click="openCloseEdit(item)"
            >
              <i :style="{ background: accountColor(item.account_id) }" />
              <span
                ><strong>{{ accountNameFor(item.account_id) }}</strong
                ><small>{{ displayDate(item.date) }}</small></span
              >
              <span
                ><small>{{ t("investmentBalances.history.balance") }}</small
                ><strong>{{ money(item.value) }}</strong></span
              >
              <span
                ><small>{{ t("investmentBalances.contribution") }}</small
                ><strong
                  :class="{
                    positive: item.contribution > 0,
                    negative: item.contribution < 0,
                  }"
                  >{{
                    item.contribution ? signedMoney(item.contribution) : "—"
                  }}</strong
                ></span
              >
              <span
                ><small>{{ t("investmentBalances.pnl") }}</small
                ><strong :class="{ positive: item.interest > 0 }">{{
                  item.interest ? signedMoney(item.interest) : "—"
                }}</strong></span
              >
            </button>
          </div>
        </article>
      </div>
    </template>

    <dialog ref="accountDialog" class="savings-dialog">
      <form @submit.prevent="saveAccount">
        <header>
          <div>
            <p class="section-label">
              {{ t("investmentBalances.accountDialog.eyebrow") }}
            </p>
            <h2>
              {{
                accountMode === "create"
                  ? t("investmentBalances.accountDialog.createTitle")
                  : t("investmentBalances.accountDialog.editTitle")
              }}
            </h2>
          </div>
        </header>
        <div class="dialog-fields">
          <label
            ><span>{{ t("common.name") }}</span
            ><input v-model="accountName" required /></label
          ><label
            ><span>{{ t("investmentBalances.platforms") }}</span
            ><input v-model="accountPlatform" /></label
          ><label
            ><span>{{ t("investmentBalances.accountDialog.currency") }}</span
            ><input
              v-model="accountCurrency"
              maxlength="3"
              minlength="3"
              pattern="[A-Za-z]{3}"
              required /></label
          ><label class="wide"
            ><span>{{ t("common.type") }}</span
            ><input
              v-model="accountType"
              :placeholder="
                t('investmentBalances.accountDialog.typePlaceholder')
              "
          /></label>
        </div>
        <p v-if="accountError" class="dialog-error">{{ accountError }}</p>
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
            }}</button
          ><i /><button type="button" @click="accountDialog?.close()">
            {{ t("common.cancel") }}</button
          ><button class="primary" type="submit">
            {{
              accountBusy
                ? t("common.saving")
                : t("investmentBalances.actions.saveAccount")
            }}
          </button>
        </footer>
      </form>
    </dialog>

    <dialog ref="closeDialog" class="savings-dialog">
      <form @submit.prevent="saveClose">
        <header>
          <div>
            <p class="section-label">
              {{ t("investmentBalances.closeDialog.eyebrow") }}
            </p>
            <h2>
              {{
                closeMode === "create"
                  ? t("investmentBalances.closeDialog.createTitle")
                  : t("investmentBalances.closeDialog.editTitle")
              }}
            </h2>
          </div>
        </header>
        <div class="dialog-fields">
          <label
            ><span>{{ t("common.account") }}</span
            ><select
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
            </select></label
          ><label
            ><span>{{ t("common.month") }}</span
            ><input v-model="closeMonth" type="month" required /></label
          ><label
            ><span>{{ t("investmentBalances.closeDialog.finalBalance") }}</span
            ><input
              v-model="closeValue"
              type="number"
              step="0.01"
              required /></label
          ><label
            ><span>{{ t("investmentBalances.closeDialog.contribution") }}</span
            ><input
              v-model="closeContribution"
              type="number"
              step="0.01" /></label
          ><label class="wide"
            ><span>{{ t("investmentBalances.closeDialog.explicitPnl") }}</span
            ><input v-model="closePnl" type="number" step="0.01" /><small>{{
              t("investmentBalances.closeDialog.calculationHelp")
            }}</small></label
          >
        </div>
        <div class="calculated-result">
          <span>{{
            closePnl === ""
              ? t("investmentBalances.closeDialog.calculatedPnl")
              : t("investmentBalances.closeDialog.providedPnl")
          }}</span
          ><strong
            :class="{ positive: projectedPnl >= 0, negative: projectedPnl < 0 }"
            >{{ signedMoney(projectedPnl) }}</strong
          >
        </div>
        <p v-if="closeError" class="dialog-error">{{ closeError }}</p>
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
            }}</button
          ><i /><button type="button" @click="closeDialog?.close()">
            {{ t("common.cancel") }}</button
          ><button class="primary" type="submit">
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

<style scoped src="./balanceAccounts.css"></style>
