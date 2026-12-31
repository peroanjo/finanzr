<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";
import { api, isWorkspaceContextChangedError, json } from "../../api/client";
import { splitCurrencyParts } from "./overviewPalette";
import PortfolioDonut, {
  type PortfolioExposureItem,
} from "../portfolio/PortfolioDonut.vue";
import { registerMessages, reportingCurrency } from "../../i18n";
import { balanceChartMessages } from "../../i18n/balanceChartMessages";
import { portfolioMessages } from "../../i18n/portfolioMessages";
import { useOptionalSessionStore } from "../../stores/session";
import type {
  ManualAsset,
  ManualAssetRequest,
  PatrimonyBucket,
  PortfolioAnalysisItem,
  PortfolioAnalysisResponse,
} from "../../types/api";

registerMessages(portfolioMessages);
registerMessages(balanceChartMessages);

export type PositionsBucketScope = "all" | "invested" | "liquid";
type Grouping = "asset" | "class" | "subtype" | "account" | "platform";
type Sort = "value" | "name" | "weight";

const props = withDefaults(
  defineProps<{
    scope?: "overview" | "portfolio";
    bucketScope?: PositionsBucketScope;
    embedded?: boolean;
  }>(),
  {
    scope: "overview",
    bucketScope: "all",
    embedded: true,
  },
);

const emit = defineEmits<{
  manualUpdated: [];
  bucketsAvailable: [available: boolean];
  configureSources: [];
  "update:bucketScope": [value: PositionsBucketScope];
}>();

const { t, n, locale } = useI18n();
const session = useOptionalSessionStore();
const refreshEvents = [
  "finanzr:sections-updated",
  "finanzr:overview-preferences-updated",
  "finanzr:summary-sources-updated",
  "finanzr:portfolio-preferences-updated",
] as const;

interface GroupedExposure {
  rawKey: string;
  label: string;
  value: number;
  share: number;
  count: number;
  color: string;
  isOther?: boolean;
}

interface ManualForm {
  name: string;
  asset_class: string;
  subtype: string;
  platform: string;
  value: string;
}

const palette = [
  "#148a62",
  "#3b679e",
  "#c6822c",
  "#7a66b8",
  "#2e8b8b",
  "#b96b54",
  "#687882",
  "#5a73c9",
  "#a8658c",
  "#6c8f58",
  "#9a7d4a",
  "#4c7b9b",
];

const fallbackSourceRoutes: Record<
  Exclude<PortfolioAnalysisItem["origen"], "manual">,
  string
> = {
  fund: "/fondos",
  stock: "/acciones",
  etf: "/acciones",
  crypto: "/crypto",
  real_estate: "/inmobiliario",
  balance_account: "/ahorro",
};

const groupings = computed<
  Array<{ key: Grouping; label: string; hint: string }>
>(() => [
  {
    key: "class",
    label: t("portfolio.groupings.class.label"),
    hint: t("portfolio.groupings.class.hint"),
  },
  {
    key: "subtype",
    label: t("portfolio.groupings.subtype.label"),
    hint: t("portfolio.groupings.subtype.hint"),
  },
  {
    key: "asset",
    label: t("portfolio.groupings.asset.label"),
    hint: t("portfolio.groupings.asset.hint"),
  },
  {
    key: "account",
    label: t("portfolio.groupings.account.label"),
    hint: t("portfolio.groupings.account.hint"),
  },
  {
    key: "platform",
    label: t("portfolio.groupings.platform.label"),
    hint: t("portfolio.groupings.platform.hint"),
  },
]);

const sourceLabels = computed<Record<PortfolioAnalysisItem["origen"], string>>(
  () => ({
    fund: t("portfolio.sources.fund"),
    stock: t("portfolio.sources.stock"),
    etf: t("portfolio.sources.etf"),
    crypto: t("portfolio.sources.crypto"),
    real_estate: t("portfolio.sources.realEstate"),
    balance_account: t("portfolio.sources.balanceAccount"),
    manual: t("portfolio.sources.manual"),
  }),
);

const portfolio = ref<PortfolioAnalysisResponse | null>(null);
const loading = ref(true);
const error = ref("");
const grouping = ref<Grouping>("class");
const search = ref("");
const sourceFilter = ref("all");
const classFilter = ref("all");
const accountFilter = ref("all");
const platformFilter = ref("all");
const sort = ref<Sort>("value");

const manualDialog = ref<HTMLDialogElement>();
const manualMode = ref<"create" | "edit">("create");
const manualId = ref<string | null>(null);
const manualBusy = ref(false);
const manualError = ref("");
const manualDeleteArmed = ref(false);
const manualForm = ref<ManualForm>({
  name: "",
  asset_class: "",
  subtype: "",
  platform: "",
  value: "",
});

const items = computed(() => portfolio.value?.items ?? []);

const sectionBucketById = computed(() => {
  const map = new Map<string, PatrimonyBucket>();
  for (const section of session?.activeSections ?? []) {
    map.set(section.id, section.patrimony_bucket);
  }
  for (const section of portfolio.value?.section_breakdown ?? []) {
    map.set(section.section_id, section.patrimony_bucket);
  }
  return map;
});

function itemBucket(item: PortfolioAnalysisItem): PatrimonyBucket {
  if (item.patrimony_bucket) return item.patrimony_bucket;
  if (item.section_id) {
    const fromSection = sectionBucketById.value.get(item.section_id);
    if (fromSection) return fromSection;
  }
  return "invested";
}

const hasBothBuckets = computed(() => {
  let hasLiquid = false;
  let hasInvested = false;
  for (const item of items.value) {
    if (itemBucket(item) === "liquid") hasLiquid = true;
    else hasInvested = true;
    if (hasLiquid && hasInvested) return true;
  }
  return false;
});

watch(
  hasBothBuckets,
  (available) => {
    emit("bucketsAvailable", available);
    if (!available && props.bucketScope !== "all") {
      emit("update:bucketScope", "all");
    }
  },
  { immediate: true },
);

const scopedItems = computed(() => {
  if (props.bucketScope === "all") return items.value;
  return items.value.filter((item) => itemBucket(item) === props.bucketScope);
});

const sourceOptions = computed(() => [
  ...new Set(scopedItems.value.map((item) => item.origen)),
]);
const classOptions = computed(() =>
  [...new Set(scopedItems.value.map((item) => item.clase))].sort(),
);
const accountOptions = computed(() =>
  [...new Set(scopedItems.value.map((item) => item.cuenta))].sort(),
);
const platformOptions = computed(() =>
  [...new Set(scopedItems.value.map((item) => item.plataforma))].sort(),
);

const hasExplicitFilters = computed(() =>
  Boolean(
    search.value ||
    sourceFilter.value !== "all" ||
    classFilter.value !== "all" ||
    accountFilter.value !== "all" ||
    platformFilter.value !== "all",
  ),
);

const isSubSelection = computed(
  () => hasExplicitFilters.value || props.bucketScope !== "all",
);

const filteredItems = computed(() => {
  const query = search.value.trim().toLocaleLowerCase(locale.value);
  const filtered = scopedItems.value.filter(
    (item) =>
      (!query ||
        [
          item.nombre,
          item.identificador,
          item.clase,
          item.subtipo,
          item.cuenta,
          item.plataforma,
        ].some((value) =>
          value.toLocaleLowerCase(locale.value).includes(query),
        )) &&
      (sourceFilter.value === "all" || item.origen === sourceFilter.value) &&
      (classFilter.value === "all" || item.clase === classFilter.value) &&
      (accountFilter.value === "all" || item.cuenta === accountFilter.value) &&
      (platformFilter.value === "all" ||
        item.plataforma === platformFilter.value),
  );
  return [...filtered].sort((a, b) => {
    if (sort.value === "name")
      return a.nombre.localeCompare(b.nombre, locale.value);
    if (sort.value === "weight") return b.peso - a.peso;
    return b.valor - a.valor;
  });
});

const filteredTotal = computed(() =>
  filteredItems.value.reduce((sum, item) => sum + item.valor, 0),
);

const heroHeading = computed(() => {
  if (hasExplicitFilters.value) return t("portfolio.hero.filteredValue");
  if (props.bucketScope === "invested")
    return t("portfolio.hero.investedValue");
  if (props.bucketScope === "liquid") return t("portfolio.hero.liquidValue");
  return t("portfolio.hero.portfolioValue");
});

const displayedTotalParts = computed(() =>
  splitCurrencyParts(
    filteredTotal.value,
    locale.value,
    reportingCurrency.value,
  ),
);

const classesCount = computed(
  () => new Set(filteredItems.value.map((item) => item.clase)).size,
);

const platformsCount = computed(
  () =>
    new Set(filteredItems.value.map((item) => item.plataforma).filter(Boolean))
      .size,
);

const accountsCount = computed(
  () =>
    new Set(filteredItems.value.map((item) => item.cuenta).filter(Boolean))
      .size,
);

const topPosition = computed(
  () => [...filteredItems.value].sort((a, b) => b.valor - a.valor)[0] ?? null,
);

const topThreeShare = computed(() => {
  if (!filteredTotal.value) return 0;
  return (
    [...filteredItems.value]
      .sort((a, b) => b.valor - a.valor)
      .slice(0, 3)
      .reduce((sum, item) => sum + item.valor, 0) / filteredTotal.value
  );
});

const groupingLabel = computed(
  () =>
    groupings.value.find((item) => item.key === grouping.value)?.label ??
    t("portfolio.groupings.class.label"),
);

const hasExcludedSections = computed(() =>
  (portfolio.value?.section_breakdown ?? []).some((item) => !item.included),
);

function classificationLabel(value: string) {
  const keyByValue: Record<string, string> = {
    Fondos: "funds",
    "Acciones y ETF": "stocks",
    Crypto: "crypto",
    Inmobiliario: "realEstate",
    Otros: "other",
    "Fondo de inversión": "investmentFund",
    "Acción o ETF": "stockOrEtf",
    "Posición manual": "manualPosition",
  };
  const key = keyByValue[value];
  return key ? t(`portfolio.classifications.${key}`) : value;
}

function groupValue(item: PortfolioAnalysisItem, dimension: Grouping) {
  return (
    {
      asset: item.nombre,
      class: item.clase,
      subtype: item.subtipo,
      account: item.cuenta,
      platform: item.plataforma,
    }[dimension] || t("portfolio.unclassified")
  );
}

function exposureLabel(label: string) {
  return grouping.value === "class" || grouping.value === "subtype"
    ? classificationLabel(label)
    : label;
}

const groupColors = computed(() => {
  const keys = [
    ...new Set(items.value.map((item) => groupValue(item, grouping.value))),
  ].sort();
  return new Map(
    keys.map((key, index) => [key, palette[index % palette.length]]),
  );
});

const groupedExposures = computed<GroupedExposure[]>(() => {
  const grouped = new Map<string, { value: number; count: number }>();
  filteredItems.value.forEach((item) => {
    const rawKey = groupValue(item, grouping.value);
    const current = grouped.get(rawKey) ?? { value: 0, count: 0 };
    grouped.set(rawKey, {
      value: current.value + item.valor,
      count: current.count + 1,
    });
  });
  return [...grouped.entries()]
    .map(([rawKey, data]) => ({
      rawKey,
      label: exposureLabel(rawKey),
      value: data.value,
      count: data.count,
      share: filteredTotal.value ? data.value / filteredTotal.value : 0,
      color: groupColors.value.get(rawKey) ?? palette[0],
    }))
    .sort((a, b) => b.value - a.value);
});

const chartExposures = computed<GroupedExposure[]>(() => {
  if (groupedExposures.value.length <= 8) return groupedExposures.value;
  const visible = groupedExposures.value.slice(0, 7);
  const rest = groupedExposures.value.slice(7);
  const value = rest.reduce((sum, item) => sum + item.value, 0);
  return [
    ...visible,
    {
      rawKey: "__other__",
      label: t("portfolio.other"),
      value,
      share: filteredTotal.value ? value / filteredTotal.value : 0,
      count: rest.reduce((sum, item) => sum + item.count, 0),
      color: palette[7],
      isOther: true,
    },
  ];
});

const isFilterableGrouping = computed(
  () =>
    grouping.value === "class" ||
    grouping.value === "account" ||
    grouping.value === "platform",
);

const allocationItems = computed<PortfolioExposureItem[]>(() =>
  chartExposures.value.map((item) => {
    const clickable = isFilterableGrouping.value && !item.isOther;
    const activeFilter =
      (grouping.value === "class" && classFilter.value === item.rawKey) ||
      (grouping.value === "account" && accountFilter.value === item.rawKey) ||
      (grouping.value === "platform" && platformFilter.value === item.rawKey);
    return {
      key: item.rawKey,
      rawKey: item.rawKey,
      label: item.label,
      subtitle: t("portfolio.positionCount", { count: item.count }),
      value: item.value,
      share: item.share,
      color: item.color,
      clickable,
      activeFilter,
    };
  }),
);

function onSelectExposure(item: PortfolioExposureItem) {
  if (grouping.value === "class") {
    classFilter.value = classFilter.value === item.rawKey ? "all" : item.rawKey;
  } else if (grouping.value === "account") {
    accountFilter.value =
      accountFilter.value === item.rawKey ? "all" : item.rawKey;
  } else if (grouping.value === "platform") {
    platformFilter.value =
      platformFilter.value === item.rawKey ? "all" : item.rawKey;
  }
}

const money = (value: number) => n(value, "currency");
const percentage = (value: number) => n(value, "percent");

function shareOfFiltered(item: PortfolioAnalysisItem) {
  return filteredTotal.value ? item.valor / filteredTotal.value : 0;
}

function clearFilters() {
  search.value = "";
  sourceFilter.value = "all";
  classFilter.value = "all";
  accountFilter.value = "all";
  platformFilter.value = "all";
}

const sectionSlugById = computed(() => {
  const map = new Map<string, string>();
  for (const section of session?.activeSections ?? []) {
    map.set(section.id, section.slug);
  }
  for (const section of portfolio.value?.section_breakdown ?? []) {
    map.set(section.section_id, section.slug);
  }
  return map;
});

function itemRoute(item: PortfolioAnalysisItem): string {
  if (item.section_id) {
    const slug = sectionSlugById.value.get(item.section_id);
    if (slug) return `/s/${slug}`;
  }
  if (item.origen === "manual") return "/?tab=positions";
  return fallbackSourceRoutes[item.origen];
}

function itemSubtitle(item: PortfolioAnalysisItem): string {
  if (item.identificador) return item.identificador;
  if (item.origen === "balance_account" && item.section_name) {
    return `${sourceLabels.value.balance_account} · ${item.section_name}`;
  }
  return sourceLabels.value[item.origen];
}

let activeLoadId = 0;

async function load() {
  const loadId = ++activeLoadId;
  loading.value = true;
  error.value = "";
  let superseded = false;
  const endpoint =
    props.scope === "overview"
      ? "/portfolio-analysis?scope=overview"
      : "/portfolio-analysis";
  try {
    const next = await api<PortfolioAnalysisResponse>(endpoint);
    if (loadId !== activeLoadId) return;
    portfolio.value = next;
  } catch (reason) {
    if (loadId !== activeLoadId) return;
    if (isWorkspaceContextChangedError(reason)) {
      superseded = true;
      return;
    }
    error.value =
      reason instanceof Error ? reason.message : t("portfolio.errors.load");
  } finally {
    if (loadId === activeLoadId && !superseded) {
      loading.value = false;
    }
  }
}

function refreshAfterPreferenceChange() {
  void load();
}

function openManualCreate() {
  manualMode.value = "create";
  manualId.value = null;
  manualForm.value = {
    name: "",
    asset_class: "",
    subtype: "",
    platform: "",
    value: "",
  };
  manualError.value = "";
  manualDeleteArmed.value = false;
  manualDialog.value?.showModal();
}

function openManualEdit(item: PortfolioAnalysisItem) {
  if (item.origen !== "manual") return;
  const assetId = item.id.startsWith("manual:") ? item.id.slice(7) : "";
  if (!assetId) return;
  manualMode.value = "edit";
  manualId.value = assetId;
  manualForm.value = {
    name: item.nombre,
    asset_class: item.clase,
    subtype: item.subtipo,
    platform: item.plataforma === "Manual" ? "" : item.plataforma,
    value: String(item.valor),
  };
  manualError.value = "";
  manualDeleteArmed.value = false;
  manualDialog.value?.showModal();
}

async function ensureManualAssetsIncludedInOverview() {
  if (props.scope !== "overview") return;
  const user = session?.user;
  if (!user || user.role === "demo") return;
  if (
    user.overview_include_manual_assets === false &&
    Array.isArray(user.overview_section_ids)
  ) {
    await session.updateOverviewPreferences(user.overview_section_ids, true);
  }
}

async function saveManual() {
  manualBusy.value = true;
  manualError.value = "";
  const isCreate = manualId.value === null;
  const payload: ManualAssetRequest = {
    name: manualForm.value.name,
    asset_class: manualForm.value.asset_class,
    subtype: manualForm.value.subtype,
    platform: manualForm.value.platform,
    value: Number(manualForm.value.value),
  };
  try {
    const path = isCreate ? "/portfolio" : `/portfolio/${manualId.value}`;
    const method = isCreate ? "POST" : "PUT";
    await api<ManualAsset>(path, json(method, payload));
    if (isCreate) {
      await ensureManualAssetsIncludedInOverview();
    }
    manualDialog.value?.close();
    await load();
    emit("manualUpdated");
  } catch (reason) {
    manualError.value =
      reason instanceof Error
        ? reason.message
        : t("portfolio.errors.savePosition");
  } finally {
    manualBusy.value = false;
  }
}

async function removeManual() {
  if (!manualDeleteArmed.value) {
    manualDeleteArmed.value = true;
    return;
  }
  if (manualId.value === null) return;
  manualBusy.value = true;
  manualError.value = "";
  try {
    await api(`/portfolio/${manualId.value}`, { method: "DELETE" });
    manualDialog.value?.close();
    await load();
    emit("manualUpdated");
  } catch (reason) {
    manualError.value =
      reason instanceof Error
        ? reason.message
        : t("portfolio.errors.deletePosition");
  } finally {
    manualBusy.value = false;
  }
}

watch(
  [
    sourceFilter,
    classFilter,
    accountFilter,
    platformFilter,
    () => props.bucketScope,
  ],
  () => {
    if (
      sourceFilter.value !== "all" &&
      !sourceOptions.value.includes(
        sourceFilter.value as PortfolioAnalysisItem["origen"],
      )
    ) {
      sourceFilter.value = "all";
    }
    if (
      classFilter.value !== "all" &&
      !classOptions.value.includes(classFilter.value)
    ) {
      classFilter.value = "all";
    }
    if (
      accountFilter.value !== "all" &&
      !accountOptions.value.includes(accountFilter.value)
    ) {
      accountFilter.value = "all";
    }
    if (
      platformFilter.value !== "all" &&
      !platformOptions.value.includes(platformFilter.value)
    ) {
      platformFilter.value = "all";
    }
  },
);

onMounted(() => {
  for (const eventName of refreshEvents) {
    window.addEventListener(eventName, refreshAfterPreferenceChange);
  }
  void load();
});

onBeforeUnmount(() => {
  activeLoadId += 1;
  for (const eventName of refreshEvents) {
    window.removeEventListener(eventName, refreshAfterPreferenceChange);
  }
});

defineExpose({
  openManualCreate,
  reload: load,
});
</script>

<template>
  <div
    class="pf-shell"
    :class="{ 'is-embedded': props.embedded }"
    aria-live="polite"
  >
    <div v-if="loading" class="pf-loading" :aria-label="t('portfolio.loading')">
      <div class="pf-skeleton pf-skeleton-hero" />
      <div class="pf-skeleton pf-skeleton-table" />
    </div>

    <article v-else-if="error" class="pf-error" role="alert">
      <span class="pf-error-mark" aria-hidden="true">!</span>
      <div>
        <strong>{{ t("portfolio.errors.title") }}</strong>
        <p>{{ error }}</p>
      </div>
      <button type="button" @click="load">{{ t("common.retry") }}</button>
    </article>

    <template v-else-if="portfolio">
      <!-- Global Filter Bar -->
      <section class="pf-toolbar" :aria-label="t('portfolio.redesign.filters')">
        <div class="pf-filters">
          <label class="pf-search">
            <svg viewBox="0 0 20 20" aria-hidden="true">
              <circle cx="8.5" cy="8.5" r="5.5" />
              <path d="m13 13 4 4" />
            </svg>
            <input
              v-model="search"
              type="search"
              :placeholder="t('portfolio.filters.searchPlaceholder')"
              :aria-label="t('portfolio.filters.searchAria')"
            />
          </label>

          <label
            class="pf-select-wrap"
            :class="{ 'is-active': sourceFilter !== 'all' }"
          >
            <span>{{ t("portfolio.filters.source") }}</span>
            <select
              v-model="sourceFilter"
              :aria-label="t('portfolio.filters.sourceAria')"
            >
              <option value="all">{{ t("common.allMasculine") }}</option>
              <option
                v-for="source in sourceOptions"
                :key="source"
                :value="source"
              >
                {{ sourceLabels[source] }}
              </option>
            </select>
          </label>

          <label
            class="pf-select-wrap"
            :class="{ 'is-active': classFilter !== 'all' }"
          >
            <span>{{ t("common.type") }}</span>
            <select
              v-model="classFilter"
              :aria-label="t('portfolio.filters.typeAria')"
            >
              <option value="all">{{ t("common.allMasculine") }}</option>
              <option v-for="item in classOptions" :key="item" :value="item">
                {{ classificationLabel(item) }}
              </option>
            </select>
          </label>

          <label
            class="pf-select-wrap"
            :class="{ 'is-active': accountFilter !== 'all' }"
          >
            <span>{{ t("common.account") }}</span>
            <select
              v-model="accountFilter"
              :aria-label="t('portfolio.filters.accountAria')"
            >
              <option value="all">{{ t("common.allFeminine") }}</option>
              <option v-for="item in accountOptions" :key="item" :value="item">
                {{ item }}
              </option>
            </select>
          </label>

          <label
            class="pf-select-wrap"
            :class="{ 'is-active': platformFilter !== 'all' }"
          >
            <span>{{ t("portfolio.platform") }}</span>
            <select
              v-model="platformFilter"
              :aria-label="t('portfolio.filters.platformAria')"
            >
              <option value="all">{{ t("common.allFeminine") }}</option>
              <option v-for="item in platformOptions" :key="item" :value="item">
                {{ item }}
              </option>
            </select>
          </label>

          <button
            v-if="hasExplicitFilters"
            class="pf-clear-btn"
            type="button"
            @click="clearFilters"
          >
            {{ t("portfolio.actions.clearFilters") }}
          </button>
        </div>
      </section>

      <!-- Zone 1: Composition Hero + Interactive Donut + 4-Column Concentration Rail -->
      <article class="pf-hero" aria-labelledby="portfolio-value-title">
        <header class="pf-hero-top">
          <div class="pf-hero-statement">
            <div class="pf-hero-eyebrow">
              <h2 id="portfolio-value-title">
                {{ heroHeading }}
              </h2>
              <span
                class="pf-scope-pill"
                :class="{ 'is-filtered': isSubSelection }"
              >
                <template v-if="isSubSelection">
                  {{
                    t("portfolio.hero.ofConsolidated", {
                      total: money(portfolio.total),
                    })
                  }}
                </template>
                <template v-else>
                  {{
                    t("portfolio.positionCount", {
                      count: filteredItems.length,
                    })
                  }}
                </template>
              </span>
            </div>

            <p class="pf-total">
              <span v-if="displayedTotalParts.prefix">{{
                displayedTotalParts.prefix
              }}</span
              ><span>{{ displayedTotalParts.integer }}</span
              ><span v-if="displayedTotalParts.decimal" class="pf-total-frac">{{
                displayedTotalParts.decimal
              }}</span
              ><span v-if="displayedTotalParts.suffix" class="pf-total-frac">{{
                displayedTotalParts.suffix
              }}</span>
            </p>
          </div>

          <div
            class="pf-lens-group"
            role="group"
            :aria-label="t('portfolio.classifyAria')"
          >
            <button
              v-for="item in groupings"
              :key="item.key"
              type="button"
              :class="{ active: grouping === item.key }"
              :aria-pressed="grouping === item.key"
              :title="item.hint"
              @click="grouping = item.key"
            >
              {{ item.label }}
            </button>
          </div>
        </header>

        <div class="pf-hero-stage">
          <PortfolioDonut
            :items="allocationItems"
            :center-count="groupedExposures.length"
            :center-label="groupingLabel"
            :legend-aria-label="t('portfolio.composition')"
            :empty-label="t('common.noData')"
            @select="onSelectExposure"
          />
        </div>

        <!-- Integrated 4-column Concentration & Diversification Rail -->
        <dl class="pf-metrics-rail">
          <div class="pf-metric-cell">
            <dt>{{ t("portfolio.hero.largestPosition") }}</dt>
            <dd class="pf-metric-value" :title="topPosition?.nombre">
              {{ topPosition?.nombre ?? "—" }}
            </dd>
            <dd v-if="topPosition" class="pf-metric-sub">
              {{ percentage(shareOfFiltered(topPosition)) }} ·
              {{ money(topPosition.valor) }}
            </dd>
          </div>

          <div class="pf-metric-cell">
            <dt>{{ t("portfolio.hero.topThreeConcentration") }}</dt>
            <dd class="pf-metric-value">
              {{ filteredItems.length ? percentage(topThreeShare) : "—" }}
            </dd>
            <dd v-if="filteredItems.length" class="pf-metric-sub">
              {{
                topThreeShare > 0.5
                  ? t("portfolio.hero.relevantWeight")
                  : t("portfolio.hero.broadDistribution")
              }}
            </dd>
          </div>

          <div class="pf-metric-cell">
            <dt>{{ t("portfolio.hero.assetTypes") }}</dt>
            <dd class="pf-metric-value">{{ classesCount }}</dd>
            <dd class="pf-metric-sub">
              {{ t("portfolio.hero.classesRepresented") }}
            </dd>
          </div>

          <div class="pf-metric-cell">
            <dt>{{ t("portfolio.redesign.custody") }}</dt>
            <dd class="pf-metric-value">
              {{
                t("portfolio.redesign.custodyPlatforms", {
                  count: platformsCount,
                })
              }}
            </dd>
            <dd class="pf-metric-sub">
              {{
                t("portfolio.redesign.custodyAccounts", {
                  count: accountsCount,
                })
              }}
            </dd>
          </div>
        </dl>
      </article>

      <!-- Zone 2: Consolidated Positions Ledger -->
      <article class="pf-panel" aria-labelledby="portfolio-positions-title">
        <header class="pf-panel-header">
          <div class="pf-panel-title">
            <h2 id="portfolio-positions-title">
              {{ t("portfolio.redesign.positions") }}
            </h2>
            <span class="pf-count-badge">{{ filteredItems.length }}</span>
          </div>

          <div class="pf-panel-controls">
            <span class="pf-weight-note">{{
              t("portfolio.redesign.weightScope")
            }}</span>
            <label class="pf-select-wrap">
              <span>{{ t("portfolio.filters.order") }}</span>
              <select
                v-model="sort"
                :aria-label="t('portfolio.filters.orderAria')"
              >
                <option value="value">
                  {{ t("portfolio.filters.highestValue") }}
                </option>
                <option value="weight">
                  {{ t("portfolio.filters.highestWeight") }}
                </option>
                <option value="name">
                  {{ t("portfolio.filters.nameAsc") }}
                </option>
              </select>
            </label>
          </div>
        </header>

        <div class="pf-table">
          <div v-if="filteredItems.length" class="pf-table-head">
            <span>{{ t("portfolio.asset") }}</span>
            <span>{{ t("portfolio.typeSubtype") }}</span>
            <span>{{ t("portfolio.redesign.accountPlatform") }}</span>
            <span class="is-right">{{ t("portfolio.value") }}</span>
            <span class="is-right">{{ t("portfolio.weight") }}</span>
            <span />
          </div>

          <div
            v-for="item in filteredItems"
            :key="item.id"
            class="pf-position-row"
          >
            <div class="pf-asset-cell">
              <i
                class="pf-source-dot"
                :class="item.origen"
                aria-hidden="true"
              />
              <span class="pf-cell-stack">
                <strong>{{ item.nombre }}</strong>
                <small :class="{ 'is-mono': Boolean(item.identificador) }">
                  {{ itemSubtitle(item) }}
                </small>
              </span>
            </div>

            <div class="pf-cell-stack">
              <strong>{{ classificationLabel(item.clase) }}</strong>
              <small>{{
                classificationLabel(item.subtipo) || sourceLabels[item.origen]
              }}</small>
            </div>

            <div class="pf-cell-stack">
              <strong>{{ item.cuenta }}</strong>
              <small>{{ item.plataforma || sourceLabels[item.origen] }}</small>
            </div>

            <strong class="pf-value-cell">{{ money(item.valor) }}</strong>

            <div class="pf-weight-cell">
              <strong>{{ percentage(shareOfFiltered(item)) }}</strong>
              <span class="pf-weight-track" aria-hidden="true">
                <b :style="{ width: `${shareOfFiltered(item) * 100}%` }" />
              </span>
            </div>

            <div class="pf-action-cell">
              <button
                v-if="item.origen === 'manual'"
                class="pf-edit-btn"
                type="button"
                @click="openManualEdit(item)"
              >
                {{ t("common.edit") }}
              </button>
              <RouterLink v-else :to="itemRoute(item)" class="pf-source-link">
                {{ t("portfolio.automatic") }}
                <span aria-hidden="true">›</span>
              </RouterLink>
            </div>
          </div>

          <div v-if="!filteredItems.length" class="pf-empty">
            <strong>
              {{
                hasExplicitFilters
                  ? t("portfolio.empty.title")
                  : t("portfolio.redesign.emptyTitle")
              }}
            </strong>
            <p v-if="!hasExplicitFilters">
              {{ t("portfolio.redesign.emptyHint") }}
            </p>
            <div class="pf-empty-actions">
              <button
                v-if="hasExplicitFilters"
                type="button"
                @click="clearFilters"
              >
                {{ t("portfolio.empty.showAll") }}
              </button>
              <template v-else>
                <button
                  v-if="hasExcludedSections"
                  type="button"
                  @click="emit('configureSources')"
                >
                  {{ t("portfolio.actions.configureSections") }}
                </button>
                <button
                  type="button"
                  class="pf-empty-primary"
                  @click="openManualCreate"
                >
                  + {{ t("portfolio.actions.manualPosition") }}
                </button>
              </template>
            </div>
          </div>
        </div>
      </article>
    </template>

    <!-- Manual Position Dialog -->
    <dialog
      ref="manualDialog"
      class="pf-dialog"
      aria-labelledby="manual-dialog-title"
    >
      <form @submit.prevent="saveManual">
        <header>
          <p>{{ t("portfolio.manualDialog.eyebrow") }}</p>
          <h2 id="manual-dialog-title">
            {{
              manualMode === "create"
                ? t("portfolio.manualDialog.createTitle")
                : t("portfolio.manualDialog.editTitle")
            }}
          </h2>
        </header>
        <div class="pf-dialog-fields">
          <label class="wide">
            <span>{{ t("common.name") }}</span>
            <input v-model="manualForm.name" required />
          </label>
          <label>
            <span>{{ t("portfolio.manualDialog.assetType") }}</span>
            <input
              v-model="manualForm.asset_class"
              required
              :placeholder="t('portfolio.manualDialog.assetTypePlaceholder')"
            />
          </label>
          <label>
            <span>{{ t("portfolio.manualDialog.subtype") }}</span>
            <input
              v-model="manualForm.subtype"
              :placeholder="t('portfolio.manualDialog.subtypePlaceholder')"
            />
          </label>
          <label>
            <span>{{ t("portfolio.manualDialog.platform") }}</span>
            <input v-model="manualForm.platform" />
          </label>
          <label>
            <span>{{ t("portfolio.manualDialog.currentValue") }}</span>
            <input
              v-model="manualForm.value"
              type="number"
              min="0"
              step="0.01"
              required
            />
          </label>
        </div>
        <p v-if="manualError" class="pf-dialog-error" role="alert">
          {{ manualError }}
        </p>
        <footer>
          <button
            v-if="manualMode === 'edit'"
            class="danger"
            type="button"
            :disabled="manualBusy"
            @click="removeManual"
          >
            {{
              manualDeleteArmed
                ? t("common.confirmDeletion")
                : t("common.delete")
            }}
          </button>
          <i />
          <button
            type="button"
            :disabled="manualBusy"
            @click="manualDialog?.close()"
          >
            {{ t("common.cancel") }}
          </button>
          <button class="primary" type="submit" :disabled="manualBusy">
            {{
              manualBusy
                ? t("common.saving")
                : t("portfolio.actions.savePosition")
            }}
          </button>
        </footer>
      </form>
    </dialog>
  </div>
</template>

<style src="../portfolio/portfolioNext.css"></style>
