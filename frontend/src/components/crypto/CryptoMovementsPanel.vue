<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import InvestmentCollapseButton from "../investments/InvestmentCollapseButton.vue";
import InvestmentMovementActions from "../investments/InvestmentMovementActions.vue";
import type { CryptoInstrument, CryptoOrder } from "../../types/api";
import { instrumentIdentity, instrumentName } from "../../domain/instruments";

export interface CryptoMovementsPanelProps {
  orders: CryptoOrder[];
  instruments: CryptoInstrument[];
  selectedAccountLabel: string;
  baseCurrency: string;
  formatMoney: (value: number) => string;
  formatQuantity: (value: number) => string;
  displayDate: (value: string) => string;
  basePrice: (order: CryptoOrder) => number;
  baseAmount: (order: CryptoOrder) => number;
  baseFee: (order: CryptoOrder) => number;
  embedded?: boolean;
}

const props = defineProps<CryptoMovementsPanelProps>();
const emit = defineEmits<{
  add: [];
  edit: [order: CryptoOrder];
  delete: [order: CryptoOrder];
}>();
const { t, n } = useI18n();

const movementSymbol = ref("all");
const movementType = ref("all");
const movementStart = ref("");
const movementEnd = ref("");
const movementDraftStart = ref("");
const movementDraftEnd = ref("");
const movementPage = ref(1);
const movementCalendarDialog = ref<HTMLDialogElement>();
const movementPageSize = 15;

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
  readStorageItem("finanzr-crypto-movements-collapsed") === "true",
);

const isCollapsed = computed(() => !props.embedded && collapsed.value);

const movementSymbols = computed(() => {
  const names = new Map(
    props.instruments.map((item) => [
      instrumentIdentity(item),
      instrumentName(item),
    ]),
  );
  props.orders.forEach((item) => {
    names.set(
      item.symbol,
      item.asset_name || names.get(item.symbol) || item.symbol,
    );
  });
  return [...names.entries()]
    .filter(([symbol]) => props.orders.some((item) => item.symbol === symbol))
    .map(([symbol, name]) => ({ symbol, name }))
    .sort((a, b) => a.symbol.localeCompare(b.symbol));
});

const movementRangeValid = computed(() =>
  Boolean(
    movementDraftStart.value &&
    movementDraftEnd.value &&
    Date.parse(movementDraftStart.value) <= Date.parse(movementDraftEnd.value),
  ),
);
const filteredMovements = computed(() =>
  [...props.orders]
    .filter(
      (item) =>
        movementSymbol.value === "all" || item.symbol === movementSymbol.value,
    )
    .filter(
      (item) =>
        movementType.value === "all" ||
        operationGroup(item) === movementType.value,
    )
    .filter(
      (item) =>
        !movementStart.value ||
        item.trade_date.slice(0, 10) >= movementStart.value,
    )
    .filter(
      (item) =>
        !movementEnd.value || item.trade_date.slice(0, 10) <= movementEnd.value,
    )
    .sort(
      (a, b) =>
        b.trade_date.localeCompare(a.trade_date) ||
        String(b.id).localeCompare(String(a.id)),
    ),
);
const movementPages = computed(() =>
  Math.max(1, Math.ceil(filteredMovements.value.length / movementPageSize)),
);
const displayedMovements = computed(() =>
  filteredMovements.value.slice(
    (movementPage.value - 1) * movementPageSize,
    movementPage.value * movementPageSize,
  ),
);
const movementRangeLabel = computed(() =>
  movementStart.value && movementEnd.value
    ? props.displayDate(movementStart.value) +
      " → " +
      props.displayDate(movementEnd.value)
    : t("crypto.movements.allDates"),
);

watch([movementSymbol, movementType, movementStart, movementEnd], () => {
  movementPage.value = 1;
});
watch(movementPages, (pages) => {
  if (movementPage.value > pages) movementPage.value = pages;
});
function initializeMovementRange() {
  if (!props.orders.length || (movementStart.value && movementEnd.value))
    return;
  const dates = props.orders.map((item) => item.trade_date.slice(0, 10)).sort();
  movementStart.value = dates[0];
  movementEnd.value = dates.at(-1) ?? dates[0];
  movementDraftStart.value = movementStart.value;
  movementDraftEnd.value = movementEnd.value;
}
watch(
  () => props.orders,
  () => {
    initializeMovementRange();
  },
  { immediate: true },
);

function resetForAccount(resetType = true) {
  movementSymbol.value = "all";
  movementStart.value = "";
  movementEnd.value = "";
  movementDraftStart.value = "";
  movementDraftEnd.value = "";
  movementPage.value = 1;
  if (resetType) movementType.value = "all";
}

function resetPage() {
  movementPage.value = 1;
}

defineExpose({ resetForAccount, resetPage, initializeMovementRange });

function toggleCollapsed() {
  collapsed.value = !collapsed.value;
  writeStorageItem(
    "finanzr-crypto-movements-collapsed",
    String(collapsed.value),
  );
}

function operationGroup(order: CryptoOrder) {
  return order.operation_type === "buy" ? "in" : "out";
}

function movementLabel(order: CryptoOrder) {
  if (order.operation_type === "buy") return t("crypto.movements.buy");
  if (order.operation_type === "sell") return t("crypto.movements.sell");
  return order.provider_operation_type || order.operation_type;
}

function originalMoney(value: number, currency?: string) {
  return n(value, {
    style: "currency",
    currency: currency || "EUR",
    maximumFractionDigits: 2,
  });
}

function hasOriginalCurrency(order: CryptoOrder) {
  return Boolean(order.currency && order.currency !== props.baseCurrency);
}

function openMovementCalendar() {
  movementDraftStart.value = movementStart.value;
  movementDraftEnd.value = movementEnd.value;
  movementCalendarDialog.value?.showModal();
}

function closeMovementCalendar() {
  movementCalendarDialog.value?.close();
}

function applyMovementRange() {
  if (!movementRangeValid.value) return;
  movementStart.value = movementDraftStart.value;
  movementEnd.value = movementDraftEnd.value;
  closeMovementCalendar();
}
</script>

<template>
  <div class="movement-panel-host">
    <article
      class="movements-panel crypto-movements-panel"
      :class="{ 'is-embedded': props.embedded, collapsed: isCollapsed }"
    >
      <header class="inv-mov-toolbar">
        <div class="inv-mov-head-copy">
          <h2 v-if="!props.embedded" class="inv-mov-title">
            {{ t("crypto.movements.title") }}
          </h2>
          <span class="inv-mov-meta">
            {{
              t(
                filteredMovements.length === 1
                  ? "crypto.movements.operation"
                  : "crypto.movements.operations",
                { count: filteredMovements.length },
              )
            }}
            · {{ movementRangeLabel }}
          </span>
        </div>

        <div class="inv-mov-actions-wrap">
          <div v-show="!isCollapsed" class="inv-mov-filters movement-filters">
            <button type="button" class="add-movement" @click="emit('add')">
              + {{ t("crypto.movements.add") }}
            </button>
            <select
              v-model="movementSymbol"
              :aria-label="t('crypto.movements.currencyFilterAria')"
            >
              <option value="all">
                {{ t("crypto.movements.allCurrencies") }}
              </option>
              <option
                v-for="item in movementSymbols"
                :key="item.symbol"
                :value="item.symbol"
              >
                {{ item.symbol }} · {{ item.name }}
              </option>
            </select>
            <select
              v-model="movementType"
              :aria-label="t('crypto.movements.filterTypeAria')"
            >
              <option value="all">
                {{ t("crypto.movements.allMovements") }}
              </option>
              <option value="in">{{ t("crypto.movements.entries") }}</option>
              <option value="out">{{ t("crypto.movements.exits") }}</option>
            </select>
            <button
              type="button"
              :aria-label="t('crypto.movements.dateFilterAria')"
              @click="openMovementCalendar"
            >
              {{ movementRangeLabel }}
            </button>
          </div>
          <InvestmentCollapseButton
            v-if="!props.embedded"
            :collapsed="collapsed"
            controls="crypto-movements-content"
            :label="
              t(
                collapsed
                  ? 'crypto.movements.expandAria'
                  : 'crypto.movements.collapseAria',
              )
            "
            @toggle="toggleCollapsed"
          />
        </div>
      </header>

      <div v-show="!isCollapsed" id="crypto-movements-content">
        <div v-if="filteredMovements.length" class="inv-table-wrap">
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
                <th>{{ t("crypto.movements.date") }}</th>
                <th>
                  {{ t("shared.investmentNext.movements.assetAccountCol") }}
                </th>
                <th class="is-right">
                  {{ t("shared.investmentNext.movements.executionCol") }}
                </th>
                <th class="is-right">{{ t("crypto.movements.amount") }}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="item in displayedMovements"
                :key="item.id"
                :data-testid="'movement-' + item.id"
              >
                <td>
                  <div class="inv-mov-date-stack">
                    <strong>{{ props.displayDate(item.trade_date) }}</strong>
                    <span
                      class="inv-op-pill operation-pill"
                      :class="operationGroup(item)"
                    >
                      {{ movementLabel(item) }}
                    </span>
                  </div>
                </td>
                <td>
                  <div class="inv-mov-asset-stack">
                    <strong>{{ item.asset_name }}</strong>
                    <small>
                      {{ item.account_name || props.selectedAccountLabel }}
                      <template v-if="item.symbol">
                        · {{ item.symbol }}</template
                      >
                    </small>
                  </div>
                </td>
                <td class="is-right">
                  <div class="inv-cell-stack">
                    <strong>{{ props.formatQuantity(item.quantity) }}</strong>
                    <small>
                      × {{ props.formatMoney(props.basePrice(item)) }}
                      <template v-if="hasOriginalCurrency(item)">
                        ({{ originalMoney(item.unit_price, item.currency) }})
                      </template>
                    </small>
                  </div>
                </td>
                <td class="is-right">
                  <div class="inv-cell-stack">
                    <strong>{{
                      props.formatMoney(props.baseAmount(item))
                    }}</strong>
                    <small v-if="props.baseFee(item) > 0">
                      {{
                        t("shared.investmentNext.movements.feeShort", {
                          amount: props.formatMoney(props.baseFee(item)),
                        })
                      }}
                      <template v-if="hasOriginalCurrency(item)">
                        · {{ originalMoney(item.fee, item.currency) }}
                      </template>
                    </small>
                    <small v-else-if="hasOriginalCurrency(item)">
                      {{ originalMoney(item.net_amount, item.currency) }}
                    </small>
                  </div>
                </td>
                <td class="is-right">
                  <InvestmentMovementActions
                    :edit-label="t('crypto.movements.edit')"
                    :delete-label="t('crypto.movements.delete')"
                    @edit="emit('edit', item)"
                    @delete="emit('delete', item)"
                  />
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-else class="inv-empty-box fund-empty-compact">
          <strong>{{ t("crypto.movements.noResults") }}</strong>
        </div>

        <nav
          v-if="filteredMovements.length && movementPages > 1"
          class="inv-mov-pagination movement-pagination"
          :aria-label="t('crypto.movements.paginationAria')"
        >
          <span>{{
            t("crypto.movements.page", {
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
              {{ t("crypto.movements.previous") }}
            </button>
            <button
              type="button"
              :disabled="movementPage === movementPages"
              @click="movementPage++"
            >
              {{ t("crypto.movements.next") }}
            </button>
          </div>
        </nav>
      </div>
    </article>

    <dialog
      ref="movementCalendarDialog"
      class="inv-dialog calendar-dialog"
      aria-labelledby="movement-calendar-title"
      @cancel.prevent="closeMovementCalendar"
    >
      <form @submit.prevent="applyMovementRange">
        <header>
          <p>{{ t("crypto.movements.title") }}</p>
          <h2 id="movement-calendar-title">
            {{ t("crypto.calendar.selectDates") }}
          </h2>
        </header>
        <div class="inv-dialog-fields inv-dialog-fields--dates calendar-fields">
          <label>
            <span>{{ t("crypto.calendar.from") }}</span>
            <input
              v-model="movementDraftStart"
              type="date"
              :max="movementDraftEnd"
              required
            />
          </label>
          <span aria-hidden="true">→</span>
          <label>
            <span>{{ t("crypto.calendar.to") }}</span>
            <input
              v-model="movementDraftEnd"
              type="date"
              :min="movementDraftStart"
              required
            />
          </label>
        </div>
        <footer class="calendar-dialog-actions">
          <button type="button" @click="closeMovementCalendar">
            {{ t("crypto.actions.cancel") }}
          </button>
          <button class="primary" type="submit" :disabled="!movementRangeValid">
            {{ t("crypto.calendar.applyPeriod") }}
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
