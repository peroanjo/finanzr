import type { ComposerNumberFormatting } from "vue-i18n";

export const ANALYTICS_PALETTE = [
  "#148a62",
  "#3b679e",
  "#c6822c",
  "#7a66b8",
  "#2e8b8b",
  "#b96b54",
  "#687882",
  "#5a73c9",
  "#a8658c",
  "#6c8f58",
  "#9a7d4a",
  "#4c7b9b",
] as const;

export function seriesColor(index: number): string {
  return ANALYTICS_PALETTE[index % ANALYTICS_PALETTE.length];
}

const SIGNED_METRICS = new Set([
  "unrealized_pnl",
  "realized_pnl",
  "total_pnl",
  "total_return_pct",
  "twr",
  "cagr",
  "cagr_1y",
  "cagr_2y",
  "cagr_3y",
  "mwr_xirr",
  "max_drawdown",
  "current_drawdown",
  "best_month",
  "worst_month",
  "sharpe_simple",
  "excess_return",
  "information_ratio",
]);

export function metricTone(
  key: string,
  value: number | null,
): "positive" | "negative" | "neutral" {
  if (value === null || !SIGNED_METRICS.has(key)) return "neutral";
  if (value > 0) return "positive";
  if (value < 0) return "negative";
  return "neutral";
}

export function formatAnalyticsValue(
  value: number | null | undefined,
  unit: "currency" | "percent" | "ratio" | "index",
  n: ComposerNumberFormatting,
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  if (unit === "currency") {
    return n(value, "currency");
  }
  if (unit === "percent") {
    return n(value, "percent");
  }
  if (unit === "index") {
    return value.toFixed(1);
  }
  return value.toFixed(2);
}

export function formatSignedPercent(
  value: number | null | undefined,
  locale: string,
  maximumFractionDigits = 2,
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return new Intl.NumberFormat(locale, {
    style: "percent",
    signDisplay: "exceptZero",
    maximumFractionDigits,
  }).format(value);
}

export function exportTableToCsv(
  filename: string,
  headers: string[],
  rows: Array<Array<string | number | null>>,
): void {
  const escapeCell = (cell: string | number | null) => {
    if (cell === null || cell === undefined) return "";
    const text = String(cell);
    return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  const csv = [
    headers.map(escapeCell).join(","),
    ...rows.map((row) => row.map(escapeCell).join(",")),
  ].join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
