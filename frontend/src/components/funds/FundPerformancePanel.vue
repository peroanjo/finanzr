<script setup lang="ts">
import FundPerformanceChart from "../FundPerformanceChart.vue";
import type { InvestmentPerformancePoint } from "../../types/api";
import InvestmentPerformanceShell, {
  type InvestmentPerformanceModel,
  type PerformanceMode,
  type PerformanceRangeOption,
} from "../investments/InvestmentPerformanceShell.vue";

export type { PerformanceMode };

export type PerformanceRange = "6m" | "1y" | "2y" | "custom";
export type FundPerformancePanelRange =
  PerformanceRangeOption<PerformanceRange>;

export interface FundPerformancePanelModel extends InvestmentPerformanceModel<PerformanceRange> {
  points: InvestmentPerformancePoint[];
}

defineProps<{
  model: FundPerformancePanelModel;
}>();

const emit = defineEmits<{
  "update:mode": [mode: PerformanceMode];
  "select-range": [range: PerformanceRange];
  retry: [];
}>();
</script>

<template>
  <InvestmentPerformanceShell
    variant="funds"
    :model="model"
    :has-history="model.points.length >= 2"
    @update:mode="emit('update:mode', $event)"
    @select-range="emit('select-range', $event)"
    @retry="emit('retry')"
  >
    <FundPerformanceChart :points="model.points" :mode="model.mode" />
  </InvestmentPerformanceShell>
</template>
