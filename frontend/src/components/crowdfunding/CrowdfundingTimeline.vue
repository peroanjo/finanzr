<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

export interface TimelineProjectItem {
  id: string;
  name: string;
  platform: string;
  color: string;
  startMs: number;
  endMs: number;
  startLabel: string;
  endLabel: string;
  liveCapital: number;
  expectedNet: number;
  irrLabel: string;
  countdownLabel: string;
  overdue: boolean;
  progress: number;
}

const props = defineProps<{
  items: TimelineProjectItem[];
  todayLabel: string;
  emptyLabel: string;
  timelineLabel: string;
}>();

const emit = defineEmits<{
  select: [id: string];
}>();

const { n, locale } = useI18n();
const hoveredId = ref<string | null>(null);

const nowMs = computed(() => {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return today.getTime();
});

const bounds = computed(() => {
  if (!props.items.length) {
    const now = nowMs.value;
    return { min: now, max: now + 1 };
  }
  const allStarts = props.items.map((item) => item.startMs);
  const allEnds = props.items.map((item) => item.endMs);
  const rawMin = Math.min(...allStarts, nowMs.value);
  const rawMax = Math.max(...allEnds, nowMs.value);
  const span = Math.max(rawMax - rawMin, 86_400_000 * 30);
  const pad = span * 0.04;
  return {
    min: rawMin - pad,
    max: rawMax + pad,
  };
});

function pctFor(ms: number): number {
  const { min, max } = bounds.value;
  return Math.max(0, Math.min(100, ((ms - min) / (max - min || 1)) * 100));
}

const todayPct = computed(() => pctFor(nowMs.value));
const todayTagPct = computed(() => Math.max(5, Math.min(95, todayPct.value)));

const axisTicks = computed(() => {
  const { min, max } = bounds.value;
  if (!props.items.length || max <= min) return [];
  const count = 4;
  const formatter = new Intl.DateTimeFormat(locale.value, {
    month: "short",
    year: "2-digit",
  });
  return Array.from({ length: count + 1 }, (_, i) => {
    const ratio = i / count;
    const ms = min + (max - min) * ratio;
    return {
      pct: ratio * 100,
      label: formatter.format(new Date(ms)).replace(".", ""),
      align: i === 0 ? "start" : i === count ? "end" : "center",
    };
  });
});

const rows = computed(() =>
  props.items.map((item) => {
    const startPct = pctFor(item.startMs);
    const endPct = pctFor(item.endMs);
    const widthPct = Math.max(2.5, endPct - startPct);
    const elapsedEndPct = Math.min(endPct, Math.max(startPct, todayPct.value));
    const elapsedRatio =
      endPct > startPct
        ? Math.max(
            0,
            Math.min(
              100,
              ((elapsedEndPct - startPct) / (endPct - startPct)) * 100,
            ),
          )
        : 100;
    return {
      ...item,
      startPct,
      widthPct,
      elapsedRatio,
    };
  }),
);
</script>

<template>
  <div v-if="rows.length" class="cft-wrap" :aria-label="props.timelineLabel">
    <!-- Chronological axis header -->
    <div class="cft-axis-row" aria-hidden="true">
      <div class="cft-axis-spacer" />
      <div class="cft-axis-track">
        <span
          v-for="(tick, idx) in axisTicks"
          :key="idx"
          class="cft-axis-tick"
          :class="`is-${tick.align}`"
          :style="{ left: `${tick.pct}%` }"
        >
          {{ tick.label }}
        </span>
        <span class="cft-today-tag" :style="{ left: `${todayTagPct}%` }">
          {{ todayLabel }}
        </span>
      </div>
      <div class="cft-axis-spacer-right" />
    </div>

    <!-- Runway rows -->
    <div class="cft-rows">
      <button
        v-for="row in rows"
        :key="row.id"
        type="button"
        class="cft-row"
        :class="{
          'is-active': hoveredId === row.id,
          'is-dimmed': hoveredId !== null && hoveredId !== row.id,
        }"
        @mouseenter="hoveredId = row.id"
        @mouseleave="hoveredId = null"
        @click="emit('select', row.id)"
      >
        <span class="cft-identity">
          <i
            class="cft-dot"
            :style="{
              background: row.overdue ? 'var(--fz-negative)' : row.color,
            }"
            aria-hidden="true"
          />
          <span class="cft-identity-text">
            <strong>{{ row.name }}</strong>
            <small>{{ row.platform }} · {{ row.irrLabel }}</small>
          </span>
        </span>

        <span class="cft-runway" aria-hidden="true">
          <span
            v-for="(tick, idx) in axisTicks"
            :key="idx"
            class="cft-grid-v"
            :style="{ left: `${tick.pct}%` }"
          />
          <span class="cft-today-line" :style="{ left: `${todayPct}%` }" />
          <span
            class="cft-bar"
            :class="{ 'is-overdue': row.overdue }"
            :style="{
              left: `${row.startPct}%`,
              width: `${row.widthPct}%`,
              '--bar-color': row.overdue ? 'var(--fz-negative)' : row.color,
            }"
          >
            <i
              class="cft-bar-elapsed"
              :class="{ 'is-full': row.elapsedRatio >= 99.5 }"
              :style="{ width: `${row.elapsedRatio}%` }"
            />
          </span>
        </span>

        <span class="cft-figures">
          <strong>{{ n(row.liveCapital, "currency") }}</strong>
          <small :class="{ 'is-overdue': row.overdue }">
            {{ row.endLabel }} · {{ row.countdownLabel }}
          </small>
        </span>
      </button>
    </div>
  </div>
  <p v-else class="cft-empty">{{ emptyLabel }}</p>
</template>

<style scoped>
.cft-wrap {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.cft-axis-row {
  display: grid;
  grid-template-columns: minmax(150px, 210px) minmax(0, 1fr) minmax(
      145px,
      190px
    );
  align-items: end;
  gap: 18px;
  padding: 0 8px 6px;
}

.cft-axis-track {
  position: relative;
  height: 30px;
}

.cft-axis-tick {
  position: absolute;
  bottom: 0;
  transform: translateX(-50%);
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  font-size: 10px;
  font-weight: 500;
  color: var(--fz-muted);
  white-space: nowrap;
}

.cft-axis-tick.is-start {
  transform: translateX(0);
}

.cft-axis-tick.is-end {
  transform: translateX(-100%);
}

.cft-today-tag {
  position: absolute;
  top: 0;
  transform: translateX(-50%);
  padding: 1px 6px;
  border-radius: 4px;
  background: color-mix(in srgb, var(--fz-accent) 14%, var(--fz-surface));
  color: var(--fz-accent);
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  font-size: 9.5px;
  font-weight: 700;
  white-space: nowrap;
}

.cft-rows {
  display: flex;
  flex-direction: column;
}

.cft-row {
  display: grid;
  grid-template-columns: minmax(150px, 210px) minmax(0, 1fr) minmax(
      145px,
      190px
    );
  align-items: center;
  gap: 18px;
  width: 100%;
  padding: 10px 8px;
  border: 0;
  border-top: 1px solid color-mix(in srgb, var(--fz-line) 72%, transparent);
  border-radius: 9px;
  background: transparent;
  color: inherit;
  text-align: left;
  cursor: pointer;
  transition:
    background 0.14s ease,
    opacity 0.16s ease;
}

.cft-row:first-child {
  border-top-color: var(--fz-line);
}

.cft-row:hover,
.cft-row.is-active {
  background: color-mix(in srgb, var(--fz-surface-soft) 64%, transparent);
}

.cft-row.is-dimmed {
  opacity: 0.48;
}

.cft-identity {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.cft-dot {
  width: 8px;
  height: 8px;
  flex: 0 0 auto;
  border-radius: 2.5px;
}

.cft-identity-text {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.cft-identity-text strong {
  font-size: 13px;
  font-weight: 620;
  color: var(--fz-ink);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.cft-identity-text small {
  font-size: 11px;
  color: var(--fz-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.cft-runway {
  position: relative;
  height: 28px;
  display: block;
}

.cft-grid-v {
  position: absolute;
  top: 0;
  bottom: 0;
  width: 1px;
  background: color-mix(in srgb, var(--fz-line) 55%, transparent);
}

.cft-today-line {
  position: absolute;
  top: -10px;
  bottom: -10px;
  width: 1.5px;
  background: color-mix(in srgb, var(--fz-accent) 45%, transparent);
  z-index: 2;
}

.cft-bar {
  position: absolute;
  top: 50%;
  height: 11px;
  transform: translateY(-50%);
  border-radius: 999px;
  border: 1px solid color-mix(in srgb, var(--bar-color) 28%, transparent);
  background: color-mix(in srgb, var(--bar-color) 18%, var(--fz-surface-soft));
  overflow: hidden;
  z-index: 1;
}

.cft-bar-elapsed {
  display: block;
  height: 100%;
  border-radius: 999px 0 0 999px;
  background: var(--bar-color);
}

.cft-bar-elapsed.is-full {
  border-radius: 999px;
}

.cft-figures {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.cft-figures strong {
  font-size: 13px;
  font-weight: 650;
  color: var(--fz-ink);
}

.cft-figures small {
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  font-size: 10.5px;
  color: var(--fz-muted);
  white-space: nowrap;
}

.cft-figures small.is-overdue {
  color: var(--fz-negative);
  font-weight: 650;
}

.cft-empty {
  margin: 0;
  padding: 20px;
  text-align: center;
  border: 1px dashed var(--fz-line);
  border-radius: 12px;
  color: var(--fz-muted);
  font-size: 12.5px;
}

@media (max-width: 820px) {
  .cft-axis-row {
    display: none;
  }
  .cft-row {
    grid-template-columns: minmax(0, 1fr) auto;
    row-gap: 8px;
  }
  .cft-runway {
    grid-column: 1 / -1;
    order: 3;
    height: 14px;
  }
  .cft-today-line {
    top: 0;
    bottom: 0;
  }
}
</style>
