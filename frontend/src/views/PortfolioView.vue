<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { api, json } from "../api/client";
import AllocationChart from "../components/AllocationChart.vue";
import NavIcon from "../components/NavIcon.vue";
import type {
  ManualAsset,
  ManualAssetRequest,
  PortfolioAnalysisItem,
  PortfolioAnalysisResponse,
} from "../types/api";
import { registerMessages } from "../i18n";
import { balanceChartMessages } from "../i18n/balanceChartMessages";
import { portfolioMessages } from "../i18n/portfolioMessages";

registerMessages(portfolioMessages);
registerMessages(balanceChartMessages);

type Grouping = "asset" | "class" | "subtype" | "account" | "platform";
type Sort = "value" | "name" | "weight";

const { t, n, locale } = useI18n();
const visibleLegendRows = 5;

interface GroupedExposure {
  label: string;
  value: number;
  share: number;
  count: number;
  color: string;
}

interface ManualForm {
  name: string;
  asset_class: string;
  subtype: string;
  platform: string;
  value: string;
}

const palette = [
  "#6f789f",
  "#6f9997",
  "#bd9472",
  "#9876d8",
  "#50a9b7",
  "#d8ae4e",
  "#d66f78",
  "#739b6a",
  "#b86e9c",
  "#748b99",
  "#8b9560",
  "#b4774e",
];
const groupings = computed<
  Array<{ key: Grouping; label: string; hint: string }>
>(() => [
  {
    key: "asset",
    label: t("portfolio.groupings.asset.label"),
    hint: t("portfolio.groupings.asset.hint"),
  },
  {
    key: "class",
    label: t("portfolio.groupings.class.label"),
    hint: t("portfolio.groupings.class.hint"),
  },
  {
    key: "subtype",
    label: t("portfolio.groupings.subtype.label"),
    hint: t("portfolio.groupings.subtype.hint"),
  },
  {
    key: "account",
    label: t("portfolio.groupings.account.label"),
    hint: t("portfolio.groupings.account.hint"),
  },
  {
    key: "platform",
    label: t("portfolio.groupings.platform.label"),
    hint: t("portfolio.groupings.platform.hint"),
  },
]);
const sourceLabels = computed<Record<PortfolioAnalysisItem["origen"], string>>(
  () => ({
    fund: t("portfolio.sources.fund"),
    stock: t("portfolio.sources.stock"),
    crypto: t("portfolio.sources.crypto"),
    real_estate: t("portfolio.sources.realEstate"),
    manual: t("portfolio.sources.manual"),
  }),
);
const sourceMarks: Record<PortfolioAnalysisItem["origen"], string> = {
  fund: "◔",
  stock: "⌁",
  crypto: "₿",
  real_estate: "⌂",
  manual: "◇",
};

const portfolio = ref<PortfolioAnalysisResponse | null>(null);
const loading = ref(true);
const error = ref("");
const grouping = ref<Grouping>("class");
const search = ref("");
const sourceFilter = ref("all");
const classFilter = ref("all");
const accountFilter = ref("all");
const platformFilter = ref("all");
const sort = ref<Sort>("value");
const manualDialog = ref<HTMLDialogElement>();
const manualMode = ref<"create" | "edit">("create");
const manualId = ref<string | null>(null);
const manualBusy = ref(false);
const manualError = ref("");
const manualDeleteArmed = ref(false);
const manualForm = ref<ManualForm>({
  name: "",
  asset_class: "",
  subtype: "",
  platform: "",
  value: "",
});

const items = computed(() => portfolio.value?.items ?? []);
const sourceOptions = computed(() => [
  ...new Set(items.value.map((item) => item.origen)),
]);
const classOptions = computed(() =>
  [...new Set(items.value.map((item) => item.clase))].sort(),
);
const accountOptions = computed(() =>
  [...new Set(items.value.map((item) => item.cuenta))].sort(),
);
const platformOptions = computed(() =>
  [...new Set(items.value.map((item) => item.plataforma))].sort(),
);
const hasFilters = computed(() =>
  Boolean(
    search.value ||
    sourceFilter.value !== "all" ||
    classFilter.value !== "all" ||
    accountFilter.value !== "all" ||
    platformFilter.value !== "all",
  ),
);
const filteredItems = computed(() => {
  const query = search.value.trim().toLocaleLowerCase(locale.value);
  const filtered = items.value.filter(
    (item) =>
      (!query ||
        [
          item.nombre,
          item.identificador,
          item.clase,
          item.subtipo,
          item.cuenta,
          item.plataforma,
        ].some((value) =>
          value.toLocaleLowerCase(locale.value).includes(query),
        )) &&
      (sourceFilter.value === "all" || item.origen === sourceFilter.value) &&
      (classFilter.value === "all" || item.clase === classFilter.value) &&
      (accountFilter.value === "all" || item.cuenta === accountFilter.value) &&
      (platformFilter.value === "all" ||
        item.plataforma === platformFilter.value),
  );
  return [...filtered].sort((a, b) => {
    if (sort.value === "name")
      return a.nombre.localeCompare(b.nombre, locale.value);
    if (sort.value === "weight") return b.peso - a.peso;
    return b.valor - a.valor;
  });
});
const filteredTotal = computed(() =>
  filteredItems.value.reduce((total, item) => total + item.valor, 0),
);
const classesCount = computed(
  () => new Set(filteredItems.value.map((item) => item.clase)).size,
);
function classificationLabel(value: string) {
  const keyByValue: Record<string, string> = {
    Fondos: "funds",
    "Acciones y ETF": "stocks",
    Crypto: "crypto",
    Inmobiliario: "realEstate",
    Otros: "other",
    "Fondo de inversión": "investmentFund",
    "Acción o ETF": "stockOrEtf",
    "Posición manual": "manualPosition",
  };
  const key = keyByValue[value];
  return key ? t(`portfolio.classifications.${key}`) : value;
}
const platformsCount = computed(
  () =>
    new Set(filteredItems.value.map((item) => item.plataforma).filter(Boolean))
      .size,
);
const topPosition = computed(
  () => [...filteredItems.value].sort((a, b) => b.valor - a.valor)[0],
);
const topThreeShare = computed(() => {
  if (!filteredTotal.value) return 0;
  return (
    [...filteredItems.value]
      .sort((a, b) => b.valor - a.valor)
      .slice(0, 3)
      .reduce((total, item) => total + item.valor, 0) / filteredTotal.value
  );
});
const groupingLabel = computed(
  () =>
    groupings.value.find((item) => item.key === grouping.value)?.label ??
    t("portfolio.groupings.class.label"),
);
const groupColors = computed(() => {
  const keys = [
    ...new Set(items.value.map((item) => groupValue(item, grouping.value))),
  ].sort();
  return new Map(
    keys.map((key, index) => [key, palette[index % palette.length]]),
  );
});
const groupedExposures = computed<GroupedExposure[]>(() => {
  const grouped = new Map<string, { value: number; count: number }>();
  filteredItems.value.forEach((item) => {
    const label = groupValue(item, grouping.value);
    const current = grouped.get(label) ?? { value: 0, count: 0 };
    grouped.set(label, {
      value: current.value + item.valor,
      count: current.count + 1,
    });
  });
  return [...grouped.entries()]
    .map(([label, value]) => ({
      label,
      value: value.value,
      count: value.count,
      share: filteredTotal.value ? value.value / filteredTotal.value : 0,
      color: groupColors.value.get(label) ?? palette[0],
    }))
    .sort((a, b) => b.value - a.value);
});
const chartExposures = computed<GroupedExposure[]>(() => {
  if (groupedExposures.value.length <= 9) return groupedExposures.value;
  const visible = groupedExposures.value.slice(0, 8);
  const rest = groupedExposures.value.slice(8);
  const value = rest.reduce((total, item) => total + item.value, 0);
  return [
    ...visible,
    {
      label: t("portfolio.other"),
      value,
      share: filteredTotal.value ? value / filteredTotal.value : 0,
      count: rest.reduce((total, item) => total + item.count, 0),
      color: palette[8],
    },
  ];
});
const allocationItems = computed(() =>
  chartExposures.value.map((item) => ({
    label: exposureLabel(item.label),
    value: item.value,
    color: item.color,
  })),
);

const money = (value: number) => n(value, "currency");
const percentage = (value: number) => n(value, "percent");

function exposureLabel(label: string) {
  return grouping.value === "class" || grouping.value === "subtype"
    ? classificationLabel(label)
    : label;
}

function groupValue(item: PortfolioAnalysisItem, dimension: Grouping) {
  return (
    {
      asset: item.nombre,
      class: item.clase,
      subtype: item.subtipo,
      account: item.cuenta,
      platform: item.plataforma,
    }[dimension] || t("portfolio.unclassified")
  );
}

function shareOfFiltered(item: PortfolioAnalysisItem) {
  return filteredTotal.value ? item.valor / filteredTotal.value : 0;
}

function clearFilters() {
  search.value = "";
  sourceFilter.value = "all";
  classFilter.value = "all";
  accountFilter.value = "all";
  platformFilter.value = "all";
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    portfolio.value = await api<PortfolioAnalysisResponse>(
      "/portfolio-analysis",
    );
  } catch (reason) {
    error.value =
      reason instanceof Error ? reason.message : t("portfolio.errors.load");
  } finally {
    loading.value = false;
  }
}

function openManualCreate() {
  manualMode.value = "create";
  manualId.value = null;
  manualForm.value = {
    name: "",
    asset_class: "",
    subtype: "",
    platform: "",
    value: "",
  };
  manualError.value = "";
  manualDeleteArmed.value = false;
  manualDialog.value?.showModal();
}

function openManualEdit(item: PortfolioAnalysisItem) {
  if (item.origen !== "manual") return;
  const assetId = item.id.startsWith("manual:") ? item.id.slice(7) : "";
  if (!assetId) return;
  manualMode.value = "edit";
  manualId.value = assetId;
  manualForm.value = {
    name: item.nombre,
    asset_class: item.clase,
    subtype: item.subtipo,
    platform: item.plataforma === "Manual" ? "" : item.plataforma,
    value: String(item.valor),
  };
  manualError.value = "";
  manualDeleteArmed.value = false;
  manualDialog.value?.showModal();
}

async function saveManual() {
  manualBusy.value = true;
  manualError.value = "";
  const payload: ManualAssetRequest = {
    name: manualForm.value.name,
    asset_class: manualForm.value.asset_class,
    subtype: manualForm.value.subtype,
    platform: manualForm.value.platform,
    value: Number(manualForm.value.value),
  };
  try {
    const path =
      manualId.value === null ? "/portfolio" : `/portfolio/${manualId.value}`;
    const method = manualId.value === null ? "POST" : "PUT";
    await api<ManualAsset>(path, json(method, payload));
    manualDialog.value?.close();
    await load();
  } catch (reason) {
    manualError.value =
      reason instanceof Error
        ? reason.message
        : t("portfolio.errors.savePosition");
  } finally {
    manualBusy.value = false;
  }
}

async function removeManual() {
  if (!manualDeleteArmed.value) {
    manualDeleteArmed.value = true;
    return;
  }
  if (manualId.value === null) return;
  manualBusy.value = true;
  manualError.value = "";
  try {
    await api(`/portfolio/${manualId.value}`, { method: "DELETE" });
    manualDialog.value?.close();
    await load();
  } catch (reason) {
    manualError.value =
      reason instanceof Error
        ? reason.message
        : t("portfolio.errors.deletePosition");
  } finally {
    manualBusy.value = false;
  }
}

watch([sourceFilter, classFilter, accountFilter, platformFilter], () => {
  if (
    sourceFilter.value !== "all" &&
    !sourceOptions.value.includes(
      sourceFilter.value as PortfolioAnalysisItem["origen"],
    )
  ) {
    sourceFilter.value = "all";
  }
});
onMounted(load);
</script>

<template>
  <section class="portfolio-page dashboard-page">
    <div
      v-if="loading"
      class="portfolio-loading"
      :aria-label="t('portfolio.loading')"
    >
      <div />
      <div />
      <div />
    </div>

    <article v-else-if="error" class="portfolio-error" role="alert">
      <span>!</span>
      <div>
        <strong>{{ t("portfolio.errors.title") }}</strong>
        <p>{{ error }}</p>
      </div>
      <button type="button" @click="load">{{ t("common.retry") }}</button>
    </article>

    <template v-else-if="portfolio">
      <Teleport to="#app-topbar-page-actions">
        <div class="portfolio-topbar-actions">
          <button class="manual-action" type="button" @click="openManualCreate">
            <span aria-hidden="true">＋</span>
            {{ t("portfolio.actions.manualPosition") }}
          </button>
        </div>
      </Teleport>
      <section
        class="portfolio-filters"
        :aria-label="t('portfolio.redesign.filters')"
      >
        <div class="filter-bar">
          <label class="search-filter">
            <span aria-hidden="true">⌕</span>
            <input
              v-model="search"
              type="search"
              :placeholder="t('portfolio.filters.searchPlaceholder')"
              :aria-label="t('portfolio.filters.searchAria')"
            />
          </label>
          <label
            ><span>{{ t("portfolio.filters.source") }}</span
            ><select
              v-model="sourceFilter"
              :aria-label="t('portfolio.filters.sourceAria')"
            >
              <option value="all">{{ t("common.allMasculine") }}</option>
              <option
                v-for="source in sourceOptions"
                :key="source"
                :value="source"
              >
                {{ sourceLabels[source] }}
              </option>
            </select></label
          >
          <label
            ><span>{{ t("common.type") }}</span
            ><select
              v-model="classFilter"
              :aria-label="t('portfolio.filters.typeAria')"
            >
              <option value="all">{{ t("common.allMasculine") }}</option>
              <option v-for="item in classOptions" :key="item" :value="item">
                {{ classificationLabel(item) }}
              </option>
            </select></label
          >
          <label
            ><span>{{ t("common.account") }}</span
            ><select
              v-model="accountFilter"
              :aria-label="t('portfolio.filters.accountAria')"
            >
              <option value="all">{{ t("common.allFeminine") }}</option>
              <option v-for="item in accountOptions" :key="item">
                {{ item }}
              </option>
            </select></label
          >
          <label
            ><span>{{ t("portfolio.platform") }}</span
            ><select
              v-model="platformFilter"
              :aria-label="t('portfolio.filters.platformAria')"
            >
              <option value="all">{{ t("common.allFeminine") }}</option>
              <option v-for="item in platformOptions" :key="item">
                {{ item }}
              </option>
            </select></label
          >
          <label
            ><span>{{ t("portfolio.filters.order") }}</span
            ><select
              v-model="sort"
              :aria-label="t('portfolio.filters.orderAria')"
            >
              <option value="value">
                {{ t("portfolio.filters.highestValue") }}
              </option>
              <option value="weight">
                {{ t("portfolio.filters.highestWeight") }}
              </option>
              <option value="name">{{ t("portfolio.filters.nameAsc") }}</option>
            </select></label
          >
        </div>

        <div class="filter-status">
          <span>{{ t("portfolio.redesign.filterScope") }}</span>
          <button
            v-if="hasFilters"
            class="clear-filters"
            type="button"
            @click="clearFilters"
          >
            {{ t("portfolio.actions.clearFilters") }}
          </button>
        </div>
      </section>
      <div class="dashboard-lead">
        <article class="portfolio-hero allocation-panel">
          <header class="portfolio-total">
            <h2>
              {{
                hasFilters
                  ? t("portfolio.hero.filteredValue")
                  : t("portfolio.hero.portfolioValue")
              }}
            </h2>
            <strong>{{ money(filteredTotal) }}</strong>
            <small v-if="hasFilters">{{
              t("portfolio.hero.ofConsolidated", {
                total: money(portfolio.total),
              })
            }}</small>
            <small v-else>{{
              t("portfolio.hero.positionsWithValue", {
                count: filteredItems.length,
              })
            }}</small>
          </header>
          <div class="lens-control" :aria-label="t('portfolio.classifyAria')">
            <span>{{ t("portfolio.classifyBy") }}</span>
            <button
              v-for="item in groupings"
              :key="item.key"
              type="button"
              :class="{ active: grouping === item.key }"
              :aria-pressed="grouping === item.key"
              :title="item.hint"
              @click="grouping = item.key"
            >
              <strong>{{ item.label }}</strong>
            </button>
          </div>
          <div class="allocation-body">
            <div class="donut-wrap">
              <AllocationChart
                v-if="allocationItems.length"
                :items="allocationItems"
              />
              <div class="donut-center">
                <strong>{{ groupedExposures.length }}</strong>
                <span>{{ groupingLabel }}</span>
              </div>
            </div>
            <div
              class="portfolio-legend"
              role="region"
              :aria-label="t('portfolio.composition')"
              :tabindex="
                chartExposures.length > visibleLegendRows ? 0 : undefined
              "
            >
              <div v-for="item in chartExposures" :key="item.label">
                <i :style="{ background: item.color }" />
                <span class="portfolio-legend-copy">
                  <strong
                    class="portfolio-legend-label"
                    :title="exposureLabel(item.label)"
                    >{{ exposureLabel(item.label) }}</strong
                  >
                  <small>{{
                    t("portfolio.positionCount", { count: item.count })
                  }}</small>
                </span>
                <strong class="portfolio-legend-share">{{
                  percentage(item.share)
                }}</strong>
                <strong class="portfolio-legend-value">{{
                  money(item.value)
                }}</strong>
              </div>
            </div>
          </div>
        </article>
        <dl class="portfolio-kpis">
          <div class="portfolio-kpi largest-position-kpi">
            <dt>
              <NavIcon name="briefcase" />
              <span>{{ t("portfolio.hero.largestPosition") }}</span>
            </dt>
            <dd class="portfolio-kpi-value">
              {{ topPosition?.nombre ?? "—" }}
            </dd>
            <dd v-if="topPosition" class="portfolio-kpi-detail">
              <span class="portfolio-kpi-share">{{
                percentage(shareOfFiltered(topPosition))
              }}</span>
            </dd>
          </div>
          <div class="portfolio-kpi concentration-kpi">
            <dt>
              <NavIcon name="tax" />
              <span>{{ t("portfolio.hero.topThreeConcentration") }}</span>
            </dt>
            <dd class="portfolio-kpi-value">
              {{ filteredItems.length ? percentage(topThreeShare) : "—" }}
            </dd>
            <dd v-if="filteredItems.length" class="portfolio-kpi-detail">
              {{
                topThreeShare > 0.5
                  ? t("portfolio.hero.relevantWeight")
                  : t("portfolio.hero.broadDistribution")
              }}
            </dd>
          </div>
          <div class="portfolio-kpi asset-types-kpi">
            <dt>
              <NavIcon name="funds" />
              <span>{{ t("portfolio.hero.assetTypes") }}</span>
            </dt>
            <dd class="portfolio-kpi-value">{{ classesCount }}</dd>
            <dd class="portfolio-kpi-detail">
              {{ t("portfolio.hero.classesRepresented") }}
            </dd>
          </div>
          <div class="portfolio-kpi platform-kpi">
            <dt>
              <NavIcon name="building" />
              <span>{{ t("portfolio.platform") }}</span>
            </dt>
            <dd class="portfolio-kpi-value">{{ platformsCount }}</dd>
            <dd class="portfolio-kpi-detail">
              {{ t("portfolio.redesign.platformsDetail") }}
            </dd>
          </div>
        </dl>
      </div>

      <article class="positions-panel">
        <header>
          <div>
            <h2>
              {{ t("portfolio.redesign.positions") }}
              <span>{{ filteredItems.length }}</span>
            </h2>
          </div>
          <span class="weight-note">{{
            t("portfolio.redesign.weightScope")
          }}</span>
        </header>

        <div class="position-table">
          <div class="position-head">
            <span>{{ t("portfolio.asset") }}</span
            ><span>{{ t("portfolio.typeSubtype") }}</span
            ><span>{{ t("common.account") }}</span
            ><span>{{ t("portfolio.platform") }}</span
            ><span>{{ t("portfolio.value") }}</span
            ><span>{{ t("portfolio.weight") }}</span
            ><span />
          </div>
          <div
            v-for="item in filteredItems"
            :key="item.id"
            class="position-row"
          >
            <span class="position-asset">
              <i :class="item.origen">{{ sourceMarks[item.origen] }}</i>
              <span
                ><strong>{{ item.nombre }}</strong
                ><small>{{
                  item.identificador || sourceLabels[item.origen]
                }}</small></span
              >
            </span>
            <span class="classification"
              ><strong>{{ classificationLabel(item.clase) }}</strong
              ><small>{{ classificationLabel(item.subtipo) }}</small></span
            >
            <span class="account-cell"
              ><strong>{{ item.cuenta }}</strong
              ><small>{{ sourceLabels[item.origen] }}</small></span
            >
            <span class="platform-cell">{{ item.plataforma }}</span>
            <strong class="numeric">{{ money(item.valor) }}</strong>
            <span class="weight-cell"
              ><strong>{{ percentage(shareOfFiltered(item)) }}</strong
              ><i><b :style="{ width: `${shareOfFiltered(item) * 100}%` }" /></i
            ></span>
            <button
              v-if="item.origen === 'manual'"
              type="button"
              @click="openManualEdit(item)"
            >
              {{ t("common.edit") }}
            </button>
            <span v-else class="automatic">{{ t("portfolio.automatic") }}</span>
          </div>
          <div v-if="!filteredItems.length" class="empty-positions">
            <strong>{{
              hasFilters
                ? t("portfolio.empty.title")
                : t("portfolio.redesign.emptyTitle")
            }}</strong>
            <p v-if="!hasFilters">{{ t("portfolio.redesign.emptyHint") }}</p>
            <button v-if="hasFilters" type="button" @click="clearFilters">
              {{ t("portfolio.empty.showAll") }}
            </button>
          </div>
        </div>
      </article>
    </template>

    <dialog
      ref="manualDialog"
      class="manual-dialog"
      aria-labelledby="manual-dialog-title"
    >
      <form @submit.prevent="saveManual">
        <header>
          <div>
            <p class="section-label">
              {{ t("portfolio.manualDialog.eyebrow") }}
            </p>
            <h2 id="manual-dialog-title">
              {{
                manualMode === "create"
                  ? t("portfolio.manualDialog.createTitle")
                  : t("portfolio.manualDialog.editTitle")
              }}
            </h2>
          </div>
        </header>
        <div class="manual-fields">
          <label class="wide"
            ><span>{{ t("common.name") }}</span
            ><input v-model="manualForm.name" required
          /></label>
          <label
            ><span>{{ t("portfolio.manualDialog.assetType") }}</span
            ><input
              v-model="manualForm.asset_class"
              required
              :placeholder="t('portfolio.manualDialog.assetTypePlaceholder')"
          /></label>
          <label
            ><span>{{ t("portfolio.manualDialog.subtype") }}</span
            ><input
              v-model="manualForm.subtype"
              :placeholder="t('portfolio.manualDialog.subtypePlaceholder')"
          /></label>
          <label
            ><span>{{ t("portfolio.manualDialog.platform") }}</span
            ><input v-model="manualForm.platform"
          /></label>
          <label
            ><span>{{ t("portfolio.manualDialog.currentValue") }}</span
            ><input
              v-model="manualForm.value"
              type="number"
              min="0"
              step="0.01"
              required
          /></label>
        </div>
        <p v-if="manualError" class="dialog-error" role="alert">
          {{ manualError }}
        </p>
        <footer>
          <button
            v-if="manualMode === 'edit'"
            class="danger"
            type="button"
            :disabled="manualBusy"
            @click="removeManual"
          >
            {{
              manualDeleteArmed
                ? t("common.confirmDeletion")
                : t("common.delete")
            }}
          </button>
          <button
            type="button"
            :disabled="manualBusy"
            @click="manualDialog?.close()"
          >
            {{ t("common.cancel") }}
          </button>
          <button class="primary" type="submit" :disabled="manualBusy">
            {{
              manualBusy
                ? t("common.saving")
                : t("portfolio.actions.savePosition")
            }}
          </button>
        </footer>
      </form>
    </dialog>
  </section>
</template>

<style scoped>
.portfolio-page {
  display: grid;
  gap: var(--dashboard-section-gap);
  font-size: 13px;
}
.portfolio-page :is(button, input, select):focus-visible {
  outline: 2px solid var(--fz-accent);
  outline-offset: 3px;
}
button {
  cursor: pointer;
  font: inherit;
}
button:disabled {
  opacity: 0.5;
  cursor: default;
}
h2,
p {
  margin: 0;
}
h2 {
  font-size: 18px;
  letter-spacing: -0.03em;
}
.portfolio-hero,
.positions-panel,
.portfolio-error {
  min-width: 0;
  border: 1px solid var(--fz-line);
  border-radius: 20px;
  background: var(--fz-surface);
}
.portfolio-hero {
  padding: 24px 28px;
  background:
    radial-gradient(
      ellipse at 95% 0%,
      color-mix(in srgb, var(--fz-accent) 9%, transparent),
      transparent 60%
    ),
    var(--fz-surface);
  box-shadow: var(--fz-shadow);
}
.portfolio-total {
  display: grid;
  gap: 8px;
}
.portfolio-total h2 {
  color: var(--fz-muted);
  font-size: 15px;
  font-weight: 600;
}
.portfolio-total > strong {
  font-size: clamp(32px, 3.4vw, 52px);
  font-weight: 600;
  letter-spacing: -0.045em;
  line-height: 1.1;
  overflow-wrap: anywhere;
}
.portfolio-total small,
.weight-note,
.filter-status {
  font-size: 12px;
  color: var(--fz-muted);
}
.portfolio-topbar-actions {
  display: flex;
}
.manual-action {
  min-height: 40px;
  padding: 9px 13px;
  border: 1px solid var(--fz-accent);
  border-radius: 9px;
  background: var(--fz-accent);
  color: var(--fz-canvas);
  font-size: 12px;
  font-weight: 650;
}
.filter-bar {
  display: grid;
  grid-template-columns: minmax(180px, 1.5fr) repeat(5, minmax(0, 1fr));
  gap: 8px;
}
.filter-bar label {
  min-width: 0;
  display: grid;
  gap: 4px;
  padding: 8px 10px;
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: var(--fz-surface);
}
.filter-bar label > span {
  font-size: 11px;
  color: var(--fz-muted);
}
.filter-bar input,
.filter-bar select {
  width: 100%;
  min-width: 0;
  border: 0;
  background: transparent;
  color: var(--fz-ink);
  font: inherit;
  font-size: 12px;
}
.filter-bar .search-filter {
  display: flex;
  align-items: center;
  gap: 8px;
}
.search-filter > span {
  font-size: 20px !important;
}
.filter-status {
  min-height: 32px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 6px;
}
.clear-filters {
  border: 0;
  padding: 6px;
  background: transparent;
  color: var(--fz-accent);
  font-size: 12px;
}
.lens-control {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
  margin-top: 24px;
  padding-top: 18px;
  border-top: 1px solid var(--fz-line);
}
.lens-control > span {
  color: var(--fz-muted);
  font-size: 11px;
  margin-right: 6px;
}
.lens-control button {
  padding: 7px 10px;
  min-height: 32px;
  border: 1px solid transparent;
  border-radius: 8px;
  background: transparent;
  color: var(--fz-muted);
  font-size: 12px;
}
.lens-control button strong {
  font-weight: 600;
}
.lens-control button.active {
  color: var(--fz-accent);
  background: var(--fz-accent-soft);
  border-color: var(--fz-line);
}
.allocation-body {
  display: grid;
  grid-template-columns: minmax(180px, 0.8fr) minmax(0, 1fr);
  align-items: center;
  gap: 24px;
  margin-top: 22px;
  min-height: 250px;
}
.donut-wrap {
  position: relative;
  display: grid;
  place-items: center;
  min-width: 0;
}
.donut-wrap :deep(.allocation-chart) {
  width: 100%;
  height: 250px;
  max-width: 280px;
}
.donut-center {
  position: absolute;
  display: grid;
  gap: 4px;
  text-align: center;
  max-width: 100px;
  pointer-events: none;
}
.donut-center strong {
  font-size: 28px;
  font-weight: 600;
}
.donut-center span {
  color: var(--fz-muted);
  font-size: 11px;
}
.portfolio-legend {
  --legend-row-height: 3.75rem;
  min-width: 0;
  max-height: calc(v-bind(visibleLegendRows) * var(--legend-row-height));
  overflow-y: auto;
  line-height: 1.25;
}
.portfolio-legend > div {
  display: grid;
  grid-template-columns: 8px minmax(0, 1fr) auto;
  gap: 5px 10px;
  align-items: center;
  height: var(--legend-row-height);
  padding: 5px 0;
  border-bottom: 1px solid var(--fz-line);
}
.portfolio-legend > div:last-child {
  border: 0;
}
.portfolio-legend i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}
.portfolio-legend-copy {
  grid-column: 2;
  grid-row: 1 / 3;
  display: grid;
  gap: 4px;
  min-width: 0;
}
.portfolio-legend strong {
  font-size: 12px;
  overflow-wrap: anywhere;
}
.portfolio-legend-label {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
}
.portfolio-legend small {
  color: var(--fz-muted);
  font-size: 11px;
}
.allocation-panel .portfolio-legend .portfolio-legend-share {
  grid-column: 3;
  grid-row: 1;
  color: var(--fz-muted);
  font-size: 11px;
  text-align: right;
}
.allocation-panel .portfolio-legend .portfolio-legend-value {
  grid-column: 3;
  grid-row: 2;
  text-align: right;
}
.portfolio-kpis {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  min-width: 0;
  margin: 0;
}
.portfolio-kpi {
  --kpi-ink: color-mix(in srgb, var(--kpi-color) 55%, var(--fz-ink));
  --kpi-tint: color-mix(in srgb, var(--kpi-color) 16%, var(--fz-surface));
  display: grid;
  align-content: start;
  min-width: 0;
  padding: 14px 16px;
  border: 1px solid color-mix(in srgb, var(--kpi-color) 15%, var(--fz-line));
  border-radius: 22px;
  background: linear-gradient(
    150deg,
    color-mix(in srgb, var(--kpi-color) 9%, var(--fz-surface)),
    var(--fz-surface) 75%
  );
  box-shadow: var(--fz-shadow);
}
.largest-position-kpi {
  --kpi-color: #7963bd;
}
.concentration-kpi {
  --kpi-color: #be7041;
}
.asset-types-kpi {
  --kpi-color: #527bc2;
}
.platform-kpi {
  --kpi-color: #368478;
}
.portfolio-kpi dt {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  color: var(--fz-muted);
  font-size: 12px;
  font-weight: 650;
  line-height: 1.25;
}
.portfolio-kpi dt svg {
  flex: none;
  width: 30px;
  height: 30px;
  padding: 6px;
  border-radius: 10px;
  background: var(--kpi-tint);
  color: var(--kpi-ink);
}
.portfolio-kpi-value {
  margin: 0;
  font-size: 30px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.055em;
  line-height: 1.1;
  overflow-wrap: anywhere;
}
.largest-position-kpi .portfolio-kpi-value {
  font-size: 20px;
  letter-spacing: -0.035em;
  line-height: 1.2;
}
.portfolio-kpi-detail {
  margin: 5px 0 0;
  color: var(--fz-muted);
  font-size: 12px;
  line-height: 1.35;
}
.portfolio-kpi-share {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 100px;
  background: var(--kpi-tint);
  color: var(--kpi-ink);
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.positions-panel {
  padding: 24px;
  container: positions / inline-size;
}
.positions-panel > header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 10px;
  align-items: center;
  margin-bottom: 20px;
}
.positions-panel h2 span {
  margin-left: 8px;
  color: var(--fz-muted);
  font-size: 12px;
}
.position-head,
.position-row {
  display: grid;
  grid-template-columns:
    minmax(0, 1.5fr) minmax(0, 1fr) minmax(0, 1fr) minmax(0, 0.8fr)
    minmax(90px, 0.8fr) 65px 72px;
  gap: 12px;
  align-items: center;
}
.position-head {
  padding: 0 12px 10px;
  color: var(--fz-muted);
  font-size: 11px;
}
.position-head span:nth-last-child(-n + 3) {
  text-align: right;
}
.position-row {
  padding: 13px 12px;
  border-top: 1px solid var(--fz-line);
  font-size: 12px;
}
.position-row:hover {
  background: var(--fz-surface-soft);
}
.position-row > * {
  min-width: 0;
  overflow-wrap: anywhere;
}
.position-asset {
  display: flex;
  align-items: center;
  gap: 10px;
}
.position-asset > i {
  flex: 0 0 32px;
  height: 32px;
  display: grid;
  place-items: center;
  border-radius: 10px;
  background: var(--fz-accent-soft);
  color: var(--fz-accent);
  font-style: normal;
}
.position-asset > span,
.classification,
.account-cell {
  display: grid;
  gap: 4px;
  min-width: 0;
}
.position-row small {
  color: var(--fz-muted);
  font-size: 11px;
}
.numeric,
.weight-cell,
.portfolio-legend-value,
.portfolio-legend-share {
  font-variant-numeric: tabular-nums;
}
.numeric {
  text-align: right;
}
.weight-cell {
  display: grid;
  justify-items: end;
  gap: 5px;
}
.weight-cell > i {
  width: 45px;
  height: 3px;
  background: var(--fz-line);
  overflow: hidden;
  border-radius: 4px;
}
.weight-cell b {
  display: block;
  height: 100%;
  background: var(--fz-accent);
}
.position-row > button {
  min-height: 32px;
  padding: 5px 8px;
  border: 1px solid var(--fz-line);
  border-radius: 8px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  font-size: 11px;
}
.automatic {
  text-align: right;
  color: var(--fz-muted);
  font-size: 11px;
}
.empty-positions {
  display: grid;
  justify-items: center;
  text-align: center;
  gap: 12px;
  padding: 44px 16px;
  color: var(--fz-muted);
}
.empty-positions button {
  border: 0;
  background: transparent;
  color: var(--fz-accent);
}
.portfolio-error {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 24px;
}
.portfolio-error div {
  flex: 1;
}
.portfolio-loading {
  display: grid;
  gap: 20px;
}
.portfolio-loading div {
  height: 110px;
  background: var(--fz-surface-soft);
  border-radius: 20px;
}
.portfolio-loading div:first-child {
  height: 400px;
}
.manual-dialog {
  width: min(560px, calc(100% - 32px));
  max-height: calc(100dvh - 32px);
  padding: 0;
  border: 1px solid var(--fz-line);
  border-radius: 20px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  box-shadow: 0 28px 80px rgb(0 0 0 / 24%);
}
.manual-dialog::backdrop {
  background: rgb(6 11 8 / 68%);
  backdrop-filter: blur(5px);
}
.manual-dialog form {
  padding: clamp(16px, 4vw, 24px);
}
.manual-dialog h2 {
  font-size: 21px;
}
.manual-dialog .section-label {
  margin-bottom: 6px;
  color: var(--fz-muted);
  font-size: 11px;
  font-weight: 700;
}
.manual-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin-top: 20px;
  padding: 16px;
  border: 1px solid var(--fz-line);
  border-radius: 14px;
  background: var(--fz-surface-soft);
}
.manual-fields label {
  display: grid;
  gap: 6px;
  min-width: 0;
}
.manual-fields .wide {
  grid-column: 1 / -1;
}
.manual-fields span {
  color: var(--fz-muted);
  font-size: 12px;
  font-weight: 650;
}
.manual-fields input {
  width: 100%;
  min-height: 44px;
  padding: 8px 10px;
  border: 1px solid var(--fz-line);
  border-radius: 9px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  font-size: 16px;
}
.manual-dialog footer {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 20px;
}
.manual-dialog footer button {
  min-height: 44px;
  padding: 8px 12px;
  border: 1px solid var(--fz-line);
  border-radius: 9px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  font-weight: 650;
}
.manual-dialog footer .primary {
  background: var(--fz-accent);
  border-color: var(--fz-accent);
  color: var(--fz-surface);
}
.manual-dialog footer .danger {
  margin-inline-end: auto;
  color: var(--fz-negative);
}
.dialog-error {
  margin-top: 12px;
  color: var(--fz-negative);
  overflow-wrap: anywhere;
}
@container dashboard (width < 1000px) {
  .filter-bar {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .allocation-body {
    grid-template-columns: 1fr;
  }
}
@container dashboard (560px <= width < 760px) {
  .allocation-body {
    grid-template-columns: minmax(180px, 0.8fr) minmax(0, 1fr);
  }
}
@container dashboard (width >= 760px) {
  .portfolio-kpis {
    grid-template-columns: minmax(0, 1fr);
    grid-auto-rows: 1fr;
  }
  .portfolio-kpi {
    align-content: center;
  }
}
@container dashboard (width < 440px) {
  .portfolio-kpi dt {
    flex-direction: column;
    align-items: flex-start;
  }
}
@container positions (width < 850px) {
  .position-head {
    display: none;
  }
  .position-row {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 8px 16px;
  }
  .position-asset {
    grid-column: 1;
    grid-row: 1;
  }
  .numeric {
    grid-column: 2;
    grid-row: 1;
    font-size: 15px;
  }
  .classification {
    grid-column: 1;
    grid-row: 2;
  }
  .weight-cell {
    grid-column: 2;
    grid-row: 2;
  }
  .account-cell {
    grid-column: 1;
    grid-row: 3;
  }
  .platform-cell {
    grid-column: 1;
    grid-row: 4;
    color: var(--fz-muted);
  }
  .position-row > button,
  .automatic {
    grid-column: 2;
    grid-row: 3 / 5;
  }
}
@media (max-width: 720px) {
  .portfolio-hero,
  .positions-panel {
    padding: 20px 16px;
  }
  .filter-bar {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .filter-bar .search-filter {
    grid-column: 1 / -1;
    min-height: 40px;
  }
  .filter-bar label:last-child {
    grid-column: 1 / -1;
  }
  .manual-action {
    min-height: 44px;
  }
  .allocation-body {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 480px) {
  .manual-fields {
    grid-template-columns: 1fr;
    padding: 12px;
  }
}
</style>
