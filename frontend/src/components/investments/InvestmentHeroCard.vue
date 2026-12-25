<script setup lang="ts" generic="Range extends string">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { splitCurrencyParts } from "../overview/overviewPalette";
import { reportingCurrency } from "../../i18n";

export type HeroPerformanceMode = "value" | "return";

export interface HeroRangeOption<Range extends string> {
  key: Range;
  label: string;
}

const props = defineProps<{
  variant: "funds" | "stocks" | "crypto";
  accountLabel: string;
  openPositionsCount: number;
  totalValue: number;
  totalInvested: number;
  unrealizedPnl: number;
  openReturn: number;
  realizedPnl: number;
  totalPnl: number;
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
  splitCurrencyParts(props.totalValue, locale.value, reportingCurrency.value),
);

const totalReturnPercent = computed(() =>
  props.totalInvested > 0 ? props.totalPnl / props.totalInvested : 0,
);

const retryKey = computed(
  () =>
    ({
      funds: "funds.actions.retry",
      stocks: "stocks.retry",
      crypto: "crypto.actions.retry",
    })[props.variant],
);

function signClass(value: number) {
  return { positive: value > 0, negative: value < 0 };
}

function formattedDelta(value: number) {
  return value === 0 ? props.formatMoney(0) : props.formatSignedMoney(value);
}
</script>

<template>
  <article
    class="inv-hero fund-performance-panel"
    :class="{
      'stock-performance-panel': variant === 'stocks',
      'crypto-performance-panel': variant === 'crypto',
    }"
    :data-variant="variant"
    :aria-labelledby="`inv-hero-title-${variant}`"
  >
    <header class="inv-hero-top">
      <div class="inv-hero-statement">
        <div class="inv-hero-eyebrow">
          <h2 :id="`inv-hero-title-${variant}`">
            {{ t(`${variant}.kpis.portfolioValue`) }}
          </h2>
          <span class="inv-pill">
            {{
              t("shared.investmentNext.hero.openPositions", {
                count: openPositionsCount,
              })
            }}
          </span>
          <button
            class="inv-refresh-btn fund-action-button"
            type="button"
            :disabled="refreshingPrices"
            @click="emit('refresh')"
          >
            <span aria-hidden="true">↻</span>
            <span>
              {{
                refreshingPrices
                  ? t(`${variant}.kpis.updating`)
                  : t("shared.investmentNext.hero.updatedAt", {
                      date: latestUpdate,
                    })
              }}
            </span>
          </button>
          <span v-if="priceMessage" class="inv-price-toast">
            {{ priceMessage }}
          </span>
        </div>

        <p class="inv-total">
          <span v-if="totalParts.prefix">{{ totalParts.prefix }}</span
          ><span>{{ totalParts.integer }}</span
          ><span v-if="totalParts.decimal" class="inv-total-frac">{{
            totalParts.decimal
          }}</span
          ><span v-if="totalParts.suffix" class="inv-total-frac">{{
            totalParts.suffix
          }}</span>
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
          :aria-label="t(`${variant}.performance.chartModeAria`)"
        >
          <button
            type="button"
            :class="{ active: mode === 'value' }"
            :aria-pressed="mode === 'value'"
            @click="emit('update:mode', 'value')"
          >
            {{ t("shared.investmentNext.hero.valueVsCost") }}
          </button>
          <button
            type="button"
            :class="{ active: mode === 'return' }"
            :aria-pressed="mode === 'return'"
            @click="emit('update:mode', 'return')"
          >
            {{ t("shared.investmentNext.hero.returnMode") }}
          </button>
        </div>

        <div
          class="inv-segmented fund-range-control"
          role="group"
          :aria-label="t(`${variant}.performance.rangeAria`)"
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
      :class="{ 'is-refreshing': performanceLoading && hasHistory }"
      :aria-busy="performanceLoading ? 'true' : undefined"
    >
      <div
        v-if="performanceLoading && !hasHistory"
        class="inv-chart-skeleton fund-chart-state"
      >
        {{ t(`${variant}.performance.calculating`) }}
      </div>
      <div
        v-else-if="performanceError && !hasHistory"
        class="inv-chart-state fund-chart-state error-state"
        role="alert"
      >
        <strong>{{ t(`${variant}.performance.unavailable`) }}</strong>
        <p>{{ performanceError }}</p>
        <button type="button" @click="emit('retry')">
          {{ t(retryKey) }}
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
          {{ t(`${variant}.performance.calculating`) }}
        </span>
      </div>
      <div v-else class="inv-chart-state fund-chart-state">
        <strong>{{ t(`${variant}.performance.insufficientHistory`) }}</strong>
        <p>{{ t(`${variant}.performance.insufficientHistoryHint`) }}</p>
      </div>
    </div>

    <dl class="inv-metrics-rail performance-metrics">
      <div class="inv-metric-cell">
        <dt>{{ t(`${variant}.performance.contributedCapital`) }}</dt>
        <dd class="inv-metric-value">{{ formatMoney(totalInvested) }}</dd>
        <dd class="inv-metric-sub">{{ accountLabel }}</dd>
      </div>

      <div class="inv-metric-cell">
        <dt>{{ t(`${variant}.kpis.unrealizedPnl`) }}</dt>
        <dd class="inv-metric-value" :class="signClass(unrealizedPnl)">
          {{ formattedDelta(unrealizedPnl) }}
        </dd>
        <dd class="inv-metric-sub">
          <template v-if="variant === 'crypto'">
            {{ formatPercentage(openReturn) }} {{ t("crypto.kpis.versusCost") }}
          </template>
          <template v-else>
            {{
              t(`${variant}.kpis.versusCost`, {
                return: formatPercentage(openReturn),
              })
            }}
          </template>
        </dd>
      </div>

      <div class="inv-metric-cell">
        <dt>{{ t(`${variant}.kpis.realizedPnl`) }}</dt>
        <dd class="inv-metric-value" :class="signClass(realizedPnl)">
          {{ formattedDelta(realizedPnl) }}
        </dd>
        <dd class="inv-metric-sub">
          {{ t(`${variant}.kpis.recordedSales`) }}
        </dd>
      </div>

      <div class="inv-metric-cell">
        <dt>{{ t(`${variant}.kpis.totalPnl`) }}</dt>
        <dd class="inv-metric-value" :class="signClass(totalPnl)">
          {{ formattedDelta(totalPnl) }}
        </dd>
        <dd class="inv-metric-sub">
          {{
            variant === "crypto"
              ? t("crypto.kpis.realizedPlusOpen")
              : t(`${variant}.kpis.realizedAndOpen`)
          }}
          <template v-if="totalInvested > 0">
            · {{ formatPercentage(totalReturnPercent) }}
          </template>
        </dd>
      </div>
    </dl>
  </article>
</template>
