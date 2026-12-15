<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { api, json } from "../../api/client";
import { buildImporterOptions } from "../../composables/useImporterCatalog";
import type {
  ImporterCatalogItem,
  TradedInvestmentAccount,
} from "../../types/api";
import ImporterCatalogStatus from "./ImporterCatalogStatus.vue";

const props = defineProps<{
  kind: "funds" | "stocks" | "crypto";
  importers: ImporterCatalogItem[];
  catalogLoading: boolean;
  catalogError: string;
  reload: () => Promise<unknown>;
}>();

const emit = defineEmits<{
  accountChanged: [accountId: string];
  retryImporters: [];
}>();

const variants = {
  funds: { endpoint: "/fund-accounts", titleId: "fund-account-dialog-title" },
  stocks: {
    endpoint: "/stock-accounts",
    titleId: "stocks-account-dialog-title",
  },
  crypto: { endpoint: "/crypto-accounts", titleId: "account-dialog-title" },
};

const { t } = useI18n();
const accountText = (key: string) => t(`${props.kind}.accounts.${key}`);
const dialog = ref<HTMLDialogElement>();
const editingAccount = ref<TradedInvestmentAccount | null>(null);
const name = ref("");
const provider = ref("");
const type = ref("");
const currency = ref("EUR");
const importer = ref("");
const busy = ref(false);
const error = ref("");
const deleteArmed = ref(false);
const importerOptions = computed(() =>
  buildImporterOptions(props.importers, editingAccount.value),
);
const canSave = computed(
  () =>
    !busy.value && name.value.trim() && provider.value.trim() && importer.value,
);

function open(account: TradedInvestmentAccount | null = null) {
  editingAccount.value = account;
  name.value = account?.name ?? "";
  provider.value = account?.platform ?? "";
  type.value = account?.type ?? "";
  currency.value = account?.currency || "EUR";
  importer.value = account ? account.importer_slug || "none" : "";
  error.value = "";
  deleteArmed.value = false;
  dialog.value?.showModal();
}

function close() {
  if (!busy.value) dialog.value?.close();
}

function cancel(event: Event) {
  if (props.kind === "stocks") return;
  event.preventDefault();
  close();
}

async function mutate(
  action: "save" | "delete",
  request: () => Promise<string>,
) {
  busy.value = true;
  if (action === "save" || props.kind !== "stocks") error.value = "";
  try {
    emit("accountChanged", await request());
    dialog.value?.close();
    await props.reload();
  } catch (reason) {
    error.value =
      reason instanceof Error
        ? reason.message
        : t(`${props.kind}.errors.${action}Account`);
  } finally {
    busy.value = false;
  }
}

async function save() {
  if (!canSave.value) return;
  const { endpoint } = variants[props.kind];
  const account = editingAccount.value;
  await mutate("save", async () => {
    const saved = await api<TradedInvestmentAccount>(
      account ? `${endpoint}/${account.id}` : endpoint,
      json(account ? "PUT" : "POST", {
        name: name.value.trim(),
        platform: provider.value.trim(),
        ...(props.kind === "funds" ? { type: type.value.trim() } : {}),
        importer_slug: importer.value,
        currency: currency.value.trim().toUpperCase(),
      }),
    );
    return String(saved.id);
  });
}

async function remove() {
  const account = editingAccount.value;
  if (busy.value || !account) return;
  if (!deleteArmed.value) {
    deleteArmed.value = true;
    return;
  }
  await mutate("delete", async () => {
    await api(`${variants[props.kind].endpoint}/${account.id}`, {
      method: "DELETE",
    });
    return "all";
  });
}

defineExpose({ open });
</script>

<template>
  <dialog
    ref="dialog"
    class="account-dialog"
    :class="kind"
    :aria-labelledby="variants[kind].titleId"
    @cancel="cancel"
  >
    <form @submit.prevent="save">
      <header>
        <p v-if="kind !== 'stocks'" class="section-label">
          {{ accountText("section") }}
        </p>
        <h2 :id="variants[kind].titleId">
          {{ accountText(editingAccount ? "manageTitle" : "addTitle") }}
        </h2>
      </header>
      <div class="account-fields">
        <label>
          <span>{{ accountText("name") }}</span>
          <input
            v-model="name"
            :placeholder="
              kind === 'stocks' ? undefined : accountText('namePlaceholder')
            "
            required
          />
        </label>
        <label>
          <span>{{
            accountText(kind === "crypto" ? "exchange" : "platform")
          }}</span>
          <input
            v-model="provider"
            :placeholder="
              kind === 'stocks'
                ? undefined
                : accountText(
                    kind === 'crypto'
                      ? 'exchangePlaceholder'
                      : 'platformPlaceholder',
                  )
            "
            required
          />
        </label>
        <label>
          <span>{{ accountText("currency") }}</span>
          <input
            v-model="currency"
            maxlength="3"
            minlength="3"
            pattern="[A-Za-z]{3}"
            required
          />
        </label>
        <label v-if="kind === 'funds'">
          <span>
            {{ accountText("portfolioType") }}
            <em>{{ t("funds.actions.optional") }}</em>
          </span>
          <input v-model="type" :placeholder="accountText('typePlaceholder')" />
        </label>
        <label class="importer-field">
          <span>{{ accountText("importer") }}</span>
          <select
            v-model="importer"
            :aria-busy="catalogLoading"
            :aria-describedby="
              catalogLoading || catalogError ? 'catalog-status' : undefined
            "
            required
          >
            <option value="" disabled>
              {{ accountText("chooseImporter") }}
            </option>
            <option value="none">{{ accountText("noImporter") }}</option>
            <option
              v-for="item in importerOptions"
              :key="item.slug"
              :value="item.slug"
            >
              {{ item.label }}
            </option>
          </select>
        </label>
      </div>
      <ImporterCatalogStatus
        :loading="catalogLoading"
        :error="catalogError"
        @retry="emit('retryImporters')"
      />
      <p v-if="kind === 'crypto'" class="account-dialog-note">
        {{ accountText("importerNote") }}
      </p>
      <p v-if="error" class="dialog-error" role="alert">{{ error }}</p>
      <footer>
        <button
          v-if="editingAccount"
          class="danger"
          :class="{ 'ghost-danger': kind !== 'stocks' }"
          type="button"
          :disabled="kind !== 'stocks' && busy"
          @click="remove"
        >
          {{ accountText(deleteArmed ? "confirmDelete" : "delete") }}
        </button>
        <span class="footer-spacer" />
        <button
          type="button"
          :disabled="kind !== 'stocks' && busy"
          @click="close"
        >
          {{
            kind === "stocks"
              ? accountText("cancel")
              : t(`${kind}.actions.cancel`)
          }}
        </button>
        <button class="primary" type="submit" :disabled="!canSave">
          {{
            accountText(
              busy
                ? "saving"
                : kind === "stocks"
                  ? "save"
                  : editingAccount
                    ? "saveChanges"
                    : "create",
            )
          }}
        </button>
      </footer>
    </form>
  </dialog>
</template>

<style scoped>
.account-dialog {
  width: min(520px, calc(100vw - 32px));
  padding: 0;
  overflow: hidden;
  border: 1px solid var(--fz-line);
  border-radius: 20px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  box-shadow: 0 28px 90px rgba(0, 0, 0, 0.34);
}
.account-dialog.stocks {
  width: min(540px, calc(100vw - 32px));
  overflow: auto;
  box-shadow: none;
}
.account-dialog:not(.stocks)::backdrop {
  background: rgba(6, 11, 8, 0.68);
  backdrop-filter: blur(5px);
}
form {
  padding: 23px;
}
h2 {
  margin: 0;
}
.account-dialog:not(.stocks) h2 {
  font-size: 18px;
}
.section-label,
em {
  font-size: 10px;
}
em {
  font-style: normal;
  font-weight: 550;
}
.account-fields {
  margin-top: 23px;
  padding: 18px;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  border-radius: 14px;
  background: var(--fz-surface-soft);
}
.stocks .account-fields {
  margin-top: 20px;
}
.funds .importer-field {
  grid-column: 1 / -1;
}
label {
  display: grid;
  gap: 7px;
}
label span,
.account-dialog-note,
.dialog-error {
  color: var(--fz-muted);
  font-size: 11px;
}
.account-dialog:not(.stocks) label span {
  font-weight: 690;
}
.stocks label span {
  font-size: 10px;
}
input,
select {
  min-width: 0;
  width: 100%;
  padding: 10px;
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: var(--fz-surface);
  color: var(--fz-ink);
}
.crypto input::placeholder {
  color: color-mix(in srgb, var(--fz-muted) 68%, transparent);
}
.account-dialog-note {
  margin: 14px 2px 0;
  line-height: 1.55;
}
.dialog-error {
  margin: 12px 2px 0;
  color: var(--fz-negative);
}
.crypto .dialog-error {
  margin-top: 10px;
  font-weight: 680;
}
footer {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
  gap: 9px;
}
.footer-spacer {
  flex: 1;
}
footer button {
  padding: 9px 13px;
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: transparent;
  color: var(--fz-muted);
}
.account-dialog:not(.stocks) :is(input, select, footer button) {
  font-size: 12px;
}
.account-dialog:not(.stocks) footer button {
  font-weight: 710;
  cursor: pointer;
}
footer .primary {
  background: var(--fz-accent);
  color: #fff;
}
.account-dialog:not(.stocks) .primary {
  border-color: var(--fz-accent);
  color: #f4fff9;
}
footer .danger {
  color: var(--fz-negative);
}
.account-dialog:not(.stocks) .danger {
  border-color: color-mix(in srgb, var(--fz-negative) 55%, var(--fz-line));
}
.account-dialog:not(.stocks) footer button:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}
@media (max-width: 720px) {
  .account-fields {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
