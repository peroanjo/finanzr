<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from "vue";
import { useI18n } from "vue-i18n";
import CryptoCandlestickChart from "../CryptoCandlestickChart.vue";
import InvestmentAllocationStrip, {
  type InvestmentAllocationItem,
} from "../investments/InvestmentAllocationStrip.vue";
import InvestmentAddAssetButton from "../investments/InvestmentAddAssetButton.vue";
import InvestmentCollapseButton from "../investments/InvestmentCollapseButton.vue";
import type { ChartOperation } from "../../domain/chartOperations";
import type { NormalizedCandlestickChartPoint } from "../../domain/investments";
import type { CandleIntervalSelection } from "../../domain/investments/marketChartInterval";
import type {
  StockPositionSortKey,
  StockSortDirection,
} from "../../composables/useStocksPortfolio";
import type { StockPosition as StockPositionData } from "../../types/api";

export type StockPerformanceRange = "6m" | "1y" | "2y" | "custom";

export interface StockPositionsPanelProps {
  positions: StockPositionData[];
  pricedPositions: number;
  selectedAccountLabel: string;
  baseCurrency: string;
  allocationItems: InvestmentAllocationItem[];
  allocationTotal: number;
  sortedPositions: StockPositionData[];
  positionSortColumns: Array<{
    key: StockPositionSortKey;
    label: string;
  }>;
  positionSortKey: StockPositionSortKey;
  positionSortDirection: StockSortDirection;
  selectedInstrumentId: string;
  selectedChartOrders: ChartOperation[];
  averagePrice: number | null;
  chartPoints: NormalizedCandlestickChartPoint[];
  chartLoading: boolean;
  chartError: string;
  chartRangeLabel: string;
  ranges: ReadonlyArray<{
    key: StockPerformanceRange;
    label: string;
  }>;
  chartRange: StockPerformanceRange;
  candleInterval: CandleIntervalSelection;
  candleIntervals: ReadonlyArray<{
    key: CandleIntervalSelection;
    label: string;
    disabled?: boolean;
  }>;
  formatMoney: (value: number) => string;
  formatPercentage: (value: number) => string;
  formatQuantity: (value: number) => string;
  formatSignedMoney: (value: number) => string;
  positionIdentity: (position: StockPositionData) => string;
  assetTicker: (position: StockPositionData) => string;
  marketValueSegmentAria: (item: InvestmentAllocationItem) => string;
  positionAriaSort: (
    key: StockPositionSortKey,
  ) => "none" | "ascending" | "descending";
  positionSortAria: (key: StockPositionSortKey, label: string) => string;
  detailId: (instrumentId: string) => string;
  embedded?: boolean;
}

const props = defineProps<StockPositionsPanelProps>();
const emit = defineEmits<{
  "toggle-position": [instrumentId: string];
  "prefetch-position": [instrumentId: string];
  "select-chart-range": [range: StockPerformanceRange];
  "select-candle-interval": [interval: CandleIntervalSelection];
  "retry-chart": [];
  "edit-position": [position: StockPositionData];
  "add-asset": [];
  sort: [key: StockPositionSortKey];
}>();
const { t } = useI18n();
const collapsed = ref(
  localStorage.getItem("finanzr-stocks-positions-collapsed") === "true",
);
const hoveredAllocKey = ref<string | null>(null);
let prefetchTimer: ReturnType<typeof setTimeout> | null = null;

function cancelPrefetch() {
  if (prefetchTimer !== null) {
    clearTimeout(prefetchTimer);
    prefetchTimer = null;
  }
}

function schedulePrefetch(instrumentId: string) {
  cancelPrefetch();
  if (props.selectedInstrumentId === instrumentId) return;
  prefetchTimer = setTimeout(() => {
    prefetchTimer = null;
    emit("prefetch-position", instrumentId);
  }, 180);
}

onBeforeUnmount(cancelPrefetch);

const isCollapsed = computed(() => !props.embedded && collapsed.value);

const colorByKey = computed(() => {
  const map = new Map<string, string>();
  for (const item of props.allocationItems) {
    map.set(item.key, item.color);
  }
  return map;
});

function dotColor(position: StockPositionData): string {
  return colorByKey.value.get(position.instrument_id) ?? "#7a8c84";
}

function isRowHighlighted(position: StockPositionData): boolean {
  if (!hoveredAllocKey.value) return false;
  if (hoveredAllocKey.value === "other") {
    return !colorByKey.value.has(position.instrument_id);
  }
  return hoveredAllocKey.value === position.instrument_id;
}

function weightShare(position: StockPositionData): number | null {
  if (
    position.current_value == null ||
    !(props.allocationTotal > 0) ||
    position.current_value <= 0
  ) {
    return null;
  }
  return position.current_value / props.allocationTotal;
}

function positionReturn(position: StockPositionData): number {
  return position.cost ? (position.unrealized_pnl ?? 0) / position.cost : 0;
}

function sortArrow(key: StockPositionSortKey) {
  if (props.positionSortKey !== key) return "";
  return props.positionSortDirection === "asc" ? "↑" : "↓";
}

function toggleCollapsed() {
  collapsed.value = !collapsed.value;
  localStorage.setItem(
    "finanzr-stocks-positions-collapsed",
    String(collapsed.value),
  );
}

function togglePosition(instrumentId: string) {
  cancelPrefetch();
  emit("toggle-position", instrumentId);
}

function selectCandleInterval(event: Event) {
  emit(
    "select-candle-interval",
    (event.target as HTMLSelectElement).value as CandleIntervalSelection,
  );
}
</script>

<template>
  <article
    class="positions-panel"
    :class="{ 'is-embedded': props.embedded, collapsed: isCollapsed }"
  >
    <header v-if="!props.embedded" class="fund-secondary-header">
      <div>
        <p class="section-label">{{ t("stocks.positions.section") }}</p>
        <h2>{{ t("stocks.positions.title") }}</h2>
        <p class="fund-range-label">
          {{
            t(
              props.positions.length === 1
                ? "stocks.positions.pricedOne"
                : "stocks.positions.pricedMany",
              { priced: props.pricedPositions, total: props.positions.length },
            )
          }}
          ·
          {{
            t("stocks.positions.pricesInCurrency", {
              currency: props.baseCurrency,
            })
          }}
        </p>
      </div>
      <div class="stock-secondary-actions">
        <InvestmentAddAssetButton
          class="stock-add-asset-button"
          :label="t('stocks.assets.add')"
          @add="emit('add-asset')"
        />
        <InvestmentCollapseButton
          :collapsed="collapsed"
          controls="stock-positions-content"
          :label="
            t(
              collapsed
                ? 'stocks.positions.expandAria'
                : 'stocks.positions.collapseAria',
            )
          "
          @toggle="toggleCollapsed"
        />
      </div>
    </header>

    <div
      v-show="!isCollapsed"
      id="stock-positions-content"
      class="fund-positions-content"
    >
      <InvestmentAllocationStrip
        :items="props.allocationItems"
        :total="props.allocationTotal"
        :account-label="props.selectedAccountLabel"
        :title="t('stocks.positions.marketValueDistribution')"
        :bar-label="t('stocks.positions.marketValueDistributionBarAria')"
        :empty-label="t('stocks.positions.noMarketValueDistribution')"
        :format-value="props.formatMoney"
        :format-share="props.formatPercentage"
        :segment-aria="props.marketValueSegmentAria"
        :hovered-key="hoveredAllocKey"
        @hover="hoveredAllocKey = $event"
      />

      <div
        v-if="props.sortedPositions.length"
        class="inv-table-wrap position-table-scroll"
      >
        <table class="inv-table fund-table position-table">
          <colgroup>
            <col class="inv-col-asset" />
            <col class="inv-col-position" />
            <col class="inv-col-price" />
            <col class="inv-col-cost" />
            <col class="inv-col-value" />
            <col class="inv-col-result" />
            <col class="inv-col-actions" />
          </colgroup>
          <thead>
            <tr>
              <th :aria-sort="props.positionAriaSort('asset')">
                <button
                  type="button"
                  class="inv-sort-btn fund-sort-button"
                  data-sort-key="asset"
                  :aria-label="
                    props.positionSortAria('asset', t('stocks.positions.asset'))
                  "
                  @click="emit('sort', 'asset')"
                >
                  <span>{{ t("stocks.positions.asset") }}</span>
                  <span
                    class="inv-sort-arrow"
                    :class="{ active: props.positionSortKey === 'asset' }"
                    aria-hidden="true"
                    >{{ sortArrow("asset") }}</span
                  >
                </button>
              </th>

              <th :aria-sort="props.positionAriaSort('quantity')">
                <button
                  type="button"
                  class="inv-sort-btn fund-sort-button"
                  data-sort-key="quantity"
                  :aria-label="
                    props.positionSortAria(
                      'quantity',
                      t('stocks.positions.shares'),
                    )
                  "
                  @click="emit('sort', 'quantity')"
                >
                  <span>{{
                    t("shared.investmentNext.positions.positionCol")
                  }}</span>
                  <span
                    class="inv-sort-arrow"
                    :class="{ active: props.positionSortKey === 'quantity' }"
                    aria-hidden="true"
                    >{{ sortArrow("quantity") }}</span
                  >
                </button>
              </th>

              <th :aria-sort="props.positionAriaSort('currentPrice')">
                <button
                  type="button"
                  class="inv-sort-btn fund-sort-button"
                  data-sort-key="currentPrice"
                  :aria-label="
                    props.positionSortAria(
                      'currentPrice',
                      t('stocks.positions.currentPrice'),
                    )
                  "
                  @click="emit('sort', 'currentPrice')"
                >
                  <span>{{ t("stocks.positions.currentPrice") }}</span>
                  <span
                    class="inv-sort-arrow"
                    :class="{
                      active: props.positionSortKey === 'currentPrice',
                    }"
                    aria-hidden="true"
                    >{{ sortArrow("currentPrice") }}</span
                  >
                </button>
              </th>

              <th :aria-sort="props.positionAriaSort('cost')">
                <button
                  type="button"
                  class="inv-sort-btn fund-sort-button"
                  data-sort-key="cost"
                  :aria-label="
                    props.positionSortAria(
                      'cost',
                      t('stocks.positions.contributed'),
                    )
                  "
                  @click="emit('sort', 'cost')"
                >
                  <span>{{ t("stocks.positions.contributed") }}</span>
                  <span
                    class="inv-sort-arrow"
                    :class="{ active: props.positionSortKey === 'cost' }"
                    aria-hidden="true"
                    >{{ sortArrow("cost") }}</span
                  >
                </button>
              </th>

              <th :aria-sort="props.positionAriaSort('value')">
                <button
                  type="button"
                  class="inv-sort-btn fund-sort-button"
                  data-sort-key="value"
                  :aria-label="
                    props.positionSortAria('value', t('stocks.positions.value'))
                  "
                  @click="emit('sort', 'value')"
                >
                  <span>{{ t("stocks.positions.value") }}</span>
                  <span
                    class="inv-sort-arrow"
                    :class="{ active: props.positionSortKey === 'value' }"
                    aria-hidden="true"
                    >{{ sortArrow("value") }}</span
                  >
                </button>
              </th>

              <th :aria-sort="props.positionAriaSort('return')">
                <span class="inv-dual-sort">
                  <button
                    type="button"
                    class="inv-sort-btn fund-sort-button"
                    data-sort-key="pnl"
                    :aria-label="
                      props.positionSortAria('pnl', t('stocks.positions.pnl'))
                    "
                    @click="emit('sort', 'pnl')"
                  >
                    <span>P&amp;L</span>
                    <span
                      class="inv-sort-arrow"
                      :class="{ active: props.positionSortKey === 'pnl' }"
                      aria-hidden="true"
                      >{{ sortArrow("pnl") }}</span
                    >
                  </button>
                  <span aria-hidden="true">/</span>
                  <button
                    type="button"
                    class="inv-sort-btn fund-sort-button"
                    data-sort-key="return"
                    :aria-label="
                      props.positionSortAria(
                        'return',
                        t('stocks.positions.return'),
                      )
                    "
                    @click="emit('sort', 'return')"
                  >
                    <span>%</span>
                    <span
                      class="inv-sort-arrow"
                      :class="{ active: props.positionSortKey === 'return' }"
                      aria-hidden="true"
                      >{{ sortArrow("return") }}</span
                    >
                  </button>
                </span>
              </th>

              <th />
            </tr>
          </thead>

          <tbody>
            <template
              v-for="position in props.sortedPositions"
              :key="position.instrument_id"
            >
              <tr
                class="fund-position-row"
                :class="{
                  active: props.selectedInstrumentId === position.instrument_id,
                  'is-highlighted': isRowHighlighted(position),
                }"
                @click="togglePosition(position.instrument_id)"
                @pointerenter="schedulePrefetch(position.instrument_id)"
                @pointerleave="cancelPrefetch"
              >
                <td>
                  <div class="inv-asset-cell">
                    <i
                      class="inv-asset-dot"
                      :style="{ background: dotColor(position) }"
                      aria-hidden="true"
                    />
                    <div class="inv-asset-text">
                      <button
                        type="button"
                        class="inv-asset-toggle fund-position-disclosure"
                        :aria-expanded="
                          props.selectedInstrumentId === position.instrument_id
                        "
                        :aria-controls="props.detailId(position.instrument_id)"
                        :aria-label="
                          t(
                            props.selectedInstrumentId ===
                              position.instrument_id
                              ? 'stocks.positions.collapseChartAria'
                              : 'stocks.positions.expandChartAria',
                            { asset: position.name },
                          )
                        "
                        @click.stop="togglePosition(position.instrument_id)"
                        @keydown.enter.prevent.stop="
                          togglePosition(position.instrument_id)
                        "
                        @keydown.space.prevent.stop="
                          togglePosition(position.instrument_id)
                        "
                      >
                        <span>{{ position.name }}</span>
                        <svg
                          class="inv-asset-chevron"
                          viewBox="0 0 16 16"
                          aria-hidden="true"
                        >
                          <path d="M4 6l4 4 4-4" />
                        </svg>
                      </button>
                      <small class="inv-asset-sub">
                        {{ props.assetTicker(position) }}
                        <template
                          v-if="
                            props.positionIdentity(position) &&
                            props.positionIdentity(position) !==
                              props.assetTicker(position)
                          "
                        >
                          · {{ props.positionIdentity(position) }}
                        </template>
                      </small>
                    </div>
                  </div>
                </td>

                <td>
                  <div class="inv-cell-stack">
                    <strong>{{
                      props.formatQuantity(position.quantity)
                    }}</strong>
                    <small>
                      {{
                        t("shared.investmentNext.positions.avgShort", {
                          price: props.formatMoney(
                            position.quantity
                              ? position.cost / position.quantity
                              : 0,
                          ),
                        })
                      }}
                    </small>
                  </div>
                </td>

                <td>
                  <div class="inv-cell-stack">
                    <strong>{{
                      position.current_price == null
                        ? t("stocks.positions.pending")
                        : props.formatMoney(position.current_price)
                    }}</strong>
                  </div>
                </td>

                <td>
                  <div class="inv-cell-stack">
                    <strong>{{ props.formatMoney(position.cost) }}</strong>
                  </div>
                </td>

                <td>
                  <div class="inv-cell-stack">
                    <strong>{{
                      position.current_value == null
                        ? "—"
                        : props.formatMoney(position.current_value)
                    }}</strong>
                    <small v-if="weightShare(position) != null">
                      {{ props.formatPercentage(weightShare(position)!) }}
                    </small>
                  </div>
                </td>

                <td>
                  <div class="inv-cell-stack">
                    <strong
                      :class="{
                        positive: (position.unrealized_pnl ?? 0) > 0,
                        negative: (position.unrealized_pnl ?? 0) < 0,
                      }"
                    >
                      {{
                        position.unrealized_pnl == null
                          ? "—"
                          : props.formatSignedMoney(position.unrealized_pnl)
                      }}
                    </strong>
                    <small
                      :class="{
                        positive: positionReturn(position) > 0,
                        negative: positionReturn(position) < 0,
                      }"
                    >
                      {{ props.formatPercentage(positionReturn(position)) }}
                    </small>
                  </div>
                </td>

                <td>
                  <button
                    type="button"
                    class="inv-edit-btn fund-edit-icon-button"
                    :aria-label="t('stocks.positions.editAria')"
                    @click.stop="emit('edit-position', position)"
                    @keydown.stop
                  >
                    {{ t("shared.investmentNext.positions.edit") }}
                  </button>
                </td>
              </tr>

              <tr
                v-if="props.selectedInstrumentId === position.instrument_id"
                class="inv-detail-row fund-inline-detail-row"
              >
                <td colspan="7">
                  <div
                    :id="props.detailId(position.instrument_id)"
                    class="fund-inline-price-panel inv-drawer"
                    role="region"
                    :aria-label="
                      t('stocks.positions.priceDetailAria', {
                        asset: position.name,
                      })
                    "
                  >
                    <div class="inv-drawer-head">
                      <div class="inv-drawer-meta">
                        <span class="inv-drawer-range-tag">{{
                          props.chartRangeLabel
                        }}</span>
                        <div class="inv-drawer-legend fund-chart-legend">
                          <span
                            ><i class="leg-candle" aria-hidden="true" />{{
                              t("stocks.chart.risingCandle")
                            }}
                            / {{ t("stocks.chart.fallingCandle") }}</span
                          >
                          <span
                            ><i class="leg-dash" aria-hidden="true" />{{
                              t("stocks.chart.averagePrice")
                            }}</span
                          >
                          <span
                            ><i class="leg-dot buy" aria-hidden="true" />{{
                              t("stocks.movements.buy")
                            }}</span
                          >
                          <span
                            ><i class="leg-dot sell" aria-hidden="true" />{{
                              t("stocks.movements.sell")
                            }}</span
                          >
                        </div>
                      </div>
                      <div class="inv-drawer-controls">
                        <label class="candle-interval-control">
                          <span class="sr-only">{{
                            t("stocks.chart.candleInterval")
                          }}</span>
                          <select
                            class="inv-interval-select"
                            :value="props.candleInterval"
                            :aria-label="t('stocks.chart.candleIntervalAria')"
                            @change="selectCandleInterval"
                          >
                            <option
                              v-for="item in props.candleIntervals"
                              :key="item.key"
                              :value="item.key"
                              :disabled="item.disabled"
                            >
                              {{ item.label }}
                            </option>
                          </select>
                        </label>
                        <div
                          class="inv-segmented fund-range-control"
                          role="group"
                          :aria-label="t('stocks.chart.rangeAria')"
                        >
                          <button
                            v-for="item in props.ranges"
                            :key="item.key"
                            type="button"
                            :class="{ active: props.chartRange === item.key }"
                            :aria-pressed="props.chartRange === item.key"
                            @click="emit('select-chart-range', item.key)"
                          >
                            {{ item.label }}
                          </button>
                        </div>
                      </div>
                    </div>

                    <div
                      class="inv-drawer-body"
                      :class="{
                        'is-refreshing':
                          props.chartLoading && props.chartPoints.length > 0,
                      }"
                      :aria-busy="props.chartLoading ? 'true' : undefined"
                    >
                      <div
                        v-if="props.chartLoading && !props.chartPoints.length"
                        class="inv-chart-state fund-chart-state"
                      >
                        {{ t("stocks.chart.loading") }}
                      </div>
                      <div
                        v-else-if="
                          props.chartError && !props.chartPoints.length
                        "
                        class="inv-chart-state fund-chart-state error-state"
                        role="alert"
                      >
                        <strong>{{ t("stocks.chart.unavailable") }}</strong>
                        <p>{{ props.chartError }}</p>
                        <button type="button" @click="emit('retry-chart')">
                          {{ t("stocks.retry") }}
                        </button>
                      </div>
                      <div
                        v-else-if="props.chartPoints.length"
                        class="inv-chart-live"
                      >
                        <CryptoCandlestickChart
                          :points="props.chartPoints"
                          :operations="props.selectedChartOrders"
                          :average-price="props.averagePrice"
                          :density-mode="
                            props.candleInterval === 'auto' ? 'auto' : 'manual'
                          "
                          operation-marker-shape="pin"
                        />
                        <span
                          v-if="props.chartLoading"
                          class="inv-chart-refresh-pill"
                          role="status"
                          aria-live="polite"
                        >
                          {{ t("stocks.chart.loading") }}
                        </span>
                      </div>
                      <div v-else class="inv-chart-state fund-chart-state">
                        {{ t("stocks.chart.empty") }}
                      </div>
                    </div>
                  </div>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>

      <div v-else class="inv-empty-box fund-empty-compact">
        <strong>{{ t("stocks.assets.emptyTitle") }}</strong>
        <p>{{ t("stocks.assets.emptyDescription") }}</p>
      </div>
    </div>
  </article>
</template>

<style scoped>
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

.positions-panel:not(.is-embedded) {
  margin-top: 18px;
  padding: 24px;
  border: 1px solid var(--fz-line);
  border-radius: 16px;
  background: var(--fz-surface);
}

.fund-secondary-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.fund-secondary-header h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 650;
}

.fund-range-label {
  margin: 4px 0 0;
  font-size: 11.5px;
  color: var(--fz-muted);
}

.stock-secondary-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.inv-dual-sort {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  gap: 5px;
}
</style>
