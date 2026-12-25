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
  CryptoPositionSortKey,
  CryptoSortDirection,
} from "../../composables/useCryptoPortfolio";
import type { CryptoPosition } from "../../types/api";

export type CryptoPerformanceRange = "6m" | "1y" | "2y" | "custom";

export interface CryptoPositionsPanelProps {
  positions: CryptoPosition[];
  pricedPositions: number;
  selectedAccountLabel: string;
  baseCurrency: string;
  allocationItems: InvestmentAllocationItem[];
  allocationTotal: number;
  sortedPositions: CryptoPosition[];
  positionSortColumns: Array<{
    key: CryptoPositionSortKey;
    label: string;
  }>;
  positionSortKey: CryptoPositionSortKey;
  positionSortDirection: CryptoSortDirection;
  selectedInstrumentId: string;
  selectedChartOrders: ChartOperation[];
  averagePrice: number | null;
  chartPoints: NormalizedCandlestickChartPoint[];
  chartLoading: boolean;
  chartError: string;
  chartRangeLabel: string;
  ranges: ReadonlyArray<{
    key: CryptoPerformanceRange;
    label: string;
  }>;
  chartRange: CryptoPerformanceRange;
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
  positionIdentity: (position: CryptoPosition) => string;
  assetTicker: (position: CryptoPosition) => string;
  marketValueSegmentAria: (item: InvestmentAllocationItem) => string;
  positionAriaSort: (
    key: CryptoPositionSortKey,
  ) => "none" | "ascending" | "descending";
  positionSortAria: (key: CryptoPositionSortKey, label: string) => string;
  detailId: (instrumentId: string) => string;
  embedded?: boolean;
}

const props = defineProps<CryptoPositionsPanelProps>();
const emit = defineEmits<{
  "toggle-position": [instrumentId: string];
  "prefetch-position": [instrumentId: string];
  "select-chart-range": [range: CryptoPerformanceRange];
  "select-candle-interval": [interval: CandleIntervalSelection];
  "retry-chart": [];
  "edit-position": [position: CryptoPosition];
  "add-asset": [];
  sort: [key: CryptoPositionSortKey];
}>();
const { t } = useI18n();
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

function readStorageItem(key: string) {
  try {
    return globalThis.localStorage?.getItem(key) ?? null;
  } catch {
    return null;
  }
}

function writeStorageItem(key: string, value: string) {
  try {
    globalThis.localStorage?.setItem(key, value);
  } catch {
    // Storage can be unavailable or read-only in privacy mode.
  }
}

const collapsed = ref(
  readStorageItem("finanzr-crypto-positions-collapsed") === "true",
);
const hoveredAllocKey = ref<string | null>(null);

const isCollapsed = computed(() => !props.embedded && collapsed.value);

const colorByKey = computed(() => {
  const map = new Map<string, string>();
  for (const item of props.allocationItems) {
    map.set(item.key, item.color);
  }
  return map;
});

function dotColor(position: CryptoPosition): string {
  return colorByKey.value.get(position.instrument_id) ?? "#7a8c84";
}

function isRowHighlighted(position: CryptoPosition): boolean {
  if (!hoveredAllocKey.value) return false;
  if (hoveredAllocKey.value === "other") {
    return !colorByKey.value.has(position.instrument_id);
  }
  return hoveredAllocKey.value === position.instrument_id;
}

function weightShare(position: CryptoPosition): number | null {
  if (
    position.current_value == null ||
    !(props.allocationTotal > 0) ||
    position.current_value <= 0
  ) {
    return null;
  }
  return position.current_value / props.allocationTotal;
}

function positionReturn(position: CryptoPosition): number {
  return position.cost ? (position.unrealized_pnl ?? 0) / position.cost : 0;
}

function sortArrow(key: CryptoPositionSortKey) {
  if (props.positionSortKey !== key) return "";
  return props.positionSortDirection === "asc" ? "↑" : "↓";
}

function toggleCollapsed() {
  collapsed.value = !collapsed.value;
  writeStorageItem(
    "finanzr-crypto-positions-collapsed",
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
    class="positions-panel crypto-positions-panel"
    :class="{ 'is-embedded': props.embedded, collapsed: isCollapsed }"
  >
    <header v-if="!props.embedded" class="fund-secondary-header">
      <div>
        <p class="section-label">{{ t("crypto.positions.section") }}</p>
        <h2>{{ t("crypto.positions.title") }}</h2>
        <p class="fund-range-label">
          {{
            t(
              props.positions.length === 1
                ? "crypto.positions.pricedOne"
                : "crypto.positions.pricedMany",
              { priced: props.pricedPositions, total: props.positions.length },
            )
          }}
          ·
          {{
            t("crypto.positions.pricesInCurrency", {
              currency: props.baseCurrency,
            })
          }}
        </p>
      </div>
      <div class="fund-collapsible-actions">
        <InvestmentAddAssetButton
          :label="t('crypto.assets.add')"
          @add="emit('add-asset')"
        />
        <InvestmentCollapseButton
          :collapsed="collapsed"
          controls="crypto-positions-content"
          :label="
            t(
              collapsed
                ? 'crypto.positions.expandAria'
                : 'crypto.positions.collapseAria',
            )
          "
          @toggle="toggleCollapsed"
        />
      </div>
    </header>

    <div
      v-show="!isCollapsed"
      id="crypto-positions-content"
      class="fund-positions-content"
    >
      <InvestmentAllocationStrip
        :items="props.allocationItems"
        :total="props.allocationTotal"
        :account-label="props.selectedAccountLabel"
        :title="t('crypto.positions.marketValueDistribution')"
        :bar-label="t('crypto.positions.marketValueDistributionBarAria')"
        :empty-label="t('crypto.positions.noMarketValueDistribution')"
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
                    props.positionSortAria('asset', t('crypto.positions.asset'))
                  "
                  @click="emit('sort', 'asset')"
                >
                  <span>{{ t("crypto.positions.asset") }}</span>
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
                      t('crypto.positions.quantity'),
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
                      t('crypto.positions.currentPrice'),
                    )
                  "
                  @click="emit('sort', 'currentPrice')"
                >
                  <span>{{ t("crypto.positions.currentPrice") }}</span>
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
                      t('crypto.positions.contributed'),
                    )
                  "
                  @click="emit('sort', 'cost')"
                >
                  <span>{{ t("crypto.positions.contributed") }}</span>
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
                    props.positionSortAria('value', t('crypto.positions.value'))
                  "
                  @click="emit('sort', 'value')"
                >
                  <span>{{ t("crypto.positions.value") }}</span>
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
                      props.positionSortAria('pnl', t('crypto.positions.pnl'))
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
                        t('crypto.positions.return'),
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
                              ? 'crypto.positions.collapseChartAria'
                              : 'crypto.positions.expandChartAria',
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
                        {{ props.positionIdentity(position) }}
                        <template
                          v-if="
                            props.assetTicker(position) &&
                            props.assetTicker(position) !==
                              props.positionIdentity(position)
                          "
                        >
                          · {{ props.assetTicker(position) }}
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
                        ? t("crypto.positions.pending")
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
                    :aria-label="t('crypto.positions.editAria')"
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
                      t('crypto.positions.priceDetailAria', {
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
                              t("crypto.chart.bullishCandle")
                            }}
                            / {{ t("crypto.chart.bearishCandle") }}</span
                          >
                          <span
                            ><i class="leg-dash" aria-hidden="true" />{{
                              t("crypto.chart.averagePrice")
                            }}</span
                          >
                          <span
                            ><i class="leg-dot buy" aria-hidden="true" />{{
                              t("crypto.movements.buy")
                            }}</span
                          >
                          <span
                            ><i class="leg-dot sell" aria-hidden="true" />{{
                              t("crypto.movements.sell")
                            }}</span
                          >
                        </div>
                      </div>
                      <div class="inv-drawer-controls">
                        <label class="candle-interval-control">
                          <span class="sr-only">{{
                            t("crypto.chart.candleInterval")
                          }}</span>
                          <select
                            class="inv-interval-select"
                            :value="props.candleInterval"
                            :aria-label="t('crypto.chart.candleIntervalAria')"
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
                          :aria-label="t('crypto.chart.rangeAria')"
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
                        {{ t("crypto.chart.loading") }}
                      </div>
                      <div
                        v-else-if="
                          props.chartError && !props.chartPoints.length
                        "
                        class="inv-chart-state fund-chart-state error-state"
                        role="alert"
                      >
                        <strong>{{ t("crypto.chart.unavailable") }}</strong>
                        <p>{{ props.chartError }}</p>
                        <button type="button" @click="emit('retry-chart')">
                          {{ t("crypto.actions.retry") }}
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
                          {{ t("crypto.chart.loading") }}
                        </span>
                      </div>
                      <div v-else class="inv-chart-state fund-chart-state">
                        {{ t("crypto.chart.noData") }}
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
        <strong>{{ t("crypto.assets.noOpenPositions") }}</strong>
        <p>{{ t("crypto.assets.noOpenPositionsHint") }}</p>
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

.fund-collapsible-actions {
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
