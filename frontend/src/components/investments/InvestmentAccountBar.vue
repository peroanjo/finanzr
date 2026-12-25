<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { hasAccountImporter } from "../../composables/useImporterCatalog";
import ImportStatementDialog from "../ImportStatementDialog.vue";
import type { ImportStatementDialogHandle } from "../ImportStatementDialog.vue";
import ImporterCatalogStatus from "./ImporterCatalogStatus.vue";

export interface InvestmentAccountBarLabels {
  portfolioView: string;
  accountAria: string;
  allAccounts: string;
  importStatement: string;
  manage: string;
  add: string;
}

export interface InvestmentImportConfig {
  endpoint: string;
  accountsEndpoint: string;
  accountId: string;
  accountLabel: string;
  importerLabel: string;
  compatibility: string;
  accept: string;
  fileHint: string;
}

const props = defineProps<{
  accounts: Array<{ id: string; name: string; importer_slug?: string | null }>;
  selectedAccount: string;
  selectedAccountLabel: string;
  labels: InvestmentAccountBarLabels;
  importConfig: InvestmentImportConfig | null;
  importerCatalogLoading?: boolean;
  importerCatalogError?: string;
}>();

const emit = defineEmits<{
  "change-account": [value: string];
  "open-account-dialog": [];
  "open-account-editor": [];
  imported: [];
  "retry-importers": [];
}>();

const { t } = useI18n();
const importDialog = ref<ImportStatementDialogHandle>();
const accountHasImporter = computed(() =>
  hasAccountImporter(
    props.accounts.find((item) => String(item.id) === props.selectedAccount) ??
      null,
  ),
);

function changeAccount(event: Event) {
  emit("change-account", (event.target as HTMLSelectElement).value);
}
</script>

<template>
  <div class="fund-account-bar investment-account-bar">
    <div class="inv-scope-left fund-account-copy">
      <span class="inv-scope-label">{{ labels.portfolioView }}</span>
      <span class="sr-only">{{ selectedAccountLabel }}</span>
    </div>

    <div class="fund-account-actions scope-actions">
      <label class="inv-scope-select-wrap">
        <span class="sr-only">{{ labels.accountAria }}</span>
        <select
          :value="selectedAccount"
          :aria-label="labels.accountAria"
          @change="changeAccount"
        >
          <option value="all">{{ labels.allAccounts }}</option>
          <option
            v-for="account in accounts"
            :key="account.id"
            :value="account.id"
          >
            {{ account.name }}
          </option>
        </select>
      </label>
      <span class="inv-scope-spacer" aria-hidden="true" />
      <button v-if="importConfig" type="button" @click="importDialog?.open()">
        {{ labels.importStatement }}
      </button>
      <button
        v-else-if="accountHasImporter && importerCatalogLoading"
        type="button"
        class="import-catalog-loading"
        disabled
        aria-busy="true"
      >
        {{ t("shared.importerCatalog.loadingAction") }}
      </button>
      <ImportStatementDialog
        v-if="importConfig"
        ref="importDialog"
        :endpoint="importConfig.endpoint"
        :accounts-endpoint="importConfig.accountsEndpoint"
        :account-id="importConfig.accountId"
        :account-label="importConfig.accountLabel"
        :importer-label="importConfig.importerLabel"
        :compatibility="importConfig.compatibility"
        :accept="importConfig.accept"
        :file-hint="importConfig.fileHint"
        @imported="emit('imported')"
      />
      <button
        v-if="selectedAccount !== 'all'"
        type="button"
        @click="emit('open-account-editor')"
      >
        {{ labels.manage }}
      </button>
      <button type="button" @click="emit('open-account-dialog')">
        <span aria-hidden="true">+</span> {{ labels.add }}
      </button>
    </div>

    <ImporterCatalogStatus
      v-if="accountHasImporter && !importConfig"
      variant="bar"
      :loading="importerCatalogLoading"
      :error="importerCatalogError"
      @retry="emit('retry-importers')"
    />
  </div>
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

.investment-account-bar {
  padding: 8px 12px 8px 16px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 16px;
  border: 1px solid var(--fz-line);
  border-radius: 12px;
  background: var(--fz-surface);
  box-shadow: 0 1px 2px rgba(15, 23, 18, 0.02);
}

.inv-scope-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.fund-account-actions {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.inv-scope-spacer {
  flex: 1;
}

.inv-scope-label {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--fz-muted);
}

.inv-scope-select-wrap select {
  height: 32px;
  min-width: 170px;
  padding: 0 28px 0 10px;
  border: 1px solid var(--fz-line);
  border-radius: 8px;
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
  font-size: 12px;
  font-weight: 620;
  cursor: pointer;
}

.fund-account-actions button {
  height: 32px;
  padding: 0 11px;
  border: 1px solid var(--fz-line);
  border-radius: 8px;
  background: transparent;
  color: var(--fz-muted);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition:
    border-color 0.14s ease,
    color 0.14s ease,
    background 0.14s ease;
}

.fund-account-actions button:hover {
  border-color: color-mix(
    in srgb,
    var(--inv-accent, var(--fz-accent)) 45%,
    var(--fz-line)
  );
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
}

.fund-account-actions button span {
  margin-right: 2px;
  color: var(--inv-accent, var(--fz-accent));
  font-weight: 700;
}

.fund-account-actions .import-catalog-loading {
  opacity: 0.65;
  cursor: wait;
}

@media (max-width: 720px) {
  .investment-account-bar {
    align-items: stretch;
    flex-direction: column;
    padding: 10px 12px;
  }
  .inv-scope-left {
    justify-content: space-between;
  }
  .inv-scope-select-wrap {
    flex: 1;
  }
  .inv-scope-select-wrap select {
    width: 100%;
    min-width: 0;
  }
}
</style>
