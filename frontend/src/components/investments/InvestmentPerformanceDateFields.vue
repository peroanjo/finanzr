<script setup lang="ts">
defineProps<{
  fromLabel: string;
  toLabel: string;
  showSeparator?: boolean;
}>();

const start = defineModel<string>("start", { required: true });
const end = defineModel<string>("end", { required: true });
</script>

<template>
  <div>
    <label>
      <span>{{ fromLabel }}</span>
      <input v-model="start" type="date" :max="end" required />
    </label>
    <span v-if="showSeparator" aria-hidden="true">→</span>
    <label>
      <span>{{ toLabel }}</span>
      <input v-model="end" type="date" :min="start" required />
    </label>
  </div>
</template>
