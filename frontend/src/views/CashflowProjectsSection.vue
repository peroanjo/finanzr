<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { api, json } from "../api/client";
import CrowdfundingTimeline, {
  type TimelineProjectItem,
} from "../components/crowdfunding/CrowdfundingTimeline.vue";
import { splitCurrencyParts } from "../components/overview/overviewPalette";
import { useRequestGuard } from "../composables/useRequestGuard";
import { registerMessages, reportingCurrency } from "../i18n";
import { cashflowSectionMessages } from "../i18n/catalog";
import { useSessionStore } from "../stores/session";
import type {
  CashflowProject,
  CashflowSectionConfig,
  CashflowTerminologyPreset,
  WorkspaceSection,
} from "../types/api";

registerMessages(cashflowSectionMessages);

const props = defineProps<{ section: WorkspaceSection; readOnly?: boolean }>();
const { t, n, d, locale } = useI18n();
const session = useSessionStore();

type HeroView = "horizon" | "platforms";
type SortKey = "name" | "maturity" | "irr" | "expectedNet" | "liveCapital";

const DAY = 86_400_000;
const platformColors = [
  "var(--cf-c1)",
  "var(--cf-c2)",
  "var(--cf-c3)",
  "var(--cf-c4)",
  "var(--cf-c5)",
  "var(--cf-c6)",
];

const sectionConfig = computed<CashflowSectionConfig>(() =>
  props.section.engine === "cashflow_projects"
    ? props.section.config
    : { terminology_preset: "projects", default_tax_rate: null },
);

const preset = computed<CashflowTerminologyPreset>(
  () => sectionConfig.value.terminology_preset ?? "projects",
);

const activeWorkspace = computed(
  () =>
    session.user?.workspaces.find(
      (item) => item.id === props.section.workspace_id,
    ) ??
    session.user?.workspaces.find(
      (item) => item.id === session.user?.active_workspace_id,
    ),
);

const readOnly = computed(() =>
  Boolean(
    props.readOnly ||
    props.section.archived_at ||
    session.user?.role === "demo" ||
    activeWorkspace.value?.role === "viewer",
  ),
);

const installationDefaultTaxRate = computed(
  () => session.user?.default_crowdfunding_tax_rate ?? 19,
);

const sectionDefaultTaxRate = computed<number | null>(() => {
  const raw = sectionConfig.value.default_tax_rate;
  if (raw === null || raw === undefined || raw === "") return null;
  const parsed = Number(raw);
  return Number.isFinite(parsed) ? parsed : null;
});

const effectiveSectionTaxRate = computed(
  () => sectionDefaultTaxRate.value ?? installationDefaultTaxRate.value,
);

const sectionPath = computed(() => `/sections/${props.section.id}`);
const sectionGuard = useRequestGuard();
const loadGuard = useRequestGuard();

function presetText(
  key: keyof typeof cashflowSectionMessages.en.cashflowSection.presets.projects,
  params?: Record<string, unknown>,
) {
  return params
    ? t(`cashflowSection.presets.${preset.value}.${key}`, params)
    : t(`cashflowSection.presets.${preset.value}.${key}`);
}

function presetCount(
  key: "activeCount" | "completedCount" | "completedBadge",
  count: number,
) {
  return t(`cashflowSection.presets.${preset.value}.${key}`, { count });
}

const projects = ref<CashflowProject[]>([]);
const loading = ref(true);
const error = ref("");
const heroView = ref<HeroView>("horizon");
const selectedPlatform = ref("all");
const expandedProjectId = ref<string | null>(null);
const projectSort = ref<{
  key: SortKey;
  direction: "ascending" | "descending";
} | null>(null);

const editor = ref<HTMLDialogElement>();
const editorMode = ref<"create" | "edit">("create");
const editingId = ref<string | null>(null);
const busy = ref(false);
const editorError = ref("");
const deleteArmed = ref(false);

interface CashflowMovementForm {
  id?: string;
  flow_type: "capital_return" | "profit";
  effective_date: string;
  amount: string;
  note: string;
}

interface ProjectForm {
  name: string;
  platform: string;
  status: CashflowProject["status"];
  initial_capital: string;
  new_capital: string;
  expected_profit: string;
  expected_irr_percent: string;
  expected_term_months: string;
  start_date: string;
  maturity_date: string;
  tax_rate: string;
  movements: CashflowMovementForm[];
  origin: string;
}

const emptyForm = (): ProjectForm => ({
  name: "",
  platform: "",
  status: "active",
  initial_capital: "",
  new_capital: "",
  expected_profit: "",
  expected_irr_percent: "",
  expected_term_months: "",
  start_date: new Date().toISOString().slice(0, 10),
  maturity_date: "",
  tax_rate: "",
  movements: [],
  origin: "",
});
const form = ref<ProjectForm>(emptyForm());

const editingProject = computed(() =>
  editingId.value === null
    ? null
    : (projects.value.find((item) => item.id === editingId.value) ?? null),
);

function canEditProject(item: CashflowProject | null | undefined) {
  return Boolean(!readOnly.value && item && item.can_edit);
}

function canDeleteProject(item: CashflowProject | null | undefined) {
  return Boolean(!readOnly.value && item && item.can_delete);
}

const editorDefaultTaxRate = computed(() => {
  if (editorMode.value === "edit" && editingProject.value) {
    return (
      editingProject.value.effective_default_tax_rate ??
      effectiveSectionTaxRate.value
    );
  }
  return effectiveSectionTaxRate.value;
});

const editorTaxPlaceholder = computed(() => {
  const rate = editorDefaultTaxRate.value;
  const usesSectionDefault =
    editorMode.value === "edit" && editingProject.value
      ? editingProject.value.effective_default_tax_rate !==
          installationDefaultTaxRate.value ||
        (!editingProject.value.is_shared &&
          sectionDefaultTaxRate.value !== null)
      : sectionDefaultTaxRate.value !== null;
  return t(
    usesSectionDefault
      ? "cashflowSection.taxSource.sectionDefaultPlaceholder"
      : "cashflowSection.taxSource.defaultPlaceholder",
    { rate },
  );
});

function liveCapital(item: CashflowProject) {
  return Math.max(
    0,
    (item.initial_capital || 0) - (item.returned_capital || 0),
  );
}

function isCompleted(item: CashflowProject) {
  return item.status === "completed" || liveCapital(item) === 0;
}

function estimatedProfit(item: CashflowProject) {
  if (item.expected_profit !== null && item.expected_profit !== undefined) {
    return item.expected_profit;
  }
  return (
    (((liveCapital(item) * (item.expected_irr_percent || 0)) / 100) *
      (item.expected_term_months || 0)) /
    12
  );
}

function itemDefaultTaxRate(item: CashflowProject) {
  return item.effective_default_tax_rate ?? effectiveSectionTaxRate.value;
}

function itemTaxRate(item: CashflowProject) {
  return item.tax_rate ?? itemDefaultTaxRate(item);
}

function itemTaxSourceLabel(item: CashflowProject) {
  if (item.tax_rate !== null && item.tax_rate !== undefined) {
    return t("cashflowSection.taxSource.project");
  }
  if (!item.is_shared && sectionDefaultTaxRate.value !== null) {
    return t("cashflowSection.taxSource.section");
  }
  if (itemDefaultTaxRate(item) !== installationDefaultTaxRate.value) {
    return t("cashflowSection.taxSource.section");
  }
  return t("cashflowSection.taxSource.installation");
}

function projectNet(item: CashflowProject, gross: number) {
  if (gross <= 0) return gross;
  return gross * (1 - itemTaxRate(item) / 100);
}

function realizedNet(item: CashflowProject) {
  return (
    item.net_realized_profit ?? projectNet(item, item.realized_profit || 0)
  );
}

function expectedNet(item: CashflowProject) {
  return item.net_expected_profit ?? projectNet(item, estimatedProfit(item));
}

function sumBy(pick: (item: CashflowProject) => number) {
  return projects.value.reduce((sum, item) => sum + (pick(item) || 0), 0);
}

const activeProjects = computed(() =>
  projects.value.filter(
    (item) => item.status === "active" && liveCapital(item) > 0,
  ),
);
const completedProjects = computed(() => projects.value.filter(isCompleted));
const activeProjectCards = computed(() =>
  projects.value.filter((item) => !isCompleted(item)),
);

const activePlatforms = computed(() =>
  [
    ...new Set(
      activeProjectCards.value.map(
        (item) => item.platform || t("cashflowSection.platforms.noPlatform"),
      ),
    ),
  ].sort(),
);

const collator = computed(
  () => new Intl.Collator(locale.value, { numeric: true, sensitivity: "base" }),
);

const visibleActiveProjects = computed(() => {
  const filtered =
    selectedPlatform.value === "all"
      ? activeProjectCards.value
      : activeProjectCards.value.filter(
          (item) =>
            (item.platform || t("cashflowSection.platforms.noPlatform")) ===
            selectedPlatform.value,
        );
  const sort = projectSort.value;
  if (!sort) return filtered;
  const compare = collator.value.compare;
  const sign = sort.direction === "ascending" ? 1 : -1;
  return [...filtered].sort((a, b) => {
    let result = 0;
    switch (sort.key) {
      case "name":
        result = compare(a.name, b.name);
        break;
      case "maturity":
        result = (a.maturity_date ?? "9999-12-31").localeCompare(
          b.maturity_date ?? "9999-12-31",
        );
        break;
      case "irr":
        result = (a.expected_irr_percent || 0) - (b.expected_irr_percent || 0);
        break;
      case "expectedNet":
        result = expectedNet(a) - expectedNet(b);
        break;
      case "liveCapital":
        result = liveCapital(a) - liveCapital(b);
        break;
    }
    return sign * result || compare(a.name, b.name);
  });
});

function toggleSort(key: SortKey) {
  const current = projectSort.value;
  const direction =
    current?.key === key
      ? current.direction === "ascending"
        ? "descending"
        : "ascending"
      : key === "name" || key === "maturity"
        ? "ascending"
        : "descending";
  projectSort.value = { key, direction };
}

function ariaSort(key: SortKey): "ascending" | "descending" | "none" {
  return projectSort.value?.key === key ? projectSort.value.direction : "none";
}

const totalInitial = computed(() => sumBy((item) => item.initial_capital));
const totalNewCapital = computed(() => sumBy((item) => item.new_capital));
const totalReturned = computed(() => sumBy((item) => item.returned_capital));
const totalLive = computed(() => sumBy(liveCapital));
const totalProfitNet = computed(() =>
  projects.value.reduce((sum, item) => sum + realizedNet(item), 0),
);
const totalExpectedGross = computed(() => sumBy(estimatedProfit));
const totalExpectedNet = computed(() =>
  projects.value.reduce((sum, item) => sum + expectedNet(item), 0),
);

const displayedLiveParts = computed(() =>
  splitCurrencyParts(totalLive.value, locale.value, reportingCurrency.value),
);

const weightedIrr = computed(() => {
  const weight = activeProjects.value.reduce(
    (sum, item) => sum + liveCapital(item),
    0,
  );
  if (!weight) return 0;
  return (
    activeProjects.value.reduce(
      (sum, item) => sum + item.expected_irr_percent * liveCapital(item),
      0,
    ) / weight
  );
});

const returnedShare = computed(() =>
  totalInitial.value
    ? Math.min(100, (totalReturned.value / totalInitial.value) * 100)
    : 0,
);
const liveShare = computed(() => Math.max(0, 100 - returnedShare.value));

const platformExposures = computed(() => {
  const byPlatform = new Map<
    string,
    { capital: number; count: number; weightedIrrSum: number }
  >();
  for (const item of activeProjects.value) {
    const name = item.platform || t("cashflowSection.platforms.noPlatform");
    const cap = liveCapital(item);
    const cur = byPlatform.get(name) ?? {
      capital: 0,
      count: 0,
      weightedIrrSum: 0,
    };
    cur.capital += cap;
    cur.count += 1;
    cur.weightedIrrSum += item.expected_irr_percent * cap;
    byPlatform.set(name, cur);
  }
  const total = totalLive.value;
  return [...byPlatform.entries()]
    .sort((a, b) => b[1].capital - a[1].capital)
    .map(([name, data], index) => ({
      name,
      capital: data.capital,
      count: data.count,
      share: total > 0 ? data.capital / total : 0,
      avgIrr: data.capital > 0 ? data.weightedIrrSum / data.capital : 0,
      color: platformColors[index % platformColors.length],
    }));
});

const platformColorMap = computed(() => {
  const map = new Map<string, string>();
  for (const entry of platformExposures.value) {
    map.set(entry.name, entry.color);
  }
  let idx = map.size;
  for (const item of projects.value) {
    const name = item.platform || t("cashflowSection.platforms.noPlatform");
    if (!map.has(name)) {
      map.set(name, platformColors[idx % platformColors.length]);
      idx += 1;
    }
  }
  return map;
});

function platformColor(platform: string) {
  const key = platform || t("cashflowSection.platforms.noPlatform");
  return platformColorMap.value.get(key) ?? platformColors[0];
}

const timelineItems = computed<TimelineProjectItem[]>(() =>
  [...activeProjects.value]
    .filter((item) => item.start_date && item.maturity_date)
    .map((item) => {
      const startMs = Date.parse(`${item.start_date.slice(0, 10)}T00:00:00`);
      const endMs = Date.parse(
        `${(item.maturity_date ?? "").slice(0, 10)}T00:00:00`,
      );
      return { item, startMs, endMs };
    })
    .filter(
      ({ startMs, endMs }) =>
        Number.isFinite(startMs) && Number.isFinite(endMs) && endMs >= startMs,
    )
    .sort((a, b) => a.endMs - b.endMs)
    .map(({ item, startMs, endMs }) => ({
      id: item.id,
      name: item.name,
      platform: item.platform || t("cashflowSection.platforms.noPlatform"),
      color: platformColor(item.platform),
      startMs,
      endMs,
      startLabel: displayDate(item.start_date),
      endLabel: displayDate(item.maturity_date),
      liveCapital: liveCapital(item),
      expectedNet: expectedNet(item),
      irrLabel: percent(item.expected_irr_percent, 1),
      countdownLabel: maturityCopy(item),
      overdue: isOverdue(item),
      progress: projectProgress(item),
    })),
);

const money = (value: number) => n(value, "currency");
const signedMoney = (value: number) =>
  `${value >= 0 ? "+" : "−"}${money(Math.abs(value))}`;
function percent(value: number, maximumFractionDigits = 1) {
  return n(value / 100, {
    style: "percent",
    maximumFractionDigits,
  });
}

function displayDate(value: string | null) {
  if (!value) return t("cashflowSection.noDate");
  const [year, month, day] = value.slice(0, 10).split("-");
  return year && month && day
    ? d(new Date(Number(year), Number(month) - 1, Number(day)), "short")
    : t("cashflowSection.noDate");
}

function projectProgress(item: CashflowProject) {
  if (isCompleted(item)) return 100;
  if (!item.start_date || !item.maturity_date) return 0;
  const start = Date.parse(`${item.start_date.slice(0, 10)}T00:00:00`);
  const end = Date.parse(`${item.maturity_date.slice(0, 10)}T00:00:00`);
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start)
    return 0;
  return Math.min(
    100,
    Math.max(0, ((Date.now() - start) / (end - start)) * 100),
  );
}

function daysToMaturity(item: CashflowProject) {
  if (!item.maturity_date) return null;
  const maturity = Date.parse(`${item.maturity_date.slice(0, 10)}T00:00:00`);
  return Number.isFinite(maturity)
    ? Math.ceil((maturity - Date.now()) / DAY)
    : null;
}

function isOverdue(item: CashflowProject) {
  if (isCompleted(item)) return false;
  const days = daysToMaturity(item);
  return days !== null && days < 0;
}

function maturityCopy(item: CashflowProject) {
  if (isCompleted(item)) return t("cashflowSection.maturity.completed");
  const days = daysToMaturity(item);
  if (days === null) return t("cashflowSection.maturity.undefined");
  if (days < 0)
    return t("cashflowSection.maturity.expired", { count: Math.abs(days) });
  if (days === 0) return t("cashflowSection.maturity.today");
  return t("cashflowSection.maturity.remaining", { count: days });
}

function statusClass(item: CashflowProject) {
  if (isCompleted(item)) return "complete";
  if (item.status === "defaulted") return "risk";
  if (item.status === "cancelled") return "cancelled";
  return "active";
}

function statusLabel(item: CashflowProject) {
  return t(`cashflowSection.status.${statusClass(item)}`);
}

function toggleExpanded(id: string) {
  expandedProjectId.value = expandedProjectId.value === id ? null : id;
}

function selectTimelineProject(id: string) {
  const match = projects.value.find((item) => item.id === id);
  if (!match) return;
  if (canEditProject(match)) {
    openEdit(match);
  } else {
    toggleExpanded(match.id);
  }
}

async function load() {
  const isCurrent = loadGuard.start(sectionGuard.capture());
  const path = sectionPath.value;
  loading.value = true;
  error.value = "";
  try {
    const next = await api<CashflowProject[]>(`${path}/projects`);
    if (!isCurrent()) return;
    projects.value = next;
  } catch (reason) {
    if (isCurrent()) {
      error.value =
        reason instanceof Error
          ? reason.message
          : t("cashflowSection.errors.load");
    }
  } finally {
    if (isCurrent()) loading.value = false;
  }
}

watch(
  () => props.section.id,
  () => {
    sectionGuard.invalidate();
    if (editor.value?.open) editor.value.close();
    busy.value = false;
    editingId.value = null;
    editorError.value = "";
    deleteArmed.value = false;
    expandedProjectId.value = null;
    selectedPlatform.value = "all";
    projectSort.value = null;
    projects.value = [];
    void load();
  },
  { immediate: true, flush: "sync" },
);

function openCreate() {
  if (busy.value || readOnly.value) return;
  editorMode.value = "create";
  editingId.value = null;
  form.value = emptyForm();
  editorError.value = "";
  deleteArmed.value = false;
  editor.value?.showModal();
}

function formatDecimalInput(
  value: number | null | undefined,
  maxDecimals = 8,
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "";
  }
  const raw = String(value);
  if (!/[eE]/.test(raw)) return raw;
  const fixed = value.toFixed(maxDecimals).replace(/\.?0+$/, "");
  return fixed === "-0" || fixed === "" ? "0" : fixed;
}

function openEdit(item: CashflowProject) {
  if (busy.value || !canEditProject(item)) return;
  editorMode.value = "edit";
  editingId.value = item.id;
  form.value = {
    name: item.name,
    platform: item.platform,
    status: item.status,
    initial_capital: formatDecimalInput(item.initial_capital),
    new_capital: formatDecimalInput(item.new_capital),
    expected_profit: formatDecimalInput(item.expected_profit),
    expected_irr_percent: item.expected_irr_percent
      ? formatDecimalInput(item.expected_irr_percent, 6)
      : "",
    expected_term_months: item.expected_term_months
      ? String(item.expected_term_months)
      : "",
    start_date: item.start_date,
    maturity_date: item.maturity_date ?? "",
    tax_rate: formatDecimalInput(item.tax_rate, 2),
    movements:
      item.movements?.map((movement) => ({
        id: movement.id,
        flow_type: movement.flow_type,
        effective_date: movement.effective_date ?? "",
        amount: formatDecimalInput(movement.amount),
        note: movement.note,
      })) ?? [],
    origin: item.origin,
  };
  editorError.value = "";
  deleteArmed.value = false;
  editor.value?.showModal();
}

function decimalString(value: string | number, fallback = "0") {
  const trimmed = String(value ?? "").trim();
  return trimmed === "" ? fallback : trimmed;
}

function inputString(event: Event) {
  return (event.target as HTMLInputElement).value;
}

function addMovement(flow_type: CashflowMovementForm["flow_type"]) {
  form.value.movements.push({
    flow_type,
    effective_date: new Date().toISOString().slice(0, 10),
    amount: "",
    note: "",
  });
}

function removeMovement(index: number) {
  form.value.movements.splice(index, 1);
}

async function save() {
  if (busy.value) return;
  const current = editingProject.value;
  if (
    readOnly.value ||
    (editorMode.value === "edit" && !canEditProject(current))
  ) {
    editorError.value = t("cashflowSection.errors.readOnly");
    return;
  }
  const isCurrent = sectionGuard.capture();
  busy.value = true;
  editorError.value = "";
  const initialCapital = decimalString(form.value.initial_capital);
  const newCapital = decimalString(form.value.new_capital, "");
  const expectedProfit = decimalString(form.value.expected_profit, "");
  const expectedTerm = decimalString(form.value.expected_term_months, "");
  const taxRate = decimalString(form.value.tax_rate, "");
  const payload = {
    name: form.value.name,
    platform: form.value.platform,
    status: form.value.status,
    initial_capital: initialCapital,
    new_capital: newCapital === "" ? initialCapital : newCapital,
    expected_profit: expectedProfit === "" ? null : expectedProfit,
    expected_irr_percent: decimalString(form.value.expected_irr_percent),
    expected_term_months:
      expectedTerm === "" ? 0 : Math.trunc(Number(expectedTerm)),
    start_date: form.value.start_date,
    maturity_date: form.value.maturity_date || null,
    tax_rate: taxRate === "" ? null : taxRate,
    movements: form.value.movements.map((movement) => ({
      ...(movement.id ? { id: movement.id } : {}),
      flow_type: movement.flow_type,
      effective_date: movement.effective_date || null,
      amount: decimalString(movement.amount),
      note: movement.note,
    })),
    origin: form.value.origin,
  };
  try {
    const path =
      editorMode.value === "edit" && current
        ? `${sectionPath.value}/projects/${current.id}`
        : `${sectionPath.value}/projects`;
    const method = editorMode.value === "edit" ? "PATCH" : "POST";
    await api(path, json(method, payload));
    if (!isCurrent()) return;
    editor.value?.close();
    await load();
  } catch (reason) {
    if (isCurrent()) {
      editorError.value =
        reason instanceof Error
          ? reason.message
          : t("cashflowSection.errors.save");
    }
  } finally {
    if (isCurrent()) busy.value = false;
  }
}

async function remove() {
  const current = editingProject.value;
  if (busy.value || !canDeleteProject(current) || !current) return;
  if (!deleteArmed.value) {
    deleteArmed.value = true;
    return;
  }
  const isCurrent = sectionGuard.capture();
  busy.value = true;
  editorError.value = "";
  try {
    await api(`${sectionPath.value}/projects/${current.id}`, {
      method: "DELETE",
    });
    if (!isCurrent()) return;
    editor.value?.close();
    await load();
  } catch (reason) {
    if (isCurrent()) {
      editorError.value =
        reason instanceof Error
          ? reason.message
          : t("cashflowSection.errors.delete");
    }
  } finally {
    if (isCurrent()) busy.value = false;
  }
}
</script>

<template>
  <section class="cf-shell" aria-live="polite" :aria-label="section.name">
    <div v-if="error" class="cf-error" role="alert">
      <span class="cf-error-mark" aria-hidden="true">!</span>
      <p>{{ error }}</p>
      <button type="button" @click="load">{{ t("common.retry") }}</button>
    </div>

    <div
      v-else-if="loading"
      class="cf-loading"
      :aria-label="t('cashflowSection.loading')"
    >
      <div class="cf-skeleton cf-skeleton-hero" />
      <div class="cf-skeleton cf-skeleton-ledger" />
    </div>

    <template v-else>
      <Teleport v-if="!readOnly" to="#app-topbar-page-actions">
        <button class="cf-topbar-action" type="button" @click="openCreate">
          + {{ presetText("newAction") }}
        </button>
      </Teleport>

      <p v-if="readOnly" class="cf-readonly-banner" role="status">
        {{ t("cashflowSection.readOnlyNotice") }}
      </p>

      <!-- Zone 1: Editorial Hero + Gantt Timeline / Platform Exposure + 4-Column Rail -->
      <article
        v-if="projects.length"
        class="cf-hero"
        aria-labelledby="cf-live-capital-title"
      >
        <header class="cf-hero-top">
          <div class="cf-hero-statement">
            <div class="cf-hero-eyebrow">
              <h2 id="cf-live-capital-title">
                {{ t("cashflowSection.liveCapital") }}
              </h2>
              <span class="cf-pill">
                {{ presetCount("activeCount", activeProjects.length) }}
                ·
                {{ presetCount("completedCount", completedProjects.length) }}
              </span>
              <span v-if="sectionDefaultTaxRate !== null" class="cf-pill">
                {{
                  t("cashflowSection.hero.sectionTaxDefault", {
                    rate: percent(sectionDefaultTaxRate, 2),
                  })
                }}
              </span>
            </div>

            <p class="cf-total">
              <span v-if="displayedLiveParts.prefix">{{
                displayedLiveParts.prefix
              }}</span
              ><span>{{ displayedLiveParts.integer }}</span
              ><span v-if="displayedLiveParts.decimal" class="cf-total-frac">{{
                displayedLiveParts.decimal
              }}</span
              ><span v-if="displayedLiveParts.suffix" class="cf-total-frac">{{
                displayedLiveParts.suffix
              }}</span>
            </p>

            <div v-if="totalInitial > 0" class="cf-lifecycle-line">
              <span
                class="cf-lifecycle-bar"
                role="img"
                :aria-label="t('cashflowSection.hero.capitalDistributionAria')"
              >
                <i :style="{ width: `${liveShare}%` }" />
                <i
                  class="is-returned"
                  :style="{ width: `${returnedShare}%` }"
                />
              </span>
              <span>
                {{ presetText("inCapital", { share: percent(liveShare) }) }}
                ·
                {{
                  t("cashflowSection.hero.returned", {
                    share: percent(returnedShare),
                  })
                }}
              </span>
              <span v-if="totalReturned > 0">
                ({{
                  t("cashflowSection.hero.returnedToCash", {
                    amount: money(totalReturned),
                  })
                }})
              </span>
            </div>
          </div>

          <div
            class="cf-mode-toggle"
            role="group"
            :aria-label="t('cashflowSection.views.aria')"
          >
            <button
              type="button"
              :class="{ active: heroView === 'horizon' }"
              :aria-pressed="heroView === 'horizon'"
              @click="heroView = 'horizon'"
            >
              {{ t("cashflowSection.views.horizon") }}
            </button>
            <button
              type="button"
              :class="{ active: heroView === 'platforms' }"
              :aria-pressed="heroView === 'platforms'"
              @click="heroView = 'platforms'"
            >
              {{ t("cashflowSection.views.platforms") }}
            </button>
          </div>
        </header>

        <div class="cf-hero-stage">
          <CrowdfundingTimeline
            v-if="heroView === 'horizon'"
            :items="timelineItems"
            :today-label="t('cashflowSection.maturities.today')"
            :empty-label="t('cashflowSection.maturities.empty')"
            :timeline-label="presetText('timelineAria')"
            @select="selectTimelineProject"
          />

          <div v-else class="cf-platform-stage">
            <template v-if="platformExposures.length">
              <div
                class="cf-platform-bar"
                role="img"
                :aria-label="t('cashflowSection.views.platforms')"
              >
                <span
                  v-for="plat in platformExposures"
                  :key="plat.name"
                  :style="{ flexGrow: plat.share, background: plat.color }"
                  :title="`${plat.name} · ${percent(plat.share * 100)}`"
                />
              </div>
              <div class="cf-platform-list">
                <div
                  v-for="plat in platformExposures"
                  :key="plat.name"
                  class="cf-platform-item"
                >
                  <div class="cf-platform-left">
                    <i :style="{ background: plat.color }" aria-hidden="true" />
                    <div>
                      <strong>{{ plat.name }}</strong>
                      <small>
                        {{
                          t("cashflowSection.platforms.itemCount", {
                            count: plat.count,
                          })
                        }}
                        ·
                        {{
                          t("cashflowSection.platforms.avgIrr", {
                            irr: percent(plat.avgIrr, 2),
                          })
                        }}
                      </small>
                    </div>
                  </div>
                  <div class="cf-platform-right">
                    <strong>{{ money(plat.capital) }}</strong>
                    <small>{{ percent(plat.share * 100) }}</small>
                  </div>
                </div>
              </div>
            </template>
            <p v-else class="cf-muted-copy">
              {{ t("cashflowSection.platforms.emptyActive") }}
            </p>
          </div>
        </div>

        <dl class="cf-metrics-rail">
          <div class="cf-metric-cell">
            <dt>{{ t("cashflowSection.contributedCapital") }}</dt>
            <dd class="cf-metric-value">{{ money(totalNewCapital) }}</dd>
            <dd class="cf-metric-sub">
              {{ t("cashflowSection.hero.newMoney") }}
            </dd>
          </div>

          <div class="cf-metric-cell">
            <dt>{{ t("cashflowSection.hero.collectedProfit") }}</dt>
            <dd
              class="cf-metric-value"
              :class="{ positive: totalProfitNet > 0 }"
            >
              {{ signedMoney(totalProfitNet) }}
            </dd>
            <dd class="cf-metric-sub">
              {{ t("cashflowSection.hero.netAfterRetention") }}
            </dd>
          </div>

          <div class="cf-metric-cell">
            <dt>{{ t("cashflowSection.hero.expectedProfit") }}</dt>
            <dd
              class="cf-metric-value"
              :class="{ positive: totalExpectedNet > 0 }"
            >
              {{ signedMoney(totalExpectedNet) }}
            </dd>
            <dd class="cf-metric-sub">
              {{
                t("cashflowSection.hero.estimatedGross", {
                  amount: money(totalExpectedGross),
                })
              }}
            </dd>
          </div>

          <div class="cf-metric-cell">
            <dt>{{ t("cashflowSection.hero.weightedIrr") }}</dt>
            <dd class="cf-metric-value">{{ percent(weightedIrr, 2) }}</dd>
            <dd class="cf-metric-sub">
              {{ t("cashflowSection.hero.onLiveCapital") }}
            </dd>
          </div>
        </dl>
      </article>

      <!-- Zone 2: Active Ledger -->
      <section
        v-if="activeProjectCards.length"
        class="cf-panel cf-panel--active"
      >
        <header class="cf-panel-head">
          <div class="cf-section-title">
            <h2>{{ section.name || presetText("activeTitle") }}</h2>
            <span class="cf-count-badge">{{
              visibleActiveProjects.length
            }}</span>
          </div>

          <div
            v-if="activePlatforms.length > 1"
            class="cf-platform-filters"
            role="group"
            :aria-label="presetText('filterAria')"
          >
            <button
              type="button"
              :class="{ active: selectedPlatform === 'all' }"
              :aria-pressed="selectedPlatform === 'all'"
              @click="selectedPlatform = 'all'"
            >
              {{ t("cashflowSection.platforms.all") }}
            </button>
            <button
              v-for="plat in activePlatforms"
              :key="plat"
              type="button"
              :class="{ active: selectedPlatform === plat }"
              :aria-pressed="selectedPlatform === plat"
              @click="selectedPlatform = plat"
            >
              {{ plat }}
            </button>
          </div>
        </header>

        <div class="cf-table">
          <div class="cf-table-head">
            <button
              type="button"
              class="cf-sort-head"
              :aria-sort="ariaSort('name')"
              @click="toggleSort('name')"
            >
              {{ presetText("ledgerEntity") }}
            </button>
            <button
              type="button"
              class="cf-sort-head"
              :aria-sort="ariaSort('maturity')"
              @click="toggleSort('maturity')"
            >
              {{ t("cashflowSection.ledger.termStatus") }}
            </button>
            <button
              type="button"
              class="cf-sort-head is-right"
              :aria-sort="ariaSort('irr')"
              @click="toggleSort('irr')"
            >
              {{ t("cashflowSection.ledger.irrTerm") }}
            </button>
            <button
              type="button"
              class="cf-sort-head is-right"
              :aria-sort="ariaSort('expectedNet')"
              @click="toggleSort('expectedNet')"
            >
              {{ t("cashflowSection.expectedNet") }}
            </button>
            <button
              type="button"
              class="cf-sort-head is-right"
              :aria-sort="ariaSort('liveCapital')"
              @click="toggleSort('liveCapital')"
            >
              {{ t("cashflowSection.liveCapital") }}
            </button>
            <span />
          </div>

          <div
            v-for="item in visibleActiveProjects"
            :key="item.id"
            class="cf-deal-group"
            :class="{ 'is-expanded': expandedProjectId === item.id }"
          >
            <div class="cf-deal-row">
              <button
                type="button"
                class="cf-deal-trigger"
                :aria-expanded="expandedProjectId === item.id"
                @click="toggleExpanded(item.id)"
              >
                <i
                  class="cf-deal-dot"
                  :style="{
                    background: isOverdue(item)
                      ? 'var(--fz-negative)'
                      : platformColor(item.platform),
                  }"
                  aria-hidden="true"
                />
                <span class="cf-deal-copy">
                  <strong>
                    {{ item.name }}
                    <span v-if="item.is_shared" class="cf-tag">
                      {{
                        item.workspace_name
                          ? t("cashflowSection.sharedBy", {
                              workspace: item.workspace_name,
                            })
                          : t("cashflowSection.sharedBadge")
                      }}
                    </span>
                  </strong>
                  <small>
                    {{
                      item.platform || t("cashflowSection.platforms.noPlatform")
                    }}
                    <template v-if="item.origin"> · {{ item.origin }}</template>
                  </small>
                </span>
                <svg class="cf-chevron" viewBox="0 0 16 16" aria-hidden="true">
                  <path d="M4 6l4 4 4-4" />
                </svg>
              </button>

              <div class="cf-term-cell">
                <div class="cf-term-top">
                  <span class="cf-status" :class="statusClass(item)">
                    {{ statusLabel(item) }}
                  </span>
                  <span
                    class="cf-countdown"
                    :class="{ 'is-overdue': isOverdue(item) }"
                  >
                    {{ maturityCopy(item) }}
                  </span>
                </div>
                <div
                  class="cf-progress-track"
                  role="progressbar"
                  :aria-label="presetText('progressAria', { name: item.name })"
                  aria-valuemin="0"
                  aria-valuemax="100"
                  :aria-valuenow="String(Math.round(projectProgress(item)))"
                >
                  <i
                    :class="{ 'is-overdue': isOverdue(item) }"
                    :style="{ width: `${projectProgress(item)}%` }"
                  />
                </div>
              </div>

              <div class="cf-num-cell">
                <strong>{{ percent(item.expected_irr_percent, 2) }}</strong>
                <small v-if="item.expected_term_months">
                  {{
                    t("cashflowSection.monthCount", {
                      count: item.expected_term_months,
                    })
                  }}
                </small>
              </div>

              <div class="cf-num-cell">
                <strong :class="{ positive: expectedNet(item) > 0 }">{{
                  signedMoney(expectedNet(item))
                }}</strong>
                <small>
                  {{
                    t("cashflowSection.grossAmount", {
                      amount: money(estimatedProfit(item)),
                    })
                  }}
                </small>
              </div>

              <div class="cf-num-cell">
                <strong>{{ money(liveCapital(item)) }}</strong>
                <small v-if="item.returned_capital > 0">
                  {{
                    presetText("ofInitial", {
                      amount: money(item.initial_capital),
                    })
                  }}
                </small>
                <small v-else>{{ displayDate(item.maturity_date) }}</small>
              </div>

              <div class="cf-action-cell">
                <button
                  v-if="canEditProject(item)"
                  class="cf-edit-btn"
                  type="button"
                  :aria-label="
                    t('cashflowSection.actions.editNamed', { name: item.name })
                  "
                  @click="openEdit(item)"
                >
                  {{ t("cashflowSection.actions.edit") }}
                </button>
                <span v-else-if="!readOnly" class="cf-tag">
                  {{ t("cashflowSection.readOnlyBadge") }}
                </span>
              </div>
            </div>

            <!-- Inline Expandable Detail Drawer -->
            <div v-if="expandedProjectId === item.id" class="cf-detail-drawer">
              <dl class="cf-detail-facts">
                <div>
                  <dt>{{ t("cashflowSection.editor.initialCapital") }}</dt>
                  <dd>{{ money(item.initial_capital) }}</dd>
                </div>
                <div>
                  <dt>{{ t("cashflowSection.contributedCapital") }}</dt>
                  <dd>{{ money(item.new_capital) }}</dd>
                </div>
                <div>
                  <dt>{{ t("cashflowSection.returnedCapital") }}</dt>
                  <dd>{{ money(item.returned_capital) }}</dd>
                </div>
                <div>
                  <dt>{{ t("cashflowSection.hero.collectedProfit") }}</dt>
                  <dd :class="{ positive: realizedNet(item) > 0 }">
                    {{
                      realizedNet(item) === 0
                        ? money(0)
                        : signedMoney(realizedNet(item))
                    }}
                  </dd>
                </div>
                <div>
                  <dt>{{ t("cashflowSection.ledger.withholding") }}</dt>
                  <dd>
                    {{ percent(itemTaxRate(item), 2) }}
                    <small class="cf-tax-source">
                      · {{ itemTaxSourceLabel(item) }}
                    </small>
                  </dd>
                </div>
                <div>
                  <dt>{{ t("cashflowSection.ledger.periodDates") }}</dt>
                  <dd>
                    {{ displayDate(item.start_date) }} →
                    {{ displayDate(item.maturity_date) }}
                  </dd>
                </div>
              </dl>

              <p v-if="item.origin" class="cf-detail-origin">
                <strong>{{ t("cashflowSection.capitalOrigin") }}:</strong>
                {{ item.origin }}
              </p>

              <div v-if="item.movements?.length" class="cf-detail-movements">
                <h4>{{ t("cashflowSection.movements.title") }}</h4>
                <div
                  v-for="mov in item.movements"
                  :key="mov.id ?? `${mov.effective_date}-${mov.amount}`"
                  class="cf-detail-mov-row"
                >
                  <span>{{ displayDate(mov.effective_date) }}</span>
                  <span>
                    {{
                      mov.flow_type === "capital_return"
                        ? t("cashflowSection.movements.capitalReturn")
                        : t("cashflowSection.movements.profit")
                    }}
                    <small
                      v-if="
                        mov.flow_type === 'profit' &&
                        mov.applied_tax_rate !== null
                      "
                      class="cf-tax-source"
                    >
                      ({{
                        t("cashflowSection.taxSource.movementWithholding", {
                          rate: percent(mov.applied_tax_rate, 2),
                        })
                      }})
                    </small>
                  </span>
                  <span>{{ mov.note || "—" }}</span>
                  <strong>{{ money(mov.amount) }}</strong>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <article v-else-if="completedProjects.length" class="cf-active-empty">
        <p>{{ presetText("activeEmpty") }}</p>
      </article>

      <article v-else class="cf-empty">
        <h2>{{ presetText("emptyTitle") }}</h2>
        <p>{{ presetText("emptyDescription") }}</p>
        <button v-if="!readOnly" type="button" @click="openCreate">
          + {{ presetText("addAction") }}
        </button>
      </article>

      <!-- Zone 3: Collapsible Completed Ledger -->
      <details v-if="completedProjects.length" class="cf-completed">
        <summary>
          <span class="cf-completed-summary-left">
            <svg
              class="cf-completed-chevron"
              viewBox="0 0 16 16"
              aria-hidden="true"
            >
              <path d="M6 4l4 4-4 4" />
            </svg>
            <span>{{ presetText("completedTitle") }}</span>
          </span>
          <small>
            {{ presetCount("completedBadge", completedProjects.length) }}
          </small>
        </summary>

        <div class="cf-completed-body">
          <div class="cf-table">
            <div class="cf-table-head" aria-hidden="true">
              <span>{{ presetText("ledgerEntity") }}</span>
              <span>{{ t("cashflowSection.ledger.termStatus") }}</span>
              <span class="is-right">{{
                t("cashflowSection.ledger.irrTerm")
              }}</span>
              <span class="is-right">{{ t("cashflowSection.netProfit") }}</span>
              <span class="is-right">{{
                t("cashflowSection.returnedCapital")
              }}</span>
              <span />
            </div>

            <div
              v-for="item in completedProjects"
              :key="item.id"
              class="cf-deal-group"
              :class="{ 'is-expanded': expandedProjectId === item.id }"
            >
              <div class="cf-deal-row">
                <button
                  type="button"
                  class="cf-deal-trigger"
                  :aria-expanded="expandedProjectId === item.id"
                  @click="toggleExpanded(item.id)"
                >
                  <i
                    class="cf-deal-dot"
                    :style="{ background: platformColor(item.platform) }"
                    aria-hidden="true"
                  />
                  <span class="cf-deal-copy">
                    <strong>
                      {{ item.name }}
                      <span v-if="item.is_shared" class="cf-tag">
                        {{
                          item.workspace_name
                            ? t("cashflowSection.sharedBy", {
                                workspace: item.workspace_name,
                              })
                            : t("cashflowSection.sharedBadge")
                        }}
                      </span>
                    </strong>
                    <small>
                      {{
                        item.platform ||
                        t("cashflowSection.platforms.noPlatform")
                      }}
                      <template v-if="item.origin">
                        · {{ item.origin }}
                      </template>
                    </small>
                  </span>
                  <svg
                    class="cf-chevron"
                    viewBox="0 0 16 16"
                    aria-hidden="true"
                  >
                    <path d="M4 6l4 4 4-4" />
                  </svg>
                </button>

                <div class="cf-term-cell">
                  <div class="cf-term-top">
                    <span class="cf-status" :class="statusClass(item)">
                      {{ statusLabel(item) }}
                    </span>
                    <span class="cf-countdown">
                      {{ displayDate(item.return_date ?? item.maturity_date) }}
                    </span>
                  </div>
                  <div
                    class="cf-progress-track"
                    role="progressbar"
                    :aria-label="
                      presetText('progressAria', { name: item.name })
                    "
                    aria-valuemin="0"
                    aria-valuemax="100"
                    :aria-valuenow="String(Math.round(projectProgress(item)))"
                  >
                    <i :style="{ width: `${projectProgress(item)}%` }" />
                  </div>
                </div>

                <div class="cf-num-cell">
                  <strong>{{ percent(item.expected_irr_percent, 2) }}</strong>
                  <small v-if="item.expected_term_months">
                    {{
                      t("cashflowSection.monthCount", {
                        count: item.expected_term_months,
                      })
                    }}
                  </small>
                </div>

                <div class="cf-num-cell">
                  <strong :class="{ positive: realizedNet(item) > 0 }">
                    {{ signedMoney(realizedNet(item)) }}
                  </strong>
                  <small>
                    {{
                      t("cashflowSection.grossAmount", {
                        amount: money(item.realized_profit),
                      })
                    }}
                  </small>
                </div>

                <div class="cf-num-cell">
                  <strong>{{ money(item.returned_capital) }}</strong>
                  <small>
                    {{
                      presetText("ofInitial", {
                        amount: money(item.initial_capital),
                      })
                    }}
                  </small>
                </div>

                <div class="cf-action-cell">
                  <button
                    v-if="canEditProject(item)"
                    class="cf-edit-btn"
                    type="button"
                    :aria-label="
                      t('cashflowSection.actions.editNamed', {
                        name: item.name,
                      })
                    "
                    @click="openEdit(item)"
                  >
                    {{ t("cashflowSection.actions.edit") }}
                  </button>
                  <span v-else-if="!readOnly" class="cf-tag">
                    {{ t("cashflowSection.readOnlyBadge") }}
                  </span>
                </div>
              </div>

              <div
                v-if="expandedProjectId === item.id"
                class="cf-detail-drawer"
              >
                <dl class="cf-detail-facts cf-detail-facts--five">
                  <div>
                    <dt>{{ t("cashflowSection.editor.initialCapital") }}</dt>
                    <dd>{{ money(item.initial_capital) }}</dd>
                  </div>
                  <div>
                    <dt>{{ t("cashflowSection.contributedCapital") }}</dt>
                    <dd>{{ money(item.new_capital) }}</dd>
                  </div>
                  <div>
                    <dt>{{ t("cashflowSection.returnedCapital") }}</dt>
                    <dd>{{ money(item.returned_capital) }}</dd>
                  </div>
                  <div>
                    <dt>{{ t("cashflowSection.ledger.withholding") }}</dt>
                    <dd>
                      {{ percent(itemTaxRate(item), 2) }}
                      <small class="cf-tax-source">
                        · {{ itemTaxSourceLabel(item) }}
                      </small>
                    </dd>
                  </div>
                  <div>
                    <dt>{{ t("cashflowSection.ledger.periodDates") }}</dt>
                    <dd>
                      {{ displayDate(item.start_date) }} →
                      {{ displayDate(item.return_date ?? item.maturity_date) }}
                    </dd>
                  </div>
                </dl>

                <p v-if="item.origin" class="cf-detail-origin">
                  <strong>{{ t("cashflowSection.capitalOrigin") }}:</strong>
                  {{ item.origin }}
                </p>

                <div v-if="item.movements?.length" class="cf-detail-movements">
                  <h4>{{ t("cashflowSection.movements.title") }}</h4>
                  <div
                    v-for="mov in item.movements"
                    :key="mov.id ?? `${mov.effective_date}-${mov.amount}`"
                    class="cf-detail-mov-row"
                  >
                    <span>{{ displayDate(mov.effective_date) }}</span>
                    <span>
                      {{
                        mov.flow_type === "capital_return"
                          ? t("cashflowSection.movements.capitalReturn")
                          : t("cashflowSection.movements.profit")
                      }}
                      <small
                        v-if="
                          mov.flow_type === 'profit' &&
                          mov.applied_tax_rate !== null
                        "
                        class="cf-tax-source"
                      >
                        ({{
                          t("cashflowSection.taxSource.movementWithholding", {
                            rate: percent(mov.applied_tax_rate, 2),
                          })
                        }})
                      </small>
                    </span>
                    <span>{{ mov.note || "—" }}</span>
                    <strong>{{ money(mov.amount) }}</strong>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </details>
    </template>

    <!-- Create / Edit Project & Cash-Flow Movements Dialog -->
    <dialog ref="editor" class="cf-dialog">
      <form @submit.prevent="save">
        <header>
          <p>{{ section.name }}</p>
          <h2>
            {{
              editorMode === "create"
                ? presetText("createTitle")
                : presetText("editTitle")
            }}
          </h2>
        </header>

        <div class="cf-form-grid">
          <label class="wide">
            <span>{{ presetText("nameLabel") }}</span>
            <input v-model="form.name" required />
          </label>
          <label>
            <span>{{ t("cashflowSection.editor.platform") }}</span>
            <input
              v-model="form.platform"
              required
              :placeholder="presetText('platformPlaceholder')"
            />
          </label>
          <label>
            <span>{{ t("cashflowSection.editor.status") }}</span>
            <select v-model="form.status">
              <option value="active">
                {{ t("cashflowSection.status.active") }}
              </option>
              <option value="completed">
                {{ t("cashflowSection.status.complete") }}
              </option>
              <option value="defaulted">
                {{ t("cashflowSection.status.risk") }}
              </option>
              <option value="cancelled">
                {{ t("cashflowSection.status.cancelled") }}
              </option>
            </select>
          </label>
          <label>
            <span>{{ t("cashflowSection.editor.initialCapital") }}</span>
            <input
              :value="form.initial_capital"
              type="number"
              min="0"
              step="any"
              required
              @input="form.initial_capital = inputString($event)"
            />
          </label>
          <label>
            <span>{{ t("cashflowSection.editor.newCapital") }}</span>
            <input
              :value="form.new_capital"
              type="number"
              min="0"
              :max="form.initial_capital || undefined"
              step="any"
              :placeholder="t('cashflowSection.editor.newCapitalPlaceholder')"
              @input="form.new_capital = inputString($event)"
            />
          </label>
          <label>
            <span>{{ t("cashflowSection.editor.grossProfitEstimated") }}</span>
            <input
              :value="form.expected_profit"
              type="number"
              min="0"
              step="any"
              :placeholder="t('cashflowSection.editor.estimatedPlaceholder')"
              @input="form.expected_profit = inputString($event)"
            />
          </label>
          <label>
            <span>{{ t("cashflowSection.editor.annualIrr") }}</span>
            <input
              :value="form.expected_irr_percent"
              type="number"
              step="any"
              @input="form.expected_irr_percent = inputString($event)"
            />
          </label>
          <label>
            <span>{{ t("cashflowSection.editor.termMonths") }}</span>
            <input
              :value="form.expected_term_months"
              type="number"
              min="0"
              max="32767"
              step="1"
              @input="form.expected_term_months = inputString($event)"
            />
          </label>
          <label>
            <span>{{ t("cashflowSection.editor.startDate") }}</span>
            <input v-model="form.start_date" type="date" required />
          </label>
          <label>
            <span>{{ t("cashflowSection.editor.maturityDate") }}</span>
            <input v-model="form.maturity_date" type="date" />
          </label>
          <label>
            <span>{{ t("cashflowSection.editor.taxRate") }}</span>
            <input
              :value="form.tax_rate"
              type="number"
              min="0"
              max="100"
              step="any"
              :placeholder="editorTaxPlaceholder"
              @input="form.tax_rate = inputString($event)"
            />
          </label>
          <label class="full">
            <span>{{ t("cashflowSection.capitalOrigin") }}</span>
            <input
              v-model="form.origin"
              :placeholder="t('cashflowSection.editor.originPlaceholder')"
            />
          </label>
        </div>

        <section class="cf-movements-box">
          <header class="cf-movements-head">
            <div>
              <strong>{{ t("cashflowSection.movements.title") }}</strong>
              <small>{{ t("cashflowSection.movements.description") }}</small>
            </div>
            <div class="cf-movements-actions">
              <button type="button" @click="addMovement('capital_return')">
                + {{ t("cashflowSection.movements.capitalReturn") }}
              </button>
              <button type="button" @click="addMovement('profit')">
                + {{ t("cashflowSection.movements.profit") }}
              </button>
            </div>
          </header>

          <div v-if="form.movements.length" class="cf-movement-list">
            <div
              v-for="(movement, index) in form.movements"
              :key="movement.id ?? index"
              class="cf-movement-row"
            >
              <label>
                <span>{{ t("common.type") }}</span>
                <select v-model="movement.flow_type">
                  <option value="capital_return">
                    {{ t("cashflowSection.movements.capitalReturn") }}
                  </option>
                  <option value="profit">
                    {{ t("cashflowSection.movements.profit") }}
                  </option>
                </select>
              </label>
              <label>
                <span>{{ t("cashflowSection.movements.date") }}</span>
                <input v-model="movement.effective_date" type="date" required />
              </label>
              <label>
                <span>{{ t("cashflowSection.movements.grossAmount") }}</span>
                <input
                  :value="movement.amount"
                  type="number"
                  min="0"
                  step="any"
                  required
                  @input="movement.amount = inputString($event)"
                />
              </label>
              <label class="cf-movement-note">
                <span>{{ t("cashflowSection.movements.note") }}</span>
                <input
                  v-model="movement.note"
                  :placeholder="t('cashflowSection.movements.notePlaceholder')"
                />
              </label>
              <button
                class="cf-remove-movement"
                type="button"
                :aria-label="t('cashflowSection.movements.remove')"
                @click="removeMovement(index)"
              >
                ×
              </button>
            </div>
          </div>
          <p v-else class="cf-movements-empty">
            {{ t("cashflowSection.movements.empty") }}
          </p>
        </section>

        <p v-if="editorError" class="cf-dialog-error" role="alert">
          {{ editorError }}
        </p>
        <footer>
          <button
            v-if="editorMode === 'edit' && canDeleteProject(editingProject)"
            class="danger"
            type="button"
            :disabled="busy"
            @click="remove"
          >
            {{
              deleteArmed
                ? t("common.confirmDeletion")
                : presetText("deleteAction")
            }}
          </button>
          <i />
          <button type="button" :disabled="busy" @click="editor?.close()">
            {{ t("common.cancel") }}
          </button>
          <button
            class="primary"
            type="submit"
            :disabled="
              busy ||
              readOnly ||
              (editorMode === 'edit' && !canEditProject(editingProject))
            "
          >
            {{ busy ? t("common.saving") : t("cashflowSection.actions.save") }}
          </button>
        </footer>
      </form>
    </dialog>
  </section>
</template>

<style src="../components/crowdfunding/crowdfundingNext.css"></style>

<style scoped>
.cf-readonly-banner {
  margin: 0;
  padding: 10px 14px;
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: var(--fz-surface-soft);
  color: var(--fz-muted);
  font-size: 12.5px;
}

.cf-sort-head {
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  letter-spacing: inherit;
  text-transform: inherit;
  text-align: left;
  cursor: pointer;
}

.cf-sort-head.is-right {
  text-align: right;
}

.cf-sort-head[aria-sort="ascending"]::after {
  content: " ↑";
}

.cf-sort-head[aria-sort="descending"]::after {
  content: " ↓";
}

.cf-tag {
  display: inline-block;
  margin-left: 6px;
  padding: 1px 6px;
  border-radius: 999px;
  border: 1px solid var(--fz-line);
  background: var(--fz-surface-soft);
  color: var(--fz-muted);
  font-size: 10.5px;
  font-weight: 500;
  vertical-align: middle;
}

.cf-tax-source {
  color: var(--fz-muted);
  font-size: 11px;
  font-weight: 400;
}
</style>
