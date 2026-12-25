<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import InvestmentCollapseButton from "../investments/InvestmentCollapseButton.vue";
import InvestmentMovementActions from "../investments/InvestmentMovementActions.vue";
import type { StockOrder, StockPosition } from "../../types/api";

export interface StockMovementsPanelProps {
  orders: StockOrder[];
  positions: StockPosition[];
  selectedAccountLabel: string;
  accountKey: string;
  baseCurrency: string;
  formatMoney: (value: number) => string;
  formatQuantity: (value: number) => string;
  displayDate: (value: string) => string;
  positionIdentity: (position: StockPosition) => string;
  embedded?: boolean;
}

const props = defineProps<StockMovementsPanelProps>();
const emit = defineEmits<{
  add: [];
  edit: [order: StockOrder];
  delete: [order: StockOrder];
}>();
const { t, n, locale } = useI18n();

const movementIsin = ref("all");
const movementType = ref("all");
const movementStart = ref("");
const movementEnd = ref("");
const movementDraftStart = ref("");
const movementDraftEnd = ref("");
const movementPage = ref(1);
const collapsed = ref(
  localStorage.getItem("finanzr-stocks-movements-collapsed") === "true",
);
const movementCalendarDialog = ref<HTMLDialogElement>();
const movementPageSize = 15;

const isCollapsed = computed(() => !props.embedded && collapsed.value);

const movementRangeValid = computed(() =>
  Boolean(
    movementDraftStart.value &&
    movementDraftEnd.value &&
    Date.parse(movementDraftStart.value) <= Date.parse(movementDraftEnd.value),
  ),
);
const filteredOrders = computed(() =>
  [...props.orders]
    .filter(
      (order) =>
        movementIsin.value === "all" || order.isin === movementIsin.value,
    )
    .filter(
      (order) =>
        movementType.value === "all" ||
        operationGroup(order) === movementType.value,
    )
    .filter(
      (order) =>
        !movementStart.value || order.trade_date >= movementStart.value,
    )
    .filter(
      (order) => !movementEnd.value || order.trade_date <= movementEnd.value,
    )
    .sort((a, b) => b.trade_date.localeCompare(a.trade_date, locale.value)),
);
const movementPages = computed(() =>
  Math.max(1, Math.ceil(filteredOrders.value.length / movementPageSize)),
);
const displayedOrders = computed(() =>
  filteredOrders.value.slice(
    (movementPage.value - 1) * movementPageSize,
    movementPage.value * movementPageSize,
  ),
);
const movementRangeLabel = computed(() =>
  movementStart.value && movementEnd.value
    ? props.displayDate(movementStart.value) +
      " → " +
      props.displayDate(movementEnd.value)
    : t("stocks.movements.allHistory"),
);

watch([movementIsin, movementType, movementStart, movementEnd], () => {
  movementPage.value = 1;
});
watch(
  () => props.accountKey,
  () => {
    movementIsin.value = "all";
    movementType.value = "all";
    movementStart.value = "";
    movementEnd.value = "";
    movementPage.value = 1;
  },
);
watch(
  () => props.orders,
  (orders) => {
    if (!movementStart.value && orders.length) {
      const dates = orders.map((order) => order.trade_date).sort();
      movementStart.value = dates[0];
      movementEnd.value = dates.at(-1) ?? dates[0];
    }
  },
  { immediate: true },
);

function toggleCollapsed() {
  collapsed.value = !collapsed.value;
  localStorage.setItem(
    "finanzr-stocks-movements-collapsed",
    String(collapsed.value),
  );
}

function operationGroup(order: StockOrder) {
  return order.operation_type === "buy" ? "in" : "out";
}

function operationLabel(order: StockOrder) {
  return order.operation_type === "buy"
    ? t("stocks.movements.buy")
    : t("stocks.movements.sell");
}

function originalMoney(value: number, currency?: string) {
  return n(value, {
    style: "currency",
    currency: currency || "EUR",
    maximumFractionDigits: 2,
  });
}

function hasOriginalCurrency(order: StockOrder) {
  return Boolean(order.currency && order.currency !== props.baseCurrency);
}

function basePrice(order: StockOrder) {
  return order.base_unit_price ?? order.unit_price;
}

function baseAmount(order: StockOrder) {
  return order.base_net_amount ?? order.net_amount;
}

function baseFee(order: StockOrder) {
  return order.base_fee ?? order.fee;
}

function openMovementCalendar() {
  movementDraftStart.value = movementStart.value;
  movementDraftEnd.value = movementEnd.value;
  movementCalendarDialog.value?.showModal();
}

function applyMovementRange() {
  if (!movementRangeValid.value) return;
  movementStart.value = movementDraftStart.value;
  movementEnd.value = movementDraftEnd.value;
  movementCalendarDialog.value?.close();
}

function closeMovementCalendar() {
  movementCalendarDialog.value?.close();
}
</script>

<template>
  <div class="movement-panel-host">
    <article
      class="movements-panel"
      :class="{ 'is-embedded': props.embedded, collapsed: isCollapsed }"
    >
      <header class="inv-mov-toolbar">
        <div class="inv-mov-head-copy">
          <h2 v-if="!props.embedded" class="inv-mov-title">
            {{ t("stocks.movements.title") }}
          </h2>
          <span class="inv-mov-meta">
            {{
              t(
                filteredOrders.length === 1
                  ? "stocks.movements.operation"
                  : "stocks.movements.operations",
                { count: filteredOrders.length },
              )
            }}
            · {{ movementRangeLabel }}
          </span>
        </div>

        <div class="inv-mov-actions-wrap">
          <div v-show="!isCollapsed" class="inv-mov-filters movement-filters">
            <button type="button" class="add-movement" @click="emit('add')">
              + {{ t("stocks.movements.add") }}
            </button>
            <select
              v-model="movementIsin"
              :aria-label="t('stocks.movements.assetFilterAria')"
            >
              <option value="all">{{ t("stocks.movements.allAssets") }}</option>
              <option
                v-for="position in props.positions"
                :key="position.instrument_id"
                :value="props.positionIdentity(position)"
              >
                {{ position.name }}
              </option>
            </select>
            <select
              v-model="movementType"
              :aria-label="t('stocks.movements.filterTypeAria')"
            >
              <option value="all">
                {{ t("stocks.movements.allMovements") }}
              </option>
              <option value="in">{{ t("stocks.movements.entries") }}</option>
              <option value="out">{{ t("stocks.movements.exits") }}</option>
            </select>
            <button
              type="button"
              :aria-label="t('stocks.movements.dateFilterAria')"
              @click="openMovementCalendar"
            >
              {{ movementRangeLabel }}
            </button>
          </div>
          <InvestmentCollapseButton
            v-if="!props.embedded"
            :collapsed="collapsed"
            controls="stock-movements-content"
            :label="
              t(
                collapsed
                  ? 'stocks.movements.expandAria'
                  : 'stocks.movements.collapseAria',
              )
            "
            @toggle="toggleCollapsed"
          />
        </div>
      </header>

      <div v-show="!isCollapsed" id="stock-movements-content">
        <div v-if="filteredOrders.length" class="inv-table-wrap">
          <table class="inv-mov-table movement-table">
            <colgroup>
              <col class="inv-mov-col-date" />
              <col class="inv-mov-col-asset" />
              <col class="inv-mov-col-exec" />
              <col class="inv-mov-col-amount" />
              <col class="inv-mov-col-actions" />
            </colgroup>
            <thead>
              <tr>
                <th>{{ t("stocks.movements.date") }}</th>
                <th>
                  {{ t("shared.investmentNext.movements.assetAccountCol") }}
                </th>
                <th class="is-right">
                  {{ t("shared.investmentNext.movements.executionCol") }}
                </th>
                <th class="is-right">{{ t("stocks.movements.amount") }}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              <tr v-for="order in displayedOrders" :key="order.id">
                <td>
                  <div class="inv-mov-date-stack">
                    <strong>{{ props.displayDate(order.trade_date) }}</strong>
                    <span
                      class="inv-op-pill operation-pill"
                      :class="operationGroup(order)"
                    >
                      {{ operationLabel(order) }}
                      <template v-if="order.is_saveback">
                        · {{ t("stocks.movements.cashback") }}
                      </template>
                    </span>
                  </div>
                </td>
                <td>
                  <div class="inv-mov-asset-stack">
                    <strong>{{ order.asset_name }}</strong>
                    <small>
                      {{ order.account_name ?? props.selectedAccountLabel }}
                      <template v-if="order.isin"> · {{ order.isin }}</template>
                    </small>
                  </div>
                </td>
                <td class="is-right">
                  <div class="inv-cell-stack">
                    <strong>{{ props.formatQuantity(order.quantity) }}</strong>
                    <small>
                      × {{ props.formatMoney(basePrice(order)) }}
                      <template v-if="hasOriginalCurrency(order)">
                        ({{
                          t("stocks.movements.originalValue", {
                            value: originalMoney(
                              order.unit_price,
                              order.currency,
                            ),
                          })
                        }})
                      </template>
                    </small>
                  </div>
                </td>
                <td class="is-right">
                  <div class="inv-cell-stack">
                    <strong>{{ props.formatMoney(baseAmount(order)) }}</strong>
                    <small v-if="baseFee(order) > 0">
                      {{
                        t("shared.investmentNext.movements.feeShort", {
                          amount: props.formatMoney(baseFee(order)),
                        })
                      }}
                      <template v-if="hasOriginalCurrency(order)">
                        ·
                        {{
                          t("stocks.movements.originalFee", {
                            value: originalMoney(order.fee, order.currency),
                          })
                        }}
                      </template>
                    </small>
                    <small v-else-if="hasOriginalCurrency(order)">
                      {{
                        t("stocks.movements.originalValue", {
                          value: originalMoney(
                            order.net_amount,
                            order.currency,
                          ),
                        })
                      }}
                    </small>
                  </div>
                </td>
                <td class="is-right">
                  <InvestmentMovementActions
                    :edit-label="
                      t('stocks.movements.editAria', {
                        asset: order.asset_name,
                      })
                    "
                    :delete-label="
                      t('stocks.movements.deleteAria', {
                        asset: order.asset_name,
                      })
                    "
                    @edit="emit('edit', order)"
                    @delete="emit('delete', order)"
                  />
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-else class="inv-empty-box fund-empty-compact">
          <strong>{{ t("stocks.movements.noResults") }}</strong>
        </div>

        <nav
          v-if="filteredOrders.length && movementPages > 1"
          class="inv-mov-pagination movement-pagination"
          :aria-label="t('stocks.movements.paginationAria')"
        >
          <span>{{
            t("stocks.movements.page", {
              page: movementPage,
              pages: movementPages,
            })
          }}</span>
          <div class="inv-mov-pagination-controls">
            <button
              type="button"
              :disabled="movementPage === 1"
              @click="movementPage--"
            >
              {{ t("stocks.movements.previous") }}
            </button>
            <button
              type="button"
              :disabled="movementPage === movementPages"
              @click="movementPage++"
            >
              {{ t("stocks.movements.next") }}
            </button>
          </div>
        </nav>
      </div>
    </article>

    <dialog
      ref="movementCalendarDialog"
      class="inv-dialog stock-dialog stock-movement-dialog"
      aria-labelledby="stocks-movement-calendar-title"
      @cancel.prevent="closeMovementCalendar"
    >
      <form @submit.prevent="applyMovementRange">
        <header>
          <p>{{ t("stocks.movements.title") }}</p>
          <h2 id="stocks-movement-calendar-title">
            {{ t("stocks.calendar.selectDates") }}
          </h2>
        </header>
        <div class="inv-dialog-fields inv-dialog-fields--dates">
          <label>
            <span>{{ t("stocks.calendar.from") }}</span>
            <input
              v-model="movementDraftStart"
              type="date"
              :max="movementDraftEnd"
              required
            />
          </label>
          <span aria-hidden="true">→</span>
          <label>
            <span>{{ t("stocks.calendar.to") }}</span>
            <input
              v-model="movementDraftEnd"
              type="date"
              :min="movementDraftStart"
              required
            />
          </label>
        </div>
        <footer>
          <button type="button" @click="closeMovementCalendar">
            {{ t("stocks.calendar.cancel") }}
          </button>
          <button class="primary" type="submit" :disabled="!movementRangeValid">
            {{ t("stocks.calendar.applyPeriod") }}
          </button>
        </footer>
      </form>
    </dialog>
  </div>
</template>

<style scoped>
.movement-panel-host {
  display: contents;
}

.movements-panel:not(.is-embedded) {
  margin-top: 18px;
  padding: 24px;
  border: 1px solid var(--fz-line);
  border-radius: 16px;
  background: var(--fz-surface);
}

.inv-mov-head-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.inv-mov-title {
  margin: 0;
  font-size: 15px;
  font-weight: 650;
}

.inv-mov-actions-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
</style>
