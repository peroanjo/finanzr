<script setup lang="ts" generic="Range extends string">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { splitCurrencyParts } from "../overview/overviewPalette";
import type { TradedSectionConfig } from "../../types/api";

export type HeroPerformanceMode = "value" | "return";

export interface HeroRangeOption<Range extends string> {
  key: Range;
  label: string;
}

const props = defineProps<{
  variant: TradedSectionConfig["terminology_preset"];
  currency: string;
  canRefresh: boolean;
  coverageNotice: string;
  accountLabel: string;
  openPositionsCount: number;
  totalValue: number | null;
  totalInvested: number | null;
  unrealizedPnl: number | null;
  openReturn: number | null;
  realizedPnl: number | null;
  totalPnl: number | null;
  periodPnl: number;
  periodPnlPercent: number;
  periodLabel: string;
  displayedRange: string;
  latestUpdate: string;
  priceMessage: string;
  refreshingPrices: boolean;
  mode: HeroPerformanceMode;
  range: Range;
  ranges: readonly HeroRangeOption<Range>[];
  hasHistory: boolean;
  performanceLoading: boolean;
  performanceError: string;
  formatMoney: (value: number) => string;
  formatPercentage: (value: number) => string;
  formatSignedMoney: (value: number) => string;
}>();

const emit = defineEmits<{
  "update:mode": [mode: HeroPerformanceMode];
  "select-range": [range: Range];
  retry: [];
  refresh: [];
}>();

const { t, locale } = useI18n();

const totalParts = computed(() =>
  props.totalValue == null
    ? null
    : splitCurrencyParts(props.totalValue, locale.value, props.currency),
);

const quoteLabel = computed(() =>
  props.latestUpdate
    ? t("shared.investmentNext.hero.updatedAt", { date: props.latestUpdate })
    : t("tradedSection.labels.noQuote"),
);

function signClass(value: number | null) {
  return {
    positive: value != null && value > 0,
    negative: value != null && value < 0,
  };
}

function formattedDelta(value: number | null) {
  if (value == null) return "—";
  return value === 0 ? props.formatMoney(0) : props.formatSignedMoney(value);
}
</script>

<template>
  <article
    class="inv-hero fund-performance-panel"
    :data-variant="variant"
    :aria-labelledby="`inv-hero-title-${variant}`"
  >
    <header class="inv-hero-top">
      <div class="inv-hero-statement">
        <div class="inv-hero-eyebrow">
          <h2 :id="`inv-hero-title-${variant}`">
            {{ t("tradedSection.labels.value") }}
          </h2>
          <span class="inv-pill">
            {{
              t("shared.investmentNext.hero.openPositions", {
                count: openPositionsCount,
              })
            }}
          </span>
          <button
            v-if="canRefresh"
            class="inv-refresh-btn fund-action-button"
            :aria-label="t('tradedSection.action.fetch')"
            :aria-description="quoteLabel"
            type="button"
            :disabled="refreshingPrices"
            @click="emit('refresh')"
          >
            <span aria-hidden="true">↻</span>
            <span>
              {{
                refreshingPrices
                  ? t("tradedSection.action.fetching")
                  : quoteLabel
              }}
            </span>
          </button>
          <span v-else class="inv-latest-quote">{{ quoteLabel }}</span>
          <span v-if="priceMessage" class="inv-price-toast" role="status">
            {{ priceMessage }}
          </span>
        </div>

        <p v-if="totalParts" class="inv-total">
          <span v-if="totalParts.prefix">{{ totalParts.prefix }}</span
          ><span>{{ totalParts.integer }}</span
          ><span v-if="totalParts.decimal" class="inv-total-frac">{{
            totalParts.decimal
          }}</span
          ><span v-if="totalParts.suffix" class="inv-total-frac">{{
            totalParts.suffix
          }}</span>
        </p>

        <p v-else class="inv-total">—</p>
        <p v-if="coverageNotice" class="inv-coverage" role="status">
          {{ coverageNotice }}
        </p>

        <div class="inv-period-line">
          <span
            v-if="hasHistory"
            class="inv-delta-badge"
            :class="{
              positive: periodPnl >= 0,
              negative: periodPnl < 0,
            }"
          >
            {{ formatSignedMoney(periodPnl) }}
            ({{ formatPercentage(periodPnlPercent) }})
          </span>
          <span>{{ periodLabel }} · {{ displayedRange }}</span>
        </div>
      </div>

      <div class="inv-hero-controls">
        <div
          class="inv-segmented fund-mode-control"
          role="group"
          :aria-label="t('tradedSection.performance.chartModeAria')"
        >
          <button
            type="button"
            :class="{ active: mode === 'value' }"
            :aria-pressed="mode === 'value'"
            @click="emit('update:mode', 'value')"
          >
            {{ t("tradedSection.performance.portfolioValue") }}
          </button>
          <button
            type="button"
            :class="{ active: mode === 'return' }"
            :aria-pressed="mode === 'return'"
            @click="emit('update:mode', 'return')"
          >
            {{ t("tradedSection.performance.returnPercent") }}
          </button>
        </div>

        <div
          class="inv-segmented fund-range-control"
          role="group"
          :aria-label="t('tradedSection.performance.rangeAria')"
        >
          <button
            v-for="item in ranges"
            :key="item.key"
            type="button"
            :class="{ active: range === item.key }"
            :aria-pressed="range === item.key"
            @click="emit('select-range', item.key)"
          >
            {{ item.label }}
          </button>
        </div>
      </div>
    </header>

    <slot name="before-chart" />

    <div
      class="inv-chart-stage"
      role="region"
      :aria-label="t('tradedSection.performance.title')"
      :class="{ 'is-refreshing': performanceLoading && hasHistory }"
      :aria-busy="performanceLoading ? 'true' : undefined"
    >
      <div
        v-if="performanceLoading && !hasHistory"
        class="inv-chart-skeleton fund-chart-state"
      >
        {{ t("tradedSection.performance.calculating") }}
      </div>
      <div
        v-else-if="performanceError && !hasHistory"
        class="inv-chart-state fund-chart-state error-state"
        role="alert"
      >
        <strong>{{ t("tradedSection.performance.unavailable") }}</strong>
        <p>{{ performanceError }}</p>
        <button type="button" @click="emit('retry')">
          {{ t("tradedSection.action.retry") }}
        </button>
      </div>
      <div v-else-if="hasHistory" class="inv-chart-live">
        <slot name="chart" />
        <span
          v-if="performanceLoading"
          class="inv-chart-refresh-pill"
          role="status"
          aria-live="polite"
        >
          {{ t("tradedSection.performance.calculating") }}
        </span>
      </div>
      <div v-else class="inv-chart-state fund-chart-state">
        <strong>{{
          t("tradedSection.performance.insufficientHistory")
        }}</strong>
        <p>{{ t("tradedSection.performance.insufficientHistoryHint") }}</p>
      </div>
    </div>

    <dl class="inv-metrics-rail performance-metrics">
      <div class="inv-metric-cell">
        <dt>{{ t("tradedSection.performance.contributedCapital") }}</dt>
        <dd class="inv-metric-value">
          {{ totalInvested == null ? "—" : formatMoney(totalInvested) }}
        </dd>
        <dd class="inv-metric-sub">{{ accountLabel }}</dd>
      </div>

      <div class="inv-metric-cell">
        <dt>{{ t("tradedSection.labels.unrealizedPnl") }}</dt>
        <dd class="inv-metric-value" :class="signClass(unrealizedPnl)">
          {{ formattedDelta(unrealizedPnl) }}
        </dd>
        <dd class="inv-metric-sub">
          {{
            openReturn == null
              ? "—"
              : t("tradedSection.labels.versusCost", {
                  return: formatPercentage(openReturn),
                })
          }}
        </dd>
      </div>

      <div class="inv-metric-cell">
        <dt>{{ t("tradedSection.labels.realizedPnl") }}</dt>
        <dd class="inv-metric-value" :class="signClass(realizedPnl)">
          {{ formattedDelta(realizedPnl) }}
        </dd>
        <dd class="inv-metric-sub">
          {{ t("tradedSection.labels.recordedSales") }}
        </dd>
      </div>

      <div class="inv-metric-cell">
        <dt>{{ t("tradedSection.labels.totalPnl") }}</dt>
        <dd class="inv-metric-value" :class="signClass(totalPnl)">
          {{ formattedDelta(totalPnl) }}
        </dd>
        <dd class="inv-metric-sub">
          {{ t("tradedSection.labels.realizedAndOpen") }}
        </dd>
      </div>
    </dl>
  </article>
</template>

<style scoped>
.inv-coverage,
.inv-latest-quote {
  margin: 0;
  color: var(--fz-muted);
  font-size: 12px;
}
</style>
