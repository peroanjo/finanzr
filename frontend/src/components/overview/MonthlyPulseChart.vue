<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import ChartTooltip, { type ChartTooltipRow } from "../charts/ChartTooltip.vue";
import { reportingCurrency } from "../../i18n";
import { formatCompactCurrency, niceScale } from "./overviewPalette";

export interface MonthlyPulseSeries {
  key: "savings" | "interest" | "pnl";
  label: string;
  values: number[];
}

const props = defineProps<{
  labels: string[];
  values: number[];
  series: MonthlyPulseSeries[];
  selectedIndex: number;
  selectedMonth: string;
  chartLabel: string;
  averagePrefix: string;
}>();

const emit = defineEmits<{
  select: [index: number];
  preview: [index: number | null];
}>();

const { locale, n } = useI18n();
const containerRef = ref<HTMLDivElement | null>(null);
const containerWidth = ref(640);
const hoveredIndex = ref<number | null>(null);

let resizeObserver: ResizeObserver | null = null;

const chartHeight = 224;
const padTop = 18;
const padBottom = 28;
const padLeft = 4;
const padRight = 72;

const plotWidth = computed(() =>
  Math.max(160, containerWidth.value - padLeft - padRight),
);
const plotHeight = chartHeight - padTop - padBottom;

onMounted(() => {
  if (!containerRef.value) return;
  containerWidth.value = Math.max(
    260,
    Math.round(containerRef.value.clientWidth || 640),
  );
  if (typeof ResizeObserver !== "undefined") {
    resizeObserver = new ResizeObserver((entries) => {
      const width = entries[0]?.contentRect.width;
      if (width && width > 120) containerWidth.value = Math.round(width);
    });
    resizeObserver.observe(containerRef.value);
  }
});

onBeforeUnmount(() => {
  resizeObserver?.disconnect();
});

const scale = computed(() => {
  let min = 0;
  let max = 0;
  for (let i = 0; i < props.labels.length; i += 1) {
    let pos = 0;
    let neg = 0;
    for (const s of props.series) {
      const v = s.values[i] ?? 0;
      if (v >= 0) pos += v;
      else neg += v;
    }
    if (pos > max) max = pos;
    if (neg < min) min = neg;
  }
  if (min === 0 && max === 0) return { min: -10, max: 10, ticks: [-10, 0, 10] };
  return niceScale(min, max, 4);
});

const stackedBounds = computed(() => ({
  min: scale.value.min,
  max: scale.value.max,
}));

function yFor(value: number): number {
  const { min, max } = stackedBounds.value;
  const ratio = (value - min) / (max - min || 1);
  return padTop + plotHeight * (1 - ratio);
}

const zeroY = computed(() => yFor(0));

const averageValue = computed(() => {
  if (!props.values.length) return null;
  const sum = props.values.reduce((acc, v) => acc + v, 0);
  return sum / props.values.length;
});

const averageY = computed(() =>
  averageValue.value === null ? null : yFor(averageValue.value),
);

const averageLabel = computed(() => {
  if (averageValue.value === null) return "";
  const formatted = formatCompactCurrency(
    Math.abs(averageValue.value),
    locale.value,
    reportingCurrency.value,
  );
  const sign = averageValue.value >= 0 ? "+" : "−";
  return `${props.averagePrefix} ${sign}${formatted}`;
});

const averagePillWidth = computed(() =>
  Math.max(66, averageLabel.value.length * 6.3 + 14),
);

const yTicks = computed(() =>
  scale.value.ticks.map((value) => ({
    value,
    y: yFor(value),
    label:
      value === 0
        ? "0"
        : formatCompactCurrency(value, locale.value, reportingCurrency.value),
  })),
);

const columnWidth = computed(() =>
  props.labels.length ? plotWidth.value / props.labels.length : 0,
);

const barWidth = computed(() => {
  const col = columnWidth.value;
  if (!col) return 0;
  return Math.max(5, Math.min(26, col * 0.62));
});

function segmentColor(key: MonthlyPulseSeries["key"], value: number): string {
  if (key === "savings") {
    return value >= 0 ? "var(--ov-bar-savings)" : "var(--ov-bar-outflow)";
  }
  if (key === "interest") {
    return "var(--ov-bar-interest)";
  }
  return value >= 0 ? "var(--ov-bar-pnl)" : "var(--ov-bar-pnl-neg)";
}

interface BarSegment {
  key: string;
  x: number;
  y: number;
  width: number;
  height: number;
  fill: string;
}

interface BarColumn {
  index: number;
  label: string;
  centerX: number;
  colX: number;
  colWidth: number;
  posSegments: BarSegment[];
  negSegments: BarSegment[];
  posClip: { x: number; y: number; width: number; height: number } | null;
  negClip: { x: number; y: number; width: number; height: number } | null;
}

const columns = computed<BarColumn[]>(() => {
  const count = props.labels.length;
  const colW = columnWidth.value;
  const bW = barWidth.value;
  const zY = zeroY.value;

  return Array.from({ length: count }, (_, index) => {
    const colX = padLeft + index * colW;
    const centerX = colX + colW / 2;
    const barX = centerX - bW / 2;

    let posAcc = 0;
    let negAcc = 0;
    const posSegments: BarSegment[] = [];
    const negSegments: BarSegment[] = [];

    for (const s of props.series) {
      const value = s.values[index] ?? 0;
      if (!value) continue;
      if (value > 0) {
        const yBottom = yFor(posAcc);
        posAcc += value;
        const yTop = yFor(posAcc);
        const h = Math.max(0.5, yBottom - yTop);
        posSegments.push({
          key: s.key,
          x: barX,
          y: yTop,
          width: bW,
          height: h,
          fill: segmentColor(s.key, value),
        });
      } else {
        const yTop = yFor(negAcc);
        negAcc += value;
        const yBottom = yFor(negAcc);
        const h = Math.max(0.5, yBottom - yTop);
        negSegments.push({
          key: s.key,
          x: barX,
          y: yTop,
          width: bW,
          height: h,
          fill: segmentColor(s.key, value),
        });
      }
    }

    const posClip = posSegments.length
      ? {
          x: barX,
          y: yFor(posAcc),
          width: bW,
          height: Math.max(0.5, zY - yFor(posAcc)),
        }
      : null;

    const negClip = negSegments.length
      ? {
          x: barX,
          y: zY,
          width: bW,
          height: Math.max(0.5, yFor(negAcc) - zY),
        }
      : null;

    return {
      index,
      label: props.labels[index] ?? "",
      centerX,
      colX,
      colWidth: colW,
      posSegments,
      negSegments,
      posClip,
      negClip,
    };
  });
});

function roundedTopRectPath(
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
): string {
  const rad = Math.min(r, w / 2, h);
  return `M ${x} ${y + h} L ${x} ${y + rad} Q ${x} ${y} ${x + rad} ${y} L ${x + w - rad} ${y} Q ${x + w} ${y} ${x + w} ${y + rad} L ${x + w} ${y + h} Z`;
}

function roundedBottomRectPath(
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
): string {
  const rad = Math.min(r, w / 2, h);
  return `M ${x} ${y} L ${x + w} ${y} L ${x + w} ${y + h - rad} Q ${x + w} ${y + h} ${x + w - rad} ${y + h} L ${x + rad} ${y + h} Q ${x} ${y + h} ${x} ${y + h - rad} Z`;
}

const xTicks = computed(() => {
  const count = props.labels.length;
  if (!count) return [];
  const maxLabels =
    containerWidth.value < 420 ? 4 : containerWidth.value < 640 ? 6 : 8;
  const step = Math.max(1, Math.ceil(count / maxLabels));
  return columns.value.filter((_, i) => (count - 1 - i) % step === 0);
});

const highlightedIndex = computed(() =>
  hoveredIndex.value !== null ? hoveredIndex.value : props.selectedIndex,
);

const signedMoney = (value: number) =>
  `${value >= 0 ? "+" : "−"}${n(Math.abs(value), "currency")}`;

const hoveredTooltip = computed(() => {
  const idx = hoveredIndex.value;
  if (idx === null || idx < 0 || idx >= columns.value.length) return null;
  const col = columns.value[idx];
  const total = props.values[idx] ?? 0;
  const rows: ChartTooltipRow[] = props.series
    .map((s) => {
      const val = s.values[idx] ?? 0;
      return {
        key: s.key,
        label: s.label,
        color: segmentColor(s.key, val),
        value: val === 0 ? n(0, "currency") : signedMoney(val),
        tone: (val > 0 ? "positive" : val < 0 ? "negative" : "neutral") as
          "positive" | "negative" | "neutral",
        raw: val,
      };
    })
    .filter((item) => item.raw !== 0)
    .map(({ raw: _raw, ...row }) => row);

  const leftPercent = (col.centerX / containerWidth.value) * 100;
  return {
    title: col.label,
    headline: total === 0 ? n(0, "currency") : signedMoney(total),
    headlineTone: (total > 0
      ? "positive"
      : total < 0
        ? "negative"
        : "neutral") as "positive" | "negative" | "neutral",
    accentColor:
      total > 0
        ? "var(--fz-accent)"
        : total < 0
          ? "var(--fz-negative)"
          : "var(--fz-muted)",
    rows,
    leftPercent,
  };
});

function setPreview(index: number | null) {
  if (hoveredIndex.value === index) return;
  hoveredIndex.value = index;
  emit("preview", index);
}

function onSelectColumn(index: number) {
  hoveredIndex.value = null;
  emit("select", index);
}

function onKeydown(event: KeyboardEvent) {
  const count = props.labels.length;
  if (!count) return;
  if (event.key === "ArrowLeft") {
    event.preventDefault();
    onSelectColumn(Math.max(0, props.selectedIndex - 1));
  } else if (event.key === "ArrowRight") {
    event.preventDefault();
    onSelectColumn(Math.min(count - 1, props.selectedIndex + 1));
  }
}
</script>

<template>
  <div
    ref="containerRef"
    class="mp-chart"
    tabindex="0"
    role="group"
    :aria-label="`${props.chartLabel} (${props.selectedMonth})`"
    @pointerleave="setPreview(null)"
    @keydown="onKeydown"
  >
    <svg
      class="mp-svg"
      :viewBox="`0 0 ${containerWidth} ${chartHeight}`"
      preserveAspectRatio="none"
    >
      <defs>
        <template v-for="col in columns" :key="`clip-${col.index}`">
          <clipPath v-if="col.posClip" :id="`mp-pos-${col.index}`">
            <path
              :d="
                roundedTopRectPath(
                  col.posClip.x,
                  col.posClip.y,
                  col.posClip.width,
                  col.posClip.height,
                  3.5,
                )
              "
            />
          </clipPath>
          <clipPath v-if="col.negClip" :id="`mp-neg-${col.index}`">
            <path
              :d="
                roundedBottomRectPath(
                  col.negClip.x,
                  col.negClip.y,
                  col.negClip.width,
                  col.negClip.height,
                  3.5,
                )
              "
            />
          </clipPath>
        </template>
      </defs>

      <!-- Horizontal scale guides -->
      <g class="mp-grid">
        <template v-for="(tick, idx) in yTicks" :key="idx">
          <line
            :x1="padLeft"
            :x2="padLeft + plotWidth"
            :y1="tick.y"
            :y2="tick.y"
            class="mp-grid-line"
            :class="{ 'is-zero': tick.value === 0 }"
          />
          <text
            :x="containerWidth - 2"
            :y="tick.y + 3.5"
            text-anchor="end"
            class="mp-axis-label"
          >
            {{ tick.label }}
          </text>
        </template>
      </g>

      <!-- Interactive columns & stacked bars -->
      <g>
        <g
          v-for="col in columns"
          :key="col.index"
          class="mp-col"
          :class="{
            'is-active': highlightedIndex === col.index,
            'is-dimmed':
              highlightedIndex !== null && highlightedIndex !== col.index,
          }"
          @pointerenter="setPreview(col.index)"
          @click="onSelectColumn(col.index)"
        >
          <rect
            :x="col.colX + 1"
            :y="padTop - 4"
            :width="Math.max(0, col.colWidth - 2)"
            :height="plotHeight + 8"
            rx="6"
            class="mp-col-bg"
          />

          <g
            v-if="col.posSegments.length"
            :clip-path="`url(#mp-pos-${col.index})`"
          >
            <rect
              v-for="seg in col.posSegments"
              :key="seg.key"
              :x="seg.x"
              :y="seg.y"
              :width="seg.width"
              :height="seg.height"
              :fill="seg.fill"
              class="mp-bar-seg"
            />
          </g>

          <g
            v-if="col.negSegments.length"
            :clip-path="`url(#mp-neg-${col.index})`"
          >
            <rect
              v-for="seg in col.negSegments"
              :key="seg.key"
              :x="seg.x"
              :y="seg.y"
              :width="seg.width"
              :height="seg.height"
              :fill="seg.fill"
              class="mp-bar-seg"
            />
          </g>
        </g>
      </g>

      <!-- Monthly average dashed guide with clean pill backdrop -->
      <g v-if="averageY !== null" class="mp-avg">
        <line
          :x1="padLeft"
          :x2="padLeft + plotWidth"
          :y1="averageY"
          :y2="averageY"
          class="mp-avg-line"
        />
        <rect
          :x="padLeft + plotWidth - averagePillWidth"
          :y="Math.max(padTop, averageY - 19)"
          :width="averagePillWidth"
          height="16"
          rx="4"
          class="mp-avg-pill"
        />
        <text
          :x="padLeft + plotWidth - 7"
          :y="Math.max(padTop + 11.5, averageY - 7.5)"
          text-anchor="end"
          class="mp-avg-label"
        >
          {{ averageLabel }}
        </text>
      </g>

      <!-- Sparse X-axis labels -->
      <g class="mp-x-axis">
        <text
          v-for="col in xTicks"
          :key="`x-${col.index}`"
          :x="col.centerX"
          :y="chartHeight - 6"
          text-anchor="middle"
          class="mp-axis-label"
          :class="{ 'is-selected': highlightedIndex === col.index }"
        >
          {{ col.label }}
        </text>
      </g>
    </svg>

    <ChartTooltip
      v-if="hoveredTooltip"
      :title="hoveredTooltip.title"
      :headline="hoveredTooltip.headline"
      :headline-tone="hoveredTooltip.headlineTone"
      :accent-color="hoveredTooltip.accentColor"
      :rows="hoveredTooltip.rows"
      :left-percent="hoveredTooltip.leftPercent"
      :align-right="hoveredTooltip.leftPercent > 58"
      :top-px="6"
    />
  </div>
</template>

<style scoped>
.mp-chart {
  position: relative;
  width: 100%;
  height: 224px;
  outline: none;
  user-select: none;
}

.mp-chart:focus-visible {
  outline: 2px solid var(--fz-accent);
  outline-offset: 4px;
  border-radius: 8px;
}

.mp-svg {
  display: block;
  width: 100%;
  height: 100%;
  overflow: visible;
}

.mp-grid-line {
  stroke: var(--fz-chart-grid);
  stroke-width: 1;
}

.mp-grid-line.is-zero {
  stroke: color-mix(in srgb, var(--fz-ink) 22%, transparent);
}

.mp-axis-label {
  fill: var(--fz-muted);
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  font-size: 10.5px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}

.mp-axis-label.is-selected {
  fill: var(--fz-ink);
  font-weight: 650;
}

.mp-col {
  cursor: pointer;
}

.mp-col-bg {
  fill: transparent;
  transition: fill 0.14s ease;
}

.mp-col.is-active .mp-col-bg {
  fill: color-mix(in srgb, var(--fz-ink) 5.5%, transparent);
}

.mp-bar-seg {
  transition: opacity 0.16s ease;
}

.mp-col.is-dimmed .mp-bar-seg {
  opacity: 0.45;
}

.mp-avg-line {
  stroke: color-mix(in srgb, var(--fz-muted) 65%, transparent);
  stroke-width: 1;
  stroke-dasharray: 3 4;
  pointer-events: none;
}

.mp-avg-pill {
  fill: var(--fz-surface);
  stroke: var(--fz-line);
  stroke-width: 1;
  pointer-events: none;
}

.mp-avg-label {
  fill: var(--fz-muted);
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  font-size: 9.5px;
  font-weight: 600;
  pointer-events: none;
}
</style>
