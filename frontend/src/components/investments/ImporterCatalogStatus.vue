<script setup lang="ts">
import { useI18n } from "vue-i18n";

defineProps<{
  loading?: boolean;
  error?: string;
  variant?: "dialog" | "bar";
}>();

const emit = defineEmits<{ retry: [] }>();
const { t } = useI18n();

function retry(event: MouseEvent) {
  // The retry button disappears during loading. Keep keyboard focus in this control group.
  const button = event.currentTarget as HTMLButtonElement;
  const control = button.form
    ? button.form.querySelector<HTMLSelectElement>(
        'select[aria-describedby="catalog-status"]',
      )
    : button
        .closest(".investment-account-bar")
        ?.querySelector<HTMLButtonElement>(
          '.inv-account-pill[aria-pressed="true"]',
        );
  control?.focus();
  emit("retry");
}
</script>

<template>
  <p
    v-if="variant !== 'bar' && loading"
    class="importer-catalog-status"
    id="catalog-status"
    role="status"
  >
    {{ t("shared.importerCatalog.loading") }}
  </p>
  <div
    v-else-if="error"
    class="importer-catalog-alert"
    :class="{ 'is-bar': variant === 'bar' }"
    :id="variant !== 'bar' ? 'catalog-status' : undefined"
    role="alert"
  >
    <div class="importer-catalog-copy">
      <strong>{{ t("shared.importerCatalog.unavailable") }}</strong>
      <span>{{ error }}</span>
    </div>
    <button type="button" :disabled="loading" @click="retry">
      {{ t("shared.importerCatalog.retry") }}
    </button>
  </div>
</template>

<style scoped>
.importer-catalog-status {
  margin: 12px 2px 0;
  color: var(--fz-muted);
  font-size: 11px;
}
.importer-catalog-alert {
  margin-top: 12px;
  padding: 10px 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border: 1px solid color-mix(in srgb, var(--fz-negative) 32%, var(--fz-line));
  border-radius: 10px;
  background: color-mix(in srgb, var(--fz-negative) 7%, var(--fz-surface));
  font-size: 11px;
}
.importer-catalog-alert.is-bar {
  margin-top: 0;
  padding: 9px 12px;
  flex: 1 0 100%;
  border-radius: 11px;
}
.importer-catalog-copy {
  display: grid;
  gap: 2px;
  color: var(--fz-muted);
}
.importer-catalog-alert.is-bar .importer-catalog-copy {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 8px;
}
.importer-catalog-copy strong {
  color: var(--fz-negative);
  font-weight: 720;
}
.importer-catalog-alert button {
  min-height: 30px;
  padding: 6px 10px;
  flex: 0 0 auto;
  border: 1px solid color-mix(in srgb, var(--fz-negative) 38%, var(--fz-line));
  border-radius: 8px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  font-size: 11px;
  font-weight: 710;
  cursor: pointer;
}
.importer-catalog-alert button:hover:not(:disabled) {
  border-color: var(--fz-accent);
}
.importer-catalog-alert button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
@media (max-width: 720px) {
  .importer-catalog-alert.is-bar {
    flex: 0 0 auto;
    width: 100%;
  }
}
</style>
