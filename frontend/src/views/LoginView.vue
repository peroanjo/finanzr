<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { useI18n } from "vue-i18n";
import { useSessionStore } from "../stores/session";
import { buildLabel } from "../buildInfo";
import { useFintechBackdrop } from "../composables/useFintechBackdrop";
import { registerMessages, useLocalePreference } from "../i18n";
import { loginMessages } from "../i18n/loginMessages";

registerMessages(loginMessages);

type Theme = "light" | "dark";
type HorizonKey = "6m" | "1y" | "2y" | "all";
type AssetKey = "savings" | "funds" | "stocks" | "crypto" | "crowdfunding";

interface HorizonPreset {
  key: HorizonKey;
  labelKey: string;
  captionKey: string;
  netWorth: number;
  deltaAmount: number;
  deltaPct: number;
  contributions: number;
  marketReturn: number;
  points: readonly number[];
  pointDates: readonly string[];
  includeYear: boolean;
  allocation: Record<AssetKey, number>;
}

const HORIZONS: readonly HorizonPreset[] = [
  {
    key: "6m",
    labelKey: "login.horizon6m",
    captionKey: "login.horizon6mLabel",
    netWorth: 42110,
    deltaAmount: 3840,
    deltaPct: 10.03,
    contributions: 2150,
    marketReturn: 1690,
    points: [38270, 38910, 39640, 39420, 40580, 41290, 42110],
    pointDates: [
      "2026-01-31",
      "2026-02-28",
      "2026-03-31",
      "2026-04-30",
      "2026-05-31",
      "2026-06-30",
      "2026-07-31",
    ],
    includeYear: false,
    allocation: {
      savings: 36,
      funds: 28,
      stocks: 19,
      crypto: 10,
      crowdfunding: 7,
    },
  },
  {
    key: "1y",
    labelKey: "login.horizon1y",
    captionKey: "login.horizon1yLabel",
    netWorth: 42110,
    deltaAmount: 9460,
    deltaPct: 28.97,
    contributions: 5800,
    marketReturn: 3660,
    points: [32650, 33900, 35210, 34880, 36950, 38270, 40120, 42110],
    pointDates: [
      "2025-08-31",
      "2025-10-31",
      "2025-12-31",
      "2026-01-31",
      "2026-03-31",
      "2026-05-31",
      "2026-06-30",
      "2026-07-31",
    ],
    includeYear: true,
    allocation: {
      savings: 38,
      funds: 27,
      stocks: 18,
      crypto: 9,
      crowdfunding: 8,
    },
  },
  {
    key: "2y",
    labelKey: "login.horizon2y",
    captionKey: "login.horizon2yLabel",
    netWorth: 42110,
    deltaAmount: 18940,
    deltaPct: 81.74,
    contributions: 12450,
    marketReturn: 6490,
    points: [23170, 26100, 28450, 27900, 31400, 34800, 38270, 40600, 42110],
    pointDates: [
      "2024-09-30",
      "2024-12-31",
      "2025-03-31",
      "2025-06-30",
      "2025-09-30",
      "2025-12-31",
      "2026-03-31",
      "2026-05-31",
      "2026-07-31",
    ],
    includeYear: true,
    allocation: {
      savings: 34,
      funds: 30,
      stocks: 20,
      crypto: 9,
      crowdfunding: 7,
    },
  },
  {
    key: "all",
    labelKey: "login.horizonAll",
    captionKey: "login.horizonAllLabel",
    netWorth: 42110,
    deltaAmount: 31210,
    deltaPct: 286.33,
    contributions: 23843,
    marketReturn: 7367,
    points: [10900, 14800, 19200, 22600, 27900, 32650, 36950, 40120, 42110],
    pointDates: [
      "2023-01-31",
      "2023-07-31",
      "2024-01-31",
      "2024-07-31",
      "2025-01-31",
      "2025-07-31",
      "2026-01-31",
      "2026-04-30",
      "2026-07-31",
    ],
    includeYear: true,
    allocation: {
      savings: 32,
      funds: 31,
      stocks: 21,
      crypto: 8,
      crowdfunding: 8,
    },
  },
];

const ASSET_META: ReadonlyArray<{
  key: AssetKey;
  labelKey: string;
  colorVar: string;
}> = [
  {
    key: "savings",
    labelKey: "login.savings",
    colorVar: "var(--fz-src-savings)",
  },
  { key: "funds", labelKey: "login.funds", colorVar: "var(--fz-src-funds)" },
  { key: "stocks", labelKey: "login.stocks", colorVar: "var(--fz-src-stocks)" },
  { key: "crypto", labelKey: "login.crypto", colorVar: "var(--fz-src-crypto)" },
  {
    key: "crowdfunding",
    labelKey: "login.crowdfunding",
    colorVar: "var(--fz-src-crowdfunding)",
  },
];

const CHART_WIDTH = 540;
const CHART_HEIGHT = 172;
const CHART_PAD_X = 6;
const CHART_PAD_TOP = 16;
const CHART_PAD_BOTTOM = 12;

const email = ref("");
const password = ref("");
const error = ref("");
const submitting = ref(false);
const passwordVisible = ref(false);

const theme = ref<Theme>("light");
const backdropCanvas = ref<HTMLCanvasElement | null>(null);
const activeHorizonIndex = ref(1);
const hoveredPointIndex = ref<number | null>(null);
const hoveredAsset = ref<AssetKey | null>(null);
const userInteracted = ref(false);
const sheenX = ref("50%");
const sheenY = ref("0%");
const chartAnimationKey = ref(0);

const displayedDelta = ref(HORIZONS[1].deltaAmount);
const displayedPct = ref(HORIZONS[1].deltaPct);
const displayedContributions = ref(HORIZONS[1].contributions);
const displayedReturn = ref(HORIZONS[1].marketReturn);

let rafId = 0;
let cycleTimer: ReturnType<typeof setInterval> | null = null;

const logoUrl = `${import.meta.env.BASE_URL}finanzr-logo.svg`;
const session = useSessionStore();
const router = useRouter();
const { t } = useI18n();
const {
  locale,
  supportedLocales,
  selectLoginLocale,
  hasLoginLocaleChoice,
  clearLoginLocaleChoice,
  loadInstallationLocale,
} = useLocalePreference();

const currentPreset = computed(() => HORIZONS[activeHorizonIndex.value]);

const chartCoordinates = computed(() => {
  const pts = currentPreset.value.points;
  const min = Math.min(...pts) * 0.94;
  const max = Math.max(...pts) * 1.03;
  const span = Math.max(1, max - min);
  const innerWidth = CHART_WIDTH - CHART_PAD_X * 2;
  const innerHeight = CHART_HEIGHT - CHART_PAD_TOP - CHART_PAD_BOTTOM;

  return pts.map((value, idx) => {
    const ratio = pts.length > 1 ? idx / (pts.length - 1) : 0;
    const x = CHART_PAD_X + ratio * innerWidth;
    const y = CHART_PAD_TOP + (1 - (value - min) / span) * innerHeight;
    return { x, y, value };
  });
});

function buildSmoothPath(
  coords: ReadonlyArray<{ x: number; y: number }>,
): string {
  if (!coords.length) return "";
  if (coords.length === 1) return `M ${coords[0].x} ${coords[0].y}`;
  let path = `M ${coords[0].x.toFixed(1)} ${coords[0].y.toFixed(1)}`;
  for (let i = 0; i < coords.length - 1; i += 1) {
    const p0 = coords[Math.max(0, i - 1)];
    const p1 = coords[i];
    const p2 = coords[i + 1];
    const p3 = coords[Math.min(coords.length - 1, i + 2)];
    const cp1x = p1.x + (p2.x - p0.x) / 6;
    const cp1y = p1.y + (p2.y - p0.y) / 6;
    const cp2x = p2.x - (p3.x - p1.x) / 6;
    const cp2y = p2.y - (p3.y - p1.y) / 6;
    path += ` C ${cp1x.toFixed(1)} ${cp1y.toFixed(1)}, ${cp2x.toFixed(1)} ${cp2y.toFixed(1)}, ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`;
  }
  return path;
}

const linePath = computed(() => buildSmoothPath(chartCoordinates.value));

const areaPath = computed(() => {
  const coords = chartCoordinates.value;
  if (!coords.length) return "";
  const last = coords[coords.length - 1];
  const first = coords[0];
  return `${linePath.value} L ${last.x.toFixed(1)} ${CHART_HEIGHT} L ${first.x.toFixed(1)} ${CHART_HEIGHT} Z`;
});

const activePoint = computed(() => {
  const coords = chartCoordinates.value;
  if (!coords.length) return null;
  const idx = hoveredPointIndex.value ?? coords.length - 1;
  return coords[Math.max(0, Math.min(coords.length - 1, idx))];
});

const hoveredTooltipStyle = computed(() => {
  if (hoveredPointIndex.value === null || !activePoint.value) return {};
  const pct = (activePoint.value.x / CHART_WIDTH) * 100;
  const clamped = Math.max(16, Math.min(84, pct));
  return { left: `${clamped}%` };
});

function formatPointDate(iso: string, includeYear: boolean): string {
  const date = new Date(`${iso}T12:00:00Z`);
  return new Intl.DateTimeFormat(locale.value, {
    month: "short",
    ...(includeYear ? { year: "2-digit" } : {}),
  }).format(date);
}

const axisDates = computed(() => {
  const dates = currentPreset.value.pointDates;
  const includeYear = currentPreset.value.includeYear;
  const indices =
    dates.length <= 5
      ? dates.map((_, idx) => idx)
      : [
          0,
          Math.floor((dates.length - 1) / 3),
          Math.floor(((dates.length - 1) * 2) / 3),
          dates.length - 1,
        ];
  return indices.map((idx) => formatPointDate(dates[idx], includeYear));
});

const hoveredDateLabel = computed(() => {
  if (hoveredPointIndex.value === null) return "";
  const iso = currentPreset.value.pointDates[hoveredPointIndex.value];
  return iso ? formatPointDate(iso, true) : "";
});

const allocationSegments = computed(() =>
  ASSET_META.map((item) => ({
    ...item,
    pct: currentPreset.value.allocation[item.key],
  })),
);

function formatCurrency(value: number, signed = false): string {
  const formatter = new Intl.NumberFormat(locale.value, {
    style: "currency",
    currency: "EUR",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
    signDisplay: signed ? "always" : "auto",
  });
  return formatter.format(value);
}

const netWorthParts = computed(() => {
  const value = activePoint.value?.value ?? currentPreset.value.netWorth;
  const parts = new Intl.NumberFormat(locale.value, {
    style: "currency",
    currency: "EUR",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).formatToParts(value);
  const decimalIdx = parts.findIndex((p) => p.type === "decimal");
  if (decimalIdx === -1) {
    return { major: formatCurrency(value), minor: "" };
  }
  return {
    major: parts
      .slice(0, decimalIdx)
      .map((p) => p.value)
      .join(""),
    minor: parts
      .slice(decimalIdx)
      .map((p) => p.value)
      .join(""),
  };
});

function formatPercent(value: number): string {
  return new Intl.NumberFormat(locale.value, {
    style: "percent",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
    signDisplay: "always",
  }).format(value / 100);
}

function prefersReducedMotion(): boolean {
  return Boolean(
    globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches,
  );
}

function animateMetrics(target: HorizonPreset) {
  if (rafId) cancelAnimationFrame(rafId);
  if (prefersReducedMotion() || typeof requestAnimationFrame !== "function") {
    displayedDelta.value = target.deltaAmount;
    displayedPct.value = target.deltaPct;
    displayedContributions.value = target.contributions;
    displayedReturn.value = target.marketReturn;
    return;
  }
  const startDelta = displayedDelta.value;
  const startPct = displayedPct.value;
  const startContrib = displayedContributions.value;
  const startRet = displayedReturn.value;
  const duration = 420;
  const startTime = performance.now();

  const step = (now: number) => {
    const tNorm = Math.min(1, (now - startTime) / duration);
    const eased = 1 - (1 - tNorm) ** 3;
    displayedDelta.value =
      startDelta + (target.deltaAmount - startDelta) * eased;
    displayedPct.value = startPct + (target.deltaPct - startPct) * eased;
    displayedContributions.value =
      startContrib + (target.contributions - startContrib) * eased;
    displayedReturn.value = startRet + (target.marketReturn - startRet) * eased;
    if (tNorm < 1) {
      rafId = requestAnimationFrame(step);
    } else {
      rafId = 0;
    }
  };
  rafId = requestAnimationFrame(step);
}

watch(currentPreset, (preset) => {
  chartAnimationKey.value += 1;
  animateMetrics(preset);
});

function selectHorizon(index: number) {
  userInteracted.value = true;
  hoveredPointIndex.value = null;
  activeHorizonIndex.value = index;
}

function handleCardPointerMove(event: MouseEvent) {
  const target = event.currentTarget as HTMLElement | null;
  if (!target) return;
  const rect = target.getBoundingClientRect();
  sheenX.value = `${(((event.clientX - rect.left) / rect.width) * 100).toFixed(1)}%`;
  sheenY.value = `${(((event.clientY - rect.top) / rect.height) * 100).toFixed(1)}%`;
}

function handleChartPointerMove(event: MouseEvent) {
  const target = event.currentTarget as HTMLElement | null;
  if (!target) return;
  const rect = target.getBoundingClientRect();
  const ratio = Math.max(
    0,
    Math.min(1, (event.clientX - rect.left) / Math.max(1, rect.width)),
  );
  const count = currentPreset.value.points.length;
  hoveredPointIndex.value = Math.round(ratio * (count - 1));
  userInteracted.value = true;
}

function handleChartPointerLeave() {
  hoveredPointIndex.value = null;
}

function toggleTheme() {
  theme.value = theme.value === "light" ? "dark" : "light";
  globalThis.localStorage?.setItem("finanzr-theme", theme.value);
}

useFintechBackdrop(backdropCanvas, theme);

onMounted(() => {
  void loadInstallationLocale();
  const savedTheme = globalThis.localStorage?.getItem("finanzr-theme");
  if (savedTheme === "dark" || savedTheme === "light") {
    theme.value = savedTheme;
  }
  if (!prefersReducedMotion()) {
    cycleTimer = setInterval(() => {
      if (userInteracted.value || hoveredPointIndex.value !== null) return;
      activeHorizonIndex.value =
        (activeHorizonIndex.value + 1) % HORIZONS.length;
    }, 5500);
  }
});

onBeforeUnmount(() => {
  if (rafId) cancelAnimationFrame(rafId);
  if (cycleTimer) clearInterval(cycleTimer);
});

async function submit() {
  if (submitting.value) return;
  error.value = "";
  submitting.value = true;
  try {
    const requestedLocale = locale.value;
    const persistRequestedLocale = hasLoginLocaleChoice();
    await session.login(email.value, password.value);
    if (persistRequestedLocale) {
      await session.updateLanguage(requestedLocale);
      clearLoginLocaleChoice();
    }
    await router.push("/");
  } catch (reason) {
    error.value =
      reason instanceof Error ? reason.message : t("login.genericError");
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <main class="fz-login" :data-theme="theme">
    <div class="fz-login-backdrop" aria-hidden="true">
      <span class="fz-aura fz-aura-primary" />
      <span class="fz-aura fz-aura-secondary" />
      <canvas ref="backdropCanvas" class="fz-backdrop-canvas" />
    </div>

    <header class="fz-login-header">
      <a class="fz-brand" href="/app/login" aria-label="Finanzr">
        <img :src="logoUrl" alt="" width="30" height="30" />
        <span
          >finanzr<span class="fz-brand-dot" aria-hidden="true">.</span></span
        >
      </a>

      <div class="fz-header-controls">
        <label class="login-language-picker">
          <span>{{ t("login.selectLanguage") }}</span>
          <svg viewBox="0 0 20 20" aria-hidden="true">
            <circle cx="10" cy="10" r="7.5" />
            <path
              d="M2.8 10h14.4M10 2.5a11 11 0 0 1 0 15M10 2.5a11 11 0 0 0 0 15"
            />
          </svg>
          <select
            :value="locale"
            :aria-label="t('login.selectLanguage')"
            @change="
              selectLoginLocale(
                ($event.target as HTMLSelectElement).value as 'es-ES' | 'en',
              )
            "
          >
            <option
              v-for="item in supportedLocales"
              :key="item.code"
              :value="item.code"
            >
              {{ item.label }}
            </option>
          </select>
        </label>

        <button
          class="fz-theme-toggle"
          type="button"
          :aria-label="
            theme === 'light'
              ? t('login.switchToDark')
              : t('login.switchToLight')
          "
          @click="toggleTheme"
        >
          <svg v-if="theme === 'light'" viewBox="0 0 20 20" aria-hidden="true">
            <path d="M16.2 12.6A6.8 6.8 0 0 1 7.4 3.8a6.8 6.8 0 1 0 8.8 8.8Z" />
          </svg>
          <svg v-else viewBox="0 0 20 20" aria-hidden="true">
            <circle cx="10" cy="10" r="3.5" />
            <path
              d="M10 2.5v2M10 15.5v2M2.5 10h2M15.5 10h2M4.7 4.7l1.4 1.4M13.9 13.9l1.4 1.4M15.3 4.7l-1.4 1.4M6.1 13.9l-1.4 1.4"
            />
          </svg>
        </button>
      </div>
    </header>

    <section class="fz-login-main">
      <div class="fz-stage">
        <div class="fz-stage-copy">
          <p class="fz-eyebrow">
            <span class="fz-eyebrow-dot" aria-hidden="true" />
            {{ t("login.eyebrow") }}
          </p>
          <h1>{{ t("login.headline") }}</h1>
          <p>{{ t("login.subhead") }}</p>
        </div>

        <article
          class="fz-instrument-card"
          :aria-label="t('login.previewAria')"
          :style="{ '--mx': sheenX, '--my': sheenY }"
          @mousemove="handleCardPointerMove"
        >
          <div class="fz-instrument-top">
            <div class="fz-metric-block">
              <div class="fz-metric-label-row">
                <span class="fz-metric-label">{{ t("login.netWorth") }}</span>
                <span class="fz-sample-chip">{{ t("login.previewTag") }}</span>
              </div>
              <p class="fz-figure">
                <span>{{ netWorthParts.major }}</span
                ><span class="fz-figure-fraction">{{
                  netWorthParts.minor
                }}</span>
              </p>
              <div class="fz-delta-row">
                <span class="fz-delta-pill">
                  <svg viewBox="0 0 12 12" aria-hidden="true">
                    <path d="M2.5 8.5 9.5 2.5M4.5 2.5h5v5" />
                  </svg>
                  {{ formatCurrency(displayedDelta, true) }} ({{
                    formatPercent(displayedPct)
                  }})
                </span>
                <span class="fz-horizon-caption">{{
                  t(currentPreset.captionKey)
                }}</span>
              </div>
            </div>

            <div class="fz-horizon-tabs" role="tablist">
              <span
                class="fz-horizon-thumb"
                aria-hidden="true"
                :style="{
                  transform: `translateX(${activeHorizonIndex * 100}%)`,
                }"
              />
              <button
                v-for="(item, idx) in HORIZONS"
                :key="item.key"
                type="button"
                role="tab"
                :aria-selected="activeHorizonIndex === idx"
                :class="{ active: activeHorizonIndex === idx }"
                @click="selectHorizon(idx)"
              >
                {{ t(item.labelKey) }}
              </button>
            </div>
          </div>

          <div
            class="fz-chart-stage"
            @mousemove="handleChartPointerMove"
            @mouseleave="handleChartPointerLeave"
          >
            <div
              v-if="hoveredPointIndex !== null && activePoint"
              class="fz-chart-tooltip"
              :style="hoveredTooltipStyle"
            >
              <span>{{ hoveredDateLabel }}</span>
              <strong>{{ formatCurrency(activePoint.value) }}</strong>
            </div>

            <svg
              class="fz-chart-svg"
              :viewBox="`0 0 ${CHART_WIDTH} ${CHART_HEIGHT}`"
              preserveAspectRatio="none"
              aria-hidden="true"
            >
              <defs>
                <linearGradient id="fz-login-area" x1="0" x2="0" y1="0" y2="1">
                  <stop
                    offset="0%"
                    stop-color="var(--fz-accent)"
                    stop-opacity="0.22"
                  />
                  <stop
                    offset="100%"
                    stop-color="var(--fz-accent)"
                    stop-opacity="0"
                  />
                </linearGradient>
              </defs>

              <line
                class="fz-chart-guide"
                x1="0"
                :x2="CHART_WIDTH"
                y1="26"
                y2="26"
              />
              <line
                class="fz-chart-guide"
                x1="0"
                :x2="CHART_WIDTH"
                y1="88"
                y2="88"
              />
              <line
                class="fz-chart-guide"
                x1="0"
                :x2="CHART_WIDTH"
                y1="150"
                y2="150"
              />

              <path
                class="fz-chart-area"
                :d="areaPath"
                fill="url(#fz-login-area)"
              />
              <path
                :key="chartAnimationKey"
                class="fz-chart-line"
                :d="linePath"
              />

              <line
                v-if="hoveredPointIndex !== null && activePoint"
                class="fz-chart-crosshair"
                :x1="activePoint.x"
                :x2="activePoint.x"
                y1="10"
                :y2="CHART_HEIGHT"
              />
              <circle
                v-if="activePoint"
                class="fz-chart-pulse"
                :cx="activePoint.x"
                :cy="activePoint.y"
                r="7"
              />
              <circle
                v-if="activePoint"
                class="fz-chart-dot"
                :cx="activePoint.x"
                :cy="activePoint.y"
                r="4.2"
              />
            </svg>

            <div class="fz-chart-dates" aria-hidden="true">
              <span
                v-for="(label, idx) in axisDates"
                :key="`${label}-${idx}`"
                >{{ label }}</span
              >
            </div>
          </div>

          <div class="fz-telemetry-strip">
            <div class="fz-telemetry-cell">
              <span class="fz-telemetry-label">{{
                t("login.contributions")
              }}</span>
              <strong class="fz-telemetry-value">{{
                formatCurrency(displayedContributions, true)
              }}</strong>
            </div>

            <div class="fz-telemetry-cell">
              <span class="fz-telemetry-label">{{
                t("login.marketReturn")
              }}</span>
              <strong class="fz-telemetry-value positive">{{
                formatCurrency(displayedReturn, true)
              }}</strong>
            </div>

            <div class="fz-telemetry-cell">
              <span class="fz-telemetry-label">{{
                t("login.allocation")
              }}</span>
              <div class="fz-alloc-bar" aria-hidden="true">
                <span
                  v-for="seg in allocationSegments"
                  :key="seg.key"
                  class="fz-alloc-segment"
                  :class="{
                    dimmed: hoveredAsset !== null && hoveredAsset !== seg.key,
                  }"
                  :style="{ width: `${seg.pct}%`, background: seg.colorVar }"
                />
              </div>
            </div>
          </div>

          <div class="fz-alloc-legend">
            <button
              v-for="seg in allocationSegments"
              :key="seg.key"
              type="button"
              class="fz-alloc-pill"
              :class="{ active: hoveredAsset === seg.key }"
              @mouseenter="hoveredAsset = seg.key"
              @mouseleave="hoveredAsset = null"
              @focus="hoveredAsset = seg.key"
              @blur="hoveredAsset = null"
            >
              <i :style="{ background: seg.colorVar }" />
              <span>{{ t(seg.labelKey) }}</span>
              <strong>{{ seg.pct }}%</strong>
            </button>
          </div>
        </article>
      </div>

      <aside class="login-panel">
        <form @submit.prevent="submit">
          <header>
            <h2>{{ t("login.heading") }}</h2>
            <p>{{ t("login.subtitle") }}</p>
          </header>

          <div class="form-fields">
            <label>
              <span>{{ t("login.email") }}</span>
              <div class="input-shell">
                <svg viewBox="0 0 20 20" aria-hidden="true">
                  <rect x="2.75" y="4.5" width="14.5" height="11" rx="2" />
                  <path d="m3.5 6 6.5 4.5L16.5 6" />
                </svg>
                <input
                  v-model.trim="email"
                  autocomplete="email"
                  inputmode="email"
                  type="email"
                  :placeholder="t('login.emailPlaceholder')"
                  required
                />
              </div>
            </label>

            <label>
              <span>{{ t("login.password") }}</span>
              <div class="input-shell">
                <svg viewBox="0 0 20 20" aria-hidden="true">
                  <rect x="4" y="8.5" width="12" height="8" rx="2" />
                  <path d="M7 8.5V6.3a3 3 0 0 1 6 0v2.2" />
                </svg>
                <input
                  v-model="password"
                  autocomplete="current-password"
                  :type="passwordVisible ? 'text' : 'password'"
                  :placeholder="t('login.passwordPlaceholder')"
                  required
                />
                <button
                  class="password-toggle"
                  type="button"
                  :aria-label="
                    passwordVisible
                      ? t('login.hidePassword')
                      : t('login.showPassword')
                  "
                  @click="passwordVisible = !passwordVisible"
                >
                  <svg
                    v-if="!passwordVisible"
                    viewBox="0 0 20 20"
                    aria-hidden="true"
                  >
                    <path
                      d="M2.5 10s2.8-4.5 7.5-4.5S17.5 10 17.5 10s-2.8 4.5-7.5 4.5S2.5 10 2.5 10Z"
                    />
                    <circle cx="10" cy="10" r="2.2" />
                  </svg>
                  <svg v-else viewBox="0 0 20 20" aria-hidden="true">
                    <path
                      d="M3 3l14 14M8.5 8.6a2.2 2.2 0 0 0 2.9 2.9M6.2 6.3C4 7.6 2.5 10 2.5 10s2.8 4.5 7.5 4.5c1.5 0 2.8-.4 3.9-1.1M10 5.5c4.7 0 7.5 4.5 7.5 4.5a12 12 0 0 1-1.9 2.3"
                    />
                  </svg>
                </button>
              </div>
            </label>
          </div>

          <Transition name="login-alert">
            <div v-if="error" class="login-error" role="alert">
              <svg viewBox="0 0 20 20" aria-hidden="true">
                <circle cx="10" cy="10" r="7.5" />
                <path d="M10 6.5v4.2M10 13.5h.01" />
              </svg>
              <p>{{ error }}</p>
            </div>
          </Transition>

          <button class="login-submit" type="submit" :disabled="submitting">
            <svg
              v-if="submitting"
              class="login-spinner"
              viewBox="0 0 20 20"
              aria-hidden="true"
            >
              <path d="M10 3a7 7 0 1 1-7 7" />
            </svg>
            <span>{{
              submitting ? t("login.checking") : t("login.submit")
            }}</span>
            <svg
              v-if="!submitting"
              class="login-submit-arrow"
              viewBox="0 0 20 20"
              aria-hidden="true"
            >
              <path d="M4.5 10h11M11 5.5 15.5 10 11 14.5" />
            </svg>
          </button>

          <div class="fz-auth-footnote">
            <svg viewBox="0 0 20 20" aria-hidden="true">
              <path
                d="M10 2.8 15.8 5v4.5c0 3.6-2.4 6.2-5.8 7.8-3.4-1.6-5.8-4.2-5.8-7.8V5Z"
              />
              <path d="m7.6 10 1.6 1.6 3.3-3.4" />
            </svg>
            <span>{{ t("login.sessionNote") }}</span>
          </div>
        </form>
      </aside>
    </section>

    <footer class="fz-login-footer">
      <span>{{ t("login.footer") }}</span>
      <span class="fz-login-version">{{
        t("login.version", { version: buildLabel })
      }}</span>
    </footer>
  </main>
</template>

<style scoped src="./loginView.css"></style>
