<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import ChartTooltip, { type ChartTooltipRow } from "../charts/ChartTooltip.vue";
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

const stackedLayers = computed(() => {
  const count = props.values.length;
  const list = props.series ?? [];
  if (!count || !list.length) return [];
  const running = new Array<number>(count).fill(0);
  return list.map((item) => {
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
  const targetTicks = props.compact ? 3 : 4;
  if (effectiveMode.value === "accounts" && stackedLayers.value.length) {
    const maxTop = Math.max(
      ...props.values,
      ...stackedLayers.value.at(-1)!.top,
      0,
    );
    const minVal = Math.min(0, ...props.values);
    return niceScale(minVal, maxTop, targetTicks);
  }
  if (effectiveMode.value === "breakdown" && props.breakdown) {
    const all = [...props.values, ...props.breakdown.capitalValues];
    const rawMin = Math.min(...all);
    const rawMax = Math.max(...all);
    const span = rawMax - rawMin || Math.max(Math.abs(rawMax) * 0.15, 10);
    const paddedMin =
      rawMin >= 0 ? Math.max(0, rawMin - span * 0.08) : rawMin - span * 0.08;
    return niceScale(paddedMin, rawMax + span * 0.06, targetTicks);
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

function buildSmoothCurveSegments(
  points: Array<{ x: number; y: number }>,
): string {
  let segments = "";
  for (let i = 0; i < points.length - 1; i += 1) {
    const p0 = points[Math.max(0, i - 1)];
    const p1 = points[i];
    const p2 = points[i + 1];
    const p3 = points[Math.min(points.length - 1, i + 2)];
    const tension = 0.16;
    const cp1x = p1.x + (p2.x - p0.x) * tension;
    const cp1y = p1.y + (p2.y - p0.y) * tension;
    const cp2x = p2.x - (p3.x - p1.x) * tension;
    const cp2y = p2.y - (p3.y - p1.y) * tension;
    segments += ` C ${cp1x.toFixed(2)} ${cp1y.toFixed(2)}, ${cp2x.toFixed(2)} ${cp2y.toFixed(2)}, ${p2.x.toFixed(2)} ${p2.y.toFixed(2)}`;
  }
  return segments;
}

function buildSmoothPath(points: Array<{ x: number; y: number }>): string {
  if (!points.length) return "";
  if (points.length === 1) return `M ${points[0].x} ${points[0].y}`;
  return `M ${points[0].x.toFixed(2)} ${points[0].y.toFixed(2)}${buildSmoothCurveSegments(points)}`;
}

const totalPoints = computed(() =>
  props.values.map((value, index) => ({ x: xFor(index), y: yFor(value) })),
);
const totalLinePath = computed(() => buildSmoothPath(totalPoints.value));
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

const stackedAreaPaths = computed(() =>
  stackedLayers.value.map((layer) => {
    const topPts = layer.top.map((v, i) => ({ x: xFor(i), y: yFor(v) }));
    const basePts = [...layer.base]
      .map((v, i) => ({ x: xFor(i), y: yFor(v) }))
      .reverse();
    if (topPts.length < 2) {
      return { ...layer, areaPath: "", linePath: "" };
    }
    const topPath = buildSmoothPath(topPts);
    const reverseBase = `L ${basePts[0].x.toFixed(2)} ${basePts[0].y.toFixed(2)}${buildSmoothCurveSegments(basePts)}`;
    return {
      ...layer,
      linePath: topPath,
      areaPath: `${topPath} ${reverseBase} Z`,
    };
  }),
);

const breakdownGeometry = computed(() => {
  const bd = props.breakdown;
  if (effectiveMode.value !== "breakdown" || !bd || props.values.length < 2) {
    return null;
  }
  const capPts = bd.capitalValues.map((v, i) => ({ x: xFor(i), y: yFor(v) }));
  const capLine = buildSmoothPath(capPts);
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

      <!-- Baseline in total mode -->
      <line
        v-if="effectiveMode === 'total' && baselineY !== null"
        :x1="padLeft"
        :x2="padLeft + plotWidth"
        :y1="baselineY"
        :y2="baselineY"
        class="atc-start-baseline"
      />

      <!-- Stacked accounts mode -->
      <g v-if="effectiveMode === 'accounts' && stackedAreaPaths.length">
        <path
          v-for="layer in stackedAreaPaths"
          :key="layer.key"
          :d="layer.areaPath"
          :fill="layer.color"
          class="atc-comp-area"
        />
        <path
          v-for="layer in stackedAreaPaths"
          :key="`${layer.key}-line`"
          :d="layer.linePath"
          :stroke="layer.color"
          class="atc-comp-line"
        />
        <path
          v-if="totalPoints.length > 1"
          :d="totalLinePath"
          class="atc-total-overlay"
        />
      </g>

      <!-- Capital vs Gains breakdown mode -->
      <g v-else-if="effectiveMode === 'breakdown' && breakdownGeometry">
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
        <path :d="totalLinePath" class="atc-total-line" />
      </g>

      <!-- Default Total curve -->
      <g v-else>
        <path
          v-if="totalAreaPath"
          :d="totalAreaPath"
          :fill="`url(#${gradientId})`"
        />
        <path
          v-if="totalPoints.length > 1"
          :d="totalLinePath"
          class="atc-total-line"
        />
        <circle
          v-if="totalPoints.length === 1"
          :cx="totalPoints[0].x"
          :cy="totalPoints[0].y"
          r="4.5"
          class="atc-active-dot"
        />
      </g>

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

.atc-total-line {
  fill: none;
  stroke: var(--atc-stroke);
  stroke-width: 2.2;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.atc-total-overlay {
  fill: none;
  stroke: var(--fz-ink);
  stroke-width: 1.7;
  stroke-linecap: round;
  stroke-linejoin: round;
  opacity: 0.72;
}

.atc-comp-area {
  opacity: 0.24;
}

.atc-comp-line {
  fill: none;
  stroke-width: 1.35;
  opacity: 0.85;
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
</style>
