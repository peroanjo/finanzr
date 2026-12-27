<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { api, isWorkspaceContextChangedError } from "../api/client";
import CapitalAllocationCard, {
  type CapitalSourceRow,
  type UpcomingMaturitySummary,
} from "../components/overview/CapitalAllocationCard.vue";
import MonthlyPulseChart, {
  type MonthlyPulseSeries,
} from "../components/overview/MonthlyPulseChart.vue";
import WealthTrajectoryChart, {
  type TrajectorySeries,
} from "../components/overview/WealthTrajectoryChart.vue";
import StarterKitOnboarding from "../components/sections/StarterKitOnboarding.vue";
import {
  formatMonthLong,
  formatMonthShort,
  historicalSourceValue,
  OVERVIEW_SOURCE_META,
  splitCurrencyParts,
} from "../components/overview/overviewPalette";
import { sectionAccentColor } from "../domain/sections";
import { registerMessages, reportingCurrency } from "../i18n";
import { balanceChartMessages } from "../i18n/balanceChartMessages";
import { overviewMessages } from "../i18n/overviewMessages";
import { useOptionalSessionStore } from "../stores/session";
import type {
  CashflowProject,
  NetWorthPoint,
  OverviewResponse,
  Summary,
  SummarySourceKey,
} from "../types/api";

registerMessages(overviewMessages);
registerMessages(balanceChartMessages);

type Period = "6m" | "1y" | "2y" | "all";
type ChartMode = "total" | "composition";
type MonthlyComponentKey = "savings" | "interest" | "pnl";

type MaturityProject = Pick<
  CashflowProject,
  | "name"
  | "platform"
  | "status"
  | "initial_capital"
  | "returned_capital"
  | "maturity_date"
> & { sectionSlug?: string };

const { t, n, d, locale } = useI18n();
const session = useOptionalSessionStore();
const refreshEvents = [
  "finanzr:summary-sources-updated",
  "finanzr:overview-preferences-updated",
  "finanzr:sections-updated",
] as const;

const summary = ref<Summary | null>(null);
const history = ref<NetWorthPoint[]>([]);
const crowdfundingProjects = ref<MaturityProject[]>([]);
const loading = ref(true);
const error = ref("");
const sourcePopoverOpen = ref(false);
const period = ref<Period>("2y");
const chartMode = ref<ChartMode>("total");
const hoveredTrajectoryIndex = ref<number | null>(null);
const highlightedSeriesKey = ref<string | null>(null);
const monthlyVisibility = ref<Record<MonthlyComponentKey, boolean>>({
  savings: true,
  interest: true,
  pnl: true,
});
const selectedVariationMonth = ref<string | null>(null);
const previewVariationIndex = ref<number | null>(null);

const periods = computed<
  Array<{
    key: Period;
    label: string;
    shortLabel: string;
    contextLabel: string;
    points?: number;
  }>
>(() => [
  {
    key: "6m",
    label: t("overview.periods.sixMonths"),
    shortLabel: t("overview.periods.sixMonthsShort"),
    contextLabel: t("overview.periodContext.sixMonths"),
    points: 7,
  },
  {
    key: "1y",
    label: t("overview.periods.oneYear"),
    shortLabel: t("overview.periods.oneYearShort"),
    contextLabel: t("overview.periodContext.oneYear"),
    points: 13,
  },
  {
    key: "2y",
    label: t("overview.periods.twoYears"),
    shortLabel: t("overview.periods.twoYearsShort"),
    contextLabel: t("overview.periodContext.twoYears"),
    points: 25,
  },
  {
    key: "all",
    label: t("overview.periods.all"),
    shortLabel: t("overview.periods.allShort"),
    contextLabel: t("overview.periodContext.all"),
  },
]);

const activePeriod = computed(
  () =>
    periods.value.find((item) => item.key === period.value) ?? periods.value[2],
);
const periodLabel = computed(() => activePeriod.value.label);
const periodContextLabel = computed(() => activePeriod.value.contextLabel);

const visibleHistory = computed(() => {
  const points = activePeriod.value.points;
  return points ? history.value.slice(-points) : history.value;
});

watch(visibleHistory, () => {
  hoveredTrajectoryIndex.value = null;
});

const chartLabels = computed(() =>
  visibleHistory.value.map((item) =>
    formatMonthShort(item.fecha, locale.value),
  ),
);

const hasSectionBreakdown = computed(
  () =>
    Array.isArray(summary.value?.section_breakdown) &&
    summary.value.section_breakdown.length > 0,
);

const showStarterKitOnboarding = computed(() => {
  if (typeof session?.user?.needs_onboarding === "boolean") {
    return session.user.needs_onboarding;
  }
  const sections = session?.user?.sections;
  if (!Array.isArray(sections) || sections.length > 0) return false;
  if (history.value.length > 0) return false;
  return (
    (summary.value?.net_worth ?? 0) === 0 &&
    (summary.value?.manual_assets_value ?? 0) === 0
  );
});

const activeSourceKeys = computed<SummarySourceKey[]>(() => {
  const breakdown = summary.value?.source_breakdown;
  if (breakdown?.length) {
    return breakdown.filter((item) => item.included).map((item) => item.key);
  }
  return (
    summary.value?.summary_sources ?? [
      "savings",
      "manual_investments",
      "crowdfunding",
    ]
  );
});

const activeToolbarSources = computed<
  Array<{ key: string; label: string; color: string }>
>(() => {
  if (hasSectionBreakdown.value && summary.value?.section_breakdown) {
    const items = summary.value.section_breakdown
      .filter((item) => item.included)
      .map((item, index) => ({
        key: item.section_id,
        label: item.name,
        color: sectionAccentColor(item, index),
      }));
    if (summary.value.overview_include_manual_assets) {
      items.push({
        key: "manual_assets",
        label: t("overview.sources.manual_assets"),
        color: OVERVIEW_SOURCE_META.manual_assets.colorVar,
      });
    }
    return items;
  }
  return activeSourceKeys.value.map((key) => ({
    key,
    label: t(`overview.sources.${key}`),
    color: OVERVIEW_SOURCE_META[key].colorVar,
  }));
});

const netWorthSourceCopy = computed(() => {
  if (hasSectionBreakdown.value) {
    if (activeToolbarSources.value.length === 0) {
      return t("overview.netWorthSourceEmpty");
    }
    const labels = activeToolbarSources.value
      .map((item) => item.label)
      .join(", ");
    return t("overview.netWorthSourceDynamic", { sources: labels });
  }
  const keys = activeSourceKeys.value;
  if (keys.length === 0) return t("overview.netWorthSourceEmpty");
  const legacy: SummarySourceKey[] = [
    "savings",
    "manual_investments",
    "crowdfunding",
  ];
  if (
    keys.length === legacy.length &&
    keys.every((key, index) => key === legacy[index])
  ) {
    return t("overview.netWorthSource");
  }
  const labels = keys.map((key) => t(`overview.sources.${key}`)).join(", ");
  return t("overview.netWorthSourceDynamic", { sources: labels });
});

const startValue = computed(
  () => visibleHistory.value[0]?.total ?? summary.value?.net_worth ?? 0,
);
const currentValue = computed(
  () => visibleHistory.value.at(-1)?.total ?? summary.value?.net_worth ?? 0,
);
const periodChange = computed(() => {
  if (visibleHistory.value.length > 1) {
    return currentValue.value - startValue.value;
  }
  return summary.value?.net_worth_change ?? 0;
});
const periodChangePercent = computed(() =>
  startValue.value ? periodChange.value / Math.abs(startValue.value) : 0,
);

const scrubbedPoint = computed(() => {
  const idx = hoveredTrajectoryIndex.value;
  if (idx === null) return null;
  return visibleHistory.value[idx] ?? null;
});

const displayedNetWorth = computed(() =>
  scrubbedPoint.value
    ? scrubbedPoint.value.total
    : (summary.value?.net_worth ?? 0),
);

const displayedNetWorthParts = computed(() =>
  splitCurrencyParts(
    displayedNetWorth.value,
    locale.value,
    reportingCurrency.value,
  ),
);

const displayedDateLabel = computed(() => {
  if (scrubbedPoint.value) {
    return formatMonthLong(scrubbedPoint.value.fecha, locale.value);
  }
  const latest = visibleHistory.value.at(-1);
  if (!latest) return "";
  return t("overview.latestClose", {
    month: formatMonthShort(latest.fecha, locale.value),
  });
});

const displayedDelta = computed(() => {
  const idx = hoveredTrajectoryIndex.value;
  if (idx !== null && visibleHistory.value[idx]) {
    if (idx === 0) {
      return { amount: 0, percent: 0, isStart: true };
    }
    const delta = visibleHistory.value[idx].total - startValue.value;
    const pct = startValue.value ? delta / Math.abs(startValue.value) : 0;
    return { amount: delta, percent: pct, isStart: false };
  }
  return {
    amount: periodChange.value,
    percent: periodChangePercent.value,
    isStart: false,
  };
});

const latestMonthDelta = computed(() => {
  if (history.value.length > 1) {
    return history.value.at(-1)!.total - history.value.at(-2)!.total;
  }
  return summary.value?.net_worth_change ?? null;
});

const trendSeries = computed<TrajectorySeries[]>(() =>
  activeSourceKeys.value
    .map((key) => {
      const meta = OVERVIEW_SOURCE_META[key];
      const values = visibleHistory.value.map((point) =>
        historicalSourceValue(point, key),
      );
      return {
        key,
        label: t(`overview.sources.${key}`),
        color: meta.colorVar,
        values,
      };
    })
    .filter((item) => item.values.some((value) => value !== 0)),
);

const capitalRows = computed<CapitalSourceRow[]>(() => {
  if (!summary.value) return [];

  if (hasSectionBreakdown.value && summary.value.section_breakdown) {
    const visibleSections = summary.value.section_breakdown
      .filter((item) => item.included)
      .map((item, index) => ({
        key: item.section_id,
        label: item.name,
        route: `/s/${item.slug}`,
        color: sectionAccentColor(item, index),
        value: item.value,
        bucket: item.patrimony_bucket,
      }));
    if (summary.value.overview_include_manual_assets) {
      visibleSections.push({
        key: "manual_assets",
        label: t("overview.sources.manual_assets"),
        route: OVERVIEW_SOURCE_META.manual_assets.route,
        color: OVERVIEW_SOURCE_META.manual_assets.colorVar,
        value: summary.value.manual_assets_value ?? 0,
        bucket: "invested",
      });
    }
    const sorted = visibleSections.sort((a, b) => b.value - a.value);
    const positiveTotal = sorted.reduce(
      (sum, item) => sum + Math.max(item.value, 0),
      0,
    );
    return sorted.map((item) => ({
      ...item,
      share: positiveTotal > 0 ? Math.max(item.value, 0) / positiveTotal : 0,
      periodDelta: null,
      periodDeltaPercent: null,
    }));
  }

  const rawItems: Array<{
    key: SummarySourceKey;
    label: string;
    value: number;
    included: boolean;
  }> = summary.value.source_breakdown?.length
    ? summary.value.source_breakdown.map((item) => ({
        ...item,
        label: t(`overview.sources.${item.key}`),
      }))
    : [
        {
          key: "savings",
          included: true,
          label: t("overview.allocation.savings"),
          value: summary.value.total_savings,
        },
        {
          key: "manual_investments",
          included: true,
          label: t("overview.allocation.investments"),
          value: summary.value.total_investments,
        },
        {
          key: "crowdfunding",
          included: true,
          label: t("overview.allocation.realEstate"),
          value: summary.value.total_real_estate,
        },
      ];

  const visibleItems = rawItems
    .filter((item) => item.included)
    .sort((a, b) => b.value - a.value);

  const positiveTotal = visibleItems.reduce(
    (sum, item) => sum + Math.max(item.value, 0),
    0,
  );
  const firstPoint = visibleHistory.value[0];
  const lastPoint = visibleHistory.value.at(-1);
  const hasRange = visibleHistory.value.length > 1 && firstPoint && lastPoint;

  return visibleItems.map((item) => {
    const meta = OVERVIEW_SOURCE_META[item.key];
    let delta: number | null = null;
    let deltaPct: number | null = null;
    if (hasRange) {
      const start = historicalSourceValue(firstPoint, item.key);
      const end = historicalSourceValue(lastPoint, item.key);
      delta = end - start;
      deltaPct = start !== 0 ? delta / Math.abs(start) : null;
    }
    return {
      key: item.key,
      label: item.label,
      route: meta.route,
      color: meta.colorVar,
      value: item.value,
      share: positiveTotal > 0 ? Math.max(item.value, 0) / positiveTotal : 0,
      bucket: meta.bucket,
      periodDelta: delta,
      periodDeltaPercent: deltaPct,
    };
  });
});

const includesCrowdfunding = computed(() => {
  if (summary.value?.has_cashflow_sections !== undefined) {
    return summary.value.has_cashflow_sections;
  }
  return activeSourceKeys.value.includes("crowdfunding");
});

const upcomingMaturity = computed<UpcomingMaturitySummary | null>(() => {
  if (!includesCrowdfunding.value) return null;
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const deadline = new Date(today);
  deadline.setMonth(deadline.getMonth() + 3);

  const matches = crowdfundingProjects.value
    .filter((item) => item.status === "active" && item.maturity_date !== null)
    .map((item) => ({
      item,
      maturity: new Date(`${item.maturity_date!.slice(0, 10)}T00:00:00`),
    }))
    .filter(
      ({ item, maturity }) =>
        item.initial_capital > item.returned_capital &&
        Number.isFinite(maturity.getTime()) &&
        maturity >= today &&
        maturity <= deadline,
    )
    .sort((a, b) => a.maturity.getTime() - b.maturity.getTime());

  const next = matches[0];
  if (!next) return null;
  return {
    name: next.item.name,
    platform: next.item.platform,
    dateFormatted: d(next.maturity, "short"),
    remainingCapital: Math.max(
      0,
      next.item.initial_capital - next.item.returned_capital,
    ),
    extraCount: matches.length - 1,
    route: next.item.sectionSlug ? `/s/${next.item.sectionSlug}` : undefined,
  };
});

/* Monthly Variation & Period Growth Attribution */
const monthlyVariationPoints = computed(() =>
  visibleHistory.value.slice(1).map((current, index) => {
    const previous = visibleHistory.value[index];
    const savingsChange = current.ahorro - previous.ahorro;
    const withPnl = current.total - previous.total;
    const withoutPnl = savingsChange + current.inv_aportes;
    return {
      fecha: current.fecha,
      withPnl,
      withoutPnl,
      savings: withoutPnl - current.ahorro_intereses,
      interest: current.ahorro_intereses,
      pnl: withPnl - withoutPnl,
    };
  }),
);

const periodContributions = computed(() =>
  monthlyVariationPoints.value.reduce((sum, item) => sum + item.savings, 0),
);
const periodInterest = computed(() =>
  monthlyVariationPoints.value.reduce((sum, item) => sum + item.interest, 0),
);
const periodPnlImpact = computed(() =>
  monthlyVariationPoints.value.reduce((sum, item) => sum + item.pnl, 0),
);
const periodMonthlyAverage = computed(() =>
  monthlyVariationPoints.value.length
    ? periodChange.value / monthlyVariationPoints.value.length
    : 0,
);
const periodPositiveMonths = computed(
  () => monthlyVariationPoints.value.filter((item) => item.withPnl > 0).length,
);

const monthlyVariationLabels = computed(() =>
  monthlyVariationPoints.value.map((item) =>
    formatMonthShort(item.fecha, locale.value),
  ),
);

const monthlyComponents: ReadonlyArray<{
  key: MonthlyComponentKey;
  labelKey: string;
  colorVar: string;
}> = [
  {
    key: "savings",
    labelKey: "overview.monthly.savingsAndMovements",
    colorVar: "var(--ov-bar-savings)",
  },
  {
    key: "interest",
    labelKey: "overview.monthly.interest",
    colorVar: "var(--ov-bar-interest)",
  },
  {
    key: "pnl",
    labelKey: "overview.monthly.balancePnl",
    colorVar: "var(--ov-bar-pnl)",
  },
];

const visibleMonthlyComponents = computed(() =>
  monthlyComponents.filter(({ key }) => monthlyVisibility.value[key]),
);
const hasMonthlySeries = computed(
  () => visibleMonthlyComponents.value.length > 0,
);

const monthlyVariationValues = computed(() => {
  const { savings, interest, pnl } = monthlyVisibility.value;
  return monthlyVariationPoints.value.map((point) => {
    if (savings && interest) return pnl ? point.withPnl : point.withoutPnl;
    return visibleMonthlyComponents.value.reduce(
      (total, { key }) => total + point[key],
      0,
    );
  });
});

const monthlyVariationSeries = computed<MonthlyPulseSeries[]>(() =>
  visibleMonthlyComponents.value.map(({ key, labelKey }) => ({
    key,
    label: t(labelKey),
    values: monthlyVariationPoints.value.map((point) => point[key]),
  })),
);

const selectedVariationIndex = computed(() => {
  const index = monthlyVariationPoints.value.findIndex(
    (item) => item.fecha === selectedVariationMonth.value,
  );
  return index >= 0
    ? index
    : Math.max(0, monthlyVariationPoints.value.length - 1);
});

const visiblePositiveMonths = computed(() =>
  hasMonthlySeries.value
    ? monthlyVariationValues.value.filter((value) => value > 0).length
    : 0,
);

function monthlyBreakdownAt(index: number) {
  const selected = monthlyVariationPoints.value[index];
  if (!selected) return null;
  return {
    ...selected,
    month: formatMonthLong(selected.fecha, locale.value),
    total: monthlyVariationValues.value[index],
  };
}

const selectedMonthlyBreakdown = computed(() =>
  monthlyBreakdownAt(selectedVariationIndex.value),
);

const visibleMonthlyBreakdown = computed(() => {
  const index = previewVariationIndex.value;
  return (
    (index === null ? null : monthlyBreakdownAt(index)) ??
    selectedMonthlyBreakdown.value
  );
});

watch(
  monthlyVariationPoints,
  (points) => {
    previewVariationIndex.value = null;
    if (!points.some((item) => item.fecha === selectedVariationMonth.value)) {
      selectedVariationMonth.value = points.at(-1)?.fecha ?? null;
    }
  },
  { immediate: true },
);

function selectVariationMonth(index: number) {
  const month = monthlyVariationPoints.value[index];
  if (month) {
    previewVariationIndex.value = null;
    selectedVariationMonth.value = month.fecha;
  }
}

function toggleMonthlySeries(key: MonthlyComponentKey) {
  monthlyVisibility.value[key] = !monthlyVisibility.value[key];
  previewVariationIndex.value = null;
}

function chipColor(key: MonthlyComponentKey, value: number): string {
  if (key === "savings" && value < 0) return "var(--ov-bar-outflow)";
  if (key === "pnl" && value < 0) return "var(--ov-bar-pnl-neg)";
  return (
    monthlyComponents.find((item) => item.key === key)?.colorVar ??
    "var(--fz-accent)"
  );
}

const money = (value: number) => n(value, "currency");
const percentage = (value: number) => n(value, "percent");
const signedMoney = (value: number) =>
  `${value >= 0 ? "+" : "−"}${money(Math.abs(value))}`;
const signedPercent = (value: number) =>
  `${value >= 0 ? "+" : "−"}${percentage(Math.abs(value))}`;

let activeLoadId = 0;

async function loadCashflowSectionProjects(
  overview: OverviewResponse,
): Promise<MaturityProject[]> {
  if (!overview.summary.has_cashflow_sections) return [];
  const breakdownCashflow = (overview.summary.section_breakdown ?? []).filter(
    (item) => item.included && item.engine === "cashflow_projects",
  );
  const targets = breakdownCashflow.length
    ? breakdownCashflow.map((item) => ({
        id: item.section_id,
        slug: item.slug,
      }))
    : (session?.activeSections ?? [])
        .filter((item) => item.engine === "cashflow_projects")
        .map((item) => ({ id: item.id, slug: item.slug }));
  if (!targets.length) return [];
  const lists = await Promise.all(
    targets.map(async ({ id, slug }) => {
      const items = await api<CashflowProject[]>(
        `/sections/${id}/projects`,
      ).catch((reason) => {
        if (isWorkspaceContextChangedError(reason)) throw reason;
        return [];
      });
      return items.map((project) => ({ ...project, sectionSlug: slug }));
    }),
  );
  return lists.flat();
}

async function load() {
  const loadId = ++activeLoadId;
  loading.value = true;
  error.value = "";
  let supersededByContextChange = false;
  try {
    const overview = await api<OverviewResponse>("/overview");
    if (loadId !== activeLoadId) return;
    const projects = await loadCashflowSectionProjects(overview);
    if (loadId !== activeLoadId) return;
    summary.value = overview.summary;
    history.value = overview.history;
    crowdfundingProjects.value = projects;
  } catch (reason) {
    if (loadId !== activeLoadId) return;
    if (isWorkspaceContextChangedError(reason)) {
      supersededByContextChange = true;
      return;
    }
    error.value =
      reason instanceof Error && reason.message
        ? reason.message
        : t("overview.errors.load");
  } finally {
    if (loadId === activeLoadId && !supersededByContextChange) {
      loading.value = false;
    }
  }
}

function refreshAfterSummarySourcesChange() {
  void load();
}

onMounted(() => {
  for (const eventName of refreshEvents) {
    window.addEventListener(eventName, refreshAfterSummarySourcesChange);
  }
  void load();
});

onBeforeUnmount(() => {
  activeLoadId += 1;
  for (const eventName of refreshEvents) {
    window.removeEventListener(eventName, refreshAfterSummarySourcesChange);
  }
});
</script>

<template>
  <section class="ov-shell" aria-live="polite">
    <!-- Loading state -->
    <div v-if="loading" class="ov-loading" :aria-label="t('overview.loading')">
      <div class="ov-skeleton ov-skeleton-hero" />
      <div class="ov-skeleton-row">
        <div class="ov-skeleton ov-skeleton-card" />
        <div class="ov-skeleton ov-skeleton-card" />
      </div>
    </div>

    <!-- Error state -->
    <div v-else-if="error" class="ov-error" role="alert">
      <span class="ov-error-mark" aria-hidden="true">!</span>
      <div>
        <strong>{{ t("overview.errors.title") }}</strong>
        <p>{{ error }}</p>
      </div>
      <button type="button" @click="load">{{ t("common.retry") }}</button>
    </div>

    <!-- Empty workspace Starter Kit onboarding -->
    <StarterKitOnboarding v-else-if="showStarterKitOnboarding" />

    <!-- Loaded Overview -->
    <template v-else-if="summary">
      <!-- Top command bar: active sources disclosure + global period lens -->
      <div class="ov-toolbar">
        <div
          class="ov-sources-wrap"
          @mouseenter="sourcePopoverOpen = true"
          @mouseleave="sourcePopoverOpen = false"
          @keydown.esc.stop="sourcePopoverOpen = false"
        >
          <button
            type="button"
            class="ov-sources-trigger"
            :aria-label="t('overview.netWorthInfo')"
            :aria-expanded="sourcePopoverOpen"
            aria-describedby="ov-sources-popover"
            @focus="sourcePopoverOpen = true"
            @blur="sourcePopoverOpen = false"
            @click="sourcePopoverOpen = !sourcePopoverOpen"
          >
            <span
              v-if="activeToolbarSources.length"
              class="ov-sources-dots"
              aria-hidden="true"
            >
              <i
                v-for="item in activeToolbarSources.slice(0, 5)"
                :key="item.key"
                :style="{ background: item.color }"
              />
            </span>
            <span>{{
              t("overview.activeSourcesBadge", activeToolbarSources.length)
            }}</span>
          </button>
          <div
            v-show="sourcePopoverOpen"
            id="ov-sources-popover"
            class="ov-sources-popover"
            role="tooltip"
          >
            {{ netWorthSourceCopy }}
          </div>
        </div>

        <div
          class="ov-period-group"
          role="group"
          :aria-label="t('overview.periodAria')"
        >
          <button
            v-for="item in periods"
            :key="item.key"
            type="button"
            :class="{ active: period === item.key }"
            :aria-pressed="period === item.key"
            :title="item.label"
            @click="period = item.key"
          >
            {{ item.shortLabel }}
          </button>
        </div>
      </div>

      <!-- Zone 1: Net Worth Statement + Trajectory + Period Attribution -->
      <article class="ov-hero" aria-labelledby="ov-net-worth-title">
        <header class="ov-hero-top">
          <div class="ov-hero-statement">
            <div class="ov-hero-eyebrow">
              <h2 id="ov-net-worth-title">{{ t("overview.netWorth") }}</h2>
              <span
                v-if="displayedDateLabel"
                class="ov-date-pill"
                :class="{ 'is-scrubbing': hoveredTrajectoryIndex !== null }"
              >
                {{ displayedDateLabel }}
              </span>
            </div>

            <p class="ov-net-worth">
              <span v-if="displayedNetWorthParts.prefix">{{
                displayedNetWorthParts.prefix
              }}</span
              ><span>{{ displayedNetWorthParts.integer }}</span
              ><span
                v-if="displayedNetWorthParts.decimal"
                class="ov-net-worth-frac"
                >{{ displayedNetWorthParts.decimal }}</span
              ><span
                v-if="displayedNetWorthParts.suffix"
                class="ov-net-worth-frac"
                >{{ displayedNetWorthParts.suffix }}</span
              >
            </p>

            <div class="ov-delta-row">
              <template v-if="displayedDelta.isStart">
                <span class="ov-delta-badge is-neutral">
                  {{ t("overview.startOfPeriod") }}
                </span>
              </template>
              <template v-else>
                <span
                  class="ov-delta-badge"
                  :class="{
                    'is-negative': displayedDelta.amount < 0,
                    'is-neutral': displayedDelta.amount === 0,
                  }"
                >
                  {{ signedMoney(displayedDelta.amount) }}
                  ({{ signedPercent(displayedDelta.percent) }})
                </span>
                <span class="ov-delta-context">
                  {{ periodContextLabel }}
                </span>
              </template>

              <template
                v-if="
                  hoveredTrajectoryIndex === null &&
                  latestMonthDelta !== null &&
                  visibleHistory.length > 1
                "
              >
                <span class="ov-delta-divider" aria-hidden="true">·</span>
                <span class="ov-delta-month">
                  {{
                    t("overview.lastMonthDelta", {
                      amount: signedMoney(latestMonthDelta),
                    })
                  }}
                </span>
              </template>
            </div>
          </div>

          <div
            v-if="visibleHistory.length && trendSeries.length > 1"
            class="ov-mode-toggle"
            role="group"
            :aria-label="t('overview.chartModes.aria')"
          >
            <button
              type="button"
              :class="{ active: chartMode === 'total' }"
              :aria-pressed="chartMode === 'total'"
              @click="chartMode = 'total'"
            >
              {{ t("overview.chartModes.total") }}
            </button>
            <button
              type="button"
              :class="{ active: chartMode === 'composition' }"
              :aria-pressed="chartMode === 'composition'"
              @click="chartMode = 'composition'"
            >
              {{ t("overview.chartModes.composition") }}
            </button>
          </div>
        </header>

        <div
          class="ov-hero-chart"
          :aria-label="t('overview.netWorthEvolution')"
        >
          <WealthTrajectoryChart
            v-if="visibleHistory.length"
            :labels="chartLabels"
            :values="visibleHistory.map((item) => item.total)"
            :series="trendSeries"
            :mode="chartMode"
            :highlighted-key="highlightedSeriesKey"
            :total-label="t('overview.totalNetWorth')"
            :chart-label="t('overview.compositionHistoryAria')"
            @hover="hoveredTrajectoryIndex = $event"
          />
          <div v-else class="ov-empty-chart">
            <strong>{{ t("overview.noHistory.title") }}</strong>
            <p>{{ t("overview.noHistory.description") }}</p>
          </div>

          <div
            v-if="visibleHistory.length && trendSeries.length"
            class="ov-chart-legend-slot"
          >
            <ul
              v-if="chartMode === 'composition'"
              key="composition"
              class="ov-composition-legend"
            >
              <li v-for="series in trendSeries" :key="series.key">
                <button
                  type="button"
                  class="ov-legend-btn"
                  :class="{
                    'is-active': highlightedSeriesKey === series.key,
                    'is-dimmed':
                      highlightedSeriesKey !== null &&
                      highlightedSeriesKey !== series.key,
                  }"
                  @mouseenter="highlightedSeriesKey = series.key"
                  @mouseleave="highlightedSeriesKey = null"
                  @focus="highlightedSeriesKey = series.key"
                  @blur="highlightedSeriesKey = null"
                >
                  <i :style="{ background: series.color }" aria-hidden="true" />
                  <span>{{ series.label }}</span>
                </button>
              </li>
            </ul>
          </div>
        </div>

        <!-- Integrated Growth Attribution Rail -->
        <dl
          v-if="monthlyVariationPoints.length"
          class="ov-attribution-rail"
          :aria-label="t('overview.attribution.aria')"
        >
          <div class="ov-attr-cell">
            <dt>{{ t("overview.attribution.contributions") }}</dt>
            <dd class="ov-attr-value">
              {{ signedMoney(periodContributions) }}
            </dd>
            <dd class="ov-attr-sub">
              {{ t("overview.attribution.contributionsHint") }}
            </dd>
          </div>

          <div class="ov-attr-cell">
            <dt>{{ t("overview.attribution.interest") }}</dt>
            <dd class="ov-attr-value" :class="{ positive: periodInterest > 0 }">
              {{ signedMoney(periodInterest) }}
            </dd>
            <dd class="ov-attr-sub">
              {{
                t("overview.attribution.interestAllTime", {
                  amount: money(summary.total_interest),
                })
              }}
            </dd>
          </div>

          <div class="ov-attr-cell">
            <dt>{{ t("overview.attribution.pnl") }}</dt>
            <dd
              class="ov-attr-value"
              :class="{
                positive: periodPnlImpact > 0,
                negative: periodPnlImpact < 0,
              }"
            >
              {{ signedMoney(periodPnlImpact) }}
            </dd>
            <dd class="ov-attr-sub">
              {{ t("overview.attribution.pnlHint") }}
            </dd>
          </div>

          <div class="ov-attr-cell">
            <dt>{{ t("overview.attribution.monthlyPace") }}</dt>
            <dd
              class="ov-attr-value"
              :class="{
                positive: periodMonthlyAverage > 0,
                negative: periodMonthlyAverage < 0,
              }"
            >
              {{ signedMoney(periodMonthlyAverage) }}
            </dd>
            <dd class="ov-attr-sub">
              {{
                t("overview.monthly.positiveMonths", {
                  positive: periodPositiveMonths,
                  count: monthlyVariationPoints.length,
                })
              }}
            </dd>
          </div>
        </dl>
      </article>

      <!-- Zone 2: Capital Allocation Ledger + Monthly Pulse -->
      <div class="ov-workspace">
        <CapitalAllocationCard
          :rows="capitalRows"
          :total-net-worth="summary.net_worth"
          :period-label="periodLabel"
          :upcoming-maturity="upcomingMaturity"
          :total-liquid="summary.total_liquid"
          :total-invested="summary.total_invested"
        />

        <article class="ov-pulse-card" aria-labelledby="ov-monthly-pulse-title">
          <header class="ov-pulse-header">
            <div class="ov-pulse-heading">
              <h2 id="ov-monthly-pulse-title">
                {{ t("overview.monthly.title") }}
              </h2>
              <div
                v-if="visibleMonthlyBreakdown && selectedMonthlyBreakdown"
                class="ov-pulse-month-row"
              >
                <h3 id="ov-monthly-breakdown-title">
                  {{ visibleMonthlyBreakdown.month }}
                </h3>
                <div class="ov-stepper">
                  <button
                    type="button"
                    :aria-label="t('overview.monthly.previousMonth')"
                    :disabled="selectedVariationIndex === 0"
                    @click="selectVariationMonth(selectedVariationIndex - 1)"
                  >
                    ‹
                  </button>
                  <button
                    type="button"
                    :aria-label="t('overview.monthly.nextMonth')"
                    :disabled="
                      selectedVariationIndex ===
                      monthlyVariationPoints.length - 1
                    "
                    @click="selectVariationMonth(selectedVariationIndex + 1)"
                  >
                    ›
                  </button>
                </div>
              </div>
            </div>

            <div
              v-if="visibleMonthlyBreakdown"
              class="ov-pulse-total"
              :class="{
                muted: !hasMonthlySeries,
                positive: hasMonthlySeries && visibleMonthlyBreakdown.total > 0,
                negative: hasMonthlySeries && visibleMonthlyBreakdown.total < 0,
              }"
            >
              {{
                hasMonthlySeries
                  ? signedMoney(visibleMonthlyBreakdown.total)
                  : "—"
              }}
            </div>
          </header>

          <template v-if="visibleMonthlyBreakdown && selectedMonthlyBreakdown">
            <!-- Interactive component breakdown & toggle chips -->
            <div class="ov-series-strip">
              <button
                v-for="component in monthlyComponents"
                :key="component.key"
                type="button"
                role="switch"
                class="ov-series-chip"
                :data-series="component.key"
                :aria-checked="monthlyVisibility[component.key]"
                :class="{ 'is-off': !monthlyVisibility[component.key] }"
                :style="{
                  '--chip-color': chipColor(
                    component.key,
                    visibleMonthlyBreakdown[component.key],
                  ),
                }"
                @click="toggleMonthlySeries(component.key)"
              >
                <span class="ov-series-chip-label">
                  <i aria-hidden="true" />
                  <span>{{ t(component.labelKey) }}</span>
                </span>
                <strong class="ov-series-chip-value">
                  {{ signedMoney(visibleMonthlyBreakdown[component.key]) }}
                </strong>
              </button>
            </div>

            <!-- Vector stacked bar chart -->
            <div class="ov-pulse-plot">
              <MonthlyPulseChart
                v-if="hasMonthlySeries"
                :labels="monthlyVariationLabels"
                :values="monthlyVariationValues"
                :series="monthlyVariationSeries"
                :selected-index="selectedVariationIndex"
                :selected-month="selectedMonthlyBreakdown.month"
                :chart-label="t('overview.monthly.chartLabel')"
                :average-prefix="t('overview.attribution.averagePrefix')"
                @select="selectVariationMonth"
                @preview="previewVariationIndex = $event"
              />
              <div v-else class="ov-pulse-empty-selection">
                {{ t("overview.monthly.selectSeries") }}
              </div>
            </div>

            <footer v-if="hasMonthlySeries" class="ov-pulse-footer">
              <span>
                {{
                  t("overview.monthly.positiveMonths", {
                    positive: visiblePositiveMonths,
                    count: monthlyVariationPoints.length,
                  })
                }}
              </span>
              <span v-if="monthlyVisibility.pnl">
                {{ t("overview.monthly.pnlEffect") }}:
                <strong
                  :class="{
                    positive: periodPnlImpact > 0,
                    negative: periodPnlImpact < 0,
                  }"
                >
                  {{ signedMoney(periodPnlImpact) }}
                </strong>
              </span>
            </footer>
          </template>

          <div v-else class="ov-empty-chart">
            <strong>{{ t("overview.monthly.emptyTitle") }}</strong>
            <p>{{ t("overview.monthly.emptyDescription") }}</p>
          </div>
        </article>
      </div>
    </template>
  </section>
</template>

<style src="./overview.css"></style>
