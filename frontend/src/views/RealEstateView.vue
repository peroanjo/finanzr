<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { api, json } from "../api/client";
import CrowdfundingTimeline, {
  type TimelineProjectItem,
} from "../components/crowdfunding/CrowdfundingTimeline.vue";
import { splitCurrencyParts } from "../components/overview/overviewPalette";
import { registerMessages, reportingCurrency } from "../i18n";
import { realEstateMessages } from "../i18n/realEstateMessages";
import { useSessionStore } from "../stores/session";
import type { RealEstateInvestment } from "../types/api";

registerMessages(realEstateMessages);

const { t, n, d, locale } = useI18n();
const session = useSessionStore();

type HeroView = "horizon" | "platforms";

const defaultTaxRate = computed(
  () => session.user?.default_crowdfunding_tax_rate ?? 19,
);
const DAY = 86_400_000;
const platformColors = [
  "var(--cf-c1)",
  "var(--cf-c2)",
  "var(--cf-c3)",
  "var(--cf-c4)",
  "var(--cf-c5)",
  "var(--cf-c6)",
];

const investments = ref<RealEstateInvestment[]>([]);
const loading = ref(true);
const error = ref("");
const heroView = ref<HeroView>("horizon");
const selectedPlatform = ref("all");
const expandedProjectId = ref<string | null>(null);

const editor = ref<HTMLDialogElement>();
const editorMode = ref<"create" | "edit">("create");
const editingId = ref<string | null>(null);
const busy = ref(false);
const editorError = ref("");
const deleteArmed = ref(false);

interface EstateMovementForm {
  id?: string;
  flow_type: "capital_return" | "profit";
  effective_date: string;
  amount: string;
  note: string;
}

interface InvestmentForm {
  name: string;
  platform: string;
  status: RealEstateInvestment["status"];
  initial_capital: string;
  new_capital: string;
  expected_profit: string;
  expected_irr_percent: string;
  expected_term_months: string;
  start_date: string;
  maturity_date: string;
  tax_rate: string;
  movements: EstateMovementForm[];
  origin: string;
}

const emptyForm = (): InvestmentForm => ({
  name: "",
  platform: "",
  status: "active",
  initial_capital: "",
  new_capital: "",
  expected_profit: "",
  expected_irr_percent: "",
  expected_term_months: "",
  start_date: new Date().toISOString().slice(0, 10),
  maturity_date: "",
  tax_rate: "",
  movements: [],
  origin: "",
});
const form = ref<InvestmentForm>(emptyForm());

function liveCapital(item: RealEstateInvestment) {
  return Math.max(
    0,
    (item.initial_capital || 0) - (item.returned_capital || 0),
  );
}

function isCompleted(item: RealEstateInvestment) {
  return item.status === "completed" || liveCapital(item) === 0;
}

function estimatedProfit(item: RealEstateInvestment) {
  if (item.expected_profit !== null && item.expected_profit !== undefined) {
    return item.expected_profit;
  }
  return (
    (((liveCapital(item) * (item.expected_irr_percent || 0)) / 100) *
      (item.expected_term_months || 0)) /
    12
  );
}

function itemTaxRate(item: RealEstateInvestment) {
  return item.tax_rate ?? defaultTaxRate.value;
}

function projectNet(item: RealEstateInvestment, gross: number) {
  if (gross <= 0) return gross;
  return gross * (1 - itemTaxRate(item) / 100);
}

function realizedNet(item: RealEstateInvestment) {
  return (
    item.net_realized_profit ?? projectNet(item, item.realized_profit || 0)
  );
}

function expectedNet(item: RealEstateInvestment) {
  return item.net_expected_profit ?? projectNet(item, estimatedProfit(item));
}

function sumBy(pick: (item: RealEstateInvestment) => number) {
  return investments.value.reduce((sum, item) => sum + (pick(item) || 0), 0);
}

const activeInvestments = computed(() =>
  investments.value.filter(
    (item) => item.status === "active" && liveCapital(item) > 0,
  ),
);
const completedInvestments = computed(() =>
  investments.value.filter(isCompleted),
);
const activeProjectCards = computed(() =>
  investments.value.filter((item) => !isCompleted(item)),
);

const activePlatforms = computed(() =>
  [
    ...new Set(
      activeProjectCards.value.map(
        (item) => item.platform || t("realEstate.projects.noPlatform"),
      ),
    ),
  ].sort(),
);

const visibleActiveProjects = computed(() => {
  if (selectedPlatform.value === "all") return activeProjectCards.value;
  return activeProjectCards.value.filter(
    (item) =>
      (item.platform || t("realEstate.projects.noPlatform")) ===
      selectedPlatform.value,
  );
});

const totalInitial = computed(() => sumBy((item) => item.initial_capital));
const totalNewCapital = computed(() => sumBy((item) => item.new_capital));
const totalReturned = computed(() => sumBy((item) => item.returned_capital));
const totalLive = computed(() => sumBy(liveCapital));
const totalProfitNet = computed(() =>
  investments.value.reduce((sum, item) => sum + realizedNet(item), 0),
);
const totalExpectedGross = computed(() => sumBy(estimatedProfit));
const totalExpectedNet = computed(() =>
  investments.value.reduce((sum, item) => sum + expectedNet(item), 0),
);

const displayedLiveParts = computed(() =>
  splitCurrencyParts(totalLive.value, locale.value, reportingCurrency.value),
);

const weightedIrr = computed(() => {
  const weight = activeInvestments.value.reduce(
    (sum, item) => sum + liveCapital(item),
    0,
  );
  if (!weight) return 0;
  return (
    activeInvestments.value.reduce(
      (sum, item) => sum + item.expected_irr_percent * liveCapital(item),
      0,
    ) / weight
  );
});

const returnedShare = computed(() =>
  totalInitial.value
    ? Math.min(100, (totalReturned.value / totalInitial.value) * 100)
    : 0,
);
const liveShare = computed(() => Math.max(0, 100 - returnedShare.value));

/* Consistent platform color mapping shared across timeline, exposure view, and ledger */
const platformExposures = computed(() => {
  const byPlatform = new Map<
    string,
    { capital: number; count: number; weightedIrrSum: number }
  >();
  for (const item of activeInvestments.value) {
    const name = item.platform || t("realEstate.projects.noPlatform");
    const cap = liveCapital(item);
    const cur = byPlatform.get(name) ?? {
      capital: 0,
      count: 0,
      weightedIrrSum: 0,
    };
    cur.capital += cap;
    cur.count += 1;
    cur.weightedIrrSum += item.expected_irr_percent * cap;
    byPlatform.set(name, cur);
  }
  const total = totalLive.value;
  return [...byPlatform.entries()]
    .sort((a, b) => b[1].capital - a[1].capital)
    .map(([name, data], index) => ({
      name,
      capital: data.capital,
      count: data.count,
      share: total > 0 ? data.capital / total : 0,
      avgIrr: data.capital > 0 ? data.weightedIrrSum / data.capital : 0,
      color: platformColors[index % platformColors.length],
    }));
});

const platformColorMap = computed(() => {
  const map = new Map<string, string>();
  for (const entry of platformExposures.value) {
    map.set(entry.name, entry.color);
  }
  let idx = map.size;
  for (const item of investments.value) {
    const name = item.platform || t("realEstate.projects.noPlatform");
    if (!map.has(name)) {
      map.set(name, platformColors[idx % platformColors.length]);
      idx += 1;
    }
  }
  return map;
});

function platformColor(platform: string) {
  const key = platform || t("realEstate.projects.noPlatform");
  return platformColorMap.value.get(key) ?? platformColors[0];
}

const timelineItems = computed<TimelineProjectItem[]>(() =>
  [...activeInvestments.value]
    .filter((item) => item.start_date && item.maturity_date)
    .map((item) => {
      const startMs = Date.parse(`${item.start_date.slice(0, 10)}T00:00:00`);
      const endMs = Date.parse(
        `${(item.maturity_date ?? "").slice(0, 10)}T00:00:00`,
      );
      return {
        item,
        startMs,
        endMs,
      };
    })
    .filter(
      ({ startMs, endMs }) =>
        Number.isFinite(startMs) && Number.isFinite(endMs) && endMs >= startMs,
    )
    .sort((a, b) => a.endMs - b.endMs)
    .map(({ item, startMs, endMs }) => ({
      id: item.id,
      name: item.name,
      platform: item.platform || t("realEstate.projects.noPlatform"),
      color: platformColor(item.platform),
      startMs,
      endMs,
      startLabel: displayDate(item.start_date),
      endLabel: displayDate(item.maturity_date),
      liveCapital: liveCapital(item),
      expectedNet: expectedNet(item),
      irrLabel: percent(item.expected_irr_percent, 1),
      countdownLabel: maturityCopy(item),
      overdue: isOverdue(item),
      progress: projectProgress(item),
    })),
);

const money = (value: number) => n(value, "currency");
const signedMoney = (value: number) =>
  `${value >= 0 ? "+" : "−"}${money(Math.abs(value))}`;
function percent(value: number, maximumFractionDigits = 1) {
  return n(value / 100, {
    style: "percent",
    maximumFractionDigits,
  });
}

function displayDate(value: string | null) {
  if (!value) return t("realEstate.noDate");
  const [year, month, day] = value.slice(0, 10).split("-");
  return year && month && day
    ? d(new Date(Number(year), Number(month) - 1, Number(day)), "short")
    : t("realEstate.noDate");
}

function projectProgress(item: RealEstateInvestment) {
  if (isCompleted(item)) return 100;
  if (!item.start_date || !item.maturity_date) return 0;
  const start = Date.parse(`${item.start_date.slice(0, 10)}T00:00:00`);
  const end = Date.parse(`${item.maturity_date.slice(0, 10)}T00:00:00`);
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start)
    return 0;
  return Math.min(
    100,
    Math.max(0, ((Date.now() - start) / (end - start)) * 100),
  );
}

function daysToMaturity(item: RealEstateInvestment) {
  if (!item.maturity_date) return null;
  const maturity = Date.parse(`${item.maturity_date.slice(0, 10)}T00:00:00`);
  return Number.isFinite(maturity)
    ? Math.ceil((maturity - Date.now()) / DAY)
    : null;
}

function isOverdue(item: RealEstateInvestment) {
  if (isCompleted(item)) return false;
  const days = daysToMaturity(item);
  return days !== null && days < 0;
}

function maturityCopy(item: RealEstateInvestment) {
  if (isCompleted(item)) return t("realEstate.maturity.completed");
  const days = daysToMaturity(item);
  if (days === null) return t("realEstate.maturity.undefined");
  if (days < 0)
    return t("realEstate.maturity.expired", { count: Math.abs(days) });
  if (days === 0) return t("realEstate.maturity.today");
  return t("realEstate.maturity.remaining", { count: days });
}

function statusClass(item: RealEstateInvestment) {
  if (isCompleted(item)) return "complete";
  if (item.status === "defaulted") return "risk";
  if (item.status === "cancelled") return "cancelled";
  return "active";
}

function statusLabel(item: RealEstateInvestment) {
  return t(`realEstate.status.${statusClass(item)}`);
}

function toggleExpanded(id: string) {
  expandedProjectId.value = expandedProjectId.value === id ? null : id;
}

function openEditById(id: string) {
  const match = investments.value.find((item) => item.id === id);
  if (match) openEdit(match);
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    investments.value = await api<RealEstateInvestment[]>("/real-estate");
  } catch (reason) {
    error.value =
      reason instanceof Error ? reason.message : t("realEstate.errors.load");
  } finally {
    loading.value = false;
  }
}

function openCreate() {
  editorMode.value = "create";
  editingId.value = null;
  form.value = emptyForm();
  editorError.value = "";
  deleteArmed.value = false;
  editor.value?.showModal();
}

function openEdit(item: RealEstateInvestment) {
  editorMode.value = "edit";
  editingId.value = item.id;
  form.value = {
    name: item.name,
    platform: item.platform,
    status: item.status,
    initial_capital: String(item.initial_capital ?? ""),
    new_capital: String(item.new_capital ?? ""),
    expected_profit:
      item.expected_profit === null ? "" : String(item.expected_profit),
    expected_irr_percent: item.expected_irr_percent
      ? String(item.expected_irr_percent)
      : "",
    expected_term_months: item.expected_term_months
      ? String(item.expected_term_months)
      : "",
    start_date: item.start_date,
    maturity_date: item.maturity_date ?? "",
    tax_rate:
      item.tax_rate !== null && item.tax_rate !== undefined
        ? String(item.tax_rate)
        : "",
    movements:
      item.movements?.map((movement) => ({
        id: movement.id,
        flow_type: movement.flow_type,
        effective_date: movement.effective_date ?? "",
        amount: String(movement.amount),
        note: movement.note,
      })) ?? [],
    origin: item.origin,
  };
  editorError.value = "";
  deleteArmed.value = false;
  editor.value?.showModal();
}

function numberValue(value: string) {
  return value === "" ? 0 : Number(value);
}

function addMovement(flow_type: EstateMovementForm["flow_type"]) {
  form.value.movements.push({
    flow_type,
    effective_date: new Date().toISOString().slice(0, 10),
    amount: "",
    note: "",
  });
}

function removeMovement(index: number) {
  form.value.movements.splice(index, 1);
}

async function save() {
  busy.value = true;
  editorError.value = "";
  const payload = {
    name: form.value.name,
    platform: form.value.platform,
    status: form.value.status,
    initial_capital: numberValue(form.value.initial_capital),
    new_capital:
      form.value.new_capital === ""
        ? numberValue(form.value.initial_capital)
        : numberValue(form.value.new_capital),
    expected_profit:
      form.value.expected_profit === ""
        ? null
        : numberValue(form.value.expected_profit),
    expected_irr_percent: numberValue(form.value.expected_irr_percent),
    expected_term_months: numberValue(form.value.expected_term_months),
    start_date: form.value.start_date,
    maturity_date: form.value.maturity_date || null,
    tax_rate:
      form.value.tax_rate === "" ? null : numberValue(form.value.tax_rate),
    movements: form.value.movements.map((movement) => ({
      id: movement.id,
      flow_type: movement.flow_type,
      effective_date: movement.effective_date || null,
      amount: numberValue(movement.amount),
      note: movement.note,
    })),
    origin: form.value.origin,
  };
  try {
    const path =
      editingId.value === null
        ? "/real-estate"
        : `/real-estate/${editingId.value}`;
    const method = editingId.value === null ? "POST" : "PUT";
    await api(path, json(method, payload));
    editor.value?.close();
    await load();
  } catch (reason) {
    editorError.value =
      reason instanceof Error ? reason.message : t("realEstate.errors.save");
  } finally {
    busy.value = false;
  }
}

async function remove() {
  if (!deleteArmed.value) {
    deleteArmed.value = true;
    return;
  }
  if (editingId.value === null) return;
  busy.value = true;
  editorError.value = "";
  try {
    await api(`/real-estate/${editingId.value}`, { method: "DELETE" });
    editor.value?.close();
    await load();
  } catch (reason) {
    editorError.value =
      reason instanceof Error ? reason.message : t("realEstate.errors.delete");
  } finally {
    busy.value = false;
  }
}

onMounted(load);
</script>

<template>
  <section class="cf-shell" aria-live="polite">
    <div v-if="error" class="cf-error" role="alert">
      <span class="cf-error-mark" aria-hidden="true">!</span>
      <p>{{ error }}</p>
      <button type="button" @click="load">{{ t("common.retry") }}</button>
    </div>

    <div
      v-else-if="loading"
      class="cf-loading"
      :aria-label="t('realEstate.loading')"
    >
      <div class="cf-skeleton cf-skeleton-hero" />
      <div class="cf-skeleton cf-skeleton-ledger" />
    </div>

    <template v-else>
      <Teleport to="#app-topbar-page-actions">
        <button class="cf-topbar-action" type="button" @click="openCreate">
          + {{ t("realEstate.actions.newInvestment") }}
        </button>
      </Teleport>

      <!-- Zone 1: Editorial Hero + Full-Width Gantt Timeline / Platform Exposure + 4-Column Rail -->
      <article
        v-if="investments.length"
        class="cf-hero"
        aria-labelledby="cf-live-capital-title"
      >
        <header class="cf-hero-top">
          <div class="cf-hero-statement">
            <div class="cf-hero-eyebrow">
              <h2 id="cf-live-capital-title">
                {{ t("realEstate.liveCapital") }}
              </h2>
              <span class="cf-pill">
                {{
                  t("realEstate.hero.activeProjects", {
                    count: activeInvestments.length,
                  })
                }}
                ·
                {{
                  t("realEstate.hero.completedProjects", {
                    count: completedInvestments.length,
                  })
                }}
              </span>
            </div>

            <p class="cf-total">
              <span v-if="displayedLiveParts.prefix">{{
                displayedLiveParts.prefix
              }}</span
              ><span>{{ displayedLiveParts.integer }}</span
              ><span v-if="displayedLiveParts.decimal" class="cf-total-frac">{{
                displayedLiveParts.decimal
              }}</span
              ><span v-if="displayedLiveParts.suffix" class="cf-total-frac">{{
                displayedLiveParts.suffix
              }}</span>
            </p>

            <div v-if="totalInitial > 0" class="cf-lifecycle-line">
              <span
                class="cf-lifecycle-bar"
                role="img"
                :aria-label="t('realEstate.hero.capitalDistributionAria')"
              >
                <i :style="{ width: `${liveShare}%` }" />
                <i
                  class="is-returned"
                  :style="{ width: `${returnedShare}%` }"
                />
              </span>
              <span>
                {{
                  t("realEstate.hero.inProjects", { share: percent(liveShare) })
                }}
                ·
                {{
                  t("realEstate.hero.returned", {
                    share: percent(returnedShare),
                  })
                }}
              </span>
              <span v-if="totalReturned > 0">
                ({{
                  t("realEstate.hero.returnedToCash", {
                    amount: money(totalReturned),
                  })
                }})
              </span>
            </div>
          </div>

          <div
            class="cf-mode-toggle"
            role="group"
            :aria-label="t('realEstate.views.aria')"
          >
            <button
              type="button"
              :class="{ active: heroView === 'horizon' }"
              :aria-pressed="heroView === 'horizon'"
              @click="heroView = 'horizon'"
            >
              {{ t("realEstate.views.horizon") }}
            </button>
            <button
              type="button"
              :class="{ active: heroView === 'platforms' }"
              :aria-pressed="heroView === 'platforms'"
              @click="heroView = 'platforms'"
            >
              {{ t("realEstate.views.platforms") }}
            </button>
          </div>
        </header>

        <div class="cf-hero-stage">
          <!-- Timeline view: full-width chronological Gantt runway -->
          <CrowdfundingTimeline
            v-if="heroView === 'horizon'"
            :items="timelineItems"
            :today-label="t('realEstate.maturities.today')"
            :empty-label="t('realEstate.maturities.empty')"
            :timeline-label="t('realEstate.maturities.chartAria')"
            @select="openEditById"
          />

          <!-- Platform concentration view -->
          <div v-else class="cf-platform-stage">
            <template v-if="platformExposures.length">
              <div
                class="cf-platform-bar"
                role="img"
                :aria-label="t('realEstate.views.platforms')"
              >
                <span
                  v-for="plat in platformExposures"
                  :key="plat.name"
                  :style="{ flexGrow: plat.share, background: plat.color }"
                  :title="`${plat.name} · ${percent(plat.share * 100)}`"
                />
              </div>
              <div class="cf-platform-list">
                <div
                  v-for="plat in platformExposures"
                  :key="plat.name"
                  class="cf-platform-item"
                >
                  <div class="cf-platform-left">
                    <i :style="{ background: plat.color }" aria-hidden="true" />
                    <div>
                      <strong>{{ plat.name }}</strong>
                      <small>
                        {{
                          t("realEstate.platforms.projectCount", {
                            count: plat.count,
                          })
                        }}
                        ·
                        {{
                          t("realEstate.platforms.avgIrr", {
                            irr: percent(plat.avgIrr, 2),
                          })
                        }}
                      </small>
                    </div>
                  </div>
                  <div class="cf-platform-right">
                    <strong>{{ money(plat.capital) }}</strong>
                    <small>{{ percent(plat.share * 100) }}</small>
                  </div>
                </div>
              </div>
            </template>
            <p v-else class="cf-muted-copy">
              {{ t("realEstate.platforms.emptyActive") }}
            </p>
          </div>
        </div>

        <!-- Integrated 4-column Attribution Rail -->
        <dl class="cf-metrics-rail">
          <div class="cf-metric-cell">
            <dt>{{ t("realEstate.contributedCapital") }}</dt>
            <dd class="cf-metric-value">{{ money(totalNewCapital) }}</dd>
            <dd class="cf-metric-sub">{{ t("realEstate.hero.newMoney") }}</dd>
          </div>

          <div class="cf-metric-cell">
            <dt>{{ t("realEstate.hero.collectedProfit") }}</dt>
            <dd
              class="cf-metric-value"
              :class="{ positive: totalProfitNet > 0 }"
            >
              {{ signedMoney(totalProfitNet) }}
            </dd>
            <dd class="cf-metric-sub">
              {{ t("realEstate.hero.netAfterRetention") }}
            </dd>
          </div>

          <div class="cf-metric-cell">
            <dt>{{ t("realEstate.hero.expectedProfit") }}</dt>
            <dd
              class="cf-metric-value"
              :class="{ positive: totalExpectedNet > 0 }"
            >
              {{ signedMoney(totalExpectedNet) }}
            </dd>
            <dd class="cf-metric-sub">
              {{
                t("realEstate.hero.estimatedGross", {
                  amount: money(totalExpectedGross),
                })
              }}
            </dd>
          </div>

          <div class="cf-metric-cell">
            <dt>{{ t("realEstate.hero.weightedIrr") }}</dt>
            <dd class="cf-metric-value">{{ percent(weightedIrr, 2) }}</dd>
            <dd class="cf-metric-sub">
              {{ t("realEstate.hero.onLiveCapital") }}
            </dd>
          </div>
        </dl>
      </article>

      <!-- Zone 2: Unified Active Deal Ledger -->
      <section
        v-if="activeProjectCards.length"
        class="cf-panel cf-panel--active"
      >
        <header class="cf-panel-head">
          <div class="cf-section-title">
            <h2>{{ t("realEstate.projects.title") }}</h2>
            <span class="cf-count-badge">{{
              visibleActiveProjects.length
            }}</span>
          </div>

          <div
            v-if="activePlatforms.length > 1"
            class="cf-platform-filters"
            role="group"
            :aria-label="t('realEstate.platforms.filterAria')"
          >
            <button
              type="button"
              :class="{ active: selectedPlatform === 'all' }"
              :aria-pressed="selectedPlatform === 'all'"
              @click="selectedPlatform = 'all'"
            >
              {{ t("realEstate.platforms.all") }}
            </button>
            <button
              v-for="plat in activePlatforms"
              :key="plat"
              type="button"
              :class="{ active: selectedPlatform === plat }"
              :aria-pressed="selectedPlatform === plat"
              @click="selectedPlatform = plat"
            >
              {{ plat }}
            </button>
          </div>
        </header>

        <div class="cf-table">
          <div class="cf-table-head" aria-hidden="true">
            <span>{{ t("realEstate.ledger.project") }}</span>
            <span>{{ t("realEstate.ledger.termStatus") }}</span>
            <span class="is-right">{{ t("realEstate.ledger.irrTerm") }}</span>
            <span class="is-right">{{ t("realEstate.expectedNet") }}</span>
            <span class="is-right">{{ t("realEstate.liveCapital") }}</span>
            <span />
          </div>

          <div
            v-for="item in visibleActiveProjects"
            :key="item.id"
            class="cf-deal-group"
            :class="{ 'is-expanded': expandedProjectId === item.id }"
          >
            <div class="cf-deal-row">
              <button
                type="button"
                class="cf-deal-trigger"
                :aria-expanded="expandedProjectId === item.id"
                @click="toggleExpanded(item.id)"
              >
                <i
                  class="cf-deal-dot"
                  :style="{
                    background: isOverdue(item)
                      ? 'var(--fz-negative)'
                      : platformColor(item.platform),
                  }"
                  aria-hidden="true"
                />
                <span class="cf-deal-copy">
                  <strong>{{ item.name }}</strong>
                  <small>
                    {{ item.platform || t("realEstate.projects.noPlatform") }}
                    <template v-if="item.origin"> · {{ item.origin }}</template>
                  </small>
                </span>
                <svg class="cf-chevron" viewBox="0 0 16 16" aria-hidden="true">
                  <path d="M4 6l4 4 4-4" />
                </svg>
              </button>

              <div class="cf-term-cell">
                <div class="cf-term-top">
                  <span class="cf-status" :class="statusClass(item)">
                    {{ statusLabel(item) }}
                  </span>
                  <span
                    class="cf-countdown"
                    :class="{ 'is-overdue': isOverdue(item) }"
                  >
                    {{ maturityCopy(item) }}
                  </span>
                </div>
                <div
                  class="cf-progress-track"
                  role="progressbar"
                  :aria-label="
                    t('realEstate.projects.progressAria', { name: item.name })
                  "
                  aria-valuemin="0"
                  aria-valuemax="100"
                  :aria-valuenow="String(Math.round(projectProgress(item)))"
                >
                  <i
                    :class="{ 'is-overdue': isOverdue(item) }"
                    :style="{ width: `${projectProgress(item)}%` }"
                  />
                </div>
              </div>

              <div class="cf-num-cell">
                <strong>{{ percent(item.expected_irr_percent, 2) }}</strong>
                <small v-if="item.expected_term_months">
                  {{
                    t("realEstate.monthCount", {
                      count: item.expected_term_months,
                    })
                  }}
                </small>
              </div>

              <div class="cf-num-cell">
                <strong class="positive">{{
                  signedMoney(expectedNet(item))
                }}</strong>
                <small>
                  {{
                    t("realEstate.grossAmount", {
                      amount: money(estimatedProfit(item)),
                    })
                  }}
                </small>
              </div>

              <div class="cf-num-cell">
                <strong>{{ money(liveCapital(item)) }}</strong>
                <small v-if="item.returned_capital > 0">
                  {{
                    t("realEstate.projects.ofInitial", {
                      amount: money(item.initial_capital),
                    })
                  }}
                </small>
                <small v-else>{{ displayDate(item.maturity_date) }}</small>
              </div>

              <div class="cf-action-cell">
                <button
                  class="cf-edit-btn"
                  type="button"
                  :aria-label="
                    t('realEstate.actions.editNamed', { name: item.name })
                  "
                  @click="openEdit(item)"
                >
                  {{ t("realEstate.actions.edit") }}
                </button>
              </div>
            </div>

            <!-- Inline Expandable Detail Drawer -->
            <div v-if="expandedProjectId === item.id" class="cf-detail-drawer">
              <dl class="cf-detail-facts">
                <div>
                  <dt>{{ t("realEstate.editor.initialCapital") }}</dt>
                  <dd>{{ money(item.initial_capital) }}</dd>
                </div>
                <div>
                  <dt>{{ t("realEstate.contributedCapital") }}</dt>
                  <dd>{{ money(item.new_capital) }}</dd>
                </div>
                <div>
                  <dt>{{ t("realEstate.returnedCapital") }}</dt>
                  <dd>{{ money(item.returned_capital) }}</dd>
                </div>
                <div>
                  <dt>{{ t("realEstate.hero.collectedProfit") }}</dt>
                  <dd :class="{ positive: realizedNet(item) > 0 }">
                    {{
                      realizedNet(item) === 0
                        ? money(0)
                        : signedMoney(realizedNet(item))
                    }}
                  </dd>
                </div>
                <div>
                  <dt>{{ t("realEstate.ledger.withholding") }}</dt>
                  <dd>{{ percent(itemTaxRate(item), 1) }}</dd>
                </div>
                <div>
                  <dt>{{ t("realEstate.ledger.periodDates") }}</dt>
                  <dd>
                    {{ displayDate(item.start_date) }} →
                    {{ displayDate(item.maturity_date) }}
                  </dd>
                </div>
              </dl>

              <p v-if="item.origin" class="cf-detail-origin">
                <strong>{{ t("realEstate.capitalOrigin") }}:</strong>
                {{ item.origin }}
              </p>

              <div v-if="item.movements?.length" class="cf-detail-movements">
                <h4>{{ t("realEstate.movements.title") }}</h4>
                <div
                  v-for="mov in item.movements"
                  :key="mov.id ?? `${mov.effective_date}-${mov.amount}`"
                  class="cf-detail-mov-row"
                >
                  <span>{{ displayDate(mov.effective_date) }}</span>
                  <span>
                    {{
                      mov.flow_type === "capital_return"
                        ? t("realEstate.movements.capitalReturn")
                        : t("realEstate.movements.profit")
                    }}
                  </span>
                  <span>{{ mov.note || "—" }}</span>
                  <strong>{{ money(mov.amount) }}</strong>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <article v-else-if="completedInvestments.length" class="cf-active-empty">
        <p>{{ t("realEstate.projects.activeEmpty") }}</p>
      </article>

      <article v-else class="cf-empty">
        <h2>{{ t("realEstate.empty.title") }}</h2>
        <p>{{ t("realEstate.empty.description") }}</p>
        <button type="button" @click="openCreate">
          + {{ t("realEstate.actions.addInvestment") }}
        </button>
      </article>

      <!-- Zone 3: Collapsible Completed Projects Ledger -->
      <details v-if="completedInvestments.length" class="cf-completed">
        <summary>
          <span class="cf-completed-summary-left">
            <svg
              class="cf-completed-chevron"
              viewBox="0 0 16 16"
              aria-hidden="true"
            >
              <path d="M6 4l4 4-4 4" />
            </svg>
            <span>{{ t("realEstate.projects.completedTitle") }}</span>
          </span>
          <small>
            {{
              t("realEstate.projects.completedCount", {
                count: completedInvestments.length,
              })
            }}
          </small>
        </summary>

        <div class="cf-completed-body">
          <div class="cf-table">
            <div class="cf-table-head" aria-hidden="true">
              <span>{{ t("realEstate.ledger.project") }}</span>
              <span>{{ t("realEstate.ledger.termStatus") }}</span>
              <span class="is-right">{{ t("realEstate.ledger.irrTerm") }}</span>
              <span class="is-right">{{ t("realEstate.netProfit") }}</span>
              <span class="is-right">{{
                t("realEstate.returnedCapital")
              }}</span>
              <span />
            </div>

            <div
              v-for="item in completedInvestments"
              :key="item.id"
              class="cf-deal-group"
              :class="{ 'is-expanded': expandedProjectId === item.id }"
            >
              <div class="cf-deal-row">
                <button
                  type="button"
                  class="cf-deal-trigger"
                  :aria-expanded="expandedProjectId === item.id"
                  @click="toggleExpanded(item.id)"
                >
                  <i
                    class="cf-deal-dot"
                    :style="{ background: platformColor(item.platform) }"
                    aria-hidden="true"
                  />
                  <span class="cf-deal-copy">
                    <strong>{{ item.name }}</strong>
                    <small>
                      {{ item.platform || t("realEstate.projects.noPlatform") }}
                      <template v-if="item.origin">
                        · {{ item.origin }}
                      </template>
                    </small>
                  </span>
                  <svg
                    class="cf-chevron"
                    viewBox="0 0 16 16"
                    aria-hidden="true"
                  >
                    <path d="M4 6l4 4 4-4" />
                  </svg>
                </button>

                <div class="cf-term-cell">
                  <div class="cf-term-top">
                    <span class="cf-status" :class="statusClass(item)">
                      {{ statusLabel(item) }}
                    </span>
                    <span class="cf-countdown">
                      {{ displayDate(item.return_date ?? item.maturity_date) }}
                    </span>
                  </div>
                  <div
                    class="cf-progress-track"
                    role="progressbar"
                    :aria-label="
                      t('realEstate.projects.progressAria', { name: item.name })
                    "
                    aria-valuemin="0"
                    aria-valuemax="100"
                    :aria-valuenow="String(Math.round(projectProgress(item)))"
                  >
                    <i :style="{ width: `${projectProgress(item)}%` }" />
                  </div>
                </div>

                <div class="cf-num-cell">
                  <strong>{{ percent(item.expected_irr_percent, 2) }}</strong>
                  <small v-if="item.expected_term_months">
                    {{
                      t("realEstate.monthCount", {
                        count: item.expected_term_months,
                      })
                    }}
                  </small>
                </div>

                <div class="cf-num-cell">
                  <strong :class="{ positive: realizedNet(item) > 0 }">
                    {{ signedMoney(realizedNet(item)) }}
                  </strong>
                  <small>
                    {{
                      t("realEstate.grossAmount", {
                        amount: money(item.realized_profit),
                      })
                    }}
                  </small>
                </div>

                <div class="cf-num-cell">
                  <strong>{{ money(item.returned_capital) }}</strong>
                  <small>
                    {{
                      t("realEstate.projects.ofInitial", {
                        amount: money(item.initial_capital),
                      })
                    }}
                  </small>
                </div>

                <div class="cf-action-cell">
                  <button
                    class="cf-edit-btn"
                    type="button"
                    :aria-label="
                      t('realEstate.actions.editNamed', { name: item.name })
                    "
                    @click="openEdit(item)"
                  >
                    {{ t("realEstate.actions.edit") }}
                  </button>
                </div>
              </div>

              <div
                v-if="expandedProjectId === item.id"
                class="cf-detail-drawer"
              >
                <dl class="cf-detail-facts cf-detail-facts--five">
                  <div>
                    <dt>{{ t("realEstate.editor.initialCapital") }}</dt>
                    <dd>{{ money(item.initial_capital) }}</dd>
                  </div>
                  <div>
                    <dt>{{ t("realEstate.contributedCapital") }}</dt>
                    <dd>{{ money(item.new_capital) }}</dd>
                  </div>
                  <div>
                    <dt>{{ t("realEstate.returnedCapital") }}</dt>
                    <dd>{{ money(item.returned_capital) }}</dd>
                  </div>
                  <div>
                    <dt>{{ t("realEstate.ledger.withholding") }}</dt>
                    <dd>{{ percent(itemTaxRate(item), 1) }}</dd>
                  </div>
                  <div>
                    <dt>{{ t("realEstate.ledger.periodDates") }}</dt>
                    <dd>
                      {{ displayDate(item.start_date) }} →
                      {{ displayDate(item.return_date ?? item.maturity_date) }}
                    </dd>
                  </div>
                </dl>

                <p v-if="item.origin" class="cf-detail-origin">
                  <strong>{{ t("realEstate.capitalOrigin") }}:</strong>
                  {{ item.origin }}
                </p>

                <div v-if="item.movements?.length" class="cf-detail-movements">
                  <h4>{{ t("realEstate.movements.title") }}</h4>
                  <div
                    v-for="mov in item.movements"
                    :key="mov.id ?? `${mov.effective_date}-${mov.amount}`"
                    class="cf-detail-mov-row"
                  >
                    <span>{{ displayDate(mov.effective_date) }}</span>
                    <span>
                      {{
                        mov.flow_type === "capital_return"
                          ? t("realEstate.movements.capitalReturn")
                          : t("realEstate.movements.profit")
                      }}
                    </span>
                    <span>{{ mov.note || "—" }}</span>
                    <strong>{{ money(mov.amount) }}</strong>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </details>
    </template>

    <!-- Create / Edit Project & Movements Dialog -->
    <dialog ref="editor" class="cf-dialog">
      <form @submit.prevent="save">
        <header>
          <p>{{ t("realEstate.editor.eyebrow") }}</p>
          <h2>
            {{
              editorMode === "create"
                ? t("realEstate.editor.createTitle")
                : t("realEstate.editor.editTitle")
            }}
          </h2>
        </header>

        <div class="cf-form-grid">
          <label class="wide">
            <span>{{ t("realEstate.editor.projectName") }}</span>
            <input v-model="form.name" required />
          </label>
          <label>
            <span>{{ t("realEstate.editor.platform") }}</span>
            <input
              v-model="form.platform"
              required
              :placeholder="t('realEstate.editor.platformPlaceholder')"
            />
          </label>
          <label>
            <span>{{ t("realEstate.editor.status") }}</span>
            <select v-model="form.status">
              <option value="active">
                {{ t("realEstate.status.active") }}
              </option>
              <option value="completed">
                {{ t("realEstate.status.complete") }}
              </option>
              <option value="defaulted">
                {{ t("realEstate.status.risk") }}
              </option>
              <option value="cancelled">
                {{ t("realEstate.status.cancelled") }}
              </option>
            </select>
          </label>
          <label>
            <span>{{ t("realEstate.editor.initialCapital") }}</span>
            <input
              v-model="form.initial_capital"
              type="number"
              min="0"
              step="0.01"
              required
            />
          </label>
          <label>
            <span>{{ t("realEstate.editor.newCapital") }}</span>
            <input
              v-model="form.new_capital"
              type="number"
              min="0"
              step="0.01"
              :placeholder="t('realEstate.editor.newCapitalPlaceholder')"
            />
          </label>
          <label>
            <span>{{ t("realEstate.editor.grossProfitEstimated") }}</span>
            <input
              v-model="form.expected_profit"
              type="number"
              min="0"
              step="0.01"
              :placeholder="t('realEstate.editor.estimatedPlaceholder')"
            />
          </label>
          <label>
            <span>{{ t("realEstate.editor.annualIrr") }}</span>
            <input
              v-model="form.expected_irr_percent"
              type="number"
              step="0.01"
            />
          </label>
          <label>
            <span>{{ t("realEstate.editor.termMonths") }}</span>
            <input
              v-model="form.expected_term_months"
              type="number"
              min="0"
              step="1"
            />
          </label>
          <label>
            <span>{{ t("realEstate.editor.startDate") }}</span>
            <input v-model="form.start_date" type="date" required />
          </label>
          <label>
            <span>{{ t("realEstate.editor.maturityDate") }}</span>
            <input v-model="form.maturity_date" type="date" />
          </label>
          <label>
            <span>{{ t("realEstate.editor.taxRate") }}</span>
            <input
              v-model="form.tax_rate"
              type="number"
              min="0"
              max="100"
              step="0.1"
              :placeholder="
                t('realEstate.editor.taxRatePlaceholder', {
                  rate: defaultTaxRate,
                })
              "
            />
          </label>
          <label class="full">
            <span>{{ t("realEstate.capitalOrigin") }}</span>
            <input
              v-model="form.origin"
              :placeholder="t('realEstate.editor.originPlaceholder')"
            />
          </label>
        </div>

        <section class="cf-movements-box">
          <header class="cf-movements-head">
            <div>
              <strong>{{ t("realEstate.movements.title") }}</strong>
              <small>{{ t("realEstate.movements.description") }}</small>
            </div>
            <div class="cf-movements-actions">
              <button type="button" @click="addMovement('capital_return')">
                + {{ t("realEstate.movements.capitalReturn") }}
              </button>
              <button type="button" @click="addMovement('profit')">
                + {{ t("realEstate.movements.profit") }}
              </button>
            </div>
          </header>

          <div v-if="form.movements.length" class="cf-movement-list">
            <div
              v-for="(movement, index) in form.movements"
              :key="movement.id ?? index"
              class="cf-movement-row"
            >
              <label>
                <span>{{ t("common.type") }}</span>
                <select v-model="movement.flow_type">
                  <option value="capital_return">
                    {{ t("realEstate.movements.capitalReturn") }}
                  </option>
                  <option value="profit">
                    {{ t("realEstate.movements.profit") }}
                  </option>
                </select>
              </label>
              <label>
                <span>{{ t("realEstate.movements.date") }}</span>
                <input v-model="movement.effective_date" type="date" required />
              </label>
              <label>
                <span>{{ t("realEstate.movements.grossAmount") }}</span>
                <input
                  v-model="movement.amount"
                  type="number"
                  min="0"
                  step="0.01"
                  required
                />
              </label>
              <label class="cf-movement-note">
                <span>{{ t("realEstate.movements.note") }}</span>
                <input
                  v-model="movement.note"
                  :placeholder="t('realEstate.movements.notePlaceholder')"
                />
              </label>
              <button
                class="cf-remove-movement"
                type="button"
                :aria-label="t('realEstate.movements.remove')"
                @click="removeMovement(index)"
              >
                ×
              </button>
            </div>
          </div>
          <p v-else class="cf-movements-empty">
            {{ t("realEstate.movements.empty") }}
          </p>
        </section>

        <p v-if="editorError" class="cf-dialog-error" role="alert">
          {{ editorError }}
        </p>
        <footer>
          <button
            v-if="editorMode === 'edit'"
            class="danger"
            type="button"
            :disabled="busy"
            @click="remove"
          >
            {{
              deleteArmed
                ? t("common.confirmDeletion")
                : t("realEstate.actions.deleteProject")
            }}
          </button>
          <i />
          <button type="button" :disabled="busy" @click="editor?.close()">
            {{ t("common.cancel") }}
          </button>
          <button class="primary" type="submit" :disabled="busy">
            {{
              busy ? t("common.saving") : t("realEstate.actions.saveInvestment")
            }}
          </button>
        </footer>
      </form>
    </dialog>
  </section>
</template>

<style src="../components/crowdfunding/crowdfundingNext.css"></style>
