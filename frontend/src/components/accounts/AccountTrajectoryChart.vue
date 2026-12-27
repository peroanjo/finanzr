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
import { formatCompactCurrency, niceScale } from "../overview/overviewPalette";

export interface AccountTrajectorySeries {
  key: string;
  label: string;
  color: string;
  values: number[];
}

export interface AccountCapitalBreakdown {
  capitalLabel: string;
  capitalColor: string;
  capitalValues: number[];
  gainLabel: string;
  gainColor: string;
  lossColor: string;
  gainValues: number[];
}

const props = defineProps<{
  labels: string[];
  values: number[];
  series?: AccountTrajectorySeries[];
  breakdown?: AccountCapitalBreakdown | null;
  mode?: "total" | "accounts" | "breakdown";
  highlightedKey?: string | null;
  compact?: boolean;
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

const chartHeight = computed(() => (props.compact ? 156 : 244));
const padTop = 16;
const padBottom = 28;
const padLeft = 6;
const padRight = computed(() => (props.compact ? 72 : 82));

const plotWidth = computed(() =>
  Math.max(160, containerWidth.value - padLeft - padRight.value),
);
const plotHeight = computed(() => chartHeight.value - padTop - padBottom);
const effectiveMode = computed(() => props.mode ?? "total");

onMounted(() => {
  if (!containerRef.value) return;
  containerWidth.value = Math.max(
    260,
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
  const list = props.series ?? [];
  if (!count || !list.length) return [];
  // Stack larger / steadier accounts at the bottom so top layers stay calm.
  return list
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

const hasComposition = computed(
  () =>
    !props.compact &&
    (stackedLayers.value.length > 0 || Boolean(props.breakdown)),
);

const scale = computed(() => {
  if (!props.values.length) {
    return { min: 0, max: 100, ticks: [0, 50, 100] };
  }
  const targetTicks = props.compact ? 3 : 4;
  // Keep a single shared Y-axis scale across Total / By account / Breakdown so
  // the total trajectory stays anchored in place while composition layers reveal beneath it.
  if (hasComposition.value) {
    const all = [
      ...props.values,
      ...(stackedLayers.value.length ? stackedLayers.value.at(-1)!.top : []),
      ...(props.breakdown ? props.breakdown.capitalValues : []),
    ];
    const rawMin = Math.min(0, ...all);
    const rawMax = Math.max(0, ...all);
    return niceScale(rawMin, rawMax, targetTicks);
  }
  const rawMin = Math.min(...props.values);
  const rawMax = Math.max(...props.values);
  const span = rawMax - rawMin || Math.max(Math.abs(rawMax) * 0.15, 10);
  const paddedMin =
    rawMin >= 0 ? Math.max(0, rawMin - span * 0.08) : rawMin - span * 0.08;
  return niceScale(paddedMin, rawMax + span * 0.05, targetTicks);
});

function xFor(index: number): number {
  const count = props.values.length;
  if (count <= 1) return padLeft + plotWidth.value / 2;
  return padLeft + (index / (count - 1)) * plotWidth.value;
}

function yFor(value: number): number {
  const { min, max } = scale.value;
  const ratio = (value - min) / (max - min || 1);
  return padTop + plotHeight.value * (1 - ratio);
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
    props.compact || containerWidth.value < 460
      ? 4
      : containerWidth.value < 720
        ? 5
        : 6;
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
  const bottomY = (padTop + plotHeight.value).toFixed(2);
  return `${totalLinePath.value} L ${pts.at(-1)!.x.toFixed(2)} ${bottomY} L ${pts[0].x.toFixed(2)} ${bottomY} Z`;
});

const baselineY = computed(() =>
  props.values.length > 1 ? yFor(props.values[0]) : null,
);

const isNegativeTrend = computed(() => {
  if (props.values.length < 2) return false;
  return props.values.at(-1)! < props.values[0];
});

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
      gradientId: `atc-band-${chartId}-${idx}`,
    };
  });
});

const activeHighlightKey = computed(() =>
  effectiveMode.value === "accounts" && props.highlightedKey
    ? props.highlightedKey
    : null,
);

const breakdownGeometry = computed(() => {
  const bd = props.breakdown;
  if (!bd || props.values.length < 2) {
    return null;
  }
  const capPts = bd.capitalValues.map((v, i) => ({ x: xFor(i), y: yFor(v) }));
  const capLine = buildMonotonePath(capPts);
  const firstX = capPts[0].x.toFixed(2);
  const lastX = capPts.at(-1)!.x.toFixed(2);
  const topY = padTop.toFixed(2);
  const bottomY = (padTop + plotHeight.value).toFixed(2);

  const capAreaPath = `${capLine} L ${lastX} ${bottomY} L ${firstX} ${bottomY} Z`;
  const aboveCapPath = `${capLine} L ${lastX} ${topY} L ${firstX} ${topY} Z`;
  const aboveTotalPath = `${totalLinePath.value} L ${lastX} ${topY} L ${firstX} ${topY} Z`;

  return {
    capLine,
    capAreaPath,
    aboveCapPath,
    aboveTotalPath,
    gainColor: bd.gainColor,
    lossColor: bd.lossColor,
    capitalColor: bd.capitalColor,
  };
});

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
  if (idx === null) return [];
  if (effectiveMode.value === "accounts" && props.series?.length) {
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
  }
  if (effectiveMode.value === "breakdown" && props.breakdown) {
    const cap = props.breakdown.capitalValues[idx] ?? 0;
    const gain = props.breakdown.gainValues[idx] ?? 0;
    return [
      {
        key: "capital",
        label: props.breakdown.capitalLabel,
        color: props.breakdown.capitalColor,
        dashed: true,
        value: n(cap, "currency"),
      },
      {
        key: "gain",
        label: props.breakdown.gainLabel,
        color:
          gain >= 0 ? props.breakdown.gainColor : props.breakdown.lossColor,
        value: gain === 0 ? n(0, "currency") : signedMoney(gain),
        tone: gain > 0 ? "positive" : gain < 0 ? "negative" : "neutral",
      },
    ];
  }
  return [];
});

const tooltipAccentColor = computed(() => {
  if (effectiveMode.value === "accounts") return "";
  if (
    effectiveMode.value === "breakdown" &&
    props.breakdown &&
    activeIndex.value !== null
  ) {
    const gain = props.breakdown.gainValues[activeIndex.value] ?? 0;
    return gain < 0 ? props.breakdown.lossColor : props.breakdown.gainColor;
  }
  return isNegativeTrend.value ? "var(--fz-negative)" : "var(--fz-accent)";
});

const tooltipLeftPercent = computed(() => {
  if (!hoveredPoint.value) return 50;
  return (hoveredPoint.value.x / containerWidth.value) * 100;
});

const chartId = Math.random().toString(36).slice(2, 8);
const gradientId = `atc-fill-${chartId}`;
const capGradientId = `atc-cap-${chartId}`;
const underTotalClipId = `atc-under-total-${chartId}`;
const aboveCapClipId = `atc-above-cap-${chartId}`;
const belowCapClipId = `atc-below-cap-${chartId}`;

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

const signedMoney = (value: number) =>
  `${value >= 0 ? "+" : "−"}${n(Math.abs(value), "currency")}`;
</script>

<template>
  <div
    ref="containerRef"
    class="atc-chart"
    :class="{
      'is-compact': compact,
      'is-negative': isNegativeTrend && effectiveMode === 'total',
    }"
    :style="{ height: `${chartHeight}px` }"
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
      class="atc-svg"
      :viewBox="`0 0 ${containerWidth} ${chartHeight}`"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <defs>
        <linearGradient :id="gradientId" x1="0" y1="0" x2="0" y2="1">
          <stop
            offset="0%"
            stop-color="var(--atc-stroke)"
            stop-opacity="0.16"
          />
          <stop
            offset="75%"
            stop-color="var(--atc-stroke)"
            stop-opacity="0.03"
          />
          <stop offset="100%" stop-color="var(--atc-stroke)" stop-opacity="0" />
        </linearGradient>
        <linearGradient
          v-if="breakdownGeometry"
          :id="capGradientId"
          x1="0"
          y1="0"
          x2="0"
          y2="1"
        >
          <stop
            offset="0%"
            :stop-color="breakdownGeometry.capitalColor"
            stop-opacity="0.18"
          />
          <stop
            offset="78%"
            :stop-color="breakdownGeometry.capitalColor"
            stop-opacity="0.05"
          />
          <stop
            offset="100%"
            :stop-color="breakdownGeometry.capitalColor"
            stop-opacity="0.01"
          />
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
        <clipPath v-if="breakdownGeometry" :id="aboveCapClipId">
          <path :d="breakdownGeometry.aboveCapPath" />
        </clipPath>
        <clipPath v-if="breakdownGeometry" :id="belowCapClipId">
          <path :d="breakdownGeometry.capAreaPath" />
        </clipPath>
      </defs>

      <!-- Horizontal grid lines & right-aligned scale labels -->
      <g>
        <template v-for="(tick, idx) in yTicks" :key="idx">
          <line
            :x1="padLeft"
            :x2="padLeft + plotWidth"
            :y1="tick.y"
            :y2="tick.y"
            class="atc-grid-line"
            :class="{ 'is-base': idx === 0 }"
          />
          <text
            :x="containerWidth - 2"
            :y="tick.y + 3.5"
            text-anchor="end"
            class="atc-axis-label"
          >
            {{ tick.label }}
          </text>
        </template>
      </g>

      <!-- Total mode baseline and gradient fill (cross-fades beneath the stationary total curve) -->
      <g
        class="atc-layer atc-layer--total"
        :class="{
          'is-active':
            effectiveMode === 'total' ||
            (effectiveMode === 'accounts' && !stackedAreaPaths.length) ||
            (effectiveMode === 'breakdown' && !breakdownGeometry),
        }"
      >
        <line
          v-if="baselineY !== null"
          :x1="padLeft"
          :x2="padLeft + plotWidth"
          :y1="baselineY"
          :y2="baselineY"
          class="atc-start-baseline"
        />
        <path
          v-if="totalAreaPath"
          :d="totalAreaPath"
          :fill="`url(#${gradientId})`"
        />
      </g>

      <!-- Editorial stacked account composition clipped cleanly beneath the stationary total line -->
      <g
        v-if="stackedAreaPaths.length"
        class="atc-layer atc-layer--accounts"
        :class="{ 'is-active': effectiveMode === 'accounts' }"
        :clip-path="totalAreaPath ? `url(#${underTotalClipId})` : undefined"
      >
        <g
          v-for="(layer, idx) in stackedAreaPaths"
          :key="layer.key"
          class="atc-comp-band"
          :class="{
            'is-highlighted': activeHighlightKey === layer.key,
            'is-dimmed':
              activeHighlightKey !== null && activeHighlightKey !== layer.key,
          }"
          :style="{ '--atc-layer-delay': `${Math.min(idx, 5) * 28}ms` }"
        >
          <path
            :d="layer.areaPath"
            :fill="`url(#${layer.gradientId})`"
            class="atc-comp-area"
          />
          <path
            v-if="layer.separatorPath"
            :d="layer.separatorPath"
            class="atc-comp-separator"
          />
          <path
            v-if="layer.highlightPath"
            :d="layer.highlightPath"
            :stroke="layer.color"
            class="atc-comp-highlight"
          />
        </g>
      </g>

      <!-- Capital vs Gains breakdown underneath the total line -->
      <g
        v-if="breakdownGeometry"
        class="atc-layer atc-layer--breakdown"
        :class="{ 'is-active': effectiveMode === 'breakdown' }"
      >
        <path
          :d="breakdownGeometry.capAreaPath"
          :fill="`url(#${capGradientId})`"
        />
        <path
          :d="totalAreaPath"
          :fill="breakdownGeometry.gainColor"
          :clip-path="`url(#${aboveCapClipId})`"
          class="atc-gain-band"
        />
        <path
          :d="breakdownGeometry.aboveTotalPath"
          :fill="breakdownGeometry.lossColor"
          :clip-path="`url(#${belowCapClipId})`"
          class="atc-gain-band"
        />
        <path
          :d="breakdownGeometry.capLine"
          :stroke="breakdownGeometry.capitalColor"
          class="atc-capital-line"
        />
      </g>

      <!-- Persistent Total trajectory always anchored on top -->
      <path
        v-if="totalPoints.length > 1"
        :d="totalLinePath"
        class="atc-total-line"
        :class="{ 'is-dimmed': activeHighlightKey !== null }"
      />
      <circle
        v-else-if="totalPoints.length === 1"
        :cx="totalPoints[0].x"
        :cy="totalPoints[0].y"
        r="4.5"
        class="atc-active-dot"
      />

      <!-- Crosshair on hover -->
      <g v-if="hoveredPoint">
        <line
          :x1="hoveredPoint.x"
          :x2="hoveredPoint.x"
          :y1="padTop"
          :y2="padTop + plotHeight"
          class="atc-crosshair-line"
        />
        <circle
          :cx="hoveredPoint.x"
          :cy="hoveredPoint.y"
          r="6.5"
          class="atc-active-halo"
        />
        <circle
          :cx="hoveredPoint.x"
          :cy="hoveredPoint.y"
          r="3.8"
          class="atc-active-dot"
        />
      </g>

      <!-- X-axis month labels -->
      <g>
        <text
          v-for="(tick, idx) in xTicks"
          :key="tick.index"
          :x="tick.x"
          :y="chartHeight - 6"
          :text-anchor="
            idx === 0 ? 'start' : idx === xTicks.length - 1 ? 'end' : 'middle'
          "
          class="atc-axis-label"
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
      :top-px="8"
    />
  </div>
</template>

<style scoped>
.atc-chart {
  --atc-stroke: var(--fz-accent);
  position: relative;
  width: 100%;
  cursor: crosshair;
  touch-action: pan-y;
  outline: none;
  user-select: none;
}

.atc-chart.is-negative {
  --atc-stroke: var(--fz-negative);
}

.atc-chart:focus-visible {
  outline: 2px solid var(--fz-accent);
  outline-offset: 4px;
  border-radius: 8px;
}

.atc-svg {
  display: block;
  width: 100%;
  height: 100%;
  overflow: visible;
}

.atc-grid-line {
  stroke: var(--fz-chart-grid);
  stroke-width: 1;
}

.atc-grid-line.is-base {
  stroke: var(--fz-line);
}

.atc-start-baseline {
  stroke: color-mix(in srgb, var(--fz-muted) 42%, transparent);
  stroke-width: 1;
  stroke-dasharray: 3 4;
}

.atc-axis-label {
  fill: var(--fz-muted);
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  font-size: 10.5px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}

.atc-layer {
  opacity: 0;
  transition: opacity 240ms cubic-bezier(0.22, 1, 0.36, 1);
  pointer-events: none;
}

.atc-layer.is-active {
  opacity: 1;
  transition: opacity 320ms cubic-bezier(0.22, 1, 0.36, 1);
}

.atc-layer--accounts {
  opacity: 1;
}

.atc-comp-band {
  opacity: 0;
  transition: opacity 200ms ease;
}

.atc-layer--accounts.is-active .atc-comp-band {
  opacity: 1;
  transition: opacity 320ms cubic-bezier(0.22, 1, 0.36, 1)
    var(--atc-layer-delay, 0ms);
}

.atc-layer--accounts.is-active .atc-comp-band.is-dimmed {
  opacity: 0.22;
  transition: opacity 180ms ease;
}

.atc-comp-area {
  opacity: 0.9;
  transition: opacity 180ms ease;
}

.atc-comp-band.is-highlighted .atc-comp-area {
  opacity: 1;
}

.atc-comp-separator {
  fill: none;
  stroke: var(--fz-surface);
  stroke-width: 1.5;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.atc-comp-highlight {
  fill: none;
  stroke-width: 1.6;
  stroke-linecap: round;
  stroke-linejoin: round;
  opacity: 0;
  transition: opacity 180ms ease;
}

.atc-comp-band.is-highlighted .atc-comp-highlight {
  opacity: 0.92;
}

.atc-total-line {
  fill: none;
  stroke: var(--atc-stroke);
  stroke-width: 2.2;
  stroke-linecap: round;
  stroke-linejoin: round;
  transition:
    stroke 260ms ease,
    stroke-width 260ms ease,
    opacity 260ms ease;
}

.atc-total-line.is-dimmed {
  opacity: 0.45;
}

.atc-gain-band {
  opacity: 0.18;
}

.atc-capital-line {
  fill: none;
  stroke-width: 1.7;
  stroke-dasharray: 4 3;
  opacity: 0.85;
}

.atc-crosshair-line {
  stroke: color-mix(in srgb, var(--fz-ink) 28%, transparent);
  stroke-width: 1;
  stroke-dasharray: 2 3;
}

.atc-active-halo {
  fill: var(--atc-stroke);
  opacity: 0.2;
}

.atc-active-dot {
  fill: var(--atc-stroke);
  stroke: var(--fz-surface);
  stroke-width: 2;
}

@media (prefers-reduced-motion: reduce) {
  .atc-layer,
  .atc-layer.is-active,
  .atc-comp-band,
  .atc-layer--accounts.is-active .atc-comp-band,
  .atc-comp-area,
  .atc-comp-highlight,
  .atc-total-line {
    transition: none;
  }
}
</style>
