<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import type { AnalyticsTableData } from "../../types/api";
import {
  exportTableToCsv,
  formatAnalyticsValue,
  metricTone,
} from "./analyticsFormat";

const props = defineProps<{
  data: AnalyticsTableData;
  title?: string;
}>();
const { t, n } = useI18n();

const sortKey = ref<string | null>(null);
const sortDir = ref<"asc" | "desc">("desc");

function toggleSort(key: string) {
  if (sortKey.value === key) {
    sortDir.value = sortDir.value === "desc" ? "asc" : "desc";
  } else {
    sortKey.value = key;
    sortDir.value = key === "label" ? "asc" : "desc";
  }
}

const sortedRows = computed(() => {
  const rows = [...props.data.rows];
  if (!sortKey.value) return rows;
  const key = sortKey.value;
  const dir = sortDir.value === "asc" ? 1 : -1;
  return rows.sort((a, b) => {
    if (key === "label") return a.label.localeCompare(b.label) * dir;
    const va = a.metrics[key];
    const vb = b.metrics[key];
    if (va === null || va === undefined) return 1;
    if (vb === null || vb === undefined) return -1;
    return (va - vb) * dir;
  });
});

function downloadCsv() {
  const headers = [
    t("analytics.builder.assetColumn"),
    ...props.data.columns.map((col) => t(`analytics.metrics.${col.key}`)),
  ];
  const rows = [
    ...sortedRows.value.map((row) => [
      row.key === "total" ? t("analytics.widget.totalRow") : row.label,
      ...props.data.columns.map((col) => row.metrics[col.key] ?? ""),
    ]),
    ...(props.data.benchmark_rows ?? []).map((bm) => [
      bm.label,
      ...props.data.columns.map((col) => bm.metrics[col.key] ?? ""),
    ]),
  ];
  const slug = (props.title || "analytics")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/(^-|-$)/g, "");
  exportTableToCsv(`${slug || "analytics"}.csv`, headers, rows);
}

defineExpose({ downloadCsv });
</script>

<template>
  <div
    v-if="
      !data.rows.length && !(data.benchmark_rows && data.benchmark_rows.length)
    "
    class="analytics-empty-inner"
  >
    {{ t("analytics.widget.noTableData") }}
  </div>
  <div v-else class="analytics-table-container">
    <div class="analytics-table-scroll">
      <table class="analytics-table">
        <thead>
          <tr>
            <th>
              <button
                type="button"
                class="analytics-sort-btn"
                @click="toggleSort('label')"
              >
                {{ t("analytics.builder.assetColumn") }}
                <span v-if="sortKey === 'label'">{{
                  sortDir === "asc" ? "↑" : "↓"
                }}</span>
              </button>
            </th>
            <th v-for="col in data.columns" :key="col.key" class="is-num">
              <button
                type="button"
                class="analytics-sort-btn is-num"
                @click="toggleSort(col.key)"
              >
                {{ t(`analytics.metrics.${col.key}`) }}
                <span v-if="sortKey === col.key">{{
                  sortDir === "asc" ? "↑" : "↓"
                }}</span>
              </button>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in sortedRows" :key="row.key">
            <td class="analytics-row-label">
              <span>{{
                row.key === "total" ? t("analytics.widget.totalRow") : row.label
              }}</span>
              <small v-if="row.currency && row.currency !== 'MIXED'">{{
                row.currency
              }}</small>
            </td>
            <td
              v-for="col in data.columns"
              :key="col.key"
              class="is-num"
              :class="`tone-${metricTone(col.key, row.metrics[col.key] ?? null)}`"
              :title="
                row.metrics[col.key] === null
                  ? t('analytics.widget.unavailableTooltip')
                  : ''
              "
            >
              {{
                formatAnalyticsValue(row.metrics[col.key] ?? null, col.unit, n)
              }}
            </td>
          </tr>
        </tbody>
        <tfoot v-if="data.rows.length > 1 && Object.keys(data.totals).length">
          <tr>
            <td class="analytics-row-label">
              <strong>{{ t("analytics.widget.totalRow") }}</strong>
            </td>
            <td
              v-for="col in data.columns"
              :key="col.key"
              class="is-num"
              :class="`tone-${metricTone(col.key, data.totals[col.key] ?? null)}`"
            >
              <strong>{{
                formatAnalyticsValue(data.totals[col.key] ?? null, col.unit, n)
              }}</strong>
            </td>
          </tr>
        </tfoot>
        <tbody
          v-if="data.benchmark_rows && data.benchmark_rows.length"
          class="analytics-benchmark-tbody"
        >
          <tr class="analytics-benchmark-divider">
            <td :colspan="data.columns.length + 1">
              {{ t("analytics.widget.benchmarkSection") }}
            </td>
          </tr>
          <tr
            v-for="bm in data.benchmark_rows"
            :key="bm.key"
            class="analytics-benchmark-row"
          >
            <td class="analytics-row-label">
              <span>{{ bm.label }}</span>
              <small v-if="bm.ticker">{{ bm.ticker }}</small>
              <small v-if="bm.return_type">
                {{ t(`analytics.widget.returnTypes.${bm.return_type}`) }}
              </small>
            </td>
            <td
              v-for="col in data.columns"
              :key="col.key"
              class="is-num"
              :class="`tone-${metricTone(col.key, bm.metrics[col.key] ?? null)}`"
            >
              {{
                formatAnalyticsValue(bm.metrics[col.key] ?? null, col.unit, n)
              }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
