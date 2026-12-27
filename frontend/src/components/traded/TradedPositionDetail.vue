<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { ChartOperation } from "../../domain/chartOperations";
import { adaptFundChart } from "../../domain/investments";
import type { CandleIntervalSelection } from "../../domain/investments/marketChartInterval";
import type {
  MarketChartCandle,
  TradedChartResponse,
  TradedTransaction,
} from "../../types/api";
import CryptoCandlestickChart from "../CryptoCandlestickChart.vue";
import FundPriceChart from "../FundPriceChart.vue";

export type PriceChartRange = "6m" | "1y" | "2y" | "custom";

const props = defineProps<{
  assetName: string;
  range: PriceChartRange;
  displayedRange: string;
  chart: TradedChartResponse | null;
  loading: boolean;
  error: string;
  candlesticks: boolean;
  intervals: { key: CandleIntervalSelection; disabled: boolean }[];
  operations: ChartOperation[];
  recentTransactions: TradedTransaction[];
  averagePrice: number | null;
  canEdit: boolean;
  hasManualPrice?: boolean;
  formatUnitPrice: (value: number) => string;
  formatQuantity: (value: number | string) => string;
  formatAmount: (value: number, currency: string) => string;
  formatDate: (value: string) => string;
  operationLabel: (item: TradedTransaction) => string;
}>();
const interval = defineModel<CandleIntervalSelection>("interval", {
  required: true,
});
const emit = defineEmits<{
  "select-range": [range: PriceChartRange];
  retry: [];
  edit: [];
  "set-price": [];
  "remove-price": [];
}>();

const { t } = useI18n();
const ranges: PriceChartRange[] = ["6m", "1y", "2y", "custom"];
const candlePoints = computed(() =>
  (props.chart?.data ?? []).filter(
    (item): item is MarketChartCandle =>
      item.open != null && item.high != null && item.low != null,
  ),
);
const linePoints = computed(() =>
  props.chart ? adaptFundChart(props.chart) : [],
);
const lineOrders = computed(() =>
  props.operations.map((item) => ({
    ...item,
    isin: ("isin" in item ? item.isin : item.symbol) ?? "",
  })),
);
</script>

<template>
  <div
    class="fund-inline-price-panel inv-drawer traded-position-detail"
    role="region"
    :aria-label="t('tradedSection.labels.assetHistory', { asset: assetName })"
  >
    <header class="inv-drawer-head">
      <div class="inv-drawer-meta">
        <strong>{{ t("tradedSection.labels.history") }}</strong>
        <span class="inv-drawer-range-tag">{{ displayedRange }}</span>
      </div>
      <div class="inv-drawer-controls">
        <label v-if="candlesticks">
          <select
            v-model="interval"
            name="candle-interval"
            :aria-label="t('tradedSection.labels.candles')"
            class="inv-interval-select"
          >
            <option
              v-for="option in intervals"
              :key="option.key"
              :value="option.key"
              :disabled="option.disabled"
            >
              {{ t(`tradedSection.ranges.${option.key}`) }}
            </option>
          </select>
        </label>
        <div
          class="inv-segmented"
          role="group"
          :aria-label="t('tradedSection.labels.pricePeriod')"
        >
          <button
            v-for="key in ranges"
            :key="key"
            type="button"
            :class="{ active: range === key }"
            :aria-pressed="range === key"
            @click="emit('select-range', key)"
          >
            {{ t(`tradedSection.ranges.${key}`) }}
          </button>
        </div>
      </div>
    </header>

    <div class="inv-drawer-body" :aria-busy="loading || undefined">
      <div v-if="error" class="inv-chart-state" role="alert">
        <p>{{ error }}</p>
        <button type="button" @click="emit('retry')">
          {{ t("tradedSection.action.retry") }}
        </button>
      </div>
      <div
        v-else-if="loading && !chart"
        class="inv-chart-skeleton"
        role="status"
      >
        {{ t("tradedSection.state.loadingChart") }}
      </div>
      <CryptoCandlestickChart
        v-else-if="candlesticks && candlePoints.length"
        :points="candlePoints"
        :operations="operations"
        :average-price="averagePrice"
        :density-mode="interval === 'auto' ? 'auto' : 'manual'"
        :format-price="formatUnitPrice"
        :format-unit-price="formatUnitPrice"
        :format-quantity="formatQuantity"
      />
      <FundPriceChart
        v-else-if="linePoints.length"
        :points="linePoints"
        :orders="lineOrders"
        :average-price="averagePrice"
        :format-unit-price="formatUnitPrice"
        :format-quantity="formatQuantity"
      />
      <p v-else class="inv-chart-state">
        {{ t("tradedSection.state.noHistory") }}
      </p>
    </div>

    <div
      v-if="canEdit || recentTransactions.length"
      class="traded-detail-footer"
    >
      <div v-if="recentTransactions.length" class="traded-detail-ops">
        <strong>{{ t("tradedSection.labels.recentOperations") }}</strong>
        <ul class="traded-recent-operations">
          <li v-for="item in recentTransactions" :key="item.id">
            <time :datetime="item.trade_date">{{
              formatDate(item.trade_date)
            }}</time>
            <span class="traded-recent-op-type">{{
              operationLabel(item)
            }}</span>
            <span class="traded-recent-op-qty">{{
              formatQuantity(item.quantity)
            }}</span>
            <span class="traded-recent-op-amount">{{
              formatAmount(item.net_amount, item.currency)
            }}</span>
          </li>
        </ul>
      </div>
      <div v-if="canEdit" class="traded-detail-actions">
        <button type="button" class="inv-secondary-btn" @click="emit('edit')">
          {{ t("tradedSection.action.editAsset") }}
        </button>
        <button
          type="button"
          class="inv-secondary-btn"
          @click="emit('set-price')"
        >
          {{ t("tradedSection.action.setManualPrice") }}
        </button>
        <button
          v-if="hasManualPrice"
          type="button"
          class="inv-secondary-btn inv-secondary-btn--danger"
          @click="emit('remove-price')"
        >
          {{ t("tradedSection.action.removePrice") }}
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.inv-drawer-head strong {
  font-size: 12.5px;
  font-weight: 650;
  color: var(--fz-ink);
}

.traded-detail-footer {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 14px 24px;
  padding: 14px 18px 16px;
  border-top: 1px solid var(--fz-line);
  background: var(--fz-surface);
}

.traded-detail-ops {
  flex: 1 1 360px;
  min-width: 0;
}

.traded-detail-ops strong {
  display: block;
  font-size: 11px;
  font-weight: 650;
  color: var(--fz-muted);
}

.traded-recent-operations {
  display: flex;
  flex-direction: column;
  margin: 8px 0 0;
  padding: 0;
  color: var(--fz-muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  list-style: none;
}

.traded-recent-operations li {
  display: grid;
  grid-template-columns:
    minmax(88px, auto) minmax(90px, 1fr) minmax(72px, auto)
    minmax(88px, auto);
  align-items: center;
  gap: 14px;
  padding: 6px 0;
  border-top: 1px solid color-mix(in srgb, var(--fz-line) 58%, transparent);
}

.traded-recent-operations li:first-child {
  border-top: 0;
  padding-top: 2px;
}

.traded-recent-operations time {
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  font-size: 11.5px;
  color: var(--fz-muted);
}

.traded-recent-op-type {
  color: var(--fz-ink);
  font-weight: 560;
}

.traded-recent-op-qty {
  text-align: right;
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  font-size: 11.5px;
  color: var(--fz-muted);
}

.traded-recent-op-amount {
  text-align: right;
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  font-size: 12px;
  font-weight: 620;
  color: var(--fz-ink);
}

.traded-detail-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

@media (max-width: 640px) {
  .traded-recent-operations li {
    grid-template-columns: 1fr auto;
    gap: 4px 12px;
  }
  .traded-recent-op-qty {
    text-align: left;
  }
}
</style>
