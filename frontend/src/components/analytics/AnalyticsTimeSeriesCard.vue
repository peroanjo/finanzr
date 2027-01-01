<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import {
  BarController,
  BarElement,
  CategoryScale,
  Chart,
  Filler,
  Legend,
  LineController,
  LineElement,
  LinearScale,
  PointElement,
  Tooltip,
  type ChartDataset,
} from "chart.js";
import {
  clearExternalTooltip,
  createExternalTooltipHandler,
} from "../charts/externalChartTooltip";
import type { AnalyticsTimeSeriesData } from "../../types/api";
import {
  formatAnalyticsValue,
  formatSignedPercent,
  seriesColor,
} from "./analyticsFormat";

Chart.register(
  BarController,
  BarElement,
  CategoryScale,
  Filler,
  Legend,
  LineController,
  LineElement,
  LinearScale,
  PointElement,
  Tooltip,
);

const props = defineProps<{ data: AnalyticsTimeSeriesData }>();
const { t, n, d, locale } = useI18n();

const stage = ref<HTMLDivElement | null>(null);
const canvas = ref<HTMLCanvasElement | null>(null);
let chart: Chart | null = null;
let resizeObserver: ResizeObserver | null = null;

const hasSeries = computed(
  () =>
    props.data.series.length > 0 &&
    props.data.series.some((item) => item.points.length > 0),
);

function seriesLabel(item: AnalyticsTimeSeriesData["series"][number]): string {
  if (item.label === "total") return t("analytics.widget.seriesTotalLabel");
  if (item.label === "invested")
    return t("analytics.widget.seriesInvestedLabel");
  if (item.is_pme) {
    return `${item.label} · ${t("analytics.widget.pmeSuffix")}`;
  }
  return item.label || item.key;
}

function formatDateLabel(iso: string): string {
  const parsed = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return iso;
  return d(parsed, "short");
}

function renderChart() {
  if (!canvas.value || !hasSeries.value) {
    chart?.destroy();
    chart = null;
    return;
  }

  const allDates = Array.from(
    new Set(
      props.data.series.flatMap((series) => series.points.map((pt) => pt.date)),
    ),
  ).sort();

  const isBar =
    props.data.chart_style === "bar" ||
    props.data.chart_style === "stacked_bar" ||
    props.data.series_metric === "monthly_variation";
  const isStacked = props.data.chart_style === "stacked_bar";
  const isArea = props.data.chart_style === "area";
  const isDrawdown = props.data.series_metric === "drawdown";
  const isTwrReturn = props.data.series_metric === "twr_index";

  const datasets: Array<ChartDataset<"line" | "bar", Array<number | null>>> =
    props.data.series.map((series, index) => {
      const pointMap = new Map(
        series.points.map((pt) => [
          pt.date,
          isTwrReturn ? (pt.value - 100) / 100 : pt.value,
        ]),
      );
      const color =
        isDrawdown && !series.is_benchmark
          ? "#c95151"
          : series.label === "invested"
            ? "#7d8790"
            : seriesColor(index);
      const values = allDates.map((dateStr) => pointMap.get(dateStr) ?? null);

      if (isBar) {
        return {
          type: "bar",
          label: seriesLabel(series),
          data: values,
          backgroundColor:
            props.data.series_metric === "monthly_variation"
              ? values.map((val) =>
                  val !== null && val < 0
                    ? "rgba(201, 81, 81, 0.78)"
                    : "rgba(20, 138, 98, 0.78)",
                )
              : `${color}cc`,
          borderColor: color,
          borderWidth: 1,
          borderRadius: 4,
          stack: isStacked ? "stack-0" : undefined,
        };
      }
      return {
        type: "line",
        label: seriesLabel(series),
        data: values,
        borderColor: color,
        backgroundColor:
          isArea && !series.is_benchmark ? `${color}24` : "transparent",
        fill:
          isArea && !series.dashed && !series.is_benchmark ? "origin" : false,
        borderWidth: series.dashed ? 1.8 : 2.2,
        borderDash: series.dashed ? [6, 4] : undefined,
        pointRadius: allDates.length <= 18 ? 2.5 : 0,
        pointHoverRadius: 4,
        tension: 0.22,
        spanGaps: true,
      };
    });

  const externalTooltip = createExternalTooltipHandler(({ tooltip }) => {
    if (!tooltip.dataPoints?.length) return null;
    const rawDate = allDates[tooltip.dataPoints[0].dataIndex] ?? "";
    return {
      title: formatDateLabel(rawDate),
      rows: tooltip.dataPoints.map((pt, rowIndex) => {
        const val = typeof pt.parsed.y === "number" ? pt.parsed.y : null;
        return {
          key: `${pt.datasetIndex}-${rowIndex}`,
          label: pt.dataset.label || "",
          value: isTwrReturn
            ? formatSignedPercent(val, locale.value, 2)
            : formatAnalyticsValue(val, props.data.unit, n),
          tone:
            isTwrReturn && val !== null
              ? val > 0
                ? "positive"
                : val < 0
                  ? "negative"
                  : undefined
              : undefined,
          color:
            typeof pt.dataset.borderColor === "string"
              ? pt.dataset.borderColor
              : undefined,
        };
      }),
    };
  });

  chart?.destroy();
  chart = new Chart(canvas.value, {
    type: isBar ? "bar" : "line",
    data: {
      labels: allDates.map(formatDateLabel),
      datasets,
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: {
          display: props.data.series.length > 1,
          position: "bottom",
          labels: { boxWidth: 10, usePointStyle: true },
        },
        tooltip: {
          enabled: false,
          external: externalTooltip,
        },
      },
      scales: {
        x: {
          stacked: isStacked,
          grid: { display: false },
          ticks: { maxTicksLimit: 8 },
        },
        y: {
          stacked: isStacked,
          grid: {
            color: (ctx) =>
              isTwrReturn && ctx.tick?.value === 0
                ? "rgba(104, 115, 108, 0.45)"
                : "rgba(104, 115, 108, 0.14)",
          },
          ticks: {
            callback: (val) =>
              isTwrReturn
                ? formatSignedPercent(Number(val), locale.value, 1)
                : formatAnalyticsValue(Number(val), props.data.unit, n),
          },
        },
      },
    },
  });
}

onMounted(() => {
  renderChart();
  if (typeof ResizeObserver !== "undefined" && stage.value) {
    resizeObserver = new ResizeObserver(() => {
      chart?.resize();
    });
    resizeObserver.observe(stage.value);
  }
});
watch(() => props.data, renderChart, { deep: true });
onBeforeUnmount(() => {
  resizeObserver?.disconnect();
  resizeObserver = null;
  clearExternalTooltip(canvas.value);
  chart?.destroy();
  chart = null;
});
</script>

<template>
  <div v-if="!hasSeries" class="analytics-empty-inner">
    {{ t("analytics.widget.noSeriesData") }}
  </div>
  <div v-else ref="stage" class="analytics-chart-stage">
    <canvas ref="canvas" />
  </div>
</template>
