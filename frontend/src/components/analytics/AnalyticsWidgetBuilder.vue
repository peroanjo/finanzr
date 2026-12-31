<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { api } from "../../api/client";
import type {
  AnalyticsBoard,
  AnalyticsCatalog,
  AnalyticsChartStyle,
  AnalyticsCustomBenchmark,
  AnalyticsGranularity,
  AnalyticsGrouping,
  AnalyticsLayoutSpan,
  AnalyticsPreset,
  AnalyticsQueryResult,
  AnalyticsSeriesMetric,
  AnalyticsTimeRange,
  AnalyticsWidget,
  AnalyticsWidgetDefinition,
  AnalyticsWidgetType,
} from "../../types/api";
import AnalyticsWidgetRenderer from "./AnalyticsWidgetRenderer.vue";

const props = defineProps<{
  catalog: AnalyticsCatalog;
  mode: "explore" | "create" | "edit";
  boards: AnalyticsBoard[];
  initialBoardId: string | null;
  widget?: AnalyticsWidget | null;
  initialPreset?: AnalyticsPreset | null;
  isDemo?: boolean;
}>();

const emit = defineEmits<{
  close: [];
  saved: [payload: { boardId: string; widget: AnalyticsWidget }];
  benchmarksChanged: [];
}>();

const { t, n } = useI18n();

const assetTab = ref<"structure" | "instruments" | "manual">("structure");
const assetSearch = ref("");
const targetBoardId = ref<string>(
  props.initialBoardId || props.boards.find((b) => b.can_edit)?.id || "",
);

const editableBoards = computed(() =>
  props.boards.filter((board) => board.can_edit),
);

function clonePlain<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function initialDefinition(): AnalyticsWidgetDefinition {
  if (props.widget) {
    return clonePlain(props.widget.definition);
  }
  if (props.initialPreset) {
    return clonePlain(props.initialPreset.definition);
  }
  return {
    widget_type: "time_series",
    scope: {
      sections: [],
      accounts: [],
      instruments: [],
      positions: [],
      projects: [],
      manual_assets: [],
      filters: { asset_classes: [], currencies: [], kinds: [] },
      grouping: "instrument",
    },
    timeframe: { range: "1y", start: null, end: null, granularity: "auto" },
    metrics: [
      "current_value",
      "weight_in_scope",
      "total_pnl",
      "twr",
      "mwr_xirr",
      "max_drawdown",
      "annualized_volatility",
      "sharpe_simple",
    ],
    series_metric: "twr_index",
    compare_invested: false,
    breakdown_metric: "current_value",
    chart_style: "line",
    sort_by: "current_value",
    sort_dir: "desc",
    risk_free_rate: "0",
  };
}

const initialDef = initialDefinition();

const title = ref(
  props.widget?.title ??
    (props.initialPreset
      ? t(`analytics.presets.${props.initialPreset.key}.title`)
      : ""),
);
const layoutSpan = ref<AnalyticsLayoutSpan>(
  props.widget?.layout_span ?? props.initialPreset?.layout_span ?? "full",
);

const form = reactive({
  widget_type: initialDef.widget_type as AnalyticsWidgetType,
  sections: [...(initialDef.scope?.sections ?? [])],
  accounts: [...(initialDef.scope?.accounts ?? [])],
  instruments: [...(initialDef.scope?.instruments ?? [])],
  positions: [...(initialDef.scope?.positions ?? [])],
  projects: [...(initialDef.scope?.projects ?? [])],
  manual_assets: [...(initialDef.scope?.manual_assets ?? [])],
  filter_asset_classes: [...(initialDef.scope?.filters?.asset_classes ?? [])],
  filter_currencies: [...(initialDef.scope?.filters?.currencies ?? [])],
  filter_kinds: [...(initialDef.scope?.filters?.kinds ?? [])],
  grouping: (initialDef.scope?.grouping ?? "instrument") as AnalyticsGrouping,
  range: (initialDef.timeframe?.range ?? "1y") as AnalyticsTimeRange,
  start: initialDef.timeframe?.start ?? "",
  end: initialDef.timeframe?.end ?? "",
  granularity: (initialDef.timeframe?.granularity ??
    "auto") as AnalyticsGranularity,
  metrics: initialDef.metrics?.length
    ? [...initialDef.metrics]
    : [
        "current_value",
        "weight_in_scope",
        "total_pnl",
        "twr",
        "mwr_xirr",
        "max_drawdown",
        "annualized_volatility",
      ],
  series_metric: (initialDef.series_metric ??
    "twr_index") as AnalyticsSeriesMetric,
  compare_invested: Boolean(initialDef.compare_invested),
  breakdown_metric: (initialDef.breakdown_metric ?? "current_value") as
    "current_value" | "invested_capital",
  chart_style: (initialDef.chart_style ?? "line") as AnalyticsChartStyle,
  risk_free_rate: String(initialDef.risk_free_rate ?? "0"),
  benchmarks: [...(initialDef.benchmarks ?? [])],
  benchmark_currency_mode: (initialDef.benchmark_currency_mode ?? "base") as
    "base" | "native",
  compare_benchmark_pme: initialDef.compare_benchmark_pme ?? true,
});

const newTicker = ref("");
const newBenchmarkName = ref("");
const newBenchmarkReturnType = ref<"price_return" | "total_return">(
  "price_return",
);
const benchmarkSaving = ref(false);
const benchmarkError = ref("");

const preview = ref<AnalyticsQueryResult | null>(null);
const previewLoading = ref(false);
const previewError = ref("");
const saving = ref(false);
const saveError = ref("");

let debounceTimer: ReturnType<typeof setTimeout> | null = null;
let previewSeq = 0;

function currentDefinition(): AnalyticsWidgetDefinition {
  return {
    widget_type: form.widget_type,
    scope: {
      sections: [...form.sections],
      accounts: [...form.accounts],
      instruments: [...form.instruments],
      positions: form.positions.map((pos) => ({ ...pos })),
      projects: [...form.projects],
      manual_assets: [...form.manual_assets],
      filters: {
        asset_classes: [...form.filter_asset_classes],
        currencies: [...form.filter_currencies],
        kinds: [...form.filter_kinds],
      },
      grouping: form.grouping,
    },
    timeframe: {
      range: form.range,
      start: form.range === "custom" && form.start ? form.start : null,
      end: form.range === "custom" && form.end ? form.end : null,
      granularity: form.granularity,
    },
    metrics: [...form.metrics],
    series_metric: form.series_metric,
    compare_invested: form.compare_invested,
    breakdown_metric: form.breakdown_metric,
    chart_style: form.chart_style,
    sort_by: "current_value",
    sort_dir: "desc",
    risk_free_rate: form.risk_free_rate || "0",
    benchmarks: [...form.benchmarks],
    benchmark_currency_mode: form.benchmark_currency_mode,
    compare_benchmark_pme: form.compare_benchmark_pme,
  };
}

async function runPreview() {
  const seq = ++previewSeq;
  previewLoading.value = true;
  previewError.value = "";
  try {
    const result = await api<AnalyticsQueryResult>("/analytics/query", {
      method: "POST",
      body: JSON.stringify(currentDefinition()),
    });
    if (seq === previewSeq) {
      preview.value = result;
    }
  } catch (err) {
    if (seq === previewSeq) {
      previewError.value =
        err instanceof Error ? err.message : t("common.error");
    }
  } finally {
    if (seq === previewSeq) {
      previewLoading.value = false;
    }
  }
}

function schedulePreview() {
  if (debounceTimer) clearTimeout(debounceTimer);
  debounceTimer = setTimeout(() => {
    void runPreview();
  }, 220);
}

watch(
  () => ({
    ...form,
    sections: [...form.sections],
    accounts: [...form.accounts],
    instruments: [...form.instruments],
    positions: form.positions.map((p) => `${p.account_id}:${p.instrument_id}`),
    projects: [...form.projects],
    manual_assets: [...form.manual_assets],
    filter_asset_classes: [...form.filter_asset_classes],
    filter_currencies: [...form.filter_currencies],
    filter_kinds: [...form.filter_kinds],
    metrics: [...form.metrics],
    benchmarks: [...form.benchmarks],
  }),
  schedulePreview,
  { immediate: true },
);

onBeforeUnmount(() => {
  if (debounceTimer) clearTimeout(debounceTimer);
});

function applyPreset(preset: AnalyticsPreset) {
  const def = preset.definition;
  form.widget_type = def.widget_type;
  if (def.scope?.grouping) form.grouping = def.scope.grouping;
  if (def.timeframe?.range) form.range = def.timeframe.range;
  if (def.timeframe?.granularity) form.granularity = def.timeframe.granularity;
  if (def.metrics?.length) form.metrics = [...def.metrics];
  if (def.series_metric) form.series_metric = def.series_metric;
  form.compare_invested = Boolean(def.compare_invested);
  if (def.breakdown_metric) form.breakdown_metric = def.breakdown_metric;
  if (def.chart_style) form.chart_style = def.chart_style;
  form.benchmarks.splice(0, form.benchmarks.length, ...(def.benchmarks ?? []));
  form.benchmark_currency_mode = def.benchmark_currency_mode ?? "base";
  form.compare_benchmark_pme = def.compare_benchmark_pme ?? true;
  layoutSpan.value = preset.layout_span;
  if (!title.value.trim()) {
    title.value = t(`analytics.presets.${preset.key}.title`);
  }
}

function toggleInList(list: string[], id: string) {
  const idx = list.indexOf(id);
  if (idx >= 0) list.splice(idx, 1);
  else list.push(id);
}

function toggleBenchmark(refKey: string) {
  const idx = form.benchmarks.indexOf(refKey);
  if (idx >= 0) {
    form.benchmarks.splice(idx, 1);
  } else if (form.benchmarks.length < 5) {
    form.benchmarks.push(refKey);
  }
}

async function addCustomBenchmark() {
  benchmarkError.value = "";
  const ticker = newTicker.value.trim();
  if (!ticker) return;
  benchmarkSaving.value = true;
  try {
    const created = await api<AnalyticsCustomBenchmark>(
      "/analytics/benchmarks",
      {
        method: "POST",
        body: JSON.stringify({
          ticker,
          name: newBenchmarkName.value.trim(),
          return_type: newBenchmarkReturnType.value,
        }),
      },
    );
    newTicker.value = "";
    newBenchmarkName.value = "";
    if (!form.benchmarks.includes(created.ref) && form.benchmarks.length < 5) {
      form.benchmarks.push(created.ref);
    }
    emit("benchmarksChanged");
  } catch (err) {
    benchmarkError.value =
      err instanceof Error ? err.message : t("common.error");
  } finally {
    benchmarkSaving.value = false;
  }
}

async function removeCustomBenchmark(bm: AnalyticsCustomBenchmark) {
  benchmarkError.value = "";
  try {
    await api(`/analytics/benchmarks/${bm.id}`, { method: "DELETE" });
    const idx = form.benchmarks.indexOf(bm.ref);
    if (idx >= 0) form.benchmarks.splice(idx, 1);
    emit("benchmarksChanged");
  } catch (err) {
    benchmarkError.value =
      err instanceof Error ? err.message : t("common.error");
  }
}

function hasPosition(accountId: string, instrumentId: string): boolean {
  return form.positions.some(
    (pos) => pos.account_id === accountId && pos.instrument_id === instrumentId,
  );
}

function togglePosition(accountId: string, instrumentId: string) {
  const idx = form.positions.findIndex(
    (pos) => pos.account_id === accountId && pos.instrument_id === instrumentId,
  );
  if (idx >= 0) form.positions.splice(idx, 1);
  else
    form.positions.push({ account_id: accountId, instrument_id: instrumentId });
}

function clearSelection() {
  form.sections.splice(0);
  form.accounts.splice(0);
  form.instruments.splice(0);
  form.positions.splice(0);
  form.projects.splice(0);
  form.manual_assets.splice(0);
  form.filter_asset_classes.splice(0);
  form.filter_currencies.splice(0);
  form.filter_kinds.splice(0);
}

const selectionCount = computed(
  () =>
    form.sections.length +
    form.accounts.length +
    form.instruments.length +
    form.positions.length +
    form.projects.length +
    form.manual_assets.length +
    form.filter_asset_classes.length +
    form.filter_currencies.length +
    form.filter_kinds.length,
);

const normalizedSearch = computed(() => assetSearch.value.trim().toLowerCase());

const filteredSections = computed(() => {
  const q = normalizedSearch.value;
  if (!q) return props.catalog.assets.sections;
  return props.catalog.assets.sections
    .map((sec) => {
      const secMatch = sec.name.toLowerCase().includes(q);
      const accounts = secMatch
        ? sec.accounts
        : sec.accounts
            .map((acc) => {
              const accMatch =
                acc.name.toLowerCase().includes(q) ||
                acc.provider.toLowerCase().includes(q);
              const positions = accMatch
                ? acc.positions
                : acc.positions.filter((pos) =>
                    pos.name.toLowerCase().includes(q),
                  );
              return accMatch || positions.length
                ? { ...acc, positions }
                : null;
            })
            .filter((item): item is NonNullable<typeof item> => Boolean(item));
      const projects = secMatch
        ? sec.projects
        : sec.projects.filter(
            (proj) =>
              proj.name.toLowerCase().includes(q) ||
              proj.provider.toLowerCase().includes(q),
          );
      return secMatch || accounts.length || projects.length
        ? { ...sec, accounts, projects }
        : null;
    })
    .filter((item): item is NonNullable<typeof item> => Boolean(item));
});

const filteredInstruments = computed(() => {
  const q = normalizedSearch.value;
  if (!q) return props.catalog.assets.instruments;
  return props.catalog.assets.instruments.filter(
    (inst) =>
      inst.name.toLowerCase().includes(q) ||
      inst.kind.toLowerCase().includes(q) ||
      inst.currency.toLowerCase().includes(q),
  );
});

const filteredManualAssets = computed(() => {
  const q = normalizedSearch.value;
  if (!q) return props.catalog.assets.manual_assets;
  return props.catalog.assets.manual_assets.filter(
    (asset) =>
      asset.name.toLowerCase().includes(q) ||
      asset.asset_class.toLowerCase().includes(q),
  );
});

const chartStyleOptions = computed<AnalyticsChartStyle[]>(() => {
  if (form.widget_type === "breakdown") return ["donut", "horizontal_bar"];
  return ["line", "area", "bar", "stacked_bar"];
});

watch(
  () => form.widget_type,
  (nextType) => {
    if (
      nextType === "breakdown" &&
      !["donut", "horizontal_bar"].includes(form.chart_style)
    ) {
      form.chart_style = "donut";
    } else if (
      nextType === "time_series" &&
      ["donut", "horizontal_bar"].includes(form.chart_style)
    ) {
      form.chart_style = "line";
    }
  },
);

const metricsByCategory = computed(() => {
  const groups = new Map<string, typeof props.catalog.metrics>();
  for (const metric of props.catalog.metrics) {
    if (form.widget_type === "kpi" && !metric.supports_kpi) continue;
    if (form.widget_type === "table" && !metric.supports_table) continue;
    const list = groups.get(metric.category) ?? [];
    list.push(metric);
    groups.set(metric.category, list);
  }
  return Array.from(groups.entries());
});

const BASIC_METRICS = [
  "current_value",
  "weight_in_scope",
  "total_pnl",
  "twr",
  "mwr_xirr",
  "max_drawdown",
  "annualized_volatility",
] as const;

function selectBasicMetrics() {
  const allowed = new Set(
    metricsByCategory.value.flatMap(([, items]) => items.map((m) => m.key)),
  );
  form.metrics.splice(
    0,
    form.metrics.length,
    ...BASIC_METRICS.filter((key) => allowed.has(key)),
  );
}

function selectAllMetrics() {
  const next = metricsByCategory.value
    .flatMap(([, items]) => items)
    .filter((m) => !m.requires_benchmark || form.benchmarks.length > 0)
    .map((m) => m.key);
  form.metrics.splice(0, form.metrics.length, ...next);
}

function moveSelectedMetric(index: number, delta: -1 | 1) {
  const target = index + delta;
  if (target < 0 || target >= form.metrics.length) return;
  const [moved] = form.metrics.splice(index, 1);
  form.metrics.splice(target, 0, moved);
}

const hasValidMetrics = computed(
  () =>
    (form.widget_type !== "table" && form.widget_type !== "kpi") ||
    form.metrics.length > 0,
);

const canPersist = computed(
  () =>
    !props.isDemo &&
    Boolean(targetBoardId.value) &&
    editableBoards.value.some((board) => board.id === targetBoardId.value) &&
    hasValidMetrics.value,
);

async function saveWidget() {
  if (!canPersist.value) return;
  saveError.value = "";
  const effectiveTitle =
    title.value.trim() || t(`analytics.widgetTypes.${form.widget_type}`);
  saving.value = true;
  try {
    const def = currentDefinition();
    const saved =
      props.mode === "edit" && props.widget
        ? await api<AnalyticsWidget>(
            `/analytics/boards/${targetBoardId.value}/widgets/${props.widget.id}`,
            {
              method: "PATCH",
              body: JSON.stringify({
                title: effectiveTitle,
                layout_span: layoutSpan.value,
                definition: def,
              }),
            },
          )
        : await api<AnalyticsWidget>(
            `/analytics/boards/${targetBoardId.value}/widgets`,
            {
              method: "POST",
              body: JSON.stringify({
                title: effectiveTitle,
                layout_span: layoutSpan.value,
                definition: def,
              }),
            },
          );
    emit("saved", { boardId: targetBoardId.value, widget: saved });
  } catch (err) {
    saveError.value = err instanceof Error ? err.message : t("common.error");
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <div
    class="analytics-modal-backdrop"
    role="dialog"
    aria-modal="true"
    @click.self="emit('close')"
  >
    <div class="analytics-builder-dialog">
      <header class="analytics-builder-header">
        <div>
          <h2>
            {{
              mode === "explore"
                ? t("analytics.builder.explorerTitle")
                : mode === "edit"
                  ? t("analytics.builder.editTitle")
                  : t("analytics.builder.createTitle")
            }}
          </h2>
        </div>
        <button
          type="button"
          class="analytics-ghost-btn"
          @click="emit('close')"
        >
          {{ t("common.close") }}
        </button>
      </header>

      <div class="analytics-builder-presets">
        <span class="analytics-muted-label">{{
          t("analytics.builder.presetsLabel")
        }}</span>
        <div class="analytics-chip-row">
          <button
            v-for="preset in catalog.presets"
            :key="preset.key"
            type="button"
            class="analytics-chip-btn"
            @click="applyPreset(preset)"
          >
            {{ t(`analytics.presets.${preset.key}.title`) }}
          </button>
        </div>
      </div>

      <div class="analytics-builder-body">
        <div class="analytics-builder-controls">
          <div class="analytics-field-grid">
            <label class="analytics-field">
              <span>{{ t("analytics.builder.titleLabel") }}</span>
              <input
                v-model="title"
                type="text"
                maxlength="120"
                :placeholder="t('analytics.builder.titlePlaceholder')"
              />
            </label>
            <label
              v-if="mode === 'explore' && editableBoards.length"
              class="analytics-field"
            >
              <span>{{ t("analytics.builder.targetBoardLabel") }}</span>
              <select v-model="targetBoardId">
                <option
                  v-for="board in editableBoards"
                  :key="board.id"
                  :value="board.id"
                >
                  {{ board.name }} ·
                  {{ t(`analytics.boards.visibility.${board.visibility}`) }}
                </option>
              </select>
            </label>
          </div>

          <section class="analytics-step">
            <div class="analytics-step-head">
              <h3>{{ t("analytics.builder.stepScope") }}</h3>
              <button
                v-if="selectionCount > 0"
                type="button"
                class="analytics-link-btn"
                @click="clearSelection"
              >
                {{ t("analytics.builder.clearSelection") }} ({{
                  selectionCount
                }})
              </button>
            </div>
            <p v-if="selectionCount === 0" class="analytics-hint">
              {{ t("analytics.builder.allWorkspaceHint") }}
            </p>

            <input
              v-model="assetSearch"
              type="search"
              class="analytics-search"
              :placeholder="t('analytics.builder.searchAssets')"
            />

            <div class="analytics-tabs">
              <button
                type="button"
                :class="{ active: assetTab === 'structure' }"
                @click="assetTab = 'structure'"
              >
                {{ t("analytics.builder.tabStructure") }}
              </button>
              <button
                type="button"
                :class="{ active: assetTab === 'instruments' }"
                @click="assetTab = 'instruments'"
              >
                {{ t("analytics.builder.tabInstruments") }}
              </button>
              <button
                type="button"
                :class="{ active: assetTab === 'manual' }"
                @click="assetTab = 'manual'"
              >
                {{ t("analytics.builder.tabManualFilters") }}
              </button>
            </div>

            <div v-if="assetTab === 'structure'" class="analytics-asset-tree">
              <div
                v-for="sec in filteredSections"
                :key="sec.id ?? 'unassigned'"
                class="analytics-tree-section"
              >
                <div class="analytics-tree-row is-section">
                  <label v-if="sec.id" class="analytics-check">
                    <input
                      type="checkbox"
                      :checked="form.sections.includes(sec.id)"
                      @change="toggleInList(form.sections, sec.id)"
                    />
                    <strong>{{ sec.name }}</strong>
                    <small>{{
                      t("analytics.builder.selectEntireSection")
                    }}</small>
                  </label>
                  <strong v-else>{{
                    t("analytics.builder.unassignedSection")
                  }}</strong>
                </div>

                <div
                  v-for="acc in sec.accounts"
                  :key="acc.id"
                  class="analytics-tree-account"
                >
                  <label class="analytics-check">
                    <input
                      type="checkbox"
                      :checked="form.accounts.includes(acc.id)"
                      @change="toggleInList(form.accounts, acc.id)"
                    />
                    <span>{{ acc.name }}</span>
                    <small>{{ n(acc.current_value, "currency") }}</small>
                  </label>

                  <div
                    v-if="acc.positions.length"
                    class="analytics-tree-positions"
                  >
                    <label
                      v-for="pos in acc.positions"
                      :key="`${acc.id}:${pos.instrument_id}`"
                      class="analytics-check is-leaf"
                    >
                      <input
                        type="checkbox"
                        :checked="hasPosition(acc.id, pos.instrument_id)"
                        @change="togglePosition(acc.id, pos.instrument_id)"
                      />
                      <span>{{ pos.name }}</span>
                      <small>{{ n(pos.current_value, "currency") }}</small>
                    </label>
                  </div>
                </div>

                <div
                  v-for="proj in sec.projects"
                  :key="proj.id"
                  class="analytics-tree-account"
                >
                  <label class="analytics-check">
                    <input
                      type="checkbox"
                      :checked="form.projects.includes(proj.id)"
                      @change="toggleInList(form.projects, proj.id)"
                    />
                    <span>{{ proj.name }}</span>
                    <small>{{ n(proj.current_value, "currency") }}</small>
                  </label>
                </div>
              </div>
            </div>

            <div
              v-else-if="assetTab === 'instruments'"
              class="analytics-asset-tree"
            >
              <label
                v-for="inst in filteredInstruments"
                :key="inst.id"
                class="analytics-check"
              >
                <input
                  type="checkbox"
                  :checked="form.instruments.includes(inst.id)"
                  @change="toggleInList(form.instruments, inst.id)"
                />
                <span>{{ inst.name }}</span>
                <small>
                  {{
                    t("analytics.builder.accountsCount", {
                      count: inst.account_count,
                    })
                  }}
                  · {{ n(inst.current_value, "currency") }}
                </small>
              </label>
            </div>

            <div v-else class="analytics-asset-tree">
              <div
                v-if="filteredManualAssets.length"
                class="analytics-filter-group"
              >
                <span class="analytics-muted-label">{{
                  t("analytics.builder.manualAssetsHeading")
                }}</span>
                <label
                  v-for="asset in filteredManualAssets"
                  :key="asset.id"
                  class="analytics-check"
                >
                  <input
                    type="checkbox"
                    :checked="form.manual_assets.includes(asset.id)"
                    @change="toggleInList(form.manual_assets, asset.id)"
                  />
                  <span>{{ asset.name }}</span>
                  <small>{{ n(asset.current_value, "currency") }}</small>
                </label>
              </div>

              <div class="analytics-filter-group">
                <span class="analytics-muted-label">{{
                  t("analytics.builder.filterAssetClass")
                }}</span>
                <div class="analytics-chip-row">
                  <button
                    v-for="cls in catalog.assets.available_filters
                      .asset_classes"
                    :key="cls"
                    type="button"
                    class="analytics-chip-btn"
                    :class="{ active: form.filter_asset_classes.includes(cls) }"
                    @click="toggleInList(form.filter_asset_classes, cls)"
                  >
                    {{ cls }}
                  </button>
                </div>
              </div>

              <div class="analytics-filter-group">
                <span class="analytics-muted-label">{{
                  t("analytics.builder.filterCurrency")
                }}</span>
                <div class="analytics-chip-row">
                  <button
                    v-for="curr in catalog.assets.available_filters.currencies"
                    :key="curr"
                    type="button"
                    class="analytics-chip-btn"
                    :class="{ active: form.filter_currencies.includes(curr) }"
                    @click="toggleInList(form.filter_currencies, curr)"
                  >
                    {{ curr }}
                  </button>
                </div>
              </div>

              <div class="analytics-filter-group">
                <span class="analytics-muted-label">{{
                  t("analytics.builder.filterKind")
                }}</span>
                <div class="analytics-chip-row">
                  <button
                    v-for="kind in catalog.assets.available_filters.kinds"
                    :key="kind"
                    type="button"
                    class="analytics-chip-btn"
                    :class="{ active: form.filter_kinds.includes(kind) }"
                    @click="toggleInList(form.filter_kinds, kind)"
                  >
                    {{ kind }}
                  </button>
                </div>
              </div>
            </div>
          </section>

          <section class="analytics-step">
            <h3>{{ t("analytics.builder.stepConfig") }}</h3>
            <div class="analytics-field-grid">
              <label class="analytics-field">
                <span>{{ t("analytics.builder.widgetTypeLabel") }}</span>
                <select v-model="form.widget_type">
                  <option
                    v-for="wt in catalog.widget_types"
                    :key="wt"
                    :value="wt"
                  >
                    {{ t(`analytics.widgetTypes.${wt}`) }}
                  </option>
                </select>
              </label>

              <label v-if="form.widget_type !== 'kpi'" class="analytics-field">
                <span>{{ t("analytics.builder.groupingLabel") }}</span>
                <select v-model="form.grouping">
                  <option
                    v-for="group in catalog.groupings"
                    :key="group"
                    :value="group"
                  >
                    {{ t(`analytics.groupings.${group}`) }}
                  </option>
                </select>
              </label>
            </div>

            <div
              v-if="form.widget_type === 'time_series'"
              class="analytics-field-grid"
            >
              <label class="analytics-field">
                <span>{{ t("analytics.builder.seriesMetricLabel") }}</span>
                <select v-model="form.series_metric">
                  <option
                    v-for="sm in catalog.series_metrics"
                    :key="sm.key"
                    :value="sm.key"
                  >
                    {{ t(`analytics.seriesMetrics.${sm.key}`) }}
                  </option>
                </select>
              </label>
              <label class="analytics-field">
                <span>{{ t("analytics.builder.chartStyleLabel") }}</span>
                <select v-model="form.chart_style">
                  <option
                    v-for="style in chartStyleOptions"
                    :key="style"
                    :value="style"
                  >
                    {{ t(`analytics.chartStyles.${style}`) }}
                  </option>
                </select>
              </label>
            </div>

            <label
              v-if="
                form.widget_type === 'time_series' &&
                form.series_metric === 'value' &&
                form.grouping === 'total'
              "
              class="analytics-check"
            >
              <input v-model="form.compare_invested" type="checkbox" />
              <span>{{ t("analytics.builder.compareInvestedLabel") }}</span>
            </label>

            <div
              v-if="form.widget_type === 'table' || form.widget_type === 'kpi'"
              class="analytics-metrics-box"
            >
              <div class="analytics-step-head">
                <span class="analytics-muted-label">
                  {{ t("analytics.builder.metricsLabel") }} ({{
                    form.metrics.length
                  }})
                </span>
                <div class="analytics-columns-quick">
                  <button
                    type="button"
                    class="analytics-link-btn"
                    @click="selectBasicMetrics"
                  >
                    {{ t("analytics.widget.columnsBasic") }}
                  </button>
                  <button
                    type="button"
                    class="analytics-link-btn"
                    @click="selectAllMetrics"
                  >
                    {{ t("analytics.widget.columnsAll") }}
                  </button>
                  <button
                    v-if="form.metrics.length"
                    type="button"
                    class="analytics-link-btn"
                    @click="form.metrics.splice(0)"
                  >
                    {{ t("analytics.widget.columnsClear") }}
                  </button>
                </div>
              </div>

              <div
                v-if="form.widget_type === 'table' && form.metrics.length"
                class="analytics-selected-order"
              >
                <small>{{ t("analytics.widget.columnsOrderLabel") }}</small>
                <div class="analytics-chip-row">
                  <span
                    v-for="(key, idx) in form.metrics"
                    :key="key"
                    class="analytics-order-pill"
                  >
                    <span>{{ t(`analytics.metrics.${key}`) }}</span>
                    <button
                      type="button"
                      class="analytics-order-btn"
                      :disabled="idx === 0"
                      :title="t('analytics.widget.moveUp')"
                      @click="moveSelectedMetric(idx, -1)"
                    >
                      ‹
                    </button>
                    <button
                      type="button"
                      class="analytics-order-btn"
                      :disabled="idx === form.metrics.length - 1"
                      :title="t('analytics.widget.moveDown')"
                      @click="moveSelectedMetric(idx, 1)"
                    >
                      ›
                    </button>
                    <button
                      type="button"
                      class="analytics-order-btn is-remove"
                      :title="t('common.delete')"
                      @click="toggleInList(form.metrics, key)"
                    >
                      ×
                    </button>
                  </span>
                </div>
              </div>

              <p v-if="!form.metrics.length" class="analytics-columns-hint">
                {{ t("analytics.widget.columnsMinHint") }}
              </p>

              <div
                v-for="[cat, items] in metricsByCategory"
                :key="cat"
                class="analytics-metric-cat"
              >
                <small>{{ t(`analytics.metricCategories.${cat}`) }}</small>
                <div class="analytics-chip-row">
                  <button
                    v-for="metric in items"
                    :key="metric.key"
                    type="button"
                    class="analytics-chip-btn"
                    :class="{ active: form.metrics.includes(metric.key) }"
                    :title="
                      metric.requires_benchmark && !form.benchmarks.length
                        ? t('analytics.widget.requiresBenchmarkTooltip')
                        : ''
                    "
                    @click="toggleInList(form.metrics, metric.key)"
                  >
                    <span
                      v-if="form.metrics.includes(metric.key)"
                      aria-hidden="true"
                      >✓
                    </span>
                    {{ t(`analytics.metrics.${metric.key}`) }}
                  </button>
                </div>
              </div>
            </div>

            <div
              v-if="form.widget_type !== 'breakdown'"
              class="analytics-benchmarks-box"
            >
              <div class="analytics-step-head">
                <span class="analytics-muted-label">{{
                  t("analytics.builder.stepBenchmarks")
                }}</span>
                <button
                  v-if="form.benchmarks.length"
                  type="button"
                  class="analytics-link-btn"
                  @click="form.benchmarks.splice(0)"
                >
                  {{ t("analytics.builder.clearSelection") }} ({{
                    form.benchmarks.length
                  }})
                </button>
              </div>
              <p class="analytics-hint">
                {{ t("analytics.builder.benchmarksHint") }}
              </p>

              <div class="analytics-filter-group">
                <small class="analytics-muted-label">{{
                  t("analytics.builder.curatedBenchmarks")
                }}</small>
                <div class="analytics-chip-row">
                  <button
                    v-for="bm in catalog.benchmarks.curated"
                    :key="bm.ref"
                    type="button"
                    class="analytics-chip-btn"
                    :class="{ active: form.benchmarks.includes(bm.ref) }"
                    :disabled="
                      !form.benchmarks.includes(bm.ref) &&
                      form.benchmarks.length >= 5
                    "
                    @click="toggleBenchmark(bm.ref)"
                  >
                    {{ bm.name }}
                  </button>
                </div>
              </div>

              <div
                v-if="catalog.benchmarks.custom.length"
                class="analytics-filter-group"
              >
                <small class="analytics-muted-label">{{
                  t("analytics.builder.customBenchmarks")
                }}</small>
                <div class="analytics-chip-row">
                  <span
                    v-for="bm in catalog.benchmarks.custom"
                    :key="bm.ref"
                    class="analytics-custom-bm-pill"
                  >
                    <button
                      type="button"
                      class="analytics-chip-btn"
                      :class="{ active: form.benchmarks.includes(bm.ref) }"
                      :disabled="
                        !form.benchmarks.includes(bm.ref) &&
                        form.benchmarks.length >= 5
                      "
                      @click="toggleBenchmark(bm.ref)"
                    >
                      {{ bm.name }} ({{ bm.ticker }})
                    </button>
                    <button
                      v-if="catalog.can_publish && !isDemo"
                      type="button"
                      class="analytics-icon-btn is-danger"
                      :title="t('analytics.builder.removeBenchmark')"
                      @click="removeCustomBenchmark(bm)"
                    >
                      ×
                    </button>
                  </span>
                </div>
              </div>

              <div
                v-if="catalog.benchmarks.instruments.length"
                class="analytics-filter-group"
              >
                <small class="analytics-muted-label">{{
                  t("analytics.builder.catalogBenchmarks")
                }}</small>
                <div class="analytics-chip-row">
                  <button
                    v-for="bm in catalog.benchmarks.instruments"
                    :key="bm.ref"
                    type="button"
                    class="analytics-chip-btn"
                    :class="{ active: form.benchmarks.includes(bm.ref) }"
                    :disabled="
                      !form.benchmarks.includes(bm.ref) &&
                      form.benchmarks.length >= 5
                    "
                    @click="toggleBenchmark(bm.ref)"
                  >
                    {{ bm.name }} ({{ bm.ticker }})
                  </button>
                </div>
              </div>

              <div
                v-if="catalog.can_publish && !isDemo"
                class="analytics-add-ticker"
              >
                <small class="analytics-muted-label">{{
                  t("analytics.builder.addTickerHeading")
                }}</small>
                <div class="analytics-add-ticker-row">
                  <input
                    v-model="newTicker"
                    type="text"
                    maxlength="40"
                    :placeholder="t('analytics.builder.tickerPlaceholder')"
                  />
                  <input
                    v-model="newBenchmarkName"
                    type="text"
                    maxlength="160"
                    :placeholder="
                      t('analytics.builder.benchmarkNamePlaceholder')
                    "
                  />
                  <select v-model="newBenchmarkReturnType">
                    <option value="price_return">
                      {{ t("analytics.widget.returnTypes.price_return") }}
                    </option>
                    <option value="total_return">
                      {{ t("analytics.widget.returnTypes.total_return") }}
                    </option>
                  </select>
                  <button
                    type="button"
                    class="analytics-ghost-btn"
                    :disabled="benchmarkSaving || !newTicker.trim()"
                    @click="addCustomBenchmark"
                  >
                    + {{ t("analytics.builder.addBenchmarkBtn") }}
                  </button>
                </div>
                <p v-if="benchmarkError" class="analytics-error">
                  {{ benchmarkError }}
                </p>
              </div>

              <div v-if="form.benchmarks.length" class="analytics-field-grid">
                <label class="analytics-field">
                  <span>{{ t("analytics.builder.currencyModeLabel") }}</span>
                  <select v-model="form.benchmark_currency_mode">
                    <option value="base">
                      {{ t("analytics.builder.currencyModeBase") }}
                    </option>
                    <option value="native">
                      {{ t("analytics.builder.currencyModeNative") }}
                    </option>
                  </select>
                </label>

                <label
                  v-if="
                    form.widget_type === 'time_series' &&
                    (form.series_metric === 'value' ||
                      form.series_metric === 'pnl')
                  "
                  class="analytics-check"
                >
                  <input v-model="form.compare_benchmark_pme" type="checkbox" />
                  <span>{{ t("analytics.builder.comparePmeLabel") }}</span>
                </label>
              </div>
            </div>

            <div
              v-if="form.widget_type === 'breakdown'"
              class="analytics-field-grid"
            >
              <label class="analytics-field">
                <span>{{ t("analytics.builder.breakdownMetricLabel") }}</span>
                <select v-model="form.breakdown_metric">
                  <option value="current_value">
                    {{ t("analytics.metrics.current_value") }}
                  </option>
                  <option value="invested_capital">
                    {{ t("analytics.metrics.invested_capital") }}
                  </option>
                </select>
              </label>
              <label class="analytics-field">
                <span>{{ t("analytics.builder.chartStyleLabel") }}</span>
                <select v-model="form.chart_style">
                  <option
                    v-for="style in chartStyleOptions"
                    :key="style"
                    :value="style"
                  >
                    {{ t(`analytics.chartStyles.${style}`) }}
                  </option>
                </select>
              </label>
            </div>
          </section>

          <section class="analytics-step">
            <h3>{{ t("analytics.builder.stepTimeframe") }}</h3>
            <div class="analytics-field-grid">
              <label class="analytics-field">
                <span>{{ t("analytics.builder.rangeLabel") }}</span>
                <select v-model="form.range">
                  <option v-for="r in catalog.ranges" :key="r" :value="r">
                    {{ t(`analytics.ranges.${r}`) }}
                  </option>
                </select>
              </label>

              <label class="analytics-field">
                <span>{{ t("analytics.builder.granularityLabel") }}</span>
                <select v-model="form.granularity">
                  <option
                    v-for="g in catalog.granularities"
                    :key="g"
                    :value="g"
                  >
                    {{ t(`analytics.granularities.${g}`) }}
                  </option>
                </select>
              </label>

              <label class="analytics-field">
                <span>{{ t("analytics.builder.layoutSpanLabel") }}</span>
                <select v-model="layoutSpan">
                  <option value="half">
                    {{ t("analytics.widget.toggleWidthHalf") }}
                  </option>
                  <option value="full">
                    {{ t("analytics.widget.toggleWidthFull") }}
                  </option>
                </select>
              </label>
            </div>

            <div v-if="form.range === 'custom'" class="analytics-field-grid">
              <label class="analytics-field">
                <span>{{ t("analytics.builder.startDateLabel") }}</span>
                <input v-model="form.start" type="date" />
              </label>
              <label class="analytics-field">
                <span>{{ t("analytics.builder.endDateLabel") }}</span>
                <input v-model="form.end" type="date" />
              </label>
            </div>
          </section>
        </div>

        <aside class="analytics-builder-preview">
          <div class="analytics-preview-head">
            <h3>{{ t("analytics.builder.previewHeading") }}</h3>
            <span v-if="previewLoading" class="analytics-muted-label">{{
              t("analytics.builder.previewUpdating")
            }}</span>
          </div>

          <p v-if="previewError" class="analytics-error">{{ previewError }}</p>
          <AnalyticsWidgetRenderer
            v-else-if="preview"
            :result="preview"
            :title="title"
          />
        </aside>
      </div>

      <footer class="analytics-builder-footer">
        <p v-if="saveError" class="analytics-error">{{ saveError }}</p>
        <p v-else-if="isDemo" class="analytics-hint">
          {{ t("analytics.builder.demoCannotSave") }}
        </p>
        <p v-else-if="!editableBoards.length" class="analytics-hint">
          {{ t("analytics.builder.createBoardInline") }}
        </p>
        <div class="analytics-footer-actions">
          <button
            type="button"
            class="analytics-ghost-btn"
            @click="emit('close')"
          >
            {{ t("common.cancel") }}
          </button>
          <button
            type="button"
            class="analytics-primary-btn"
            :disabled="!canPersist || saving"
            @click="saveWidget"
          >
            {{
              saving
                ? t("common.saving")
                : mode === "explore"
                  ? t("analytics.builder.saveToBoard")
                  : t("analytics.builder.saveChanges")
            }}
          </button>
        </div>
      </footer>
    </div>
  </div>
</template>
