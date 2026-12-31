<script setup lang="ts">
import { useI18n } from "vue-i18n";
import type { AnalyticsKpiData } from "../../types/api";
import { formatAnalyticsValue, metricTone } from "./analyticsFormat";

defineProps<{ data: AnalyticsKpiData }>();
const { t, n } = useI18n();
</script>

<template>
  <div class="analytics-kpi-wrap">
    <p v-if="data.primary_benchmark" class="analytics-hint">
      {{
        t("analytics.widget.primaryBenchmarkNote", {
          name: data.primary_benchmark.name,
          ticker: data.primary_benchmark.ticker,
        })
      }}
    </p>
    <div class="analytics-kpi-grid">
      <div
        v-for="item in data.items"
        :key="item.key"
        class="analytics-kpi-tile"
        :title="
          item.value === null ? t('analytics.widget.unavailableTooltip') : ''
        "
      >
        <span class="analytics-kpi-label">{{
          t(`analytics.metrics.${item.key}`)
        }}</span>
        <strong
          class="analytics-kpi-value"
          :class="`tone-${metricTone(item.key, item.value)}`"
        >
          {{ formatAnalyticsValue(item.value, item.unit, n) }}
        </strong>
      </div>
    </div>
  </div>
</template>
