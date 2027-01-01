<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useI18n } from "vue-i18n";
import { primaryIdentifier } from "../../domain/instruments";
import type {
  InstrumentIdentifier,
  TradedAccount,
  TradedInstrument,
  TradedPrice,
  TradedSectionConfig,
  TradedSectionImporter,
  TradedTransaction,
  TransactionOperationType,
} from "../../types/api";

export type TradedEditorTarget =
  | { kind: "account"; item?: TradedAccount }
  | { kind: "instrument"; item?: TradedInstrument }
  | { kind: "transaction"; item?: TradedTransaction }
  | { kind: "price"; instrument: TradedInstrument; price?: TradedPrice }
  | { kind: "split"; instruments: TradedInstrument[] }
  | { kind: "delete"; title: string; description: string; path: string };

const props = defineProps<{
  target: TradedEditorTarget;
  sectionName?: string;
  config: TradedSectionConfig;
  accounts: TradedAccount[];
  instruments: TradedInstrument[];
  importers: TradedSectionImporter[];
  accountId: string;
  instrumentId: string;
  currency: string;
  busy: boolean;
  error: string;
}>();
const emit = defineEmits<{
  close: [];
  save: [payload: Record<string, unknown>];
  remove: [];
  "request-delete": [];
}>();
const { t } = useI18n();
const dialog = ref<HTMLDialogElement>();
onMounted(() => dialog.value?.showModal());

const target = props.target;
const account = target.kind === "account" ? target.item : undefined;
const instrument = target.kind === "instrument" ? target.item : undefined;
const transaction = target.kind === "transaction" ? target.item : undefined;
const accountId =
  transaction?.account_id ||
  (props.accounts.some((item) => item.id === props.accountId)
    ? props.accountId
    : props.accounts[0]?.id) ||
  "";

function instrumentsForAccount(selectedAccountId: string) {
  const selected = props.accounts.find((item) => item.id === selectedAccountId);
  const allowed = new Set(
    selected?.allowed_instrument_kinds ?? props.config.allowed_instrument_kinds,
  );
  return props.instruments.filter(
    (item) =>
      allowed.has(item.kind) ||
      (transaction &&
        transaction.account_id === selectedAccountId &&
        transaction.instrument_id === item.id),
  );
}

const initialAvailableInstruments = instrumentsForAccount(accountId);
const initialInstrumentId =
  transaction?.instrument_id ||
  (initialAvailableInstruments.some((item) => item.id === props.instrumentId)
    ? props.instrumentId
    : initialAvailableInstruments[0]?.id) ||
  "";
const initialInstrument = props.instruments.find(
  (item) => item.id === initialInstrumentId,
);

const initialKind =
  instrument?.kind ?? props.config.allowed_instrument_kinds[0];
const accountFields = reactive({
  name: account?.name ?? "",
  platform: account?.platform ?? "",
  subtype: account?.subtype ?? "",
  currency: account?.currency ?? props.currency,
  importer_slug: account?.importer_slug ?? "",
});
const assetFields = reactive({
  kind: initialKind,
  name: instrument?.name ?? "",
  identity: instrument?.isin || instrument?.symbol || "",
  ticker: instrument?.ticker ?? "",
  quote_currency: instrument?.quote_currency ?? props.currency,
  provider: instrument?.provider ?? "",
  asset_class: instrument?.asset_class ?? "",
  subtype: instrument?.subtype ?? "",
});
const today = new Date();
const localDate = new Date(today.getTime() - today.getTimezoneOffset() * 60_000)
  .toISOString()
  .slice(0, 10);
const initialTrade = {
  account_id: accountId,
  instrument_id: initialInstrumentId,
  trade_date: transaction?.trade_date ?? localDate,
  settlement_date: transaction?.settlement_date ?? "",
  operation_type:
    transaction?.operation_type ?? ("buy" as TransactionOperationType),
  quantity: transaction?.quantity ?? "",
  unit_price: String(transaction?.unit_price ?? ""),
  net_amount: String(transaction?.net_amount ?? ""),
  fee: String(transaction?.fee ?? "0"),
  currency:
    transaction?.currency ??
    initialInstrument?.quote_currency ??
    props.currency,
  is_saveback: transaction?.is_saveback ?? false,
};
const trade = reactive({ ...initialTrade });
const market = reactive({
  instrument_id:
    target.kind === "split" ? (target.instruments[0]?.id ?? "") : "",
  effective_date: localDate,
  ratio: "",
  close: target.kind === "price" ? String(target.price?.close ?? "") : "",
  currency:
    target.kind === "price"
      ? (target.price?.currency ?? target.instrument.quote_currency)
      : props.currency,
});

const selectedTradeAccount = computed(() =>
  props.accounts.find((item) => item.id === trade.account_id),
);
const availableTradeInstruments = computed(() =>
  instrumentsForAccount(trade.account_id),
);
const tradeKind = computed(
  () => props.instruments.find((item) => item.id === trade.instrument_id)?.kind,
);
const sameHolding = computed(
  () =>
    transaction?.account_id === trade.account_id &&
    transaction.instrument_id === trade.instrument_id,
);
const canTransfer = computed(
  () =>
    tradeKind.value === "fund" &&
    (selectedTradeAccount.value?.enable_transfers ??
      props.config.enable_transfers),
);
const showSaveback = computed(
  () =>
    (tradeKind.value === "stock" || tradeKind.value === "etf") &&
    (selectedTradeAccount.value?.enable_savebacks ??
      props.config.enable_savebacks),
);
const operationOptions = computed<TransactionOperationType[]>(() => {
  if (canTransfer.value) return ["buy", "sell", "transfer_in", "transfer_out"];
  if (sameHolding.value && transaction?.operation_type.startsWith("transfer_"))
    return ["buy", "sell", transaction.operation_type];
  return ["buy", "sell"];
});
const accountImporters = computed(() => {
  if (!account?.allowed_importer_slugs) return props.importers;
  const allowed = new Set(account.allowed_importer_slugs);
  return props.importers.filter((item) => allowed.has(item.slug));
});
const missingImporter = computed(
  () =>
    account?.importer_slug &&
    !accountImporters.value.some((item) => item.slug === account.importer_slug),
);
const preset = `tradedSection.presets.${props.config.terminology_preset}`;
const quantityKey = computed(() =>
  tradeKind.value === "fund"
    ? "funds"
    : tradeKind.value === "stock"
      ? "stocks"
      : tradeKind.value === "etf"
        ? "etfs"
        : "crypto",
);
const title = computed(() => {
  switch (target.kind) {
    case "account":
      return t(
        account
          ? "tradedSection.dialog.editAccount"
          : "tradedSection.action.addAccount",
      );
    case "instrument":
      return t(instrument ? "tradedSection.dialog.editAsset" : `${preset}.add`);
    case "transaction":
      return t(
        transaction
          ? "tradedSection.dialog.editMovement"
          : "tradedSection.action.addMovement",
      );
    case "price":
      return `${t("tradedSection.action.setPrice")} · ${target.instrument.name}`;
    case "split":
      return t("tradedSection.action.addSplit");
    default:
      return t("tradedSection.dialog.deleteTitle", { item: target.title });
  }
});
const tradeDecimals = ["quantity", "unit_price", "net_amount", "fee"] as const;

function selectTradeAccount() {
  if (
    !availableTradeInstruments.value.some(
      (item) => item.id === trade.instrument_id,
    )
  ) {
    const nextInstrument = availableTradeInstruments.value[0];
    trade.instrument_id = nextInstrument?.id ?? "";
    if (!transaction || transaction.instrument_id !== trade.instrument_id) {
      trade.currency = nextInstrument?.quote_currency ?? props.currency;
    }
  }
  normalizeOperation();
  if (!showSaveback.value) trade.is_saveback = false;
}

function selectTradeInstrument(event: Event) {
  const id = inputValue(event);
  trade.instrument_id = id;
  if (!transaction || transaction.instrument_id !== id) {
    trade.currency =
      props.instruments.find((item) => item.id === id)?.quote_currency ??
      props.currency;
  }
  normalizeOperation();
  if (!showSaveback.value) trade.is_saveback = false;
}

function normalizeOperation() {
  if (!operationOptions.value.includes(trade.operation_type))
    trade.operation_type = "buy";
}

function operationLabel(operation: TransactionOperationType) {
  if (tradeKind.value === "fund" && operation === "buy")
    return t("tradedSection.operation.fundBuy");
  if (tradeKind.value === "fund" && operation === "sell")
    return t("tradedSection.operation.fundSell");
  return t(`tradedSection.operation.${operation}`);
}

function inputValue(event: Event) {
  return (event.target as HTMLInputElement | HTMLSelectElement).value;
}

function assetPayload() {
  const {
    kind,
    name,
    identity,
    ticker,
    quote_currency,
    provider,
    asset_class,
    subtype,
  } = assetFields;
  const identifiers: Array<Partial<InstrumentIdentifier>> = [];
  if (!instrument)
    identifiers.push({
      scheme: kind === "crypto" ? "crypto_symbol" : "isin",
      value: identity.trim(),
      is_primary: true,
    });
  if (ticker.trim() !== (instrument?.ticker ?? "")) {
    const current = primaryIdentifier(instrument, "yahoo");
    identifiers.push({
      scheme: "yahoo",
      value: ticker.trim(),
      venue: current?.venue ?? "",
      is_primary: current?.is_primary ?? false,
    });
  }
  return {
    ...(!instrument ? { kind } : {}),
    name: name.trim(),
    quote_currency: quote_currency.trim(),
    ...(identifiers.length ? { identifiers } : {}),
    provider: provider.trim(),
    asset_class: asset_class.trim(),
    subtype: subtype.trim(),
  };
}

function transactionPayload() {
  const payload: Record<string, unknown> = {};
  for (const key of [
    "account_id",
    "instrument_id",
    "trade_date",
    "operation_type",
    ...tradeDecimals,
    "currency",
  ] as const) {
    if (!transaction || trade[key] !== initialTrade[key]) {
      payload[key] = key === "currency" ? trade.currency.trim() : trade[key];
    }
  }
  if (tradeKind.value === "fund") {
    if (
      !transaction ||
      trade.settlement_date !== initialTrade.settlement_date ||
      !sameHolding.value
    )
      payload.settlement_date = trade.settlement_date || null;
  } else if (transaction?.settlement_date && !sameHolding.value) {
    payload.settlement_date = null;
  }
  if (showSaveback.value) {
    if (
      !transaction ||
      trade.is_saveback !== initialTrade.is_saveback ||
      !sameHolding.value
    )
      payload.is_saveback = trade.is_saveback;
  } else if (transaction?.is_saveback && !sameHolding.value) {
    payload.is_saveback = false;
  }
  return payload;
}

function submit() {
  if (props.busy) return;
  switch (target.kind) {
    case "account": {
      const { name, platform, subtype, currency, importer_slug } =
        accountFields;
      emit("save", {
        name: name.trim(),
        platform: platform.trim(),
        subtype: subtype.trim(),
        currency: currency.trim(),
        ...(!account || importer_slug !== account.importer_slug
          ? { importer_slug }
          : {}),
      });
      break;
    }
    case "instrument":
      emit("save", assetPayload());
      break;
    case "transaction":
      emit("save", transactionPayload());
      break;
    case "price":
      emit("save", {
        instrument_id: target.instrument.id,
        close: market.close,
        currency: market.currency.trim(),
      });
      break;
    case "split":
      emit("save", {
        instrument_id: market.instrument_id,
        effective_date: market.effective_date,
        ratio: market.ratio,
      });
      break;
    case "delete":
      emit("remove");
      break;
  }
}
</script>

<template>
  <dialog
    ref="dialog"
    class="inv-dialog traded-dialog"
    :class="`traded-dialog--${target.kind}`"
    :aria-label="title"
    @cancel.prevent="!busy && emit('close')"
    @mousedown.self="!busy && emit('close')"
  >
    <form @submit.prevent="submit">
      <header class="inv-dialog-head">
        <div class="inv-dialog-head-copy">
          <p v-if="sectionName">{{ sectionName }}</p>
          <h2>{{ title }}</h2>
        </div>
        <button
          type="button"
          class="inv-dialog-close"
          :disabled="busy"
          :aria-label="t('common.close')"
          @click="emit('close')"
        >
          ×
        </button>
      </header>

      <fieldset :disabled="busy" class="traded-dialog-fieldset">
        <div v-if="target.kind === 'account'" class="inv-dialog-fields">
          <label
            ><span>{{ t("tradedSection.labels.name") }}</span
            ><input
              v-model.trim="accountFields.name"
              name="name"
              required
              maxlength="160"
          /></label>
          <label
            ><span>{{ t("tradedSection.labels.platform") }}</span
            ><input
              v-model.trim="accountFields.platform"
              name="platform"
              maxlength="160"
          /></label>
          <label
            ><span>{{ t("tradedSection.labels.subtype") }}</span
            ><input
              v-model.trim="accountFields.subtype"
              name="subtype"
              maxlength="80"
          /></label>
          <label
            ><span>{{ t("tradedSection.labels.currency") }}</span
            ><input
              v-model.trim="accountFields.currency"
              name="currency"
              required
              pattern="[A-Za-z]{3}"
              maxlength="3"
          /></label>
          <label class="full">
            <span>{{ t("tradedSection.labels.importer") }}</span>
            <select v-model="accountFields.importer_slug" name="importer_slug">
              <option value="">{{ t("tradedSection.labels.manual") }}</option>
              <option v-if="missingImporter" :value="account?.importer_slug">
                {{
                  t("tradedSection.labels.unavailableImporter", {
                    slug: account?.importer_slug,
                  })
                }}
              </option>
              <option
                v-for="item in accountImporters"
                :key="item.slug"
                :value="item.slug"
              >
                {{ item.display_name }}
              </option>
            </select>
          </label>
        </div>

        <div v-else-if="target.kind === 'instrument'" class="inv-dialog-fields">
          <label class="full"
            ><span>{{ t("tradedSection.labels.name") }}</span
            ><input
              v-model.trim="assetFields.name"
              name="name"
              required
              maxlength="240"
          /></label>
          <label
            v-if="config.allowed_instrument_kinds.length > 1 || instrument"
          >
            <span>{{ t("tradedSection.labels.kind") }}</span>
            <select
              v-model="assetFields.kind"
              name="kind"
              :disabled="Boolean(instrument)"
            >
              <option
                v-for="kind in config.allowed_instrument_kinds"
                :key="kind"
                :value="kind"
              >
                {{ t(`tradedSection.kind.${kind}`) }}
              </option>
            </select>
          </label>
          <label
            ><span>{{
              t(
                assetFields.kind === "crypto"
                  ? "tradedSection.labels.symbol"
                  : "tradedSection.labels.isin",
              )
            }}</span
            ><input
              v-model.trim="assetFields.identity"
              name="identity"
              required
              :readonly="Boolean(instrument)"
              maxlength="120"
          /></label>
          <label
            ><span>{{ t("tradedSection.labels.ticker") }}</span
            ><input
              v-model.trim="assetFields.ticker"
              name="ticker"
              :required="
                Boolean(instrument?.ticker && assetFields.kind !== 'fund')
              "
              maxlength="120"
          /></label>
          <label
            ><span>{{ t("tradedSection.labels.quoteCurrency") }}</span
            ><input
              v-model.trim="assetFields.quote_currency"
              name="quote_currency"
              required
              pattern="[A-Za-z]{3}"
              maxlength="3"
          /></label>
          <label v-if="assetFields.kind === 'fund'"
            ><span>{{ t("tradedSection.labels.platform") }}</span
            ><input
              v-model.trim="assetFields.provider"
              name="provider"
              maxlength="160"
          /></label>
          <label
            ><span>{{ t("tradedSection.labels.assetClass") }}</span
            ><input
              v-model.trim="assetFields.asset_class"
              name="asset_class"
              maxlength="80"
          /></label>
          <label
            ><span>{{ t("tradedSection.labels.subtype") }}</span
            ><input
              v-model.trim="assetFields.subtype"
              name="subtype"
              maxlength="120"
          /></label>
        </div>

        <div
          v-else-if="target.kind === 'transaction'"
          class="traded-dialog-stack"
        >
          <section class="traded-dialog-group">
            <h3 class="traded-dialog-group-title">
              {{ t("tradedSection.dialog.operationSection") }}
            </h3>
            <div
              class="inv-dialog-fields traded-fields-operation"
              :class="{ 'is-fund': tradeKind === 'fund' }"
            >
              <label class="traded-field-account">
                <span>{{ t("tradedSection.labels.account") }}</span>
                <select
                  v-model="trade.account_id"
                  name="account_id"
                  required
                  @change="selectTradeAccount"
                >
                  <option
                    v-for="item in accounts"
                    :key="item.id"
                    :value="item.id"
                  >
                    {{ item.name }}
                  </option>
                </select>
              </label>
              <label class="traded-field-operation">
                <span>{{ t("tradedSection.labels.operation") }}</span>
                <select
                  v-model="trade.operation_type"
                  name="operation_type"
                  required
                >
                  <option
                    v-for="operation in operationOptions"
                    :key="operation"
                    :value="operation"
                  >
                    {{ operationLabel(operation) }}
                  </option>
                </select>
              </label>
              <label v-if="tradeKind !== 'fund'" class="traded-field-date">
                <span>{{ t("tradedSection.labels.date") }}</span>
                <input
                  v-model="trade.trade_date"
                  name="trade_date"
                  type="date"
                  required
                />
              </label>
              <label class="full">
                <span>{{ t(`${preset}.asset`) }}</span>
                <select
                  :value="trade.instrument_id"
                  name="instrument_id"
                  required
                  @change="selectTradeInstrument"
                >
                  <option
                    v-for="item in availableTradeInstruments"
                    :key="item.id"
                    :value="item.id"
                  >
                    {{ item.name }} · {{ item.isin || item.symbol }}
                  </option>
                </select>
              </label>
              <template v-if="tradeKind === 'fund'">
                <label>
                  <span>{{ t("tradedSection.labels.date") }}</span>
                  <input
                    v-model="trade.trade_date"
                    name="trade_date"
                    type="date"
                    required
                  />
                </label>
                <label>
                  <span>{{ t("tradedSection.labels.settlementDate") }}</span>
                  <input
                    v-model="trade.settlement_date"
                    name="settlement_date"
                    type="date"
                  />
                </label>
              </template>
            </div>
          </section>

          <section class="traded-dialog-group">
            <h3 class="traded-dialog-group-title">
              {{ t("tradedSection.dialog.amountsSection") }}
            </h3>
            <div class="inv-dialog-fields traded-fields-amounts">
              <div class="traded-row-pair">
                <label>
                  <span>{{
                    t(`tradedSection.presets.${quantityKey}.quantity`)
                  }}</span>
                  <input
                    :value="trade.quantity"
                    name="quantity"
                    type="number"
                    step="any"
                    required
                    @input="trade.quantity = inputValue($event)"
                  />
                </label>
                <label>
                  <span>{{ t("tradedSection.labels.price") }}</span>
                  <input
                    :value="trade.unit_price"
                    name="unit_price"
                    type="number"
                    step="any"
                    :required="
                      transaction?.unit_price != null ||
                      !transaction ||
                      Boolean(trade.unit_price)
                    "
                    @input="trade.unit_price = inputValue($event)"
                  />
                </label>
              </div>
              <small v-if="tradeKind === 'crypto'" class="traded-dialog-hint">
                {{ t("tradedSection.labels.precision") }}
              </small>
              <div class="traded-row-monetary">
                <label class="traded-field-net">
                  <span>{{ t("tradedSection.labels.netAmount") }}</span>
                  <input
                    :value="trade.net_amount"
                    name="net_amount"
                    type="number"
                    step="any"
                    required
                    @input="trade.net_amount = inputValue($event)"
                  />
                </label>
                <label class="traded-field-fee">
                  <span>{{ t("tradedSection.labels.fee") }}</span>
                  <input
                    :value="trade.fee"
                    name="fee"
                    type="number"
                    step="any"
                    required
                    @input="trade.fee = inputValue($event)"
                  />
                </label>
                <label class="traded-field-currency">
                  <span>{{ t("tradedSection.labels.currency") }}</span>
                  <input
                    v-model.trim="trade.currency"
                    name="currency"
                    required
                    pattern="[A-Za-z]{3}"
                    maxlength="3"
                  />
                </label>
              </div>
              <label v-if="showSaveback" class="traded-check">
                <input
                  v-model="trade.is_saveback"
                  name="is_saveback"
                  type="checkbox"
                />
                <span>{{ t("tradedSection.labels.saveback") }}</span>
              </label>
            </div>
          </section>
        </div>

        <div
          v-else-if="target.kind === 'price'"
          class="inv-dialog-fields traded-fields-price"
        >
          <label
            ><span>{{ t("tradedSection.labels.price") }}</span
            ><input
              :value="market.close"
              name="close"
              type="number"
              step="any"
              min="0"
              required
              @input="market.close = inputValue($event)"
          /></label>
          <label
            ><span>{{ t("tradedSection.labels.currency") }}</span
            ><input
              v-model.trim="market.currency"
              name="currency"
              required
              pattern="[A-Za-z]{3}"
              maxlength="3"
          /></label>
        </div>

        <div v-else-if="target.kind === 'split'" class="inv-dialog-fields">
          <label class="full">
            <span>{{ t(`${preset}.asset`) }}</span>
            <select
              v-model="market.instrument_id"
              name="instrument_id"
              required
            >
              <option
                v-for="item in target.instruments"
                :key="item.id"
                :value="item.id"
              >
                {{ item.name }}
              </option>
            </select>
          </label>
          <label
            ><span>{{ t("tradedSection.labels.date") }}</span
            ><input
              v-model="market.effective_date"
              name="effective_date"
              type="date"
              required
          /></label>
          <label
            ><span>{{ t("tradedSection.labels.ratio") }}</span
            ><input
              :value="market.ratio"
              name="ratio"
              type="number"
              step="any"
              required
              @input="market.ratio = inputValue($event)"
          /></label>
          <small class="traded-dialog-hint full">{{
            t("tradedSection.labels.ratioHelp")
          }}</small>
        </div>

        <p v-else class="traded-dialog-warning">{{ target.description }}</p>
      </fieldset>

      <p v-if="error" class="inv-dialog-error" role="alert">{{ error }}</p>
      <footer>
        <button
          v-if="target.kind === 'account' && account?.can_delete"
          type="button"
          class="traded-danger traded-footer-start"
          :disabled="busy"
          @click="emit('request-delete')"
        >
          {{ t("tradedSection.action.deleteAccount") }}
        </button>
        <button type="button" :disabled="busy" @click="emit('close')">
          {{ t("tradedSection.action.cancel") }}
        </button>
        <button
          :class="target.kind === 'delete' ? 'traded-danger' : 'primary'"
          type="submit"
          :disabled="busy"
        >
          {{
            t(
              target.kind === "delete"
                ? "tradedSection.action.confirmDelete"
                : "tradedSection.action.save",
            )
          }}
        </button>
      </footer>
    </form>
  </dialog>
</template>

<style scoped>
.traded-dialog--transaction {
  width: min(580px, calc(100vw - 32px));
}

.traded-dialog--account,
.traded-dialog--instrument {
  width: min(540px, calc(100vw - 32px));
}

.traded-dialog--price,
.traded-dialog--split,
.traded-dialog--delete {
  width: min(460px, calc(100vw - 32px));
}

.traded-dialog-fieldset {
  border: 0;
  padding: 0;
  margin: 0;
  min-inline-size: 0;
}

.traded-dialog-stack {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.traded-dialog-group {
  display: flex;
  flex-direction: column;
  gap: 7px;
  min-width: 0;
}

.traded-dialog-group-title {
  margin: 0;
  padding-left: 2px;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--fz-muted);
}

.traded-fields-operation {
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 0.85fr) minmax(150px, 1fr);
}

.traded-fields-operation.is-fund {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.traded-fields-amounts {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.traded-row-pair {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 14px;
}

.traded-row-monetary {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr) 96px;
  gap: 12px 14px;
}

.traded-fields-price {
  grid-template-columns: minmax(0, 1fr) 112px;
}

.traded-dialog-hint {
  display: block;
  margin: -4px 0 0;
  font-size: 11px;
  font-weight: 500;
  line-height: 1.4;
  color: var(--fz-muted);
}

.traded-dialog-hint.full {
  grid-column: 1 / -1;
}

.traded-dialog-warning {
  margin: 0;
  font-size: 13px;
  line-height: 1.55;
  color: var(--fz-muted);
}

.traded-dialog .traded-check {
  flex-direction: row;
  align-items: center;
  gap: 10px;
  min-height: 40px;
  padding: 8px 12px;
  border: 1px solid var(--fz-line);
  border-radius: 9px;
  background: var(--fz-surface);
  cursor: pointer;
  transition: border-color 0.14s ease;
}

.traded-dialog .traded-check:hover {
  border-color: color-mix(in srgb, var(--fz-ink) 24%, var(--fz-line));
}

.traded-dialog .traded-check input {
  width: 16px;
  height: 16px;
  padding: 0;
  margin: 0;
  flex: 0 0 auto;
  border-radius: 4px;
  accent-color: var(--inv-accent);
  cursor: pointer;
}

.traded-dialog .traded-check span {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--fz-ink);
}

.traded-dialog footer button.traded-footer-start {
  margin-right: auto;
}

.traded-dialog footer button.traded-danger {
  border-color: color-mix(in srgb, var(--fz-negative) 38%, var(--fz-line));
  background: color-mix(in srgb, var(--fz-negative) 10%, var(--fz-surface));
  color: var(--fz-negative);
}

.traded-dialog footer button.traded-danger:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--fz-negative) 56%, var(--fz-line));
  background: color-mix(in srgb, var(--fz-negative) 16%, var(--fz-surface));
}

@media (max-width: 560px) {
  .traded-dialog form {
    padding: 20px 18px;
  }

  .traded-fields-operation {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .traded-field-date {
    grid-column: 1 / -1;
  }

  .traded-row-monetary {
    grid-template-columns: minmax(0, 1fr) 96px;
  }

  .traded-field-net {
    grid-column: 1 / -1;
  }
}

@media (max-width: 420px) {
  .traded-fields-operation,
  .traded-fields-operation.is-fund,
  .traded-row-pair,
  .traded-row-monetary,
  .traded-fields-price {
    grid-template-columns: 1fr;
  }
}
</style>
