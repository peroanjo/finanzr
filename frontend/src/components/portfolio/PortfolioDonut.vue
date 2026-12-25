<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

export interface PortfolioExposureItem {
  key: string;
  rawKey: string;
  label: string;
  subtitle: string;
  value: number;
  share: number;
  color: string;
  clickable?: boolean;
  activeFilter?: boolean;
}

const props = defineProps<{
  items: PortfolioExposureItem[];
  centerCount: number;
  centerLabel: string;
  legendAriaLabel: string;
  emptyLabel: string;
}>();

const emit = defineEmits<{
  select: [item: PortfolioExposureItem];
}>();

const { n } = useI18n();
const hoveredKey = ref<string | null>(null);

const positiveItems = computed(() =>
  props.items.filter((item) => item.share > 0),
);

const activeItem = computed(
  () =>
    positiveItems.value.find((item) => item.key === hoveredKey.value) ?? null,
);

const outerRadius = 94;
const innerRadius = 66;
const cx = 110;
const cy = 110;

const slices = computed(() => {
  const list = positiveItems.value;
  if (!list.length) return [];
  const gapAngle = list.length > 1 ? 0.022 : 0;
  let angle = -Math.PI / 2;

  return list.map((item) => {
    const rawSweep = item.share * Math.PI * 2;
    const effectiveGap = Math.min(gapAngle, rawSweep * 0.35);
    const start = angle + effectiveGap / 2;
    const end = angle + rawSweep - effectiveGap / 2;
    const mid = (start + end) / 2;
    angle += rawSweep;

    const pt = (r: number, a: number) =>
      `${(cx + r * Math.cos(a)).toFixed(2)} ${(cy + r * Math.sin(a)).toFixed(2)}`;

    const path = [
      `M ${pt(outerRadius, start)}`,
      `A ${outerRadius} ${outerRadius} 0 0 1 ${pt(outerRadius, mid)}`,
      `A ${outerRadius} ${outerRadius} 0 0 1 ${pt(outerRadius, end)}`,
      `L ${pt(innerRadius, end)}`,
      `A ${innerRadius} ${innerRadius} 0 0 0 ${pt(innerRadius, mid)}`,
      `A ${innerRadius} ${innerRadius} 0 0 0 ${pt(innerRadius, start)}`,
      "Z",
    ].join(" ");

    const nudge =
      list.length > 1
        ? `translate(${(Math.cos(mid) * 4).toFixed(2)}px, ${(Math.sin(mid) * 4).toFixed(2)}px)`
        : "none";

    return {
      ...item,
      path,
      nudge,
    };
  });
});

function handleSelect(item: PortfolioExposureItem) {
  if (item.clickable) emit("select", item);
}
</script>

<template>
  <div class="pd-layout" :class="{ 'has-hover': Boolean(activeItem) }">
    <div class="pd-ring-wrap">
      <div v-if="slices.length" class="pd-ring">
        <svg viewBox="0 0 220 220" class="pd-svg" aria-hidden="true">
          <g
            v-for="slice in slices"
            :key="slice.key"
            class="pd-slice"
            :class="{
              'is-active': activeItem?.key === slice.key,
              'is-dimmed': activeItem !== null && activeItem.key !== slice.key,
              'is-clickable': slice.clickable,
            }"
            :style="{ '--slice-nudge': slice.nudge }"
            @mouseenter="hoveredKey = slice.key"
            @mouseleave="hoveredKey = null"
            @click="handleSelect(slice)"
          >
            <path :d="slice.path" :fill="slice.color" class="pd-slice-path" />
          </g>
        </svg>

        <div class="pd-center" aria-hidden="true">
          <template v-if="activeItem">
            <span class="pd-center-eyebrow">{{ activeItem.label }}</span>
            <strong class="pd-center-value">{{
              n(activeItem.value, "currency")
            }}</strong>
            <small class="pd-center-share">{{
              n(activeItem.share, "percent")
            }}</small>
          </template>
          <template v-else>
            <strong class="pd-center-count">{{ centerCount }}</strong>
            <span class="pd-center-label">{{ centerLabel }}</span>
          </template>
        </div>
      </div>

      <div v-else class="pd-empty-ring">{{ emptyLabel }}</div>
    </div>

    <div class="pd-legend" role="region" :aria-label="legendAriaLabel">
      <template v-if="items.length">
        <button
          v-for="item in items"
          :key="item.key"
          type="button"
          class="pd-row"
          :class="{
            'is-active': activeItem?.key === item.key,
            'is-dimmed': activeItem !== null && activeItem.key !== item.key,
            'is-filtered': item.activeFilter,
            'is-clickable': item.clickable,
          }"
          :style="{ '--row-color': item.color }"
          @mouseenter="hoveredKey = item.key"
          @mouseleave="hoveredKey = null"
          @focus="hoveredKey = item.key"
          @blur="hoveredKey = null"
          @click="handleSelect(item)"
        >
          <i class="pd-dot" aria-hidden="true" />
          <span class="pd-row-identity">
            <strong class="pd-row-name">{{ item.label }}</strong>
            <small class="pd-row-sub">{{ item.subtitle }}</small>
          </span>
          <span class="pd-row-bar" aria-hidden="true">
            <b :style="{ width: `${Math.max(item.share * 100, 1.5)}%` }" />
          </span>
          <span class="pd-row-metrics">
            <strong class="pd-row-value">{{
              n(item.value, "currency")
            }}</strong>
            <small class="pd-row-share">{{ n(item.share, "percent") }}</small>
          </span>
        </button>
      </template>
      <p v-else class="pd-empty-copy">{{ emptyLabel }}</p>
    </div>
  </div>
</template>

<style scoped>
.pd-layout {
  display: grid;
  grid-template-columns: 224px minmax(0, 1fr);
  gap: 28px 36px;
  align-items: center;
}

.pd-ring-wrap {
  display: grid;
  place-items: center;
}

.pd-ring {
  position: relative;
  width: 212px;
  height: 212px;
}

.pd-svg {
  display: block;
  width: 100%;
  height: 100%;
  overflow: visible;
}

.pd-slice {
  transition:
    transform 0.18s ease,
    opacity 0.18s ease;
}

.pd-slice.is-clickable {
  cursor: pointer;
}

.pd-slice.is-active {
  transform: var(--slice-nudge);
}

.pd-slice.is-dimmed {
  opacity: 0.34;
}

.pd-center {
  position: absolute;
  inset: 38px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 3px;
  pointer-events: none;
}

.pd-center-count {
  font-size: 30px;
  font-weight: 650;
  letter-spacing: -0.04em;
  line-height: 1;
  color: var(--fz-ink);
  font-variant-numeric: tabular-nums;
}

.pd-center-label {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--fz-muted);
}

.pd-center-eyebrow {
  max-width: 118px;
  font-size: 11px;
  font-weight: 600;
  color: var(--fz-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.pd-center-value {
  font-size: 15px;
  font-weight: 680;
  letter-spacing: -0.025em;
  color: var(--fz-ink);
  font-variant-numeric: tabular-nums;
}

.pd-center-share {
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  font-size: 11px;
  font-weight: 600;
  color: var(--fz-accent);
  font-variant-numeric: tabular-nums;
}

.pd-empty-ring {
  width: 196px;
  height: 196px;
  border-radius: 50%;
  border: 1px dashed var(--fz-line);
  display: grid;
  place-items: center;
  color: var(--fz-muted);
  font-size: 12px;
  text-align: center;
  padding: 18px;
}

.pd-legend {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.pd-row {
  display: grid;
  grid-template-columns: 9px minmax(110px, 1.4fr) minmax(60px, 0.9fr) auto;
  align-items: center;
  gap: 12px;
  width: 100%;
  padding: 10px 10px;
  border: 0;
  border-bottom: 1px solid color-mix(in srgb, var(--fz-line) 70%, transparent);
  border-radius: 9px;
  background: transparent;
  color: inherit;
  text-align: left;
  cursor: default;
  transition:
    background 0.14s ease,
    opacity 0.16s ease;
}

.pd-row:last-child {
  border-bottom: 0;
}

.pd-row.is-clickable {
  cursor: pointer;
}

.pd-row:hover,
.pd-row.is-active,
.pd-row.is-filtered {
  background: color-mix(in srgb, var(--fz-surface-soft) 68%, transparent);
}

.pd-row.is-dimmed {
  opacity: 0.44;
}

.pd-dot {
  width: 9px;
  height: 9px;
  border-radius: 3px;
  background: var(--row-color);
}

.pd-row-identity {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.pd-row-name {
  font-size: 13px;
  font-weight: 620;
  color: var(--fz-ink);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.pd-row-sub {
  font-size: 11px;
  color: var(--fz-muted);
}

.pd-row-bar {
  height: 5px;
  border-radius: 999px;
  background: var(--fz-surface-soft);
  overflow: hidden;
}

.pd-row-bar b {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: var(--row-color);
}

.pd-row-metrics {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.pd-row-value {
  font-size: 13px;
  font-weight: 650;
  color: var(--fz-ink);
}

.pd-row-share {
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  font-size: 11px;
  color: var(--fz-muted);
}

.pd-empty-copy {
  margin: 0;
  font-size: 13px;
  color: var(--fz-muted);
}

@media (max-width: 820px) {
  .pd-layout {
    grid-template-columns: 1fr;
    gap: 20px;
  }
}

@media (max-width: 560px) {
  .pd-row {
    grid-template-columns: 9px minmax(0, 1fr) auto;
  }
  .pd-row-bar {
    display: none;
  }
}
</style>
