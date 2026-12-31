<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink } from "vue-router";

export interface CapitalSourceRow {
  key: string;
  label: string;
  route: string;
  color: string;
  value: number;
  share: number;
  bucket: "liquid" | "invested";
  periodDelta: number | null;
  periodDeltaPercent: number | null;
}

export interface UpcomingMaturitySummary {
  name: string;
  platform: string;
  dateFormatted: string;
  remainingCapital: number;
  extraCount: number;
  route?: string;
}

const props = defineProps<{
  rows: CapitalSourceRow[];
  totalNetWorth: number;
  periodLabel: string;
  upcomingMaturity: UpcomingMaturitySummary | null;
  totalLiquid?: number;
  totalInvested?: number;
}>();

const emit = defineEmits<{
  viewPositions: [];
}>();

const { t, n } = useI18n();
const hoveredKey = ref<string | null>(null);

const positiveRows = computed(() => props.rows.filter((row) => row.share > 0));

const liquidityBuckets = computed(() => {
  if (props.totalLiquid !== undefined && props.totalInvested !== undefined) {
    return {
      liquid: Math.max(props.totalLiquid, 0),
      invested: Math.max(props.totalInvested, 0),
      explicit: true,
    };
  }
  const liquid = props.rows
    .filter((r) => r.bucket === "liquid" && r.value > 0)
    .reduce((sum, r) => sum + r.value, 0);
  const invested = props.rows
    .filter((r) => r.bucket === "invested" && r.value > 0)
    .reduce((sum, r) => sum + r.value, 0);
  return { liquid, invested, explicit: false };
});

const liquiditySplit = computed(() => {
  const { liquid, invested } = liquidityBuckets.value;
  const total = liquid + invested;
  if (liquid <= 0 || invested <= 0 || total <= 0) return null;
  return {
    liquidShare: liquid / total,
    investedShare: invested / total,
  };
});

const showBucketSummary = computed(
  () =>
    liquidityBuckets.value.explicit &&
    (liquidityBuckets.value.liquid > 0 || liquidityBuckets.value.invested > 0),
);

const money = (value: number) => n(value, "currency");
const percentage = (value: number) => n(value, "percent");
const signedMoney = (value: number) =>
  `${value >= 0 ? "+" : "−"}${money(Math.abs(value))}`;
</script>

<template>
  <section class="ca-card" aria-labelledby="capital-allocation-title">
    <header class="ca-header">
      <div>
        <h2 id="capital-allocation-title">
          {{ t("overview.currentDistribution") }}
        </h2>
        <p v-if="liquiditySplit" class="ca-subtitle">
          {{
            t("overview.liquiditySplit", {
              liquid: percentage(liquiditySplit.liquidShare),
              invested: percentage(liquiditySplit.investedShare),
            })
          }}
        </p>
        <p v-else class="ca-subtitle">
          {{
            t("overview.activeSourcesCount", {
              count: rows.length,
            })
          }}
        </p>
      </div>
      <span class="ca-period-tag">{{ periodLabel }}</span>
    </header>

    <dl v-if="showBucketSummary" class="ca-buckets">
      <div class="ca-bucket">
        <dt>{{ t("overview.liquidCapital") }}</dt>
        <dd>{{ money(totalLiquid ?? 0) }}</dd>
      </div>
      <div class="ca-bucket">
        <dt>{{ t("overview.investedCapital") }}</dt>
        <dd>{{ money(totalInvested ?? 0) }}</dd>
      </div>
    </dl>

    <!-- Proportional segmented distribution bar -->
    <div
      v-if="positiveRows.length"
      class="ca-bar"
      role="img"
      :aria-label="t('overview.allocationBarAria')"
    >
      <div
        v-for="row in positiveRows"
        :key="row.key"
        class="ca-bar-segment"
        :class="{
          'is-active': hoveredKey === row.key,
          'is-dimmed': hoveredKey !== null && hoveredKey !== row.key,
        }"
        :style="{
          flexGrow: row.share,
          background: row.color,
        }"
        @mouseenter="hoveredKey = row.key"
        @mouseleave="hoveredKey = null"
      />
    </div>

    <!-- Balance-sheet ledger rows -->
    <ul v-if="rows.length" class="ca-list">
      <li
        v-for="row in rows"
        :key="row.key"
        class="ca-item"
        :class="{
          'is-active': hoveredKey === row.key,
          'is-dimmed': hoveredKey !== null && hoveredKey !== row.key,
        }"
        @mouseenter="hoveredKey = row.key"
        @mouseleave="hoveredKey = null"
      >
        <RouterLink :to="row.route" class="ca-row">
          <span
            class="ca-dot"
            :style="{ background: row.color }"
            aria-hidden="true"
          />
          <span class="ca-identity">
            <strong class="ca-name">{{ row.label }}</strong>
            <small class="ca-share">{{ percentage(row.share) }}</small>
          </span>
          <span class="ca-figures">
            <strong class="ca-amount">{{ money(row.value) }}</strong>
            <small
              v-if="row.periodDelta !== null"
              class="ca-delta"
              :class="{
                positive: row.periodDelta > 0,
                negative: row.periodDelta < 0,
              }"
            >
              {{ signedMoney(row.periodDelta) }}
            </small>
          </span>
          <span class="ca-chevron" aria-hidden="true">›</span>
        </RouterLink>
      </li>
    </ul>
    <p v-else class="ca-empty">{{ t("overview.netWorthSourceEmpty") }}</p>

    <!-- Contextual upcoming maturity callout (only shown when relevant) -->
    <RouterLink
      v-if="upcomingMaturity"
      :to="upcomingMaturity.route ?? '/inmobiliario'"
      class="ca-maturity"
    >
      <span class="ca-maturity-indicator" aria-hidden="true" />
      <div class="ca-maturity-body">
        <span class="ca-maturity-kicker">
          {{ t("overview.upcomingMaturity") }}
          <template v-if="upcomingMaturity.extraCount > 0">
            ·
            {{
              t("overview.moreMaturities", {
                count: upcomingMaturity.extraCount,
              })
            }}
          </template>
        </span>
        <strong class="ca-maturity-name">{{ upcomingMaturity.name }}</strong>
        <small class="ca-maturity-meta">
          {{
            t("overview.maturesOn", { date: upcomingMaturity.dateFormatted })
          }}
          <template v-if="upcomingMaturity.platform">
            · {{ upcomingMaturity.platform }}
          </template>
        </small>
      </div>
      <span class="ca-maturity-amount">{{
        money(upcomingMaturity.remainingCapital)
      }}</span>
      <span class="ca-chevron" aria-hidden="true">›</span>
    </RouterLink>

    <button
      v-if="rows.length"
      type="button"
      class="ca-positions-bridge"
      @click="emit('viewPositions')"
    >
      <span>{{ t("overview.viewPositions") }}</span>
      <span class="ca-chevron" aria-hidden="true">›</span>
    </button>
  </section>
</template>

<style scoped>
.ca-card {
  display: flex;
  flex-direction: column;
  gap: 20px;
  min-width: 0;
  padding: 24px 26px;
  border: 1px solid var(--fz-line);
  border-radius: 16px;
  background: var(--fz-surface);
  box-shadow: 0 1px 2px rgba(15, 23, 18, 0.03);
}

.ca-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.ca-header h2 {
  margin: 0;
  font-size: 15px;
  font-weight: 650;
  letter-spacing: -0.02em;
  color: var(--fz-ink);
}

.ca-subtitle {
  margin: 4px 0 0;
  font-size: 12px;
  font-weight: 500;
  color: var(--fz-muted);
  font-variant-numeric: tabular-nums;
}

.ca-period-tag {
  flex: 0 0 auto;
  padding: 3px 8px;
  border-radius: 6px;
  background: var(--fz-surface-soft);
  color: var(--fz-muted);
  font-size: 11px;
  font-weight: 600;
}

.ca-buckets {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin: 0;
}

.ca-bucket {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 12px;
  border: 1px solid color-mix(in srgb, var(--fz-line) 75%, transparent);
  border-radius: 10px;
  background: color-mix(in srgb, var(--fz-surface-soft) 42%, var(--fz-surface));
}

.ca-bucket dt {
  font-size: 11px;
  font-weight: 600;
  color: var(--fz-muted);
}

.ca-bucket dd {
  margin: 0;
  font-size: 13.5px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  color: var(--fz-ink);
}

.ca-bar {
  display: flex;
  gap: 3px;
  height: 9px;
  width: 100%;
  border-radius: 999px;
  overflow: hidden;
}

.ca-bar-segment {
  min-width: 4px;
  border-radius: 3px;
  transition:
    opacity 0.16s ease,
    transform 0.16s ease;
  cursor: pointer;
}

.ca-bar-segment.is-dimmed {
  opacity: 0.28;
}

.ca-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
}

.ca-item {
  border-top: 1px solid color-mix(in srgb, var(--fz-line) 70%, transparent);
  transition: opacity 0.16s ease;
}

.ca-item:first-child {
  border-top: 0;
}

.ca-item.is-dimmed {
  opacity: 0.48;
}

.ca-row {
  display: grid;
  grid-template-columns: 9px minmax(0, 1fr) auto 12px;
  align-items: center;
  gap: 12px;
  padding: 12px 8px;
  margin: 0 -8px;
  border-radius: 10px;
  text-decoration: none;
  color: inherit;
  transition: background 0.14s ease;
}

.ca-row:hover,
.ca-item.is-active .ca-row {
  background: color-mix(in srgb, var(--fz-surface-soft) 72%, transparent);
}

.ca-dot {
  width: 9px;
  height: 9px;
  border-radius: 3px;
}

.ca-identity {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.ca-name {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--fz-ink);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ca-share {
  font-size: 11.5px;
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  color: var(--fz-muted);
  font-variant-numeric: tabular-nums;
}

.ca-figures {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
  text-align: right;
}

.ca-amount {
  font-size: 13.5px;
  font-weight: 650;
  color: var(--fz-ink);
  font-variant-numeric: tabular-nums;
}

.ca-delta {
  font-size: 11px;
  font-family: "IBM Plex Mono", ui-monospace, monospace;
  color: var(--fz-muted);
  font-variant-numeric: tabular-nums;
}

.ca-delta.positive {
  color: var(--fz-accent);
}

.ca-delta.negative {
  color: var(--fz-negative);
}

.ca-chevron {
  color: var(--fz-muted);
  font-size: 16px;
  line-height: 1;
  opacity: 0.45;
  transition:
    transform 0.14s ease,
    opacity 0.14s ease;
}

.ca-row:hover .ca-chevron,
.ca-maturity:hover .ca-chevron {
  opacity: 1;
  transform: translateX(2px);
}

.ca-empty {
  margin: 12px 0;
  font-size: 12.5px;
  color: var(--fz-muted);
}

.ca-maturity {
  margin-top: auto;
  display: grid;
  grid-template-columns: 8px minmax(0, 1fr) auto 12px;
  align-items: center;
  gap: 12px;
  padding: 13px 14px;
  border-radius: 12px;
  border: 1px solid
    color-mix(in srgb, var(--ov-src-crowdfunding) 28%, var(--fz-line));
  background: color-mix(
    in srgb,
    var(--ov-src-crowdfunding) 6%,
    var(--fz-surface)
  );
  text-decoration: none;
  color: inherit;
  transition:
    border-color 0.16s ease,
    background 0.16s ease;
}

.ca-maturity:hover {
  border-color: color-mix(
    in srgb,
    var(--ov-src-crowdfunding) 50%,
    var(--fz-line)
  );
  background: color-mix(
    in srgb,
    var(--ov-src-crowdfunding) 10%,
    var(--fz-surface)
  );
}

.ca-maturity-indicator {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--ov-src-crowdfunding);
}

.ca-maturity-body {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.ca-maturity-kicker {
  font-size: 10.5px;
  font-weight: 650;
  letter-spacing: 0.02em;
  color: var(--ov-src-crowdfunding);
}

.ca-maturity-name {
  font-size: 13px;
  font-weight: 650;
  color: var(--fz-ink);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ca-maturity-meta {
  font-size: 11.5px;
  color: var(--fz-muted);
}

.ca-maturity-amount {
  font-size: 13px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  color: var(--fz-ink);
}

.ca-positions-bridge {
  margin-top: auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 11px 12px;
  border: 1px solid color-mix(in srgb, var(--fz-line) 82%, transparent);
  border-radius: 10px;
  background: color-mix(in srgb, var(--fz-surface-soft) 45%, var(--fz-surface));
  color: var(--fz-ink);
  font: inherit;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  transition:
    border-color 0.14s ease,
    background 0.14s ease;
}

.ca-positions-bridge:hover {
  border-color: color-mix(in srgb, var(--fz-accent) 42%, var(--fz-line));
  background: color-mix(in srgb, var(--fz-accent) 6%, var(--fz-surface));
}

.ca-positions-bridge:hover .ca-chevron {
  opacity: 1;
  transform: translateX(2px);
}

.ca-maturity + .ca-positions-bridge {
  margin-top: 0;
}

@media (max-width: 600px) {
  .ca-card {
    padding: 20px 18px;
  }
}
</style>
