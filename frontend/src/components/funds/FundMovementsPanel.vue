<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import InvestmentCollapseButton from "../investments/InvestmentCollapseButton.vue";
import InvestmentMovementActions from "../investments/InvestmentMovementActions.vue";
import type { FundOrder, FundPosition } from "../../types/api";

export interface FundMovementsPanelProps {
  orders: FundOrder[];
  positions: FundPosition[];
  selectedAccountLabel: string;
  accountKey: string;
  formatMoney: (value: number) => string;
  formatQuantity: (value: number, maximumFractionDigits: number) => string;
  displayDate: (value: string) => string;
  positionIdentity: (position: FundPosition) => string;
  embedded?: boolean;
}

const props = defineProps<FundMovementsPanelProps>();
const emit = defineEmits<{
  add: [];
  edit: [order: FundOrder];
  delete: [order: FundOrder];
}>();
const { t, n, locale } = useI18n();

const movementFund = ref("all");
const movementType = ref("all");
const movementStart = ref("");
const movementEnd = ref("");
const movementPage = ref(1);
const movementDraftStart = ref("");
const movementDraftEnd = ref("");
const collapsed = ref(
  localStorage.getItem("finanzr-funds-movements-collapsed") === "true",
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
      (item) =>
        movementFund.value === "all" || item.isin === movementFund.value,
    )
    .filter(
      (item) =>
        movementType.value === "all" ||
        operationGroup(item) === movementType.value,
    )
    .filter(
      (item) => !movementStart.value || item.trade_date >= movementStart.value,
    )
    .filter(
      (item) => !movementEnd.value || item.trade_date <= movementEnd.value,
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
    ? `${props.displayDate(movementStart.value)} → ${props.displayDate(movementEnd.value)}`
    : t("funds.movements.allHistory"),
);

watch([movementFund, movementType, movementStart, movementEnd], () => {
  movementPage.value = 1;
});
watch(
  () => props.accountKey,
  () => {
    movementStart.value = "";
    movementEnd.value = "";
    movementPage.value = 1;
  },
);
watch(
  () => props.orders,
  (orders) => {
    if (!movementStart.value && orders.length) {
      const dates = orders.map((item) => item.trade_date).sort();
      movementStart.value = dates[0];
      movementEnd.value = dates.at(-1) ?? dates[0];
    }
  },
  { immediate: true },
);

function toggleCollapsed() {
  collapsed.value = !collapsed.value;
  localStorage.setItem(
    "finanzr-funds-movements-collapsed",
    String(collapsed.value),
  );
}

function operationGroup(item: FundOrder) {
  return ["buy", "transfer_in"].includes(item.operation_type) ? "in" : "out";
}

function operationLabel(item: FundOrder) {
  const operation = item.provider_operation_type || item.operation_type;
  return (
    {
      buy: t("funds.movements.contribution"),
      SUSCRIPCION: t("funds.movements.contribution"),
      transfer_in: t("funds.movements.transferIn"),
      "SUSCR.POR TRASPASO I": t("funds.movements.transferIn"),
      transfer_out: t("funds.movements.transferOut"),
      "REEMB.POR TRASPASO I": t("funds.movements.transferOut"),
      sell: t("funds.movements.redemption"),
      REEMBOLSO: t("funds.movements.redemption"),
      Compra: t("funds.movements.contribution"),
      Venta: t("funds.movements.redemption"),
    }[operation] ?? operation
  );
}

function originalMoney(value: number, currency?: string) {
  return n(value, {
    style: "currency",
    currency: currency || "EUR",
    maximumFractionDigits: 2,
  });
}

function baseUnitPrice(item: FundOrder) {
  return item.base_unit_price ?? item.unit_price;
}

function baseAmount(item: FundOrder) {
  return item.base_net_amount ?? item.net_amount;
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
            {{ t("funds.movements.title") }}
          </h2>
          <span class="inv-mov-meta">
            {{
              t(
                filteredOrders.length === 1
                  ? "funds.movements.operation"
                  : "funds.movements.operations",
                { count: filteredOrders.length },
              )
            }}
            · {{ movementRangeLabel }}
          </span>
        </div>

        <div class="inv-mov-actions-wrap">
          <div v-show="!isCollapsed" class="inv-mov-filters movement-filters">
            <button type="button" class="add-movement" @click="emit('add')">
              + {{ t("funds.movements.add") }}
            </button>
            <select
              v-model="movementFund"
              :aria-label="t('funds.movements.filterFundAria')"
            >
              <option value="all">{{ t("funds.movements.allFunds") }}</option>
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
              :aria-label="t('funds.movements.filterTypeAria')"
            >
              <option value="all">
                {{ t("funds.movements.allMovements") }}
              </option>
              <option value="in">{{ t("funds.movements.entries") }}</option>
              <option value="out">{{ t("funds.movements.exits") }}</option>
            </select>
            <button type="button" @click="openMovementCalendar">
              {{ movementRangeLabel }}
            </button>
          </div>
          <InvestmentCollapseButton
            v-if="!props.embedded"
            :collapsed="collapsed"
            controls="fund-movements-content"
            :label="
              t(
                collapsed
                  ? 'funds.movements.expandAria'
                  : 'funds.movements.collapseAria',
              )
            "
            @toggle="toggleCollapsed"
          />
        </div>
      </header>

      <div v-show="!isCollapsed" id="fund-movements-content">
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
                <th>{{ t("funds.movements.date") }}</th>
                <th>
                  {{ t("shared.investmentNext.movements.assetAccountCol") }}
                </th>
                <th class="is-right">
                  {{ t("shared.investmentNext.movements.executionCol") }}
                </th>
                <th class="is-right">{{ t("funds.movements.amount") }}</th>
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
                    <strong>{{
                      props.formatQuantity(order.quantity, 5)
                    }}</strong>
                    <small>
                      × {{ props.formatMoney(baseUnitPrice(order)) }}
                      <template
                        v-if="order.currency && order.currency !== 'EUR'"
                      >
                        ({{ originalMoney(order.unit_price, order.currency) }})
                      </template>
                    </small>
                  </div>
                </td>
                <td class="is-right">
                  <div class="inv-cell-stack">
                    <strong>{{ props.formatMoney(baseAmount(order)) }}</strong>
                    <small v-if="order.currency && order.currency !== 'EUR'">
                      {{
                        t("shared.investmentNext.movements.originalShort", {
                          amount: originalMoney(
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
                    :edit-label="t('funds.movements.edit')"
                    :delete-label="t('funds.movements.delete')"
                    @edit="emit('edit', order)"
                    @delete="emit('delete', order)"
                  />
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-else class="inv-empty-box fund-empty-compact">
          <strong>{{ t("funds.movements.noResults") }}</strong>
        </div>

        <nav
          v-if="filteredOrders.length && movementPages > 1"
          class="inv-mov-pagination movement-pagination"
          :aria-label="t('funds.movements.paginationAria')"
        >
          <span>{{
            t("funds.movements.page", {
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
              {{ t("funds.movements.previous") }}
            </button>
            <button
              type="button"
              :disabled="movementPage === movementPages"
              @click="movementPage++"
            >
              {{ t("funds.movements.next") }}
            </button>
          </div>
        </nav>
      </div>
    </article>

    <dialog
      ref="movementCalendarDialog"
      class="inv-dialog fund-dialog"
      aria-labelledby="movement-calendar-title"
      @cancel.prevent="closeMovementCalendar"
    >
      <form @submit.prevent="applyMovementRange">
        <header>
          <p>{{ t("funds.movements.filterSection") }}</p>
          <h2 id="movement-calendar-title">
            {{ t("funds.calendar.selectDates") }}
          </h2>
        </header>
        <div class="inv-dialog-fields inv-dialog-fields--dates">
          <label>
            <span>{{ t("funds.calendar.from") }}</span>
            <input
              v-model="movementDraftStart"
              type="date"
              :max="movementDraftEnd"
              required
            />
          </label>
          <span aria-hidden="true">→</span>
          <label>
            <span>{{ t("funds.calendar.to") }}</span>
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
            {{ t("funds.actions.cancel") }}
          </button>
          <button class="primary" type="submit" :disabled="!movementRangeValid">
            {{ t("funds.calendar.applyFilter") }}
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
