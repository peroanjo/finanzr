<script setup lang="ts">
import { computed, ref, watch } from "vue";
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
import { balanceSectionMessages } from "../i18n/balanceSectionMessages";
import { useSessionStore } from "../stores/session";
import { useRequestGuard } from "../composables/useRequestGuard";
import type {
  BalanceAccount,
  BalanceSnapshot,
  WorkspaceSection,
} from "../types/api";

registerMessages(balanceSectionMessages);
registerMessages(balanceChartMessages);

type Range = "6m" | "12m" | "24m" | "all";
type ChartMode = "total" | "accounts" | "breakdown";

const sortColumns = [
  { key: "name", label: "common.account" },
  { key: "owner", label: "balanceSection.accounts.columnOwner" },
  { key: "status", label: "balanceSection.accounts.status" },
  { key: "balance", label: "balanceSection.accounts.latestBalance" },
] as const;

type SortKey = (typeof sortColumns)[number]["key"];

const props = defineProps<{ section: WorkspaceSection; readOnly?: boolean }>();
const { t, n, d, locale } = useI18n();
const session = useSessionStore();
const sectionConfig = computed(() =>
  props.section.engine === "balance_accounts" ? props.section.config : {},
);
const preset = computed(
  () => sectionConfig.value.terminology_preset ?? "generic",
);
const allowContributions = computed(
  () => sectionConfig.value.allow_contributions ?? true,
);
const isLiquid = computed(() => props.section.patrimony_bucket === "liquid");
const manualInterest = computed(() =>
  ["savings", "liquidity", "deposits"].includes(preset.value),
);
const activeWorkspace = computed(() =>
  session.user?.workspaces.find(
    (item) => item.id === session.user?.active_workspace_id,
  ),
);
const readOnly = computed(() =>
  Boolean(
    props.section.archived_at ||
    session.user?.role === "demo" ||
    activeWorkspace.value?.role === "viewer" ||
    props.readOnly,
  ),
);
const sectionPath = computed(() => `/sections/${props.section.id}`);
const sectionGuard = useRequestGuard();
const loadGuard = useRequestGuard();

function term(
  key: keyof typeof balanceSectionMessages.en.balanceSection.presets.generic,
) {
  return t(`balanceSection.presets.${preset.value}.${key}`);
}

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
    { key: "6m", label: t("balanceSection.ranges.sixMonths"), months: 6 },
    { key: "12m", label: t("balanceSection.ranges.oneYear"), months: 12 },
    { key: "24m", label: t("balanceSection.ranges.twoYears"), months: 24 },
    { key: "all", label: t("balanceSection.ranges.all") },
  ],
);

const accounts = ref<BalanceAccount[]>([]);
const editableAccounts = computed(() => accounts.value.filter(canEdit));
const editingAccount = computed(() =>
  accounts.value.find((item) => item.id === editingAccountId.value),
);

function canEdit(account: BalanceAccount) {
  return !readOnly.value && account.can_edit;
}

function canEditSnapshot(item: BalanceSnapshot) {
  return editableAccounts.value.some(
    (account) => account.id === item.account_id,
  );
}
const history = ref<BalanceSnapshot[]>([]);
const loading = ref(true);
const error = ref("");
const range = ref<Range>("12m");
const chartMode = ref<ChartMode>("total");
const hoveredTrajectoryIndex = ref<number | null>(null);
const highlightedAccountKey = ref<string | null>(null);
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
const accountType = ref("");
const accountCurrency = ref("EUR");
const accountBusy = ref(false);
const accountError = ref("");
const accountDeleteArmed = ref(false);

const closeMode = ref<"create" | "edit">("create");
const closeOriginal = ref<BalanceSnapshot | null>(null);
const closeAccountId = ref("");
const closeAccount = computed(() =>
  editableAccounts.value.find(({ id }) => id === closeAccountId.value),
);
const closeAllowsContributions = computed(
  () => allowContributions.value && closeAccount.value?.allow_contributions,
);
const closeCurrency = computed(
  () =>
    closeOriginal.value?.currency ??
    closeAccount.value?.currency ??
    reportingCurrency.value,
);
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
const latestMonth = computed(() => months.value.at(-1) ?? "");

const visibleMonths = computed(() => {
  const amount = ranges.value.find((item) => item.key === range.value)?.months;
  if (!amount || !latestMonth.value) return months.value;
  const [year, month] = latestMonth.value.split("-").map(Number);
  const cutoff = new Date(year, month - amount, 1);
  const cutoffMonth = `${cutoff.getFullYear()}-${String(cutoff.getMonth() + 1).padStart(2, "0")}`;
  return months.value.filter((value) => value >= cutoffMonth);
});

watch(visibleMonths, () => {
  hoveredTrajectoryIndex.value = null;
  previewPnlIndex.value = null;
});

function snapshotAmount(
  snapshot: BalanceSnapshot,
  field: "value" | "contribution" | "earnings",
) {
  const base = snapshot[`base_${field}`];
  if (base !== null && snapshot.base_currency === reportingCurrency.value)
    return base;
  return snapshot.currency === reportingCurrency.value
    ? Number(snapshot[field])
    : null;
}

function snapshotValue(snapshot: BalanceSnapshot) {
  return snapshotAmount(snapshot, "value");
}

function snapshotContribution(snapshot: BalanceSnapshot) {
  return snapshotAmount(snapshot, "contribution");
}

function snapshotEarnings(snapshot: BalanceSnapshot) {
  return snapshotAmount(snapshot, "earnings");
}

const workspaceTags = useAccountWorkspaceTags(accounts);

const rows = computed(() =>
  accounts.value.map((account, index) => {
    const snapshots = history.value
      .filter((item) => item.account_id === account.id)
      .sort((a, b) => a.date.localeCompare(b.date));
    const latest = snapshots.at(-1) ?? null;
    const previous = snapshots.at(-2) ?? null;
    const value = latest ? snapshotValue(latest) : null;
    const contribution = latest ? snapshotContribution(latest) : null;
    const pnl = latest ? snapshotEarnings(latest) : null;
    const previousValue = previous ? snapshotValue(previous) : 0;
    const returnBase =
      previousValue === null || contribution === null
        ? 0
        : previousValue + Math.max(contribution, 0);
    const ownerTag = workspaceTags.value.get(account.workspace_id);
    return {
      account,
      color: palette[index % palette.length],
      snapshots,
      latest,
      previousValue,
      value,
      contribution,
      pnl,
      returnRate: returnBase && pnl !== null ? pnl / returnBase : null,
      ownerTag,
      ownerName:
        account.workspace_name ||
        (ownerTag
          ? t("balanceSection.accounts.numberedOwner", {
              number: ownerTag.number,
            })
          : t("balanceSection.accounts.unnamedOwner")),
      pnlTotal: snapshots.reduce(
        (sum, snapshot) => sum + (snapshotEarnings(snapshot) ?? 0),
        0,
      ),
      upToDate: Boolean(
        latest && latest.date.slice(0, 7) === latestMonth.value,
      ),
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
        if ((a.value === null) !== (b.value === null))
          return a.value === null ? 1 : -1;
        result = (a.value ?? 0) - (b.value ?? 0);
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
  rows.value.reduce((sum, item) => sum + (item.value ?? 0), 0),
);

const distributionSegments = computed(() =>
  totalValue.value > 0
    ? [...rows.value]
        .filter(
          (item): item is typeof item & { value: number } =>
            item.value !== null && item.value > 0,
        )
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

function valueAt(snapshots: BalanceSnapshot[], month: string) {
  const snapshot = [...snapshots]
    .reverse()
    .find((item) => item.date.slice(0, 7) <= month);
  return snapshot ? (snapshotValue(snapshot) ?? 0) : 0;
}

function monthValue(month: string) {
  return rows.value.reduce(
    (sum, row) => sum + valueAt(row.snapshots, month),
    0,
  );
}

const monthlyValues = computed(() => visibleMonths.value.map(monthValue));

const latestMonthRows = computed(() =>
  rows.value.filter((item) => item.upToDate),
);
const monthContribution = computed(() =>
  latestMonthRows.value.reduce(
    (sum, item) => sum + (item.contribution ?? 0),
    0,
  ),
);
const monthPnl = computed(() =>
  latestMonthRows.value.reduce((sum, item) => sum + (item.pnl ?? 0), 0),
);
const monthReturn = computed(() => {
  let capital = 0;
  let contributions = 0;
  let earnings = 0;
  for (const {
    previousValue,
    value,
    contribution,
    pnl,
  } of latestMonthRows.value) {
    if (
      previousValue === null ||
      value === null ||
      contribution === null ||
      pnl === null
    )
      continue;
    if (previousValue === 0 && contribution <= 0) continue;
    capital += previousValue;
    contributions += contribution;
    earnings += pnl;
  }
  const base = capital + Math.max(contributions, 0);
  return base ? earnings / base : 0;
});
const periodContributions = computed(() =>
  history.value
    .filter((item) => visibleMonths.value.includes(item.date.slice(0, 7)))
    .reduce((sum, item) => sum + (snapshotContribution(item) ?? 0), 0),
);
const periodPnl = computed(() =>
  history.value
    .filter((item) => visibleMonths.value.includes(item.date.slice(0, 7)))
    .reduce((sum, item) => sum + (snapshotEarnings(item) ?? 0), 0),
);
const accumulatedPnl = computed(() =>
  history.value.reduce((sum, item) => sum + (snapshotEarnings(item) ?? 0), 0),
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
  return t("balanceSection.hero.latestClose", {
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
    .reduce((sum, item) => sum + (snapshotEarnings(item) ?? 0), 0);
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
    gainLabel: term("accumulatedEarnings"),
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
          .reduce(
            (sum, snapshot) => sum + (snapshotEarnings(snapshot) ?? 0),
            0,
          ),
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
    .filter(
      (item) =>
        item.date < closingDate && item.date !== closeOriginal.value?.date,
    )
    .at(-1);
  if (!previous) return 0;
  const original = closeOriginal.value;
  const rate = original?.date === closingDate ? original.fx_rate_to_base : null;
  const previousBalance =
    rate &&
    previous.base_currency === original?.base_currency &&
    previous.base_value !== null
      ? previous.base_value / rate
      : previous.currency === closeCurrency.value
        ? Number(previous.value)
        : null;
  if (previousBalance === null) return null;
  return (
    Number(closeValue.value || 0) -
    previousBalance -
    Number(
      (closeAllowsContributions.value
        ? closeContribution.value
        : original?.contribution) || 0,
    )
  );
});

const money = (value: number) => n(value, "currency");
const percentage = (value: number) => n(value, "percent");
const signedMoney = (value: number) =>
  `${value >= 0 ? "+" : "−"}${money(Math.abs(value))}`;
const signedPercent = (value: number) =>
  `${value >= 0 ? "+" : "−"}${percentage(Math.abs(value))}`;
const displayAmount = (value: number | null, signed = false) =>
  value === null
    ? t("balanceSection.history.unavailable")
    : signed
      ? signedMoney(value)
      : money(value);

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
    t("balanceSection.accountFallback", { id })
  );
}

function accountColor(id: string) {
  return rows.value.find((item) => item.account.id === id)?.color ?? palette[0];
}

function openAccountCreate() {
  if (accountBusy.value || readOnly.value) return;
  accountMode.value = "create";
  editingAccountId.value = null;
  accountName.value = "";
  accountPlatform.value = "";
  accountType.value =
    sectionConfig.value.default_subtype || term("defaultSubtype");
  accountCurrency.value =
    activeWorkspace.value?.base_currency ?? reportingCurrency.value;
  accountError.value = "";
  accountDeleteArmed.value = false;
  accountDialog.value?.showModal();
}

function openAccountEdit(account: BalanceAccount) {
  if (accountBusy.value || !canEdit(account)) return;
  accountMode.value = "edit";
  editingAccountId.value = account.id;
  accountName.value = account.name;
  accountPlatform.value = account.platform;
  accountType.value = account.subtype;
  accountCurrency.value = account.currency;
  accountError.value = "";
  accountDeleteArmed.value = false;
  accountDialog.value?.showModal();
}

async function changeAccount(
  path: string,
  options: RequestInit,
  errorKey: string,
) {
  const isCurrent = sectionGuard.capture();
  accountBusy.value = true;
  accountError.value = "";
  try {
    await api(path, options);
    if (!isCurrent()) return;
    accountDialog.value?.close();
    await load();
  } catch (reason) {
    if (isCurrent())
      accountError.value =
        reason instanceof Error ? reason.message : t(errorKey);
  } finally {
    if (isCurrent()) accountBusy.value = false;
  }
}

async function saveAccount() {
  if (accountBusy.value || readOnly.value) return;
  const item = editingAccount.value;
  if (accountMode.value === "edit" && (!item || !canEdit(item))) return;
  const path = `${sectionPath.value}/accounts${item ? `/${item.id}` : ""}`;
  await changeAccount(
    path,
    json(item ? "PATCH" : "POST", {
      name: accountName.value,
      platform: accountPlatform.value,
      subtype: accountType.value,
      currency: accountCurrency.value.trim().toUpperCase(),
    }),
    "balanceSection.errors.saveAccount",
  );
}

async function removeAccount() {
  const item = editingAccount.value;
  if (accountBusy.value || readOnly.value || !item?.can_delete) return;
  if (!accountDeleteArmed.value) {
    accountDeleteArmed.value = true;
    return;
  }
  await changeAccount(
    `${sectionPath.value}/accounts/${item.id}`,
    { method: "DELETE" },
    "balanceSection.errors.deleteAccount",
  );
}

function openCloseCreate(accountId?: string) {
  if (closeBusy.value) return;
  const item = accountId
    ? editableAccounts.value.find(({ id }) => id === accountId)
    : editableAccounts.value[0];
  if (!item) return;
  closeMode.value = "create";
  closeOriginal.value = null;
  closeAccountId.value = item.id;
  closeMonth.value = new Date().toISOString().slice(0, 7);
  seedCloseFromAccount();
  closeError.value = "";
  closeDeleteArmed.value = false;
  closeDialog.value?.showModal();
}

function seedCloseFromAccount() {
  if (closeMode.value !== "create") return;
  const account = rows.value.find(
    (item) => item.account.id === closeAccountId.value,
  );
  closeValue.value =
    account?.latest?.currency === closeCurrency.value
      ? account.latest.value
      : "";
  closeContribution.value = "";
  closePnl.value = "";
}

function openCloseEdit(item: BalanceSnapshot) {
  if (closeBusy.value || !canEditSnapshot(item)) return;
  closeMode.value = "edit";
  closeOriginal.value = item;
  closeAccountId.value = item.account_id;
  closeMonth.value = item.date.slice(0, 7);
  closeValue.value = item.value;
  closeContribution.value = item.contribution;
  closePnl.value = item.earnings;
  closeError.value = "";
  closeDeleteArmed.value = false;
  closeDialog.value?.showModal();
}

async function changeClose(
  path: string,
  options: RequestInit,
  errorKey: string,
) {
  const isCurrent = sectionGuard.capture();
  closeBusy.value = true;
  closeError.value = "";
  try {
    await api(path, options);
    if (!isCurrent()) return;
    closeDialog.value?.close();
    await load();
  } catch (reason) {
    if (isCurrent())
      closeError.value = reason instanceof Error ? reason.message : t(errorKey);
  } finally {
    if (isCurrent()) closeBusy.value = false;
  }
}

async function saveClose() {
  if (closeBusy.value || !closeAccount.value) return;
  const original = closeOriginal.value;
  const path = `${sectionPath.value}/history${original ? `/${original.account_id}/${original.date}` : ""}`;
  const payload = {
    ...(original ? {} : { account_id: closeAccountId.value }),
    ...(original?.date.startsWith(closeMonth.value)
      ? {}
      : { date: monthEndDate(closeMonth.value) }),
    value: closeValue.value,
    ...(closeAllowsContributions.value
      ? { contribution: closeContribution.value || "0" }
      : {}),
    earnings: closePnl.value || (manualInterest.value ? "0" : null),
  };
  await changeClose(
    path,
    json(original ? "PATCH" : "POST", payload),
    "balanceSection.errors.saveClose",
  );
}

async function removeClose() {
  const original = closeOriginal.value;
  if (closeBusy.value || !original || !canEditSnapshot(original)) return;
  if (!closeDeleteArmed.value) {
    closeDeleteArmed.value = true;
    return;
  }
  await changeClose(
    `${sectionPath.value}/history/${original.account_id}/${original.date}`,
    { method: "DELETE" },
    "balanceSection.errors.deleteClose",
  );
}

async function load() {
  const isCurrent = loadGuard.start(sectionGuard.capture());
  const path = sectionPath.value;
  loading.value = true;
  error.value = "";
  try {
    const [nextAccounts, nextHistory] = await Promise.all([
      api<BalanceAccount[]>(`${path}/accounts`),
      api<BalanceSnapshot[]>(`${path}/history`),
    ]);
    if (!isCurrent()) return;
    accounts.value = nextAccounts;
    history.value = nextHistory;
  } catch (reason) {
    if (isCurrent())
      error.value =
        reason instanceof Error
          ? reason.message
          : t("balanceSection.errors.load");
  } finally {
    if (isCurrent()) loading.value = false;
  }
}

watch(
  () => props.section.id,
  () => {
    sectionGuard.invalidate();
    if (accountDialog.value?.open) accountDialog.value.close();
    if (closeDialog.value?.open) closeDialog.value.close();
    accountBusy.value = false;
    closeBusy.value = false;
    expandedAccount.value = null;
    hoveredAccountId.value = null;
    historyAccount.value = "all";
    hiddenPnlAccounts.value = new Set();
    selectedPnlMonth.value = null;
    accounts.value = [];
    history.value = [];
    void load();
  },
  { immediate: true, flush: "sync" },
);
</script>

<template>
  <section class="ba-shell" aria-live="polite" :aria-label="section.name">
    <div
      v-if="loading"
      class="ba-loading"
      :aria-label="t('balanceSection.loading')"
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
        <strong>{{ t("balanceSection.errors.title") }}</strong>
        <p>{{ error }}</p>
      </div>
      <button type="button" @click="load">{{ t("common.retry") }}</button>
    </article>

    <template v-else>
      <Teleport v-if="!readOnly" to="#app-topbar-page-actions">
        <div class="ba-topbar-actions">
          <button type="button" @click="openAccountCreate">
            + {{ term("newAccount") }}
          </button>
          <button
            class="primary"
            type="button"
            :disabled="!editableAccounts.length"
            @click="openCloseCreate()"
          >
            + {{ term("recordClose") }}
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
            t("balanceSection.accounts.pendingCount", {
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

      <article class="ba-hero" aria-labelledby="section-total-title">
        <header class="ba-hero-top">
          <div class="ba-hero-statement">
            <div class="ba-hero-eyebrow">
              <h2 id="section-total-title">
                {{ section.name }}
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
                    {{ t("balanceSection.hero.startOfPeriod") }}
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
                {{ t("balanceSection.charts.needHistory") }}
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
              {{ t("balanceSection.chartModes.total") }}
            </button>
            <button
              type="button"
              :class="{ active: chartMode === 'accounts' }"
              :aria-pressed="chartMode === 'accounts'"
              @click="chartMode = 'accounts'"
            >
              {{ t("balanceSection.chartModes.accounts") }}
            </button>
            <button
              type="button"
              :class="{ active: chartMode === 'breakdown' }"
              :aria-pressed="chartMode === 'breakdown'"
              @click="chartMode = 'breakdown'"
            >
              {{ term("breakdown") }}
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
            :highlighted-key="highlightedAccountKey"
            :total-label="section.name"
            :chart-label="term('valueTitle')"
            @hover="hoveredTrajectoryIndex = $event"
          />
          <p v-else class="ba-empty-chart">
            {{ t("balanceSection.charts.noValue") }}
          </p>

          <div
            v-if="visibleMonths.length && (rows.length || valueBreakdown)"
            class="ba-chart-legend-slot"
          >
            <ul
              v-if="chartMode === 'accounts' && rows.length"
              key="accounts"
              class="ba-chart-legend"
            >
              <li v-for="item in rows" :key="item.account.id">
                <button
                  type="button"
                  class="ba-legend-btn"
                  :class="{
                    'is-active': highlightedAccountKey === item.account.id,
                    'is-dimmed':
                      highlightedAccountKey !== null &&
                      highlightedAccountKey !== item.account.id,
                  }"
                  @mouseenter="highlightedAccountKey = item.account.id"
                  @mouseleave="highlightedAccountKey = null"
                  @focus="highlightedAccountKey = item.account.id"
                  @blur="highlightedAccountKey = null"
                >
                  <i :style="{ background: item.color }" aria-hidden="true" />
                  <span>{{ item.account.name }}</span>
                </button>
              </li>
            </ul>
            <ul
              v-else-if="chartMode === 'breakdown' && valueBreakdown"
              key="breakdown"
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
        </div>

        <dl class="ba-metrics-rail" :aria-label="t('overview.essentials')">
          <div v-if="allowContributions" class="ba-metric-cell">
            <dt>{{ t("balanceSection.metrics.periodContributions") }}</dt>
            <dd class="ba-metric-value">
              {{ signedMoney(periodContributions) }}
            </dd>
            <dd v-if="latestMonth" class="ba-metric-sub">
              {{
                t("balanceSection.metrics.lastMonthFlow", {
                  amount: signedMoney(monthContribution),
                })
              }}
            </dd>
          </div>

          <div class="ba-metric-cell">
            <dt>{{ term("periodEarnings") }}</dt>
            <dd
              class="ba-metric-value"
              :class="{ positive: periodPnl > 0, negative: periodPnl < 0 }"
            >
              {{ signedMoney(periodPnl) }}
            </dd>
            <dd class="ba-metric-sub">
              {{
                t("balanceSection.metrics.allTimePnl", {
                  amount: signedMoney(accumulatedPnl),
                })
              }}
            </dd>
          </div>

          <div class="ba-metric-cell">
            <dt>
              {{
                t(
                  isLiquid
                    ? "balanceSection.metrics.latestEarnings"
                    : "balanceSection.metrics.latestReturn",
                )
              }}
            </dt>
            <dd
              class="ba-metric-value"
              :class="{
                positive: (isLiquid ? monthPnl : monthReturn) > 0,
                negative: (isLiquid ? monthPnl : monthReturn) < 0,
              }"
            >
              {{
                latestMonth
                  ? isLiquid
                    ? signedMoney(monthPnl)
                    : signedPercent(monthReturn)
                  : "—"
              }}
            </dd>
            <dd v-if="latestMonth" class="ba-metric-sub">
              {{ formatMonthShort(latestMonth, locale)
              }}<template v-if="!isLiquid">
                · {{ signedMoney(monthPnl) }}</template
              >
            </dd>
          </div>

          <div class="ba-metric-cell">
            <dt>{{ t("balanceSection.metrics.closeStatus") }}</dt>
            <dd class="ba-metric-value">
              {{
                t("balanceSection.metrics.upToDateSummary", {
                  current: upToDateCount,
                  total: rows.length,
                })
              }}
            </dd>
            <dd class="ba-metric-sub">
              {{
                t("balanceSection.accounts.pendingCount", {
                  count: pendingAccounts,
                })
              }}
            </dd>
          </div>
        </dl>
      </article>

      <section aria-labelledby="section-accounts-title">
        <article v-if="!rows.length" class="ba-panel ba-empty-accounts">
          <h2 id="section-accounts-title" class="ba-sr-only">
            {{ t("balanceSection.accounts.title") }}
          </h2>
          <h3>{{ term("emptyTitle") }}</h3>
          <p v-if="!readOnly">
            {{ t("balanceSection.accounts.emptyDescription") }}
          </p>
          <button v-if="!readOnly" type="button" @click="openAccountCreate">
            + {{ term("newAccount") }}
          </button>
        </article>

        <template v-else>
          <article class="ba-panel">
            <header class="ba-panel-header">
              <div class="ba-panel-title">
                <h2 id="section-accounts-title">
                  {{ t("balanceSection.accounts.title") }}
                </h2>
                <span class="ba-count-badge">{{ accounts.length }}</span>
              </div>
            </header>

            <div
              v-if="distributionSegments.length"
              class="ba-dist-bar"
              role="img"
              :aria-label="t('balanceSection.accounts.distributionAria')"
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
              aria-labelledby="section-accounts-title"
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
                  <template v-if="!readOnly">{{
                    t("balanceSection.accounts.columnActions")
                  }}</template>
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
                            ? "balanceSection.accounts.current"
                            : "balanceSection.accounts.pending",
                        )
                      }}
                    </span>
                  </div>

                  <div class="ba-col-balance ba-balance-cell" role="cell">
                    <strong>{{
                      item.latest ? displayAmount(item.value) : "—"
                    }}</strong>
                    <span
                      v-if="item.value !== null && totalValue > 0"
                      class="ba-balance-meta"
                    >
                      <span
                        v-if="item.pnl"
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
                      v-if="canEdit(item.account)"
                      class="ba-row-action"
                      type="button"
                      @click="openCloseCreate(item.account.id)"
                    >
                      {{ term("recordClose") }}
                    </button>
                    <button
                      v-if="canEdit(item.account)"
                      class="ba-row-action ba-row-action-icon"
                      type="button"
                      :aria-label="
                        t('balanceSection.actions.editNamed', {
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
                      <div v-if="item.account.subtype">
                        <dt>{{ t("common.type") }}</dt>
                        <dd>{{ item.account.subtype }}</dd>
                      </div>
                      <template v-if="item.latest">
                        <div v-if="item.account.allow_contributions">
                          <dt>{{ t("balanceSection.contribution") }}</dt>
                          <dd>{{ displayAmount(item.contribution, true) }}</dd>
                        </div>
                        <div>
                          <dt>{{ term("monthlyEarnings") }}</dt>
                          <dd
                            :class="{
                              positive: (item.pnl ?? 0) > 0,
                              negative: (item.pnl ?? 0) < 0,
                            }"
                          >
                            {{ displayAmount(item.pnl, true) }}
                          </dd>
                        </div>
                        <div v-if="!isLiquid">
                          <dt>{{ t("balanceSection.return") }}</dt>
                          <dd
                            :class="{
                              positive: (item.returnRate ?? 0) > 0,
                              negative: (item.returnRate ?? 0) < 0,
                            }"
                          >
                            {{
                              item.returnRate === null
                                ? "—"
                                : percentage(item.returnRate)
                            }}
                          </dd>
                        </div>
                      </template>
                      <div>
                        <dt>
                          {{ term("accumulatedEarnings") }}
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
                          {{ t("balanceSection.accounts.latestClose") }}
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
                      <h3>{{ term("valueTitle") }}</h3>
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
                      :chart-label="term('valueTitle')"
                    />
                    <p v-else class="ba-empty-chart">
                      {{ t("balanceSection.charts.noValue") }}
                    </p>

                    <div v-if="item.snapshots.length" class="ba-detail-history">
                      <button
                        v-for="entry in [...item.snapshots].reverse()"
                        :key="entry.date"
                        type="button"
                        :disabled="!canEdit(item.account)"
                        @click="openCloseEdit(entry)"
                      >
                        <span>{{ displayDate(entry.date) }}</span>
                        <span>
                          {{ t("balanceSection.history.balance") }}
                          <strong>{{
                            displayAmount(snapshotValue(entry))
                          }}</strong>
                        </span>
                        <span>
                          <template v-if="item.account.allow_contributions">
                            {{ t("balanceSection.contribution") }}
                            <strong>{{
                              displayAmount(snapshotContribution(entry))
                            }}</strong>
                          </template>
                        </span>
                        <span>
                          {{ term("earnings") }}
                          <strong>{{
                            displayAmount(snapshotEarnings(entry), true)
                          }}</strong>
                        </span>
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </article>
        </template>
      </section>

      <div class="ba-lower-grid">
        <article
          class="ba-panel ba-bars-card"
          aria-labelledby="section-earnings-title"
        >
          <header class="ba-bars-header">
            <div>
              <h2 id="section-earnings-title">
                {{ term("monthlyEarnings") }}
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
            :chart-label="term('monthlyEarnings')"
            :average-prefix="t('balanceSection.metrics.averagePrefix')"
            @select="selectedPnlMonth = visibleMonths[$event]"
            @preview="previewPnlIndex = $event"
          />
          <div v-else class="ba-bars-empty">
            {{
              pnlSeries.length && chartLabels.length
                ? t("overview.monthly.selectSeries")
                : term("noEarnings")
            }}
          </div>
        </article>

        <article class="ba-panel ba-history-card">
          <header class="ba-panel-header">
            <div class="ba-panel-title">
              <h2>{{ t("balanceSection.history.title") }}</h2>
              <span class="ba-count-badge">{{ displayedHistory.length }}</span>
            </div>
            <select
              v-model="historyAccount"
              class="ba-history-select"
              :aria-label="t('balanceSection.history.filterAria')"
            >
              <option value="all">
                {{ t("balanceSection.history.allAccounts") }}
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
              {{ t("balanceSection.charts.noValue") }}
            </p>
            <button
              v-for="item in displayedHistory"
              :key="`${item.account_id}:${item.date}`"
              class="ba-history-row"
              type="button"
              :disabled="!canEditSnapshot(item)"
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
                <small>{{ t("balanceSection.history.balance") }}</small>
                <strong>{{ displayAmount(snapshotValue(item)) }}</strong>
              </span>
              <span class="ba-history-col is-num">
                <template v-if="allowContributions">
                  <small>{{ t("balanceSection.contribution") }}</small>
                  <strong
                    :class="{
                      positive: (snapshotContribution(item) ?? 0) > 0,
                      negative: (snapshotContribution(item) ?? 0) < 0,
                    }"
                  >
                    {{
                      snapshotContribution(item) === 0
                        ? "—"
                        : displayAmount(snapshotContribution(item), true)
                    }}
                  </strong>
                </template>
              </span>
              <span class="ba-history-col is-num">
                <small>{{ term("earnings") }}</small>
                <strong
                  :class="{
                    positive: (snapshotEarnings(item) ?? 0) > 0,
                    negative: (snapshotEarnings(item) ?? 0) < 0,
                  }"
                >
                  {{
                    snapshotEarnings(item) === 0
                      ? "—"
                      : displayAmount(snapshotEarnings(item), true)
                  }}
                </strong>
              </span>
            </button>
          </div>
        </article>
      </div>
    </template>

    <!-- Create / Edit Account Dialog -->
    <dialog v-if="!readOnly" ref="accountDialog" class="ba-dialog">
      <form @submit.prevent="saveAccount">
        <header>
          <p>{{ section.name }}</p>
          <h2>
            {{
              accountMode === "create"
                ? term("newAccount")
                : term("editAccount")
            }}
          </h2>
        </header>
        <div class="ba-dialog-fields">
          <label>
            <span>{{ t("common.name") }}</span>
            <input v-model="accountName" maxlength="160" required />
          </label>
          <label>
            <span>{{ term("platform") }}</span>
            <input v-model="accountPlatform" maxlength="160" />
          </label>
          <label>
            <span>{{ t("balanceSection.accountDialog.currency") }}</span>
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
              maxlength="80"
              :placeholder="term('defaultSubtype')"
            />
          </label>
        </div>
        <p v-if="accountError" class="ba-dialog-error">{{ accountError }}</p>
        <footer>
          <button
            v-if="!readOnly && editingAccount?.can_delete"
            :disabled="accountBusy"
            class="danger"
            type="button"
            @click="removeAccount"
          >
            {{
              accountDeleteArmed
                ? t("common.confirmDeletion")
                : t("balanceSection.actions.deleteAccount")
            }}
          </button>
          <i />
          <button type="button" @click="accountDialog?.close()">
            {{ t("common.cancel") }}
          </button>
          <button class="primary" type="submit" :disabled="accountBusy">
            {{
              accountBusy
                ? t("common.saving")
                : t("balanceSection.actions.saveAccount")
            }}
          </button>
        </footer>
      </form>
    </dialog>

    <!-- Create / Edit Monthly Close Dialog -->
    <dialog v-if="!readOnly" ref="closeDialog" class="ba-dialog">
      <form @submit.prevent="saveClose">
        <header>
          <p>{{ section.name }}</p>
          <h2>
            {{
              closeMode === "create" ? term("createClose") : term("editClose")
            }}
          </h2>
        </header>
        <div class="ba-dialog-fields">
          <label>
            <span>{{ t("common.account") }}</span>
            <select
              v-model="closeAccountId"
              required
              :disabled="closeMode === 'edit'"
              @change="seedCloseFromAccount"
            >
              <option
                v-for="item in editableAccounts"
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
            <span
              >{{ t("balanceSection.closeDialog.finalBalance") }} ({{
                closeCurrency
              }})</span
            >
            <input
              :value="closeValue"
              type="number"
              step="any"
              required
              @input="closeValue = ($event.target as HTMLInputElement).value"
            />
          </label>
          <label v-if="closeAllowsContributions">
            <span>{{ t("balanceSection.closeDialog.contribution") }}</span>
            <input
              :value="closeContribution"
              type="number"
              step="any"
              @input="
                closeContribution = ($event.target as HTMLInputElement).value
              "
            />
          </label>
          <label class="wide">
            <span>{{ term("earningsInput") }}</span>
            <input
              :value="closePnl"
              type="number"
              step="any"
              @input="closePnl = ($event.target as HTMLInputElement).value"
            />
            <small v-if="!manualInterest">{{
              t(
                closeAllowsContributions
                  ? "balanceSection.closeDialog.calculationHelp"
                  : "balanceSection.closeDialog.calculationHelpWithoutContribution",
              )
            }}</small>
          </label>
        </div>
        <div v-if="!manualInterest" class="ba-calculated-result">
          <span>
            {{
              closePnl === ""
                ? term("calculatedEarnings")
                : term("providedEarnings")
            }}
          </span>
          <strong
            :class="{
              positive: projectedPnl !== null && projectedPnl >= 0,
              negative: projectedPnl !== null && projectedPnl < 0,
            }"
          >
            {{
              projectedPnl === null
                ? t("balanceSection.history.unavailable")
                : n(projectedPnl, { key: "currency", currency: closeCurrency })
            }}
          </strong>
        </div>
        <p v-if="closeError" class="ba-dialog-error" role="alert">
          {{ closeError }}
        </p>
        <footer>
          <button
            v-if="closeMode === 'edit' && !readOnly"
            :disabled="closeBusy"
            class="danger"
            type="button"
            @click="removeClose"
          >
            {{
              closeDeleteArmed
                ? t("common.confirmDeletion")
                : t("balanceSection.actions.deleteClose")
            }}
          </button>
          <i />
          <button type="button" @click="closeDialog?.close()">
            {{ t("common.cancel") }}
          </button>
          <button class="primary" type="submit" :disabled="closeBusy">
            {{
              closeBusy
                ? t("common.saving")
                : t("balanceSection.actions.saveClose")
            }}
          </button>
        </footer>
      </form>
    </dialog>
  </section>
</template>

<style scoped src="./balanceAccounts.css"></style>
<style src="../components/accounts/accountsNext.css"></style>
