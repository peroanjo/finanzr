<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from "vue";
import { useI18n } from "vue-i18n";
import FundPriceChart from "../../components/FundPriceChart.vue";
import type { NormalizedLineChartPoint } from "../../domain/investments/normalized";
import InvestmentAllocationStrip, {
  type InvestmentAllocationItem,
} from "../investments/InvestmentAllocationStrip.vue";
import InvestmentCollapseButton from "../investments/InvestmentCollapseButton.vue";
import type { FundOrder, FundPosition } from "../../types/api";
import type {
  FundPositionAriaSort,
  FundPositionSortKey,
  FundSortDirection,
} from "../../composables/useFundsPortfolio";
import type { PerformanceRange } from "./FundPerformancePanel.vue";

export interface FundPositionsPanelProps {
  positions: FundPosition[];
  pricedPositions: number;
  priceMessage: string;
  selectedAccountLabel: string;
  allocationItems: InvestmentAllocationItem[];
  allocationTotal: number;
  sortedPositions: FundPosition[];
  positionSortColumns: Array<{ key: FundPositionSortKey; label: string }>;
  positionSortKey: FundPositionSortKey;
  positionSortDirection: FundSortDirection;
  selectedFund: string;
  selectedFundPosition: FundPosition | null;
  selectedFundOrders: FundOrder[];
  fundChartPoints: NormalizedLineChartPoint[];
  fundChartLoading: boolean;
  fundChartError: string;
  fundChartRangeLabel: string;
  ranges: ReadonlyArray<{ key: PerformanceRange; label: string }>;
  fundRange: PerformanceRange;
  formatMoney: (value: number) => string;
  formatPercentage: (value: number) => string;
  formatQuantity: (value: number, maximumFractionDigits: number) => string;
  formatSignedMoney: (value: number) => string;
  positionIdentity: (position: FundPosition) => string;
  marketValueSegmentAria: (item: InvestmentAllocationItem) => string;
  positionAriaSort: (key: FundPositionSortKey) => FundPositionAriaSort;
  positionSortAria: (key: FundPositionSortKey, label: string) => string;
  fundDetailId: (instrumentId: string) => string;
  embedded?: boolean;
  allocationMode?: "asset" | "category";
}

const props = defineProps<FundPositionsPanelProps>();
const emit = defineEmits<{
  "toggle-fund": [instrumentId: string];
  "prefetch-fund": [instrumentId: string];
  "select-range": [range: PerformanceRange];
  "retry-chart": [];
  "edit-fund": [position: FundPosition];
  sort: [key: FundPositionSortKey];
}>();
const { t } = useI18n();
const collapsed = ref(
  localStorage.getItem("finanzr-funds-positions-collapsed") === "true",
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
  if (props.selectedFund === instrumentId) return;
  prefetchTimer = setTimeout(() => {
    prefetchTimer = null;
    emit("prefetch-fund", instrumentId);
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

function dotColor(position: FundPosition): string {
  if (props.allocationMode === "category") {
    const key =
      position.asset_class ||
      t("shared.investmentNext.allocation.uncategorized");
    return colorByKey.value.get(key) ?? "var(--fz-line)";
  }
  return colorByKey.value.get(position.instrument_id) ?? "#7a8c84";
}

function isRowHighlighted(position: FundPosition): boolean {
  if (!hoveredAllocKey.value) return false;
  if (props.allocationMode === "category") {
    const key =
      position.asset_class ||
      t("shared.investmentNext.allocation.uncategorized");
    return hoveredAllocKey.value === key;
  }
  if (hoveredAllocKey.value === "other") {
    return !colorByKey.value.has(position.instrument_id);
  }
  return hoveredAllocKey.value === position.instrument_id;
}

function weightShare(position: FundPosition): number | null {
  if (
    position.current_value == null ||
    !(props.allocationTotal > 0) ||
    position.current_value <= 0
  ) {
    return null;
  }
  return position.current_value / props.allocationTotal;
}

function sortArrow(key: FundPositionSortKey) {
  if (props.positionSortKey !== key) return "";
  return props.positionSortDirection === "asc" ? "↑" : "↓";
}

function toggleCollapsed() {
  collapsed.value = !collapsed.value;
  localStorage.setItem(
    "finanzr-funds-positions-collapsed",
    String(collapsed.value),
  );
}

function toggleFund(instrumentId: string) {
  cancelPrefetch();
  emit("toggle-fund", instrumentId);
}
</script>

<template>
  <article
    class="positions-panel"
    :class="{ 'is-embedded': props.embedded, collapsed: isCollapsed }"
  >
    <header v-if="!props.embedded" class="fund-secondary-header">
      <div>
        <p class="section-label">{{ t("funds.positions.section") }}</p>
        <h2>{{ t("funds.positions.title") }}</h2>
        <p class="fund-range-label">
          {{
            t(
              props.positions.length === 1
                ? "funds.positions.pricedOne"
                : "funds.positions.pricedMany",
              { priced: props.pricedPositions, total: props.positions.length },
            )
          }}
          ·
          {{ props.priceMessage || t("funds.positions.pricesInEuros") }}
        </p>
      </div>
      <InvestmentCollapseButton
        :collapsed="collapsed"
        controls="fund-positions-content"
        :label="
          t(
            collapsed
              ? 'funds.positions.expandAria'
              : 'funds.positions.collapseAria',
          )
        "
        @toggle="toggleCollapsed"
      />
    </header>

    <div
      v-show="!isCollapsed"
      id="fund-positions-content"
      class="fund-positions-content"
    >
      <InvestmentAllocationStrip
        :items="props.allocationItems"
        :total="props.allocationTotal"
        :account-label="props.selectedAccountLabel"
        :title="t('funds.positions.marketValueDistribution')"
        :bar-label="t('funds.positions.marketValueDistributionBarAria')"
        :empty-label="t('funds.positions.noMarketValueDistribution')"
        :format-value="props.formatMoney"
        :format-share="props.formatPercentage"
        :segment-aria="props.marketValueSegmentAria"
        :hovered-key="hoveredAllocKey"
        @hover="hoveredAllocKey = $event"
      >
        <template #controls>
          <slot name="allocation-controls" />
        </template>
      </InvestmentAllocationStrip>

      <div
        v-if="props.sortedPositions.length"
        class="inv-table-wrap position-table-scroll"
      >
        <table class="inv-table fund-table">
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
              <th :aria-sort="props.positionAriaSort('fund')">
                <button
                  type="button"
                  class="inv-sort-btn fund-sort-button"
                  data-sort-key="fund"
                  :aria-label="
                    props.positionSortAria('fund', t('funds.positions.fund'))
                  "
                  @click="emit('sort', 'fund')"
                >
                  <span>{{ t("funds.positions.fund") }}</span>
                  <span
                    class="inv-sort-arrow"
                    :class="{ active: props.positionSortKey === 'fund' }"
                    aria-hidden="true"
                    >{{ sortArrow("fund") }}</span
                  >
                </button>
              </th>

              <th :aria-sort="props.positionAriaSort('shares')">
                <button
                  type="button"
                  class="inv-sort-btn fund-sort-button"
                  data-sort-key="shares"
                  :aria-label="
                    props.positionSortAria(
                      'shares',
                      t('funds.positions.shares'),
                    )
                  "
                  @click="emit('sort', 'shares')"
                >
                  <span>{{
                    t("shared.investmentNext.positions.positionCol")
                  }}</span>
                  <span
                    class="inv-sort-arrow"
                    :class="{ active: props.positionSortKey === 'shares' }"
                    aria-hidden="true"
                    >{{ sortArrow("shares") }}</span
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
                      t('funds.positions.currentPrice'),
                    )
                  "
                  @click="emit('sort', 'currentPrice')"
                >
                  <span>{{ t("funds.positions.currentPrice") }}</span>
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

              <th :aria-sort="props.positionAriaSort('contributed')">
                <button
                  type="button"
                  class="inv-sort-btn fund-sort-button"
                  data-sort-key="contributed"
                  :aria-label="
                    props.positionSortAria(
                      'contributed',
                      t('funds.positions.contributed'),
                    )
                  "
                  @click="emit('sort', 'contributed')"
                >
                  <span>{{ t("funds.positions.contributed") }}</span>
                  <span
                    class="inv-sort-arrow"
                    :class="{ active: props.positionSortKey === 'contributed' }"
                    aria-hidden="true"
                    >{{ sortArrow("contributed") }}</span
                  >
                </button>
              </th>

              <th :aria-sort="props.positionAriaSort('value')">
                <button
                  type="button"
                  class="inv-sort-btn fund-sort-button"
                  data-sort-key="value"
                  :aria-label="
                    props.positionSortAria('value', t('funds.positions.value'))
                  "
                  @click="emit('sort', 'value')"
                >
                  <span>{{ t("funds.positions.value") }}</span>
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
                    :aria-label="props.positionSortAria('pnl', 'P&L')"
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
                        t('funds.positions.return'),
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
                  active: props.selectedFund === position.instrument_id,
                  'is-highlighted': isRowHighlighted(position),
                }"
                @click="toggleFund(position.instrument_id)"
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
                          props.selectedFund === position.instrument_id
                        "
                        :aria-controls="
                          props.fundDetailId(position.instrument_id)
                        "
                        :aria-label="
                          t(
                            props.selectedFund === position.instrument_id
                              ? 'funds.positions.collapseChartAria'
                              : 'funds.positions.expandChartAria',
                            { asset: position.name },
                          )
                        "
                        @click.stop="toggleFund(position.instrument_id)"
                        @keydown.enter.prevent.stop="
                          toggleFund(position.instrument_id)
                        "
                        @keydown.space.prevent.stop="
                          toggleFund(position.instrument_id)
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
                        <template v-if="position.asset_class">
                          · {{ position.asset_class }}
                        </template>
                        <template v-if="position.subtype">
                          · {{ position.subtype }}
                        </template>
                      </small>
                    </div>
                  </div>
                </td>

                <td>
                  <div class="inv-cell-stack">
                    <strong>{{
                      props.formatQuantity(position.quantity, 4)
                    }}</strong>
                    <small>
                      {{
                        t("shared.investmentNext.positions.avgShort", {
                          price: props.formatMoney(position.average_price),
                        })
                      }}
                    </small>
                  </div>
                </td>

                <td>
                  <div class="inv-cell-stack">
                    <strong>{{
                      position.current_price == null
                        ? t("funds.positions.pending")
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
                        positive: (position.return_percent ?? 0) > 0,
                        negative: (position.return_percent ?? 0) < 0,
                      }"
                    >
                      {{
                        position.return_percent == null
                          ? "—"
                          : props.formatPercentage(position.return_percent)
                      }}
                    </small>
                  </div>
                </td>

                <td>
                  <button
                    type="button"
                    class="inv-edit-btn fund-edit-icon-button"
                    :aria-label="t('funds.positions.editAria')"
                    @click.stop="emit('edit-fund', position)"
                    @keydown.stop
                  >
                    {{ t("shared.investmentNext.positions.edit") }}
                  </button>
                </td>
              </tr>

              <tr
                v-if="props.selectedFund === position.instrument_id"
                class="inv-detail-row fund-inline-detail-row"
              >
                <td colspan="7">
                  <div
                    :id="props.fundDetailId(position.instrument_id)"
                    class="fund-inline-price-panel inv-drawer"
                    role="region"
                    :aria-label="
                      t('funds.positions.priceDetailAria', {
                        fund: position.name,
                      })
                    "
                  >
                    <div class="inv-drawer-head">
                      <div class="inv-drawer-meta">
                        <span class="inv-drawer-range-tag">{{
                          props.fundChartRangeLabel
                        }}</span>
                        <div class="inv-drawer-legend fund-chart-legend">
                          <span
                            ><i class="leg-line" aria-hidden="true" />{{
                              t("funds.priceChart.price")
                            }}</span
                          >
                          <span
                            ><i class="leg-dash" aria-hidden="true" />{{
                              t("funds.priceChart.averagePrice")
                            }}</span
                          >
                          <span
                            ><i class="leg-dot buy" aria-hidden="true" />{{
                              t("funds.priceChart.contributionEntry")
                            }}</span
                          >
                          <span
                            ><i class="leg-dot sell" aria-hidden="true" />{{
                              t("funds.priceChart.redemptionExit")
                            }}</span
                          >
                        </div>
                      </div>
                      <div class="inv-drawer-controls">
                        <div
                          class="inv-segmented fund-range-control"
                          role="group"
                          :aria-label="t('funds.priceChart.rangeAria')"
                        >
                          <button
                            v-for="item in props.ranges"
                            :key="item.key"
                            type="button"
                            :class="{ active: props.fundRange === item.key }"
                            :aria-pressed="props.fundRange === item.key"
                            @click="emit('select-range', item.key)"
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
                          props.fundChartLoading &&
                          props.fundChartPoints.length > 0,
                      }"
                      :aria-busy="props.fundChartLoading ? 'true' : undefined"
                    >
                      <div
                        v-if="
                          props.fundChartLoading &&
                          !props.fundChartPoints.length
                        "
                        class="inv-chart-state fund-chart-state"
                      >
                        {{ t("funds.priceChart.loading") }}
                      </div>
                      <div
                        v-else-if="
                          props.fundChartError && !props.fundChartPoints.length
                        "
                        class="inv-chart-state fund-chart-state error-state"
                        role="alert"
                      >
                        <strong>{{ t("funds.priceChart.unavailable") }}</strong>
                        <p>{{ props.fundChartError }}</p>
                        <button type="button" @click="emit('retry-chart')">
                          {{ t("funds.actions.retry") }}
                        </button>
                      </div>
                      <div
                        v-else-if="props.fundChartPoints.length"
                        class="inv-chart-live"
                      >
                        <FundPriceChart
                          :points="props.fundChartPoints"
                          :orders="props.selectedFundOrders"
                          :average-price="
                            props.selectedFundPosition?.average_price ?? null
                          "
                        />
                        <span
                          v-if="props.fundChartLoading"
                          class="inv-chart-refresh-pill"
                          role="status"
                          aria-live="polite"
                        >
                          {{ t("funds.priceChart.loading") }}
                        </span>
                      </div>
                      <div v-else class="inv-chart-state">
                        {{ t("funds.priceChart.noHistory") }}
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
        <strong>{{ t("funds.assets.emptyTitle") }}</strong>
        <p>{{ t("funds.assets.emptyDescription") }}</p>
      </div>
    </div>
  </article>
</template>

<style scoped>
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

.inv-dual-sort {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  gap: 5px;
}

.fund-chart-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 14px;
  font-size: 11px;
  color: var(--fz-muted);
}

.fund-chart-legend span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.fund-chart-legend .line {
  width: 12px;
  height: 2px;
  display: inline-block;
  border-radius: 2px;
}

.fund-chart-legend .line.price {
  background: var(--fz-accent);
}

.fund-chart-legend .line.average {
  border-top: 1.5px dashed var(--fz-muted);
  background: transparent;
}

.fund-chart-legend .marker {
  width: 7px;
  height: 7px;
  display: inline-block;
  border-radius: 50%;
}

.fund-chart-legend .marker.buy {
  background: var(--inv-positive, var(--fz-accent));
}

.fund-chart-legend .marker.sell {
  background: var(--fz-negative);
}
</style>
