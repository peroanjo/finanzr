<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import ChartTooltip, { type ChartTooltipRow } from "../charts/ChartTooltip.vue";
import {
  activeBoundaryPath,
  buildMonotonePath,
  computeMonotoneSegments,
  reverseSegmentsToPath,
  segmentsToPath,
} from "../charts/monotoneCurve";
import { reportingCurrency } from "../../i18n";
import { formatCompactCurrency, niceScale } from "./overviewPalette";

export interface TrajectorySeries {
  key: string;
  label: string;
  color: string;
  values: number[];
}

const props = defineProps<{
  labels: string[];
  values: number[];
  series: TrajectorySeries[];
  mode: "total" | "composition";
  highlightedKey?: string | null;
  chartLabel: string;
  totalLabel: string;
}>();

const emit = defineEmits<{
  hover: [index: number | null];
}>();

const { locale, n } = useI18n();
const containerRef = ref<HTMLDivElement | null>(null);
const containerWidth = ref(760);
const activeIndex = ref<number | null>(null);

let resizeObserver: ResizeObserver | null = null;

const chartHeight = 248;
const padTop = 18;
const padBottom = 30;
const padLeft = 6;
const padRight = 82;

const plotWidth = computed(() =>
  Math.max(180, containerWidth.value - padLeft - padRight),
);
const plotHeight = chartHeight - padTop - padBottom;

onMounted(() => {
  if (!containerRef.value) return;
  containerWidth.value = Math.max(
    280,
    Math.round(containerRef.value.clientWidth || 760),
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

const activeSeries = computed(() => {
  const count = props.values.length;
  if (!count || !props.series.length) return [];
  // Stack larger / steadier wealth sources at the bottom so upper bands stay calm.
  return props.series
    .map((item, originalIndex) => ({
      item,
      originalIndex,
      weight: item.values.reduce((sum, v) => sum + Math.max(0, v), 0),
    }))
    .filter(({ weight }) => weight > 0)
    .sort((a, b) => b.weight - a.weight || a.originalIndex - b.originalIndex)
    .map(({ item }) => item);
});

const stackedLayers = computed(() => {
  const count = props.values.length;
  if (!count || !activeSeries.value.length) return [];
  const running = new Array<number>(count).fill(0);
  return activeSeries.value.map((item) => {
    const base = [...running];
    const top = item.values.map((val, idx) => {
      const next = running[idx] + Math.max(0, val);
      running[idx] = next;
      return next;
    });
    return { ...item, base, top };
  });
});

const scale = computed(() => {
  if (!props.values.length) {
    return { min: 0, max: 100, ticks: [0, 50, 100] };
  }
  // Keep a single shared Y-axis scale across Total and Composition so the
  // net-worth curve stays anchored in place while composition unfolds beneath it.
  if (stackedLayers.value.length) {
    const maxTop = Math.max(
      ...props.values,
      ...stackedLayers.value.at(-1)!.top,
      0,
    );
    const minVal = Math.min(0, ...props.values);
    return niceScale(minVal, maxTop, 4);
  }
  const rawMin = Math.min(...props.values);
  const rawMax = Math.max(...props.values);
  const span = rawMax - rawMin || Math.max(Math.abs(rawMax) * 0.15, 10);
  const paddedMin =
    rawMin >= 0 ? Math.max(0, rawMin - span * 0.08) : rawMin - span * 0.08;
  return niceScale(paddedMin, rawMax + span * 0.05, 4);
});

const bounds = computed(() => ({
  min: scale.value.min,
  max: scale.value.max,
}));

function xFor(index: number): number {
  const count = props.values.length;
  if (count <= 1) return padLeft + plotWidth.value / 2;
  return padLeft + (index / (count - 1)) * plotWidth.value;
}

function yFor(value: number): number {
  const { min, max } = bounds.value;
  const ratio = (value - min) / (max - min || 1);
  return padTop + plotHeight * (1 - ratio);
}

const yTicks = computed(() =>
  scale.value.ticks.map((value) => ({
    value,
    y: yFor(value),
    label: formatCompactCurrency(value, locale.value, reportingCurrency.value),
  })),
);

const xTicks = computed(() => {
  const count = props.labels.length;
  if (!count) return [];
  if (count === 1) return [{ index: 0, x: xFor(0), label: props.labels[0] }];
  const maxTicks =
    containerWidth.value < 460 ? 4 : containerWidth.value < 720 ? 5 : 6;
  if (count <= maxTicks) {
    return props.labels.map((label, index) => ({
      index,
      x: xFor(index),
      label,
    }));
  }
  const indices = new Set<number>([0, count - 1]);
  const slots = maxTicks - 1;
  for (let i = 1; i < slots; i += 1) {
    indices.add(Math.round((i * (count - 1)) / slots));
  }
  return [...indices]
    .sort((a, b) => a - b)
    .map((index) => ({ index, x: xFor(index), label: props.labels[index] }));
});

const totalPoints = computed(() =>
  props.values.map((value, index) => ({ x: xFor(index), y: yFor(value) })),
);

const totalLinePath = computed(() => buildMonotonePath(totalPoints.value));

const totalAreaPath = computed(() => {
  const pts = totalPoints.value;
  if (pts.length < 2) return "";
  const bottomY = (padTop + plotHeight).toFixed(2);
  return `${totalLinePath.value} L ${pts.at(-1)!.x.toFixed(2)} ${bottomY} L ${pts[0].x.toFixed(2)} ${bottomY} Z`;
});

const baselineY = computed(() =>
  props.values.length > 1 ? yFor(props.values[0]) : null,
);

const isNegativeTrend = computed(() => {
  if (props.values.length < 2) return false;
  return props.values.at(-1)! < props.values[0];
});

const chartId = Math.random().toString(36).slice(2, 8);
const totalGradientId = `wt-fill-${chartId}`;
const underTotalClipId = `wt-under-total-${chartId}`;

const stackedAreaPaths = computed(() => {
  const count = props.values.length;
  if (count < 2 || !stackedLayers.value.length) return [];
  const zeroPts = props.values.map((_, i) => ({ x: xFor(i), y: yFor(0) }));
  let prevSegments = computeMonotoneSegments(zeroPts);
  const lastIdx = stackedLayers.value.length - 1;

  return stackedLayers.value.map((layer, idx) => {
    const topPts = layer.top.map((v, i) => ({ x: xFor(i), y: yFor(v) }));
    const topSegments = computeMonotoneSegments(topPts, prevSegments);
    const areaPath = `${segmentsToPath(topSegments)} ${reverseSegmentsToPath(prevSegments)} Z`;
    const activeTopPath = activeBoundaryPath(topSegments, layer.values);
    const separatorPath = idx < lastIdx ? activeTopPath : "";
    prevSegments = topSegments;
    return {
      ...layer,
      areaPath,
      separatorPath,
      highlightPath: activeTopPath,
      gradientId: `wt-band-${chartId}-${idx}`,
    };
  });
});

const activeHighlightKey = computed(() =>
  props.mode === "composition" && props.highlightedKey
    ? props.highlightedKey
    : null,
);

const hoveredPoint = computed(() => {
  const idx = activeIndex.value;
  if (idx === null || idx < 0 || idx >= props.values.length) return null;
  return {
    index: idx,
    x: xFor(idx),
    y: yFor(props.values[idx]),
    value: props.values[idx],
    label: props.labels[idx] ?? "",
  };
});

const tooltipRows = computed<ChartTooltipRow[]>(() => {
  const idx = activeIndex.value;
  if (idx === null || props.mode !== "composition") return [];
  return props.series
    .map((item) => ({
      key: item.key,
      label: item.label,
      color: item.color,
      value: n(item.values[idx] ?? 0, "currency"),
      raw: item.values[idx] ?? 0,
    }))
    .filter((item) => item.raw !== 0)
    .sort((a, b) => b.raw - a.raw)
    .map(({ raw: _raw, ...row }) => row);
});

const tooltipAccentColor = computed(() => {
  if (props.mode === "composition") return "";
  return isNegativeTrend.value ? "var(--fz-negative)" : "var(--fz-accent)";
});

const tooltipLeftPercent = computed(() => {
  if (!hoveredPoint.value) return 50;
  return (hoveredPoint.value.x / containerWidth.value) * 100;
});

function setHover(index: number | null) {
  if (activeIndex.value === index) return;
  activeIndex.value = index;
  emit("hover", index);
}

function updateFromPointer(event: PointerEvent) {
  const el = containerRef.value;
  const count = props.values.length;
  if (!el || !count) return;
  const rect = el.getBoundingClientRect();
  const relX = event.clientX - rect.left;
  if (count === 1) {
    setHover(0);
    return;
  }
  const clamped = Math.max(padLeft, Math.min(padLeft + plotWidth.value, relX));
  const ratio = (clamped - padLeft) / plotWidth.value;
  setHover(Math.round(ratio * (count - 1)));
}

function onKeydown(event: KeyboardEvent) {
  const count = props.values.length;
  if (!count) return;
  if (event.key === "ArrowLeft") {
    event.preventDefault();
    const current = activeIndex.value ?? count - 1;
    setHover(Math.max(0, current - 1));
  } else if (event.key === "ArrowRight") {
    event.preventDefault();
    const current = activeIndex.value ?? 0;
    setHover(Math.min(count - 1, current + 1));
  } else if (event.key === "Escape") {
    setHover(null);
  }
}
</script>

<template>
  <div
    ref="containerRef"
    class="wt-chart"
    :class="{ 'is-negative': isNegativeTrend && mode === 'total' }"
    tabindex="0"
    role="img"
    :aria-label="props.chartLabel"
    @pointermove="updateFromPointer"
    @pointerdown="updateFromPointer"
    @pointerleave="setHover(null)"
    @blur="setHover(null)"
    @keydown="onKeydown"
  >
    <svg
      class="wt-svg"
      :viewBox="`0 0 ${containerWidth} ${chartHeight}`"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <defs>
        <linearGradient :id="totalGradientId" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="var(--wt-stroke)" stop-opacity="0.16" />
          <stop
            offset="75%"
            stop-color="var(--wt-stroke)"
            stop-opacity="0.03"
          />
          <stop offset="100%" stop-color="var(--wt-stroke)" stop-opacity="0" />
        </linearGradient>
        <linearGradient
          v-for="layer in stackedAreaPaths"
          :id="layer.gradientId"
          :key="layer.gradientId"
          x1="0"
          y1="0"
          x2="0"
          y2="1"
        >
          <stop offset="0%" :stop-color="layer.color" stop-opacity="0.22" />
          <stop offset="100%" :stop-color="layer.color" stop-opacity="0.08" />
        </linearGradient>
        <clipPath v-if="totalAreaPath" :id="underTotalClipId">
          <path :d="totalAreaPath" />
        </clipPath>
      </defs>

      <!-- Subtle horizontal grid lines & right-aligned scale labels -->
      <g class="wt-grid">
        <template v-for="(tick, idx) in yTicks" :key="idx">
          <line
            :x1="padLeft"
            :x2="padLeft + plotWidth"
            :y1="tick.y"
            :y2="tick.y"
            class="wt-grid-line"
            :class="{ 'is-base': idx === 0 }"
          />
          <text
            :x="containerWidth - 2"
            :y="tick.y + 3.5"
            text-anchor="end"
            class="wt-axis-label"
          >
            {{ tick.label }}
          </text>
        </template>
      </g>

      <!-- Total wealth baseline & gradient wash (fades beneath the stationary total curve) -->
      <g
        class="wt-layer wt-layer--total"
        :class="{
          'is-active': mode === 'total' || !stackedAreaPaths.length,
        }"
      >
        <line
          v-if="baselineY !== null"
          :x1="padLeft"
          :x2="padLeft + plotWidth"
          :y1="baselineY"
          :y2="baselineY"
          class="wt-start-baseline"
        />
        <path
          v-if="totalAreaPath"
          :d="totalAreaPath"
          :fill="`url(#${totalGradientId})`"
        />
      </g>

      <!-- Editorial stacked composition clipped cleanly beneath the stationary total line -->
      <g
        v-if="stackedAreaPaths.length"
        class="wt-layer wt-layer--composition"
        :class="{ 'is-active': mode === 'composition' }"
        :clip-path="totalAreaPath ? `url(#${underTotalClipId})` : undefined"
      >
        <g
          v-for="(layer, idx) in stackedAreaPaths"
          :key="layer.key"
          class="wt-comp-band"
          :class="{
            'is-highlighted': activeHighlightKey === layer.key,
            'is-dimmed':
              activeHighlightKey !== null && activeHighlightKey !== layer.key,
          }"
          :style="{ '--wt-layer-delay': `${Math.min(idx, 5) * 28}ms` }"
        >
          <path
            :d="layer.areaPath"
            :fill="`url(#${layer.gradientId})`"
            class="wt-comp-area"
          />
          <path
            v-if="layer.separatorPath"
            :d="layer.separatorPath"
            class="wt-comp-separator"
          />
          <path
            v-if="layer.highlightPath"
            :d="layer.highlightPath"
            :stroke="layer.color"
            class="wt-comp-highlight"
          />
        </g>
      </g>

      <!-- Persistent Total net worth trajectory always anchored on top -->
      <path
        v-if="totalPoints.length > 1"
        :d="totalLinePath"
        class="wt-total-line"
        :class="{ 'is-dimmed': activeHighlightKey !== null }"
      />
      <circle
        v-else-if="totalPoints.length === 1"
        :cx="totalPoints[0].x"
        :cy="totalPoints[0].y"
        r="5"
        class="wt-active-dot"
      />

      <!-- Interactive crosshair -->
      <g v-if="hoveredPoint" class="wt-crosshair">
        <line
          :x1="hoveredPoint.x"
          :x2="hoveredPoint.x"
          :y1="padTop"
          :y2="padTop + plotHeight"
          class="wt-crosshair-line"
        />
        <circle
          :cx="hoveredPoint.x"
          :cy="hoveredPoint.y"
          r="7"
          class="wt-active-halo"
        />
        <circle
          :cx="hoveredPoint.x"
          :cy="hoveredPoint.y"
          r="4"
          class="wt-active-dot"
        />
      </g>

      <!-- Sparse X-axis month labels -->
      <g class="wt-x-axis">
        <text
          v-for="(tick, idx) in xTicks"
          :key="tick.index"
          :x="tick.x"
          :y="chartHeight - 7"
          :text-anchor="
            idx === 0 ? 'start' : idx === xTicks.length - 1 ? 'end' : 'middle'
          "
          class="wt-axis-label"
        >
          {{ tick.label }}
        </text>
      </g>
    </svg>

    <ChartTooltip
      v-if="hoveredPoint"
      :title="hoveredPoint.label"
      :headline="n(hoveredPoint.value, 'currency')"
      :accent-color="tooltipAccentColor"
      :rows="tooltipRows"
      :left-percent="tooltipLeftPercent"
      :align-right="tooltipLeftPercent > 58"
    />
  </div>
</template>

<style scoped>
.wt-chart {
  --wt-stroke: var(--fz-accent);
  position: relative;
  width: 100%;
  height: 248px;
  cursor: crosshair;
  touch-action: pan-y;
  outline: none;
  user-select: none;
}

.wt-chart.is-negative {
  --wt-stroke: var(--fz-negative);
}

.wt-chart:focus-visible {
  outline: 2px solid var(--fz-accent);
  outline-offset: 4px;
  border-radius: 8px;
}

.wt-svg {
  display: block;
  width: 100%;
  height: 100%;
  overflow: visible;
}

.wt-grid-line {
  stroke: var(--fz-chart-grid);
  stroke-width: 1;
}

.wt-grid-line.is-base {
  stroke: var(--fz-line);
}

.wt-start-baseline {
  stroke: color-mix(in srgb, var(--fz-muted) 42%, transparent);
  stroke-width: 1;
  stroke-dasharray: 3 4;
}

.wt-axis-label {
  fill: var(--fz-muted);
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  font-size: 10.5px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}

.wt-layer {
  opacity: 0;
  transition: opacity 240ms cubic-bezier(0.22, 1, 0.36, 1);
  pointer-events: none;
}

.wt-layer.is-active {
  opacity: 1;
  transition: opacity 320ms cubic-bezier(0.22, 1, 0.36, 1);
}

.wt-layer--composition {
  opacity: 1;
}

.wt-comp-band {
  opacity: 0;
  transition: opacity 200ms ease;
}

.wt-layer--composition.is-active .wt-comp-band {
  opacity: 1;
  transition: opacity 320ms cubic-bezier(0.22, 1, 0.36, 1)
    var(--wt-layer-delay, 0ms);
}

.wt-layer--composition.is-active .wt-comp-band.is-dimmed {
  opacity: 0.22;
  transition: opacity 180ms ease;
}

.wt-comp-area {
  opacity: 0.9;
  transition: opacity 180ms ease;
}

.wt-comp-band.is-highlighted .wt-comp-area {
  opacity: 1;
}

.wt-comp-separator {
  fill: none;
  stroke: var(--fz-surface);
  stroke-width: 1.5;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.wt-comp-highlight {
  fill: none;
  stroke-width: 1.6;
  stroke-linecap: round;
  stroke-linejoin: round;
  opacity: 0;
  transition: opacity 180ms ease;
}

.wt-comp-band.is-highlighted .wt-comp-highlight {
  opacity: 0.92;
}

.wt-total-line {
  fill: none;
  stroke: var(--wt-stroke);
  stroke-width: 2.25;
  stroke-linecap: round;
  stroke-linejoin: round;
  transition:
    stroke 260ms ease,
    stroke-width 260ms ease,
    opacity 260ms ease;
}

.wt-total-line.is-dimmed {
  opacity: 0.45;
}

.wt-crosshair-line {
  stroke: color-mix(in srgb, var(--fz-ink) 28%, transparent);
  stroke-width: 1;
  stroke-dasharray: 2 3;
}

.wt-active-halo {
  fill: var(--wt-stroke);
  opacity: 0.2;
}

.wt-active-dot {
  fill: var(--wt-stroke);
  stroke: var(--fz-surface);
  stroke-width: 2;
}

@media (prefers-reduced-motion: reduce) {
  .wt-layer,
  .wt-layer.is-active,
  .wt-comp-band,
  .wt-layer--composition.is-active .wt-comp-band,
  .wt-comp-area,
  .wt-comp-highlight,
  .wt-total-line {
    transition: none;
  }
}
</style>
