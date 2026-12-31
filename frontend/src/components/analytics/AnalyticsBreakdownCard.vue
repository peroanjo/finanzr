<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import PortfolioDonut, {
  type PortfolioExposureItem,
} from "../portfolio/PortfolioDonut.vue";
import type { AnalyticsBreakdownData } from "../../types/api";
import { seriesColor } from "./analyticsFormat";

const props = defineProps<{ data: AnalyticsBreakdownData }>();
const { t, n } = useI18n();

const donutItems = computed<PortfolioExposureItem[]>(() =>
  props.data.items.map((item, index) => ({
    key: item.key,
    rawKey: item.key,
    label: item.label,
    subtitle: t("analytics.widget.breakdownItemCount", { count: item.count }),
    value: item.value,
    share: item.share,
    color: seriesColor(index),
  })),
);
</script>

<template>
  <div v-if="!data.items.length" class="analytics-empty-inner">
    {{ t("analytics.widget.noBreakdownData") }}
  </div>
  <div v-else-if="data.chart_style === 'horizontal_bar'" class="analytics-bars">
    <div
      v-for="(item, index) in data.items"
      :key="item.key"
      class="analytics-bar-row"
    >
      <div class="analytics-bar-head">
        <span class="analytics-bar-label">
          <span
            class="analytics-swatch"
            :style="{ background: seriesColor(index) }"
          />
          {{ item.label }}
        </span>
        <span class="analytics-bar-metrics">
          <strong>{{ n(item.value, "currency") }}</strong>
          <small>{{ n(item.share, "percent") }}</small>
        </span>
      </div>
      <div class="analytics-bar-track">
        <div
          class="analytics-bar-fill"
          :style="{
            width: `${Math.max(2, item.share * 100)}%`,
            background: seriesColor(index),
          }"
        />
      </div>
    </div>
  </div>
  <div v-else class="analytics-donut-wrap">
    <PortfolioDonut
      :items="donutItems"
      :center-count="data.items.length"
      :center-label="t('analytics.widget.breakdownGroups')"
      :legend-aria-label="t('analytics.widgetTypes.breakdown')"
      :empty-label="t('analytics.widget.noBreakdownData')"
    />
  </div>
</template>

<style scoped>
.analytics-donut-wrap {
  container-type: inline-size;
  padding: 4px 2px;
}

@container (max-width: 520px) {
  .analytics-donut-wrap :deep(.pd-layout) {
    grid-template-columns: 1fr;
    gap: 20px;
  }
}
</style>
