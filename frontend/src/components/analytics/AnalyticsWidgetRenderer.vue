<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import type {
  AnalyticsBreakdownData,
  AnalyticsKpiData,
  AnalyticsMetricMeta,
  AnalyticsQueryResult,
  AnalyticsTableData,
  AnalyticsTimeSeriesData,
} from "../../types/api";
import AnalyticsBreakdownCard from "./AnalyticsBreakdownCard.vue";
import AnalyticsKpiCard from "./AnalyticsKpiCard.vue";
import AnalyticsTableCard from "./AnalyticsTableCard.vue";
import AnalyticsTimeSeriesCard from "./AnalyticsTimeSeriesCard.vue";

const BASIC_TABLE_METRICS = [
  "current_value",
  "weight_in_scope",
  "total_pnl",
  "twr",
  "mwr_xirr",
  "max_drawdown",
  "annualized_volatility",
] as const;

const props = defineProps<{
  result: AnalyticsQueryResult;
  title?: string;
  availableMetrics?: AnalyticsMetricMeta[];
  selectedMetrics?: string[];
  hasBenchmarks?: boolean;
  updatingMetrics?: boolean;
}>();

const emit = defineEmits<{
  updateMetrics: [metrics: string[]];
}>();

const { t } = useI18n();

const tableCardRef = ref<InstanceType<typeof AnalyticsTableCard> | null>(null);
const columnsWrapRef = ref<HTMLElement | null>(null);
const columnsOpen = ref(false);
const draftMetrics = ref<string[]>([]);

const tableData = computed<AnalyticsTableData | null>(() =>
  props.result.widget_type === "table"
    ? (props.result.data as AnalyticsTableData)
    : null,
);

const canExportCsv = computed(() => {
  if (!tableData.value) return false;
  return (
    tableData.value.rows.length > 0 ||
    Boolean(tableData.value.benchmark_rows?.length)
  );
});

const tableMetricsByCategory = computed(() => {
  const groups = new Map<string, AnalyticsMetricMeta[]>();
  for (const metric of props.availableMetrics ?? []) {
    if (!metric.supports_table) continue;
    const list = groups.get(metric.category) ?? [];
    list.push(metric);
    groups.set(metric.category, list);
  }
  return Array.from(groups.entries());
});

const canPickColumns = computed(
  () => Boolean(tableData.value) && tableMetricsByCategory.value.length > 0,
);

const activeColumnKeys = computed(() => {
  if (props.selectedMetrics?.length) return props.selectedMetrics;
  return tableData.value?.columns.map((col) => col.key) ?? [];
});

function openColumnsPopover() {
  if (columnsOpen.value) {
    columnsOpen.value = false;
    return;
  }
  draftMetrics.value = [...activeColumnKeys.value];
  columnsOpen.value = true;
}

function toggleDraftMetric(key: string) {
  const idx = draftMetrics.value.indexOf(key);
  if (idx >= 0) draftMetrics.value.splice(idx, 1);
  else draftMetrics.value.push(key);
}

function selectBasicMetrics() {
  const valid = new Set(
    (props.availableMetrics ?? [])
      .filter((m) => m.supports_table)
      .map((m) => m.key),
  );
  draftMetrics.value = BASIC_TABLE_METRICS.filter((key) => valid.has(key));
}

function selectAllMetrics() {
  draftMetrics.value = (props.availableMetrics ?? [])
    .filter(
      (m) => m.supports_table && (!m.requires_benchmark || props.hasBenchmarks),
    )
    .map((m) => m.key);
}

function applyColumns() {
  if (!draftMetrics.value.length) return;
  emit("updateMetrics", [...draftMetrics.value]);
  columnsOpen.value = false;
}

function handleDocumentPointerDown(event: PointerEvent) {
  if (!columnsOpen.value) return;
  const target = event.target as Node | null;
  if (
    columnsWrapRef.value &&
    target &&
    !columnsWrapRef.value.contains(target)
  ) {
    columnsOpen.value = false;
  }
}

function handleDocumentKeydown(event: KeyboardEvent) {
  if (columnsOpen.value && event.key === "Escape") {
    columnsOpen.value = false;
  }
}

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointerDown);
  document.addEventListener("keydown", handleDocumentKeydown);
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointerDown);
  document.removeEventListener("keydown", handleDocumentKeydown);
});
</script>

<template>
  <div class="analytics-renderer">
    <div class="analytics-result-meta">
      <div class="analytics-result-pills">
        <span class="analytics-pill">
          {{
            t("analytics.widget.matchedAssets", {
              count: result.matched_assets,
            })
          }}
        </span>
        <span class="analytics-pill">
          {{
            t(
              `analytics.widget.granularityBadge.${result.effective_granularity}`,
            )
          }}
        </span>
        <span
          v-if="result.start_date && result.end_date"
          class="analytics-pill"
        >
          {{ result.start_date }} → {{ result.end_date }}
        </span>
        <span
          v-if="tableData?.primary_benchmark"
          class="analytics-pill analytics-pill--benchmark"
        >
          {{
            t("analytics.widget.primaryBenchmarkNote", {
              name: tableData.primary_benchmark.name,
              ticker: tableData.primary_benchmark.ticker,
            })
          }}
        </span>
      </div>

      <div
        v-if="canPickColumns || canExportCsv"
        class="analytics-result-actions"
      >
        <div
          v-if="canPickColumns"
          ref="columnsWrapRef"
          class="analytics-columns-wrap"
        >
          <button
            type="button"
            class="analytics-export-btn"
            :class="{ 'is-open': columnsOpen }"
            :aria-expanded="columnsOpen"
            :disabled="updatingMetrics"
            @click="openColumnsPopover"
          >
            <svg
              class="analytics-export-icon"
              viewBox="0 0 16 16"
              fill="none"
              stroke="currentColor"
              stroke-width="1.5"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <rect x="2.25" y="2.75" width="11.5" height="10.5" rx="1.75" />
              <path d="M6.25 2.75v10.5" />
              <path d="M10 2.75v10.5" />
            </svg>
            <span>{{
              t("analytics.widget.columnsButton", {
                count: activeColumnKeys.length,
              })
            }}</span>
          </button>

          <div
            v-if="columnsOpen"
            class="analytics-columns-popover"
            role="dialog"
            :aria-label="t('analytics.widget.columnsTitle')"
          >
            <header class="analytics-columns-head">
              <strong>{{ t("analytics.widget.columnsTitle") }}</strong>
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
              </div>
            </header>

            <div class="analytics-columns-list">
              <div
                v-for="[cat, items] in tableMetricsByCategory"
                :key="cat"
                class="analytics-columns-group"
              >
                <small>{{ t(`analytics.metricCategories.${cat}`) }}</small>
                <label
                  v-for="metric in items"
                  :key="metric.key"
                  class="analytics-columns-option"
                  :title="
                    metric.requires_benchmark && !hasBenchmarks
                      ? t('analytics.widget.requiresBenchmarkTooltip')
                      : ''
                  "
                >
                  <input
                    type="checkbox"
                    :checked="draftMetrics.includes(metric.key)"
                    @change="toggleDraftMetric(metric.key)"
                  />
                  <span>{{ t(`analytics.metrics.${metric.key}`) }}</span>
                  <em
                    v-if="metric.requires_benchmark && !hasBenchmarks"
                    class="analytics-columns-tag"
                  >
                    {{ t("analytics.widget.requiresBenchmarkTag") }}
                  </em>
                </label>
              </div>
            </div>

            <p v-if="!draftMetrics.length" class="analytics-columns-hint">
              {{ t("analytics.widget.columnsMinHint") }}
            </p>

            <footer class="analytics-columns-footer">
              <button
                type="button"
                class="analytics-dialog-btn"
                @click="columnsOpen = false"
              >
                {{ t("common.cancel") }}
              </button>
              <button
                type="button"
                class="analytics-dialog-btn is-primary"
                :disabled="!draftMetrics.length || updatingMetrics"
                @click="applyColumns"
              >
                {{
                  updatingMetrics
                    ? t("common.saving")
                    : t("analytics.widget.columnsApply")
                }}
              </button>
            </footer>
          </div>
        </div>

        <button
          v-if="canExportCsv"
          type="button"
          class="analytics-export-btn"
          :title="t('analytics.widget.exportCsv')"
          @click="tableCardRef?.downloadCsv()"
        >
          <svg
            class="analytics-export-icon"
            viewBox="0 0 16 16"
            fill="none"
            stroke="currentColor"
            stroke-width="1.6"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path d="M8 2.5v7.5" />
            <path d="M5.25 7.5 8 10.25 10.75 7.5" />
            <path d="M3 12.75h10" />
          </svg>
          <span>{{ t("analytics.widget.exportCsv") }}</span>
        </button>
      </div>
    </div>

    <div v-if="result.notices.length" class="analytics-notices">
      <p
        v-for="notice in result.notices"
        :key="notice"
        class="analytics-notice"
      >
        {{ t(`analytics.notices.${notice}`) }}
      </p>
    </div>

    <AnalyticsTimeSeriesCard
      v-if="result.widget_type === 'time_series'"
      :data="result.data as AnalyticsTimeSeriesData"
    />
    <AnalyticsBreakdownCard
      v-else-if="result.widget_type === 'breakdown'"
      :data="result.data as AnalyticsBreakdownData"
    />
    <AnalyticsTableCard
      v-else-if="tableData"
      ref="tableCardRef"
      :data="tableData"
      :title="title"
    />
    <AnalyticsKpiCard v-else :data="result.data as AnalyticsKpiData" />
  </div>
</template>
