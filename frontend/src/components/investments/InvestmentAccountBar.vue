<script setup lang="ts">
import { computed, toRef } from "vue";
import { useI18n } from "vue-i18n";
import { useAccountWorkspaceTags } from "../../composables/useAccountWorkspaceTags";
import type { TradedAccount } from "../../types/api";
import ImporterCatalogStatus from "./ImporterCatalogStatus.vue";

const props = defineProps<{
  accounts: TradedAccount[];
  selectedAccountId: string;
  selectedAccount?: TradedAccount;
  readOnly: boolean;
  canImport: boolean;
  importerCatalogLoading: boolean;
  importerCatalogError: string;
}>();

const emit = defineEmits<{
  "change-account": [id: string];
  "add-account": [];
  "edit-account": [account: TradedAccount];
  "open-import": [account: TradedAccount];
  "retry-importers": [];
}>();

const { t } = useI18n();
const workspaceTags = useAccountWorkspaceTags(toRef(props, "accounts"));
const showWorkspaceTags = computed(
  () =>
    workspaceTags.value.size > 1 ||
    props.accounts.some((account) => account.is_shared),
);
</script>

<template>
  <div class="fund-account-bar investment-account-bar">
    <div
      class="inv-scope-pills"
      role="group"
      :aria-label="t('tradedSection.labels.account')"
    >
      <button
        type="button"
        class="inv-account-pill"
        :aria-pressed="selectedAccountId === 'all'"
        @click="emit('change-account', 'all')"
      >
        {{ t("tradedSection.labels.allAccounts") }}
      </button>
      <button
        v-for="account in accounts"
        :key="account.id"
        type="button"
        class="inv-account-pill"
        :aria-pressed="selectedAccountId === account.id"
        @click="emit('change-account', account.id)"
      >
        {{ account.name }}
        <small
          v-if="showWorkspaceTags && account.workspace_name"
          class="inv-workspace-tag"
          :style="{
            '--tag-accent': workspaceTags.get(account.workspace_id)?.color,
          }"
        >
          {{ account.workspace_name }}
        </small>
      </button>
    </div>

    <div class="fund-account-actions">
      <template v-if="selectedAccount?.can_edit && !readOnly">
        <button
          v-if="canImport"
          type="button"
          class="inv-secondary-btn"
          @click="emit('open-import', selectedAccount)"
        >
          {{ t("tradedSection.action.import") }}
        </button>
        <button
          v-else-if="
            importerCatalogLoading &&
            selectedAccount.importer_slug &&
            (!selectedAccount.allowed_importer_slugs ||
              selectedAccount.allowed_importer_slugs.includes(
                selectedAccount.importer_slug,
              ))
          "
          type="button"
          class="inv-secondary-btn"
          disabled
          aria-busy="true"
        >
          {{ t("shared.importerCatalog.loadingAction") }}
        </button>
        <button
          type="button"
          class="inv-secondary-btn"
          @click="emit('edit-account', selectedAccount)"
        >
          {{ t("tradedSection.dialog.editAccount") }}
        </button>
      </template>
      <span
        v-else-if="selectedAccount && !selectedAccount.can_edit && !readOnly"
        class="inv-account-readonly"
      >
        {{ t("tradedSection.labels.accountReadOnly") }}
      </span>
      <button
        v-if="!readOnly"
        type="button"
        class="inv-secondary-btn"
        :aria-label="t('tradedSection.action.addAccount')"
        @click="emit('add-account')"
      >
        <span aria-hidden="true">+</span>
        {{ t("tradedSection.action.addAccount") }}
      </button>
    </div>

    <ImporterCatalogStatus
      v-if="!readOnly"
      variant="bar"
      :loading="importerCatalogLoading"
      :error="importerCatalogError"
      @retry="emit('retry-importers')"
    />
  </div>
</template>

<style scoped>
.investment-account-bar {
  padding: 8px 12px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  border: 1px solid var(--fz-line);
  border-radius: 12px;
  background: var(--fz-surface);
  box-shadow: 0 1px 2px rgba(15, 23, 18, 0.02);
}

.inv-scope-pills,
.fund-account-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.inv-account-pill {
  display: inline-flex;
  min-height: 32px;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: transparent;
  color: var(--fz-muted);
  font: inherit;
  font-size: 12px;
  font-weight: 650;
  cursor: pointer;
}

.inv-account-pill:hover,
.inv-account-pill[aria-pressed="true"] {
  border-color: var(--fz-line);
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
}

.inv-account-readonly {
  display: inline-flex;
  align-items: center;
  height: 32px;
  padding: 0 10px;
  border: 1px solid var(--fz-line);
  border-radius: 8px;
  background: var(--fz-surface-soft);
  color: var(--fz-muted);
  font-size: 11.5px;
  font-weight: 600;
  white-space: nowrap;
}

.inv-workspace-tag {
  padding: 2px 6px;
  border-radius: 999px;
  background: color-mix(
    in srgb,
    var(--tag-accent, var(--inv-accent)) 14%,
    var(--fz-surface)
  );
  color: var(--fz-ink);
  font-size: 10px;
}
</style>
