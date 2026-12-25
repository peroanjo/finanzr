<script setup lang="ts">
import {
  CategoryScale,
  Chart,
  Filler,
  LineController,
  LineElement,
  LinearScale,
  PointElement,
  Tooltip,
} from "chart.js";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import {
  clearExternalTooltip,
  createExternalTooltipHandler,
} from "./charts/externalChartTooltip";
import type { FxRateChartPoint } from "../types/api";

Chart.register(
  LineController,
  LineElement,
  LinearScale,
  PointElement,
  Tooltip,
  CategoryScale,
  Filler,
);

const props = withDefaults(
  defineProps<{
    points: FxRateChartPoint[];
    fromCurrency: string;
    toCurrency: string;
    averageRate?: number | null;
    averageLabel?: string;
    changeLabel?: string;
  }>(),
  {
    averageRate: null,
    averageLabel: "",
    changeLabel: "",
  },
);

const { locale, t } = useI18n();
const canvas = ref<HTMLCanvasElement>();
let chart: Chart | null = null;
let themeObserver: MutationObserver | null = null;

function dateLabel(value: string) {
  const parsed = new Date(`${value.slice(0, 10)}T00:00:00`);
  return Number.isNaN(parsed.getTime())
    ? value
    : new Intl.DateTimeFormat(locale.value, {
        day: "2-digit",
        month: "short",
        year: "numeric",
      }).format(parsed);
}

function shortAxisDate(value: string, compactDay: boolean) {
  const parsed = new Date(`${value.slice(0, 10)}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return value;
  if (compactDay) {
    return new Intl.DateTimeFormat(locale.value, {
      day: "2-digit",
      month: "short",
    })
      .format(parsed)
      .replace(".", "");
  }
  const month = new Intl.DateTimeFormat(locale.value, { month: "short" })
    .format(parsed)
    .replace(".", "");
  return `${month} ${String(parsed.getFullYear()).slice(2)}`;
}

function formatRate(value: number, maxDecimals = 4) {
  const decimals =
    Math.abs(value) < 0.1 ? Math.max(maxDecimals, 6) : maxDecimals;
  return new Intl.NumberFormat(locale.value, {
    minimumFractionDigits: Math.min(2, decimals),
    maximumFractionDigits: decimals,
  }).format(value);
}

function colorWithAlpha(color: string, alpha: number): string {
  const trimmed = color.trim();
  if (/^#[0-9a-f]{6}$/i.test(trimmed)) {
    const r = Number.parseInt(trimmed.slice(1, 3), 16);
    const g = Number.parseInt(trimmed.slice(3, 5), 16);
    const b = Number.parseInt(trimmed.slice(5, 7), 16);
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
  }
  return trimmed;
}

function render() {
  chart?.destroy();
  if (!canvas.value || !props.points.length) return;
  const ctx = canvas.value.getContext("2d");
  const styles = getComputedStyle(canvas.value);
  const accent =
    styles.getPropertyValue("--fx-chart-accent").trim() ||
    styles.getPropertyValue("--fz-accent").trim() ||
    "#2563a6";
  const muted = styles.getPropertyValue("--fz-muted").trim() || "#64746c";
  const grid =
    styles.getPropertyValue("--fz-chart-grid").trim() ||
    "rgba(143,164,154,.15)";
  const labels = props.points.map((point) => point.fecha);
  const firstRate = props.points[0]?.rate ?? 0;

  const spanDays =
    props.points.length > 1
      ? Math.abs(
          Date.parse(props.points.at(-1)!.fecha) -
            Date.parse(props.points[0].fecha),
        ) / 86_400_000
      : 0;
  const compactDayAxis = spanDays > 0 && spanDays <= 55;

  const percentages = new Intl.NumberFormat(locale.value, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

  let fillStyle: string | CanvasGradient = colorWithAlpha(accent, 0.12);
  if (ctx && /^#[0-9a-f]{6}$/i.test(accent)) {
    const grad = ctx.createLinearGradient(
      0,
      0,
      0,
      canvas.value.clientHeight || 260,
    );
    grad.addColorStop(0, colorWithAlpha(accent, 0.18));
    grad.addColorStop(1, colorWithAlpha(accent, 0));
    fillStyle = grad;
  }

  const datasets: Array<{
    label: string;
    data: number[];
    borderColor: string;
    backgroundColor: string | CanvasGradient;
    borderWidth: number;
    borderDash?: number[];
    fill: boolean;
    tension: number;
    pointRadius: number;
    pointHoverRadius: number;
    pointHoverBackgroundColor?: string;
    pointHoverBorderColor?: string;
    pointHoverBorderWidth?: number;
  }> = [
    {
      label: `${props.fromCurrency}/${props.toCurrency}`,
      data: props.points.map((point) => point.rate),
      borderColor: accent,
      backgroundColor: fillStyle,
      borderWidth: 2,
      fill: true,
      tension: 0.2,
      pointRadius: 0,
      pointHoverRadius: 4,
      pointHoverBackgroundColor: accent,
      pointHoverBorderColor: "#ffffff",
      pointHoverBorderWidth: 1.5,
    },
  ];

  if (props.averageRate && props.averageRate > 0 && props.points.length > 1) {
    datasets.push({
      label: props.averageLabel || "Avg",
      data: props.points.map(() => props.averageRate as number),
      borderColor: colorWithAlpha(muted, 0.55),
      backgroundColor: "transparent",
      borderWidth: 1.25,
      borderDash: [4, 4],
      fill: false,
      tension: 0,
      pointRadius: 0,
      pointHoverRadius: 0,
    });
  }

  chart = new Chart(canvas.value, {
    type: "line",
    data: {
      labels,
      datasets,
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { intersect: false, mode: "index" },
      plugins: {
        legend: { display: false },
        tooltip: {
          enabled: false,
          external: createExternalTooltipHandler(({ tooltip: model }) => {
            const index = model.dataPoints?.[0]?.dataIndex;
            if (index == null) return null;
            const point = props.points[index];
            if (!point) return null;

            const rows = [
              {
                key: "inverse",
                label: `1 ${props.toCurrency}`,
                value:
                  point.rate > 0
                    ? `${formatRate(1 / point.rate, 4)} ${props.fromCurrency}`
                    : "—",
                color: accent,
              },
            ];
            if (
              props.averageRate &&
              props.averageRate > 0 &&
              props.averageLabel
            ) {
              rows.push({
                key: "avg",
                label: props.averageLabel,
                value: `${formatRate(props.averageRate, 4)} ${props.toCurrency}`,
                color: colorWithAlpha(muted, 0.78),
                dashed: true,
              } as (typeof rows)[number] & { dashed: boolean });
            }

            const deltaPct =
              firstRate > 0 ? ((point.rate - firstRate) / firstRate) * 100 : 0;
            const deltaTone =
              deltaPct > 0.005
                ? "positive"
                : deltaPct < -0.005
                  ? "negative"
                  : "neutral";

            return {
              title: dateLabel(point.fecha),
              headline: `${formatRate(point.rate, 4)} ${props.toCurrency}`,
              accentColor: accent,
              rows,
              footer:
                firstRate > 0 && index > 0 && props.changeLabel
                  ? {
                      label: props.changeLabel,
                      value: `${deltaPct >= 0 ? "+" : "−"}${percentages.format(Math.abs(deltaPct))} %`,
                      tone: deltaTone,
                    }
                  : null,
            };
          }),
        },
      },
      scales: {
        x: {
          border: { display: false },
          grid: { display: false },
          ticks: {
            color: muted,
            maxTicksLimit: 7,
            maxRotation: 0,
            padding: 6,
            callback: (_value, index) =>
              shortAxisDate(labels[index] ?? "", compactDayAxis),
            font: {
              family: '"IBM Plex Mono", ui-monospace, monospace',
              size: 10.5,
              weight: 500,
            },
          },
        },
        y: {
          position: "right",
          border: { display: false },
          grid: { color: grid },
          ticks: {
            color: muted,
            maxTicksLimit: 5,
            padding: 8,
            callback: (value) => formatRate(Number(value), 4),
            font: {
              family: '"IBM Plex Mono", ui-monospace, monospace',
              size: 10.5,
              weight: 500,
            },
          },
        },
      },
    },
  });
}

onMounted(() => {
  render();
  const shell = canvas.value?.closest(".app-shell");
  if (shell) {
    themeObserver = new MutationObserver(render);
    themeObserver.observe(shell, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
  }
});

watch(
  () => [
    props.points,
    props.fromCurrency,
    props.toCurrency,
    props.averageRate,
    props.averageLabel,
    locale.value,
  ],
  render,
  { deep: true },
);
onBeforeUnmount(() => {
  themeObserver?.disconnect();
  clearExternalTooltip(canvas.value);
  chart?.destroy();
});
</script>

<template>
  <div class="currency-rate-chart">
    <canvas
      ref="canvas"
      role="img"
      :aria-label="
        t('currencies.chart.aria', { from: fromCurrency, to: toCurrency })
      "
    />
  </div>
</template>

<style scoped>
.currency-rate-chart {
  position: relative;
  width: 100%;
  height: 268px;
}

@media (max-width: 768px) {
  .currency-rate-chart {
    height: 232px;
  }
}
</style>
