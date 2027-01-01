<script setup lang="ts" generic="Range extends string">
import { useI18n } from "vue-i18n";
import type { InvestmentPerformancePoint } from "../../types/api";

export type PerformanceMode = "value" | "return";

export interface PerformanceRangeOption<Range extends string> {
  key: Range;
  label: string;
}

export interface InvestmentPerformanceModel<Range extends string> {
  accountLabel: string;
  displayedRange: string;
  range: Range;
  mode: PerformanceMode;
  ranges: readonly PerformanceRangeOption<Range>[];
  lastPerformance: InvestmentPerformancePoint | null;
  totalValue: number;
  totalInvested: number;
  realizedPnl: number;
  periodLabel: string;
  periodPnl: number;
  periodPnlPercent: number;
  loading: boolean;
  error: string;
  formatters: {
    money(value: number): string;
    percentage(value: number): string;
    signedMoney(value: number): string;
  };
}

defineProps<{
  variant: "funds" | "stocks" | "crypto" | "tradedSection";
  model: InvestmentPerformanceModel<Range>;
  hasHistory: boolean;
}>();

const emit = defineEmits<{
  "update:mode": [mode: PerformanceMode];
  "select-range": [range: Range];
  retry: [];
}>();

const { t } = useI18n();
const modeOptions = [
  { key: "value", label: "portfolioValue" },
  { key: "return", label: "returnPercent" },
] as const;
const retryKeys = {
  funds: "funds.actions.retry",
  stocks: "stocks.retry",
  crypto: "crypto.actions.retry",
  tradedSection: "tradedSection.action.retry",
};

function signClass(value: number) {
  return { positive: value >= 0, negative: value < 0 };
}
</script>

<template>
  <article
    class="fund-performance-panel"
    :class="{
      'stock-performance-panel': variant === 'stocks',
      'crypto-performance-panel': variant === 'crypto',
    }"
    :data-variant="variant"
  >
    <header class="fund-performance-header">
      <div>
        <p class="section-label">{{ t(`${variant}.performance.section`) }}</p>
        <h2>{{ t(`${variant}.performance.title`) }}</h2>
        <p class="fund-range-label">
          {{ model.accountLabel }} · {{ model.displayedRange }}
        </p>
      </div>
      <div
        :class="
          variant === 'funds'
            ? 'fund-chart-controls'
            : 'stock-performance-controls'
        "
      >
        <div
          class="fund-mode-control"
          :aria-label="t(`${variant}.performance.chartModeAria`)"
        >
          <button
            v-for="item in modeOptions"
            :key="item.key"
            type="button"
            :class="{ active: model.mode === item.key }"
            :aria-pressed="model.mode === item.key"
            @click="emit('update:mode', item.key)"
          >
            {{ t(`${variant}.performance.${item.label}`) }}
          </button>
        </div>
        <div
          class="fund-range-control"
          :aria-label="t(`${variant}.performance.rangeAria`)"
        >
          <button
            v-for="item in model.ranges"
            :key="item.key"
            type="button"
            :class="{ active: model.range === item.key }"
            :aria-pressed="model.range === item.key"
            @click="emit('select-range', item.key)"
          >
            {{ item.label }}
          </button>
        </div>
      </div>
    </header>

    <div
      class="performance-metrics"
      :class="
        variant === 'funds' ? 'fund-period-kpis' : 'stock-performance-meta'
      "
    >
      <div>
        <small>{{ t(`${variant}.performance.closingValue`) }}</small>
        <strong>{{
          model.formatters.money(
            model.lastPerformance?.value ?? model.totalValue,
          )
        }}</strong>
      </div>
      <div>
        <small>{{ t(`${variant}.performance.contributedCapital`) }}</small>
        <strong>{{
          model.formatters.money(
            model.lastPerformance?.invested ?? model.totalInvested,
          )
        }}</strong>
      </div>
      <div>
        <small>{{ t(`${variant}.performance.totalPnl`) }}</small>
        <strong :class="signClass(model.lastPerformance?.pnl ?? 0)">
          {{ model.formatters.signedMoney(model.lastPerformance?.pnl ?? 0) }}
        </strong>
        <span>{{
          model.formatters.percentage(
            (model.lastPerformance?.pnl_percent ?? 0) / 100,
          )
        }}</span>
      </div>
      <div>
        <small>{{ t(`${variant}.performance.realizedPnl`) }}</small>
        <strong :class="signClass(model.realizedPnl)">
          {{ model.formatters.signedMoney(model.realizedPnl) }}
        </strong>
      </div>
      <div>
        <small>{{ model.periodLabel }}</small>
        <strong :class="signClass(model.periodPnl)">
          {{ model.formatters.signedMoney(model.periodPnl) }}
        </strong>
        <span>{{ model.formatters.percentage(model.periodPnlPercent) }}</span>
      </div>
    </div>

    <slot name="before-chart" />
    <div v-if="model.loading" class="fund-chart-state">
      {{ t(`${variant}.performance.calculating`) }}
    </div>
    <div v-else-if="model.error" class="fund-chart-state error-state">
      <strong>{{ t(`${variant}.performance.unavailable`) }}</strong>
      <p>{{ model.error }}</p>
      <button type="button" @click="emit('retry')">
        {{ t(retryKeys[variant]) }}
      </button>
    </div>
    <slot v-else-if="hasHistory" />
    <div v-else class="fund-chart-state">
      <strong>{{ t(`${variant}.performance.insufficientHistory`) }}</strong>
      <p>{{ t(`${variant}.performance.insufficientHistoryHint`) }}</p>
    </div>
  </article>
</template>

<style scoped>
.fund-performance-panel {
  margin-top: 20px;
  padding: 24px;
  border: 1px solid var(--fz-line);
  border-radius: 22px;
  background: var(--fz-surface);
  box-shadow: var(--fz-shadow);
}
[data-variant="funds"] {
  margin-top: 18px;
}
:is([data-variant="funds"], .crypto-performance-panel) {
  overflow: hidden;
}
.fund-performance-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 18px;
}
.fund-performance-header h2 {
  margin: 0;
  font-size: 20px;
}
.fund-range-label {
  margin: 7px 0 0;
  color: var(--fz-muted);
  font-size: 11px;
}
:is([data-variant="funds"], .crypto-performance-panel) h2 {
  font-weight: 750;
  letter-spacing: -0.03em;
}
:is([data-variant="funds"], .crypto-performance-panel) .fund-range-label {
  font-variant-numeric: tabular-nums;
}
[data-variant="funds"] .fund-performance-header {
  align-items: flex-start;
  gap: 24px;
}
[data-variant="funds"] h2 {
  letter-spacing: -0.035em;
}
[data-variant="funds"] .fund-range-label {
  font-weight: 650;
}
.fund-chart-controls,
.stock-performance-controls {
  display: flex;
  align-items: center;
  gap: 8px;
}
.fund-chart-controls {
  gap: 10px;
}
.crypto-performance-panel .stock-performance-controls {
  display: grid;
  align-items: normal;
  justify-items: end;
  gap: 9px;
}
.fund-mode-control,
.fund-range-control {
  display: flex;
  padding: 4px;
  border-radius: 12px;
  background: var(--fz-surface-soft);
}
.stock-performance-panel :is(.fund-mode-control, .fund-range-control) {
  gap: 3px;
}
.crypto-performance-panel :is(.fund-mode-control, .fund-range-control) {
  border-radius: 11px;
}
:is(.fund-mode-control, .fund-range-control) button {
  padding: 7px 10px;
  border: 0;
  border-radius: 9px;
  background: transparent;
  color: var(--fz-muted);
  font-size: 11px;
  cursor: pointer;
}
[data-variant="funds"] :is(.fund-mode-control, .fund-range-control) button {
  font-weight: 720;
  white-space: nowrap;
}
.crypto-performance-panel :is(.fund-mode-control, .fund-range-control) button {
  border-radius: 8px;
  font-size: 10px;
  font-weight: 700;
}
:is(.fund-mode-control, .fund-range-control) button.active {
  background: var(--fz-surface);
  color: var(--fz-ink);
}
:is([data-variant="funds"], .crypto-performance-panel)
  :is(.fund-mode-control, .fund-range-control)
  button.active {
  box-shadow: 0 3px 10px rgba(0, 0, 0, 0.08);
}
.performance-metrics {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
}
.performance-metrics small,
.performance-metrics span {
  color: var(--fz-muted);
  font-size: 10px;
}
:is([data-variant="funds"], .crypto-performance-panel)
  .performance-metrics
  > div {
  min-width: 0;
  display: grid;
}
:is([data-variant="funds"], .crypto-performance-panel)
  .performance-metrics
  strong {
  overflow: hidden;
  font-size: 14px;
  font-variant-numeric: tabular-nums;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.fund-period-kpis {
  margin: 20px 0 14px;
  padding: 14px 0;
  border-block: 1px solid var(--fz-line);
}
.fund-period-kpis > div {
  padding: 0 16px;
  gap: 3px;
  border-left: 1px solid var(--fz-line);
}
.fund-period-kpis > div:first-child {
  padding-left: 0;
  border-left: 0;
}
[data-variant="funds"] .fund-period-kpis strong {
  font-size: 16px;
  font-weight: 740;
}
.stock-performance-meta {
  margin: 19px 0 4px;
  border-top: 1px solid var(--fz-line);
  border-left: 1px solid var(--fz-line);
}
.stock-performance-meta > div {
  padding: 12px 13px;
  gap: 4px;
  border-right: 1px solid var(--fz-line);
  border-bottom: 1px solid var(--fz-line);
}
.stock-performance-panel .stock-performance-meta {
  grid-template-columns: repeat(5, 1fr);
  margin: 21px 0 14px;
}
.stock-performance-panel .stock-performance-meta > div {
  padding: 13px;
}
.stock-performance-panel .stock-performance-meta :is(small, strong, span) {
  display: block;
}
.stock-performance-panel .stock-performance-meta strong {
  margin-top: 4px;
  font-size: 15px;
}
.stock-performance-panel .positive {
  color: var(--fz-positive);
}
.stock-performance-panel .negative {
  color: var(--fz-negative);
}
.fund-chart-state {
  min-height: 180px;
  display: grid;
  place-content: center;
  gap: 5px;
  text-align: center;
  color: var(--fz-muted);
  font-size: 11px;
}
.fund-chart-state strong {
  color: var(--fz-ink);
}
[data-variant="funds"] .fund-chart-state {
  min-height: 330px;
  gap: normal;
}
[data-variant="funds"] .fund-chart-state strong {
  font-size: 13px;
}
[data-variant="funds"] .fund-chart-state p {
  margin: 5px 0 12px;
}
:is([data-variant="funds"], .crypto-performance-panel)
  .fund-chart-state
  button {
  border: 1px solid var(--fz-line);
  background: transparent;
  cursor: pointer;
}
[data-variant="funds"] .fund-chart-state button {
  justify-self: center;
  padding: 8px 11px;
  border-radius: 9px;
  color: var(--fz-muted);
  font-size: 11px;
  font-weight: 700;
}
.crypto-performance-panel .fund-chart-state {
  font-size: 10px;
}
.crypto-performance-panel .fund-chart-state strong {
  font-size: 12px;
}
.crypto-performance-panel .fund-chart-state p {
  margin: 0;
}
.crypto-performance-panel .fund-chart-state button {
  width: fit-content;
  margin: 4px auto 0;
  padding: 7px 10px;
  border-radius: 8px;
  color: inherit;
}

@media (max-width: 1180px) {
  .crypto-performance-panel .stock-performance-meta {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
@media (max-width: 1050px) {
  :is([data-variant="funds"], .stock-performance-panel)
    .fund-performance-header {
    align-items: stretch;
    flex-direction: column;
  }
  .fund-chart-controls {
    justify-content: space-between;
  }
  .stock-performance-panel .stock-performance-meta {
    grid-template-columns: repeat(3, 1fr);
  }
}
@media (max-width: 720px) {
  .fund-performance-panel {
    padding: 19px 17px;
  }
  :is([data-variant="funds"], .crypto-performance-panel) {
    border-radius: 18px;
  }
  .performance-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .stock-performance-panel .stock-performance-meta {
    grid-template-columns: repeat(2, 1fr);
  }
  .stock-performance-panel .stock-performance-controls {
    flex-wrap: wrap;
  }
  .fund-chart-controls {
    align-items: stretch;
    flex-direction: column;
  }
  [data-variant="funds"] :is(.fund-mode-control, .fund-range-control) {
    overflow-x: auto;
  }
  [data-variant="funds"] :is(.fund-mode-control, .fund-range-control) button {
    flex: 1;
  }
  .fund-period-kpis {
    gap: 14px 0;
  }
  .fund-period-kpis > div {
    min-height: 42px;
  }
  .fund-period-kpis > div:nth-child(odd) {
    padding-left: 0;
    border-left: 0;
  }
  .crypto-performance-panel .fund-performance-header {
    display: grid;
    justify-content: stretch;
    gap: 14px;
  }
  .crypto-performance-panel .stock-performance-controls {
    justify-items: stretch;
    overflow-x: auto;
  }
  .crypto-performance-panel :is(.fund-mode-control, .fund-range-control) {
    width: max-content;
    max-width: 100%;
    overflow-x: auto;
  }
  .crypto-performance-panel .stock-performance-meta {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (prefers-reduced-motion: reduce) {
  .stock-performance-panel * {
    scroll-behavior: auto !important;
    transition: none !important;
  }
  .crypto-performance-panel *,
  .crypto-performance-panel *::before,
  .crypto-performance-panel *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    scroll-behavior: auto !important;
    transition-duration: 0.01ms !important;
  }
}
</style>
