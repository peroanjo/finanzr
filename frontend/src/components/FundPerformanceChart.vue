<script setup lang="ts">
import {
  CategoryScale,
  Chart,
  Filler,
  Legend,
  LineController,
  LineElement,
  LinearScale,
  PointElement,
  Tooltip,
} from "chart.js";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { reportingCurrency } from "../i18n";
import type { InvestmentPerformancePoint } from "../types/api";
import {
  clearExternalTooltip,
  createExternalTooltipHandler,
} from "./charts/externalChartTooltip";

Chart.register(
  LineController,
  LineElement,
  LinearScale,
  PointElement,
  Tooltip,
  CategoryScale,
  Filler,
  Legend,
);

const props = defineProps<{
  points: InvestmentPerformancePoint[];
  mode: "value" | "return";
}>();
const { locale, t } = useI18n();
const canvas = ref<HTMLCanvasElement>();
let chart: Chart | null = null;
let themeObserver: MutationObserver | null = null;

const rebasedReturns = computed(() => {
  const first = props.points[0];
  if (!first) return [];
  const base = 1 + first.pnl_percent / 100;
  return props.points.map(
    (point) => ((1 + point.pnl_percent / 100) / base - 1) * 100,
  );
});

function verticalFill(
  ctx: CanvasRenderingContext2D,
  color: string,
  topAlpha: number,
) {
  const height = ctx.canvas.clientHeight || 250;
  const gradient = ctx.createLinearGradient(0, 0, 0, height);
  gradient.addColorStop(0, colorWithAlpha(color, topAlpha));
  gradient.addColorStop(1, colorWithAlpha(color, 0));
  return gradient;
}

function colorWithAlpha(hexOrRgb: string, alpha: number): string {
  const trimmed = hexOrRgb.trim();
  if (/^#[0-9a-f]{6}$/i.test(trimmed)) {
    const r = Number.parseInt(trimmed.slice(1, 3), 16);
    const g = Number.parseInt(trimmed.slice(3, 5), 16);
    const b = Number.parseInt(trimmed.slice(5, 7), 16);
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
  }
  return trimmed;
}

function render(animate = true) {
  if (!canvas.value || props.points.length < 2) {
    clearExternalTooltip(canvas.value);
    chart?.destroy();
    chart = null;
    return;
  }
  const ctx = canvas.value.getContext("2d");
  if (!ctx) return;

  const styles = getComputedStyle(canvas.value);
  const accent =
    styles.getPropertyValue("--inv-chart-accent").trim() ||
    styles.getPropertyValue("--fz-accent").trim() ||
    "#187958";
  const positive =
    styles.getPropertyValue("--inv-positive").trim() ||
    styles.getPropertyValue("--fz-accent").trim() ||
    "#187958";
  const muted = styles.getPropertyValue("--fz-muted").trim() || "#64746c";
  const grid =
    styles.getPropertyValue("--fz-chart-grid").trim() ||
    "rgba(143,164,154,.14)";
  const negative = styles.getPropertyValue("--fz-negative").trim() || "#c95151";

  const labels = props.points.map((point) => point.date);
  const money = new Intl.NumberFormat(locale.value, {
    style: "currency",
    currency: reportingCurrency.value,
    maximumFractionDigits: 0,
  });
  const exactMoney = new Intl.NumberFormat(locale.value, {
    style: "currency",
    currency: reportingCurrency.value,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  const compactMoney = new Intl.NumberFormat(locale.value, {
    style: "currency",
    currency: reportingCurrency.value,
    notation: "compact",
    maximumFractionDigits: 1,
  });
  const dates = new Intl.DateTimeFormat(locale.value, {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
  const percentages = new Intl.NumberFormat(locale.value, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

  const isReturn = props.mode === "return";
  const returnValues = rebasedReturns.value;
  const lastReturn = returnValues.at(-1) ?? 0;
  const returnColor = lastReturn >= 0 ? positive : negative;

  const datasets = isReturn
    ? [
        {
          label: t("shared.fundPerformance.return"),
          data: returnValues,
          borderColor: returnColor,
          backgroundColor: verticalFill(ctx, returnColor, 0.16),
          borderWidth: 2,
          fill: true,
          tension: 0.25,
          pointRadius: 0,
          pointHoverRadius: 4,
          pointHoverBackgroundColor: returnColor,
          pointHoverBorderColor: "#ffffff",
          pointHoverBorderWidth: 1.5,
        },
      ]
    : [
        {
          label: t("shared.fundPerformance.portfolioValue"),
          data: props.points.map((point) => point.value),
          borderColor: accent,
          backgroundColor: verticalFill(ctx, accent, 0.16),
          borderWidth: 2,
          fill: true,
          tension: 0.25,
          pointRadius: 0,
          pointHoverRadius: 4,
          pointHoverBackgroundColor: accent,
          pointHoverBorderColor: "#ffffff",
          pointHoverBorderWidth: 1.5,
        },
        {
          label: t("shared.fundPerformance.contributedCapital"),
          data: props.points.map((point) => point.invested),
          borderColor: colorWithAlpha(muted, 0.72),
          backgroundColor: "transparent",
          borderWidth: 1.4,
          borderDash: [4, 4],
          fill: false,
          tension: 0,
          pointRadius: 0,
          pointHoverRadius: 3,
        },
      ];

  const options: NonNullable<
    ConstructorParameters<typeof Chart>[1]["options"]
  > = {
    responsive: true,
    maintainAspectRatio: false,
    animation: animate ? { duration: 180 } : false,
    interaction: { intersect: false, mode: "index" },
    plugins: {
      legend: {
        display: !isReturn,
        position: "bottom",
        align: "start",
        labels: {
          color: muted,
          boxWidth: 16,
          boxHeight: 2,
          padding: 14,
          font: {
            family: "Manrope, system-ui, sans-serif",
            size: 11,
            weight: 600,
          },
        },
      },
      tooltip: {
        enabled: false,
        external: createExternalTooltipHandler(({ tooltip }) => {
          const index = tooltip.dataPoints?.[0]?.dataIndex;
          if (index == null) return null;
          const point = props.points[index];
          if (!point) return null;

          const dateText = dates.format(new Date(`${point.date}T00:00:00`));
          const pnlTone =
            point.pnl > 0 ? "positive" : point.pnl < 0 ? "negative" : "neutral";
          const pnlSigned = `${point.pnl >= 0 ? "+" : "−"}${exactMoney.format(Math.abs(point.pnl))}`;
          const rebased = returnValues[index] ?? 0;
          const pctSigned = `${rebased >= 0 ? "+" : "−"}${percentages.format(Math.abs(rebased))} %`;
          const retTone =
            rebased > 0 ? "positive" : rebased < 0 ? "negative" : "neutral";

          if (isReturn) {
            return {
              title: dateText,
              headline: pctSigned,
              headlineTone: retTone,
              accentColor: rebased >= 0 ? positive : negative,
              rows: [
                {
                  key: "value",
                  label: t("shared.fundPerformance.portfolioValue"),
                  value: exactMoney.format(point.value),
                  color: accent,
                },
                {
                  key: "invested",
                  label: t("shared.fundPerformance.contributedCapital"),
                  value: exactMoney.format(point.invested),
                  color: colorWithAlpha(muted, 0.78),
                  dashed: true,
                },
              ],
              footer: {
                label: "P&L",
                value: pnlSigned,
                tone: pnlTone,
              },
            };
          }

          return {
            title: dateText,
            headline: exactMoney.format(point.value),
            accentColor: accent,
            rows: [
              {
                key: "invested",
                label: t("shared.fundPerformance.contributedCapital"),
                value: exactMoney.format(point.invested),
                color: colorWithAlpha(muted, 0.78),
                dashed: true,
              },
            ],
            footer: {
              label: "P&L",
              value: `${pnlSigned} (${pctSigned})`,
              tone: pnlTone,
            },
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
          callback: (_value, index) => {
            const [year, month] = labels[index]?.split("-") ?? [];
            if (!year || !month) return "";
            return (
              new Intl.DateTimeFormat(locale.value, { month: "short" })
                .format(new Date(Number(year), Number(month) - 1, 1))
                .replace(".", "") + ` ${year.slice(2)}`
            );
          },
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
          callback: (value) =>
            isReturn
              ? `${Number(value) >= 0 ? "+" : ""}${Number(value).toFixed(1)} %`
              : Math.abs(Number(value)) >= 10000
                ? compactMoney.format(Number(value))
                : money.format(Number(value)),
          font: {
            family: '"IBM Plex Mono", ui-monospace, monospace',
            size: 10.5,
            weight: 500,
          },
        },
      },
    },
  };

  if (chart && chart.canvas === canvas.value) {
    chart.data.labels = labels;
    chart.data.datasets = datasets;
    chart.options = options;
    chart.update(animate ? undefined : "none");
    return;
  }

  chart?.destroy();
  chart = new Chart(canvas.value, {
    type: "line",
    data: { labels, datasets },
    options,
  });
}

onMounted(() => {
  render(true);
  const shell = canvas.value?.closest(".app-shell");
  if (shell) {
    themeObserver = new MutationObserver(() => render(false));
    themeObserver.observe(shell, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
  }
});
watch(
  () => [props.points, props.mode, locale.value, reportingCurrency.value],
  () => render(true),
);
onBeforeUnmount(() => {
  themeObserver?.disconnect();
  clearExternalTooltip(canvas.value);
  chart?.destroy();
  chart = null;
});
</script>

<template>
  <div class="fund-performance-chart">
    <canvas
      ref="canvas"
      role="img"
      :aria-label="t('shared.fundPerformance.chartAria')"
    />
  </div>
</template>

<style scoped>
.fund-performance-chart {
  position: relative;
  width: 100%;
  height: 255px;
}
@media (max-width: 720px) {
  .fund-performance-chart {
    height: 225px;
  }
}
</style>
