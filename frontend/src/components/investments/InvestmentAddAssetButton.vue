<script setup lang="ts">
defineProps<{ label: string; disabled?: boolean }>();

defineEmits<{ add: [] }>();
</script>

<template>
  <button
    type="button"
    class="investment-add-asset-button"
    :aria-label="label"
    :title="label"
    :disabled="disabled"
    @click="$emit('add')"
  >
    <svg aria-hidden="true" viewBox="0 0 20 20">
      <path d="M10 4v12M4 10h12" />
    </svg>
    <span>{{ label }}</span>
  </button>
</template>

<style scoped>
.investment-add-asset-button {
  height: 32px;
  padding: 0 12px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  flex: 0 0 auto;
  border: 1px solid
    color-mix(in srgb, var(--inv-accent, var(--fz-accent)) 32%, var(--fz-line));
  border-radius: 8px;
  background: color-mix(
    in srgb,
    var(--inv-accent, var(--fz-accent)) 8%,
    var(--fz-surface)
  );
  color: var(--inv-accent, var(--fz-accent));
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
  cursor: pointer;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease,
    color 0.14s ease;
}

.investment-add-asset-button svg {
  width: 14px;
  height: 14px;
  flex: 0 0 auto;
  fill: none;
  stroke: currentColor;
  stroke-linecap: round;
  stroke-width: 2;
}

.investment-add-asset-button:hover:not(:disabled) {
  border-color: color-mix(
    in srgb,
    var(--inv-accent, var(--fz-accent)) 55%,
    var(--fz-line)
  );
  background: color-mix(
    in srgb,
    var(--inv-accent, var(--fz-accent)) 14%,
    var(--fz-surface)
  );
}

.investment-add-asset-button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.investment-add-asset-button:focus-visible {
  outline: 2px solid var(--inv-accent, var(--fz-accent));
  outline-offset: 2px;
}
</style>
