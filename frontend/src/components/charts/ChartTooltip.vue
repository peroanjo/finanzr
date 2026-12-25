<script setup lang="ts">
export type TooltipTone = "neutral" | "positive" | "negative";

export interface ChartTooltipRow {
  key: string;
  label: string;
  value: string;
  color?: string;
  dashed?: boolean;
  tone?: TooltipTone;
}

export interface ChartTooltipFooter {
  label: string;
  value: string;
  tone?: TooltipTone;
}

const props = withDefaults(
  defineProps<{
    title: string;
    headline?: string;
    headlineTone?: TooltipTone;
    accentColor?: string;
    rows?: ChartTooltipRow[];
    footer?: ChartTooltipFooter | null;
    leftPercent: number;
    topPx?: number;
    alignRight?: boolean;
  }>(),
  {
    headline: "",
    headlineTone: "neutral",
    accentColor: "",
    rows: () => [],
    footer: null,
    topPx: 10,
    alignRight: false,
  },
);
</script>

<template>
  <div
    class="fz-chart-tip"
    :class="{
      'is-right': props.alignRight,
      'has-accent': Boolean(props.accentColor),
    }"
    :style="{
      left: `${Math.min(Math.max(props.leftPercent, 6), 94)}%`,
      top: `${props.topPx}px`,
      '--fz-tip-accent-color': props.accentColor || undefined,
    }"
    aria-hidden="true"
  >
    <span v-if="props.accentColor" class="fz-tip-accent" />
    <div
      class="fz-tip-head"
      :class="{ 'has-body': Boolean(props.rows.length || props.footer) }"
    >
      <span class="fz-tip-title">{{ props.title }}</span>
      <strong
        v-if="props.headline"
        class="fz-tip-headline"
        :class="{
          'is-positive': props.headlineTone === 'positive',
          'is-negative': props.headlineTone === 'negative',
        }"
      >
        {{ props.headline }}
      </strong>
    </div>

    <ul v-if="props.rows.length" class="fz-tip-list">
      <li
        v-for="row in props.rows"
        :key="row.key"
        class="fz-tip-row"
        :class="{ 'no-dot': !row.color && !row.dashed }"
      >
        <i
          v-if="row.color || row.dashed"
          class="fz-tip-dot"
          :class="{ 'is-dashed': row.dashed }"
          :style="
            row.dashed
              ? { borderTopColor: row.color || 'var(--fz-tip-muted)' }
              : { background: row.color }
          "
        />
        <span class="fz-tip-label">{{ row.label }}</span>
        <strong
          class="fz-tip-val"
          :class="{
            'is-positive': row.tone === 'positive',
            'is-negative': row.tone === 'negative',
          }"
        >
          {{ row.value }}
        </strong>
      </li>
    </ul>

    <div v-if="props.footer" class="fz-tip-foot">
      <span class="fz-tip-label">{{ props.footer.label }}</span>
      <strong
        class="fz-tip-val"
        :class="{
          'is-positive': props.footer.tone === 'positive',
          'is-negative': props.footer.tone === 'negative',
        }"
      >
        {{ props.footer.value }}
      </strong>
    </div>
  </div>
</template>
