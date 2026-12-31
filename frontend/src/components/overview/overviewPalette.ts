import type { NetWorthPoint, SummarySourceKey } from "../../types/api";

export interface OverviewSourceMeta {
  key: SummarySourceKey;
  route: string;
  colorVar: string;
  fallbackColor: string;
  bucket: "liquid" | "invested";
}

export const OVERVIEW_SOURCE_META: Record<
  SummarySourceKey,
  OverviewSourceMeta
> = {
  savings: {
    key: "savings",
    route: "/ahorro",
    colorVar: "var(--ov-src-savings)",
    fallbackColor: "#148a62",
    bucket: "liquid",
  },
  manual_investments: {
    key: "manual_investments",
    route: "/inversiones",
    colorVar: "var(--ov-src-manual-investments)",
    fallbackColor: "#3b679e",
    bucket: "invested",
  },
  funds: {
    key: "funds",
    route: "/fondos",
    colorVar: "var(--ov-src-funds)",
    fallbackColor: "#2e8b8b",
    bucket: "invested",
  },
  stocks: {
    key: "stocks",
    route: "/acciones",
    colorVar: "var(--ov-src-stocks)",
    fallbackColor: "#c6822c",
    bucket: "invested",
  },
  crypto: {
    key: "crypto",
    route: "/crypto",
    colorVar: "var(--ov-src-crypto)",
    fallbackColor: "#7a66b8",
    bucket: "invested",
  },
  crowdfunding: {
    key: "crowdfunding",
    route: "/inmobiliario",
    colorVar: "var(--ov-src-crowdfunding)",
    fallbackColor: "#b96b54",
    bucket: "invested",
  },
  manual_assets: {
    key: "manual_assets",
    route: "/?tab=positions",
    colorVar: "var(--ov-src-manual-assets)",
    fallbackColor: "#687882",
    bucket: "invested",
  },
};

export function historicalSourceValue(
  point: NetWorthPoint,
  key: SummarySourceKey,
): number {
  const explicitValue = point.source_totals?.[key];
  if (explicitValue !== undefined) return explicitValue;
  if (key === "savings") return point.ahorro;
  if (key === "manual_investments") return point.balances;
  if (key === "crowdfunding") return point.inversiones - point.balances;
  return 0;
}

export interface FormattedMoneyParts {
  prefix: string;
  integer: string;
  decimal: string;
  suffix: string;
}

/**
 * Splits a localized currency string so the fractional part can be styled
 * subtly without breaking locale conventions (e.g. "€2,700.00" vs "2.700,00 €").
 */
export function splitCurrencyParts(
  value: number,
  locale: string,
  currency: string,
): FormattedMoneyParts {
  const formatter = new Intl.NumberFormat(locale, {
    style: "currency",
    currency,
  });
  const parts = formatter.formatToParts(value);
  let prefix = "";
  let integer = "";
  let decimal = "";
  let suffix = "";
  let seenInteger = false;
  let seenDecimal = false;

  for (const part of parts) {
    if (part.type === "integer" || part.type === "group") {
      seenInteger = true;
      integer += part.value;
    } else if (part.type === "decimal" || part.type === "fraction") {
      seenDecimal = true;
      decimal += part.value;
    } else if (!seenInteger) {
      prefix += part.value;
    } else if (seenDecimal || seenInteger) {
      suffix += part.value;
    }
  }

  return { prefix, integer, decimal, suffix };
}

export function formatCompactCurrency(
  value: number,
  locale: string,
  currency: string,
): string {
  const abs = Math.abs(value);
  if (abs >= 10_000) {
    return new Intl.NumberFormat(locale, {
      style: "currency",
      currency,
      notation: "compact",
      maximumFractionDigits: 1,
    }).format(value);
  }
  return new Intl.NumberFormat(locale, {
    style: "currency",
    currency,
    maximumFractionDigits: 0,
  }).format(value);
}

export function formatMonthShort(isoMonth: string, locale: string): string {
  const [year, month] = isoMonth.split("-").map(Number);
  if (!year || !month) return isoMonth;
  return new Intl.DateTimeFormat(locale, {
    month: "short",
    year: "2-digit",
  })
    .format(new Date(year, month - 1, 1))
    .replace(".", "");
}

export function formatMonthLong(isoMonth: string, locale: string): string {
  const [year, month] = isoMonth.split("-").map(Number);
  if (!year || !month) return isoMonth;
  const formatted = new Intl.DateTimeFormat(locale, {
    month: "long",
    year: "numeric",
  }).format(new Date(year, month - 1, 1));
  return formatted.charAt(0).toUpperCase() + formatted.slice(1);
}

/**
 * Computes human-friendly rounded axis ticks and outer bounds for a value range.
 */
export function niceScale(
  rawMin: number,
  rawMax: number,
  targetTickCount = 4,
): { min: number; max: number; ticks: number[] } {
  if (!Number.isFinite(rawMin) || !Number.isFinite(rawMax)) {
    return { min: 0, max: 100, ticks: [0, 50, 100] };
  }
  let lo = rawMin;
  let hi = rawMax;
  if (lo === hi) {
    const pad = Math.max(Math.abs(hi) * 0.15, 10);
    lo = hi >= 0 ? Math.max(0, lo - pad) : lo - pad;
    hi += pad;
  }
  const range = hi - lo;
  const roughStep = range / Math.max(1, targetTickCount - 1);
  const magnitude = 10 ** Math.floor(Math.log10(roughStep));
  const residual = roughStep / magnitude;
  const niceFactor =
    residual <= 1.2 ? 1 : residual <= 2.4 ? 2 : residual <= 5.5 ? 5 : 10;
  const step = niceFactor * magnitude;

  const min = Math.floor(lo / step) * step;
  const max = Math.ceil(hi / step) * step;
  const ticks: number[] = [];
  const count = Math.min(12, Math.round((max - min) / step));
  for (let i = 0; i <= count; i += 1) {
    const val = min + i * step;
    ticks.push(Math.abs(val) < step * 1e-6 ? 0 : Number(val.toPrecision(10)));
  }
  return { min, max, ticks };
}
