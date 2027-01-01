<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { api, json } from "../../api/client";
import { templateIcon } from "../../domain/sections";
import NavIcon from "../NavIcon.vue";
import type {
  BalanceSectionConfig,
  BalanceTerminologyPreset,
  CashflowSectionConfig,
  CashflowTerminologyPreset,
  InstrumentKind,
  PatrimonyBucket,
  SectionEngine,
  SectionTemplateItem,
  TradedSectionConfig,
  WorkspaceSection,
} from "../../types/api";

const props = defineProps<{
  open: boolean;
  section: WorkspaceSection | null;
  templates: SectionTemplateItem[];
}>();

const emit = defineEmits<{
  close: [];
  saved: [section: WorkspaceSection, mode: "create" | "edit"];
}>();

const { t } = useI18n();

const ICON_OPTIONS = [
  "wallet",
  "landmark",
  "piggy-bank",
  "shield",
  "trend",
  "funds",
  "stocks",
  "layers",
  "crypto",
  "building",
  "handshake",
  "calendar",
  "briefcase",
] as const;

const COLOR_OPTIONS = [
  { value: "#148a62", key: "emerald" },
  { value: "#3b679e", key: "slateBlue" },
  { value: "#2e8b8b", key: "teal" },
  { value: "#c6822c", key: "amber" },
  { value: "#7a66b8", key: "violet" },
  { value: "#b96b54", key: "terracotta" },
  { value: "#687882", key: "steelGray" },
  { value: "#5a73c9", key: "indigo" },
] as const;

const ENGINE_OPTIONS: ReadonlyArray<{ value: SectionEngine; icon: string }> = [
  { value: "balance_accounts", icon: "wallet" },
  { value: "traded_portfolio", icon: "stocks" },
  { value: "cashflow_projects", icon: "building" },
];

const FOCUSABLE_SELECTOR =
  'input:not([disabled]), select:not([disabled]), textarea:not([disabled]), button:not([disabled]), [tabindex]:not([tabindex="-1"])';

const BALANCE_PRESETS: BalanceTerminologyPreset[] = [
  "generic",
  "savings",
  "investment",
  "liquidity",
  "deposits",
  "pension",
];

const CASHFLOW_PRESETS: CashflowTerminologyPreset[] = [
  "projects",
  "crowdfunding",
  "crowdlending",
];

const ALL_INSTRUMENT_KINDS: InstrumentKind[] = [
  "fund",
  "stock",
  "etf",
  "crypto",
];

function inferTradedTerminology(
  kinds: readonly InstrumentKind[],
): TradedSectionConfig["terminology_preset"] {
  if (kinds.length === 1) {
    switch (kinds[0]) {
      case "fund":
        return "funds";
      case "stock":
        return "stocks";
      case "etf":
        return "etfs";
      case "crypto":
        return "crypto";
    }
  }
  return "mixed";
}

const isEdit = computed(() => props.section !== null);
const creationMode = ref<"template" | "custom">("template");
const selectedTemplateKey = ref("");
const engine = ref<SectionEngine>("balance_accounts");
const name = ref("");
const slug = ref("");
const patrimonyBucket = ref<PatrimonyBucket>("invested");
const icon = ref("");
const color = ref("");
const includeInNetWorth = ref(true);
const advancedOpen = ref(false);

// Engine-specific config state
const balancePreset = ref<BalanceTerminologyPreset>("generic");
const allowContributions = ref(true);
const defaultSubtype = ref("");

const allowedInstrumentKinds = ref<InstrumentKind[]>(["stock", "etf"]);
const enableTransfers = ref(false);
const enableSplits = ref(true);
const enableSavebacks = ref(true);
const excludeSavebacks = ref(false);
const enableCandlesticks = ref(true);

watch(enableSavebacks, (enabled) => {
  if (!enabled) excludeSavebacks.value = false;
});

const cashflowPreset = ref<CashflowTerminologyPreset>("projects");
const defaultTaxRate = ref("");

const busy = ref(false);
const error = ref("");
const dialogRef = ref<HTMLElement>();
let previousFocus: HTMLElement | null = null;
let keydownBound = false;

const selectedTemplate = computed(
  () =>
    props.templates.find((item) => item.key === selectedTemplateKey.value) ??
    null,
);

function handleWindowKeydown(event: KeyboardEvent) {
  if (event.key !== "Escape") return;
  event.preventDefault();
  event.stopPropagation();
  event.stopImmediatePropagation();
  if (!busy.value) {
    emit("close");
  }
}

function bindDialogEvents() {
  if (keydownBound) return;
  window.addEventListener("keydown", handleWindowKeydown, true);
  keydownBound = true;
}

function unbindDialogEvents() {
  if (!keydownBound) return;
  window.removeEventListener("keydown", handleWindowKeydown, true);
  keydownBound = false;
}

function restoreFocus() {
  const target = previousFocus;
  previousFocus = null;
  if (target && target.isConnected) {
    target.focus();
  }
}

watch(
  () => props.open,
  async (open, wasOpen) => {
    if (open) {
      if (!wasOpen) {
        previousFocus =
          document.activeElement instanceof HTMLElement
            ? document.activeElement
            : null;
      }
      bindDialogEvents();
      await nextTick();
      if (!props.open) return;
      const firstControl =
        dialogRef.value?.querySelector<HTMLElement>(
          ".section-form input:not([disabled]), .section-form select:not([disabled]), .section-form button:not([disabled])",
        ) ??
        dialogRef.value?.querySelector<HTMLElement>(FOCUSABLE_SELECTOR) ??
        dialogRef.value;
      firstControl?.focus();
    } else if (wasOpen) {
      unbindDialogEvents();
      restoreFocus();
    }
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  unbindDialogEvents();
  restoreFocus();
});

function slugPreviewValue(rawName: string, rawSlug: string): string {
  const source = rawSlug.trim() || rawName.trim();
  const normalized = source
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 80);
  return normalized || "section";
}

const slugPreview = computed(() => slugPreviewValue(name.value, slug.value));

function applyEngineDefaults(nextEngine: SectionEngine) {
  engine.value = nextEngine;
  if (nextEngine === "balance_accounts") {
    patrimonyBucket.value = "liquid";
    includeInNetWorth.value = true;
    balancePreset.value = "generic";
    allowContributions.value = true;
    defaultSubtype.value = "";
  } else if (nextEngine === "traded_portfolio") {
    patrimonyBucket.value = "invested";
    includeInNetWorth.value = true;
    allowedInstrumentKinds.value = ["stock", "etf"];
    enableTransfers.value = false;
    enableSplits.value = true;
    enableSavebacks.value = true;
    excludeSavebacks.value = false;
    enableCandlesticks.value = true;
  } else {
    patrimonyBucket.value = "invested";
    includeInNetWorth.value = true;
    cashflowPreset.value = "projects";
    defaultTaxRate.value = "";
  }
}

function applyTemplate(templateKey: string) {
  selectedTemplateKey.value = templateKey;
  const tpl = props.templates.find((item) => item.key === templateKey);
  if (!tpl) return;
  engine.value = tpl.engine;
  name.value = tpl.name;
  slug.value = "";
  patrimonyBucket.value =
    tpl.engine === "balance_accounts" ? tpl.patrimony_bucket : "invested";
  icon.value = templateIcon(tpl.key, tpl.engine);
  color.value = "";
  includeInNetWorth.value = tpl.include_in_net_worth;
  applyConfig(tpl.engine, tpl.config);
}

function applyConfig(
  targetEngine: SectionEngine,
  config: BalanceSectionConfig | TradedSectionConfig | CashflowSectionConfig,
) {
  if (targetEngine === "balance_accounts") {
    const cfg = config as BalanceSectionConfig;
    balancePreset.value = cfg.terminology_preset ?? "generic";
    allowContributions.value = cfg.allow_contributions ?? true;
    defaultSubtype.value = cfg.default_subtype ?? "";
  } else if (targetEngine === "traded_portfolio") {
    const cfg = config as TradedSectionConfig;
    allowedInstrumentKinds.value = [
      ...(cfg.allowed_instrument_kinds ?? ["stock"]),
    ];
    enableTransfers.value = Boolean(cfg.enable_transfers);
    enableSplits.value = Boolean(cfg.enable_splits);
    enableSavebacks.value = Boolean(cfg.enable_savebacks);
    excludeSavebacks.value = Boolean(
      cfg.enable_savebacks && cfg.exclude_savebacks,
    );
    enableCandlesticks.value = Boolean(cfg.enable_candlesticks);
  } else {
    const cfg = config as CashflowSectionConfig;
    cashflowPreset.value = cfg.terminology_preset ?? "projects";
    defaultTaxRate.value =
      cfg.default_tax_rate !== null && cfg.default_tax_rate !== undefined
        ? String(cfg.default_tax_rate)
        : "";
  }
}

function initializeForm() {
  error.value = "";
  busy.value = false;
  advancedOpen.value = Boolean(props.section);
  if (props.section) {
    creationMode.value = "custom";
    selectedTemplateKey.value = props.section.template_key;
    engine.value = props.section.engine;
    name.value = props.section.name;
    slug.value = props.section.slug;
    patrimonyBucket.value =
      props.section.engine === "balance_accounts"
        ? props.section.patrimony_bucket
        : "invested";
    icon.value = props.section.icon;
    color.value = props.section.color;
    includeInNetWorth.value = props.section.include_in_net_worth;
    applyConfig(props.section.engine, props.section.config);
  } else if (props.templates.length > 0) {
    creationMode.value = "template";
    applyTemplate(props.templates[0].key);
  } else {
    creationMode.value = "custom";
    selectedTemplateKey.value = "";
    name.value = "";
    slug.value = "";
    icon.value = "";
    color.value = "";
    applyEngineDefaults("balance_accounts");
  }
}

watch(
  () => [props.open, props.section, props.templates.length],
  ([open]) => {
    if (open) initializeForm();
  },
  { immediate: true },
);

function selectMode(mode: "template" | "custom") {
  if (creationMode.value === mode) return;
  creationMode.value = mode;
  error.value = "";
  if (mode === "template" && props.templates.length > 0) {
    applyTemplate(selectedTemplateKey.value || props.templates[0].key);
  } else if (mode === "custom") {
    selectedTemplateKey.value = "";
    name.value = "";
    slug.value = "";
    icon.value = "";
    applyEngineDefaults(engine.value);
  }
}

function toggleInstrumentKind(kind: InstrumentKind) {
  if (allowedInstrumentKinds.value.includes(kind)) {
    allowedInstrumentKinds.value = allowedInstrumentKinds.value.filter(
      (item) => item !== kind,
    );
  } else {
    allowedInstrumentKinds.value = [...allowedInstrumentKinds.value, kind];
  }
}

function buildConfig():
  BalanceSectionConfig | TradedSectionConfig | CashflowSectionConfig {
  if (engine.value === "balance_accounts") {
    return {
      terminology_preset: balancePreset.value,
      allow_contributions: allowContributions.value,
      default_subtype: defaultSubtype.value.trim(),
    };
  }
  if (engine.value === "traded_portfolio") {
    const kinds = ALL_INSTRUMENT_KINDS.filter((kind) =>
      allowedInstrumentKinds.value.includes(kind),
    );
    return {
      terminology_preset: inferTradedTerminology(kinds),
      allowed_instrument_kinds: kinds,
      enable_transfers: enableTransfers.value,
      enable_splits: enableSplits.value,
      enable_savebacks: enableSavebacks.value,
      exclude_savebacks: enableSavebacks.value && excludeSavebacks.value,
      enable_candlesticks: enableCandlesticks.value,
    };
  }
  const trimmedRate = String(defaultTaxRate.value ?? "").trim();
  return {
    terminology_preset: cashflowPreset.value,
    default_tax_rate: trimmedRate === "" ? null : trimmedRate,
  };
}

async function submit() {
  if (busy.value) return;
  error.value = "";
  if (
    engine.value === "traded_portfolio" &&
    allowedInstrumentKinds.value.length === 0
  ) {
    error.value = t("sections.form.allowedKindsRequired");
    return;
  }
  busy.value = true;
  try {
    const config = buildConfig();
    const effectiveBucket: PatrimonyBucket =
      engine.value === "balance_accounts" ? patrimonyBucket.value : "invested";
    if (props.section) {
      const payload: Record<string, unknown> = {
        name: name.value.trim(),
        patrimony_bucket: effectiveBucket,
        icon: icon.value.trim(),
        color: color.value.trim(),
        include_in_net_worth: includeInNetWorth.value,
        include_in_portfolio: includeInNetWorth.value,
        config,
      };
      if (slug.value.trim() && slug.value.trim() !== props.section.slug) {
        payload.slug = slug.value.trim();
      }
      const updated = await api<WorkspaceSection>(
        `/sections/${props.section.id}`,
        json("PATCH", payload),
      );
      emit("saved", updated, "edit");
    } else {
      const payload: Record<string, unknown> = {
        name: name.value.trim(),
        patrimony_bucket: effectiveBucket,
        icon: icon.value.trim(),
        color: color.value.trim(),
        include_in_net_worth: includeInNetWorth.value,
        include_in_portfolio: includeInNetWorth.value,
        config,
      };
      if (creationMode.value === "template" && selectedTemplateKey.value) {
        payload.template_key = selectedTemplateKey.value;
      } else {
        payload.engine = engine.value;
      }
      if (slug.value.trim()) {
        payload.slug = slug.value.trim();
      }
      const created = await api<WorkspaceSection>(
        "/sections",
        json("POST", payload),
      );
      emit("saved", created, "create");
    }
  } catch (reason) {
    error.value =
      reason instanceof Error && reason.message
        ? reason.message
        : t("sections.form.saveError");
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div
    v-if="props.open"
    class="section-dialog-backdrop"
    role="presentation"
    @mousedown.self="!busy && emit('close')"
    @keydown.esc.stop="!busy && emit('close')"
  >
    <div
      ref="dialogRef"
      class="section-dialog"
      role="dialog"
      aria-modal="true"
      aria-labelledby="section-form-title"
      tabindex="-1"
    >
      <header class="section-dialog-header">
        <h4 id="section-form-title">
          {{
            isEdit
              ? t("sections.form.editTitle", { name: props.section?.name })
              : t("sections.form.createTitle")
          }}
        </h4>
        <button
          type="button"
          class="section-dialog-close"
          :disabled="busy"
          :aria-label="t('common.close')"
          @click="emit('close')"
        >
          ×
        </button>
      </header>

      <form class="section-form" @submit.prevent="submit">
        <div
          v-if="!isEdit && props.templates.length > 0"
          class="section-mode-toggle"
          role="group"
          :aria-label="t('sections.form.modeLabel')"
        >
          <button
            type="button"
            :class="{ active: creationMode === 'template' }"
            :aria-pressed="creationMode === 'template'"
            @click="selectMode('template')"
          >
            {{ t("sections.form.fromTemplate") }}
          </button>
          <button
            type="button"
            :class="{ active: creationMode === 'custom' }"
            :aria-pressed="creationMode === 'custom'"
            @click="selectMode('custom')"
          >
            {{ t("sections.form.customEngine") }}
          </button>
        </div>

        <label
          v-if="
            !isEdit && creationMode === 'template' && props.templates.length
          "
          class="section-field"
        >
          <span>{{ t("sections.form.templateLabel") }}</span>
          <select
            :value="selectedTemplateKey"
            :disabled="busy"
            @change="applyTemplate(($event.target as HTMLSelectElement).value)"
          >
            <option
              v-for="tpl in props.templates"
              :key="tpl.key"
              :value="tpl.key"
            >
              {{ tpl.name }}
            </option>
          </select>
          <small
            v-if="selectedTemplate?.description"
            class="section-field-hint"
          >
            {{ selectedTemplate.description }}
          </small>
        </label>

        <div v-if="!isEdit && creationMode === 'custom'" class="section-field">
          <span>{{ t("sections.form.engineLabel") }}</span>
          <div class="engine-card-grid" role="radiogroup">
            <button
              v-for="opt in ENGINE_OPTIONS"
              :key="opt.value"
              type="button"
              class="engine-card"
              :class="{ selected: engine === opt.value }"
              :data-engine="opt.value"
              :aria-pressed="engine === opt.value"
              :disabled="busy"
              @click="applyEngineDefaults(opt.value)"
            >
              <span class="engine-card-head">
                <NavIcon :name="opt.icon" />
                <strong>{{ t(`sections.engines.${opt.value}`) }}</strong>
              </span>
              <small>{{ t(`sections.engineDescriptions.${opt.value}`) }}</small>
            </button>
          </div>
        </div>

        <div v-else-if="isEdit" class="section-readonly-engine">
          <span>{{ t("sections.form.engineLabel") }}</span>
          <strong>{{ t(`sections.engines.${engine}`) }}</strong>
          <small>{{ t("sections.form.engineLockedHint") }}</small>
        </div>

        <label class="section-field">
          <span>{{ t("sections.form.nameLabel") }}</span>
          <input
            v-model="name"
            type="text"
            required
            maxlength="120"
            :disabled="busy"
            :placeholder="t('sections.form.namePlaceholder')"
          />
        </label>

        <!-- Primary type-specific setting -->
        <div v-if="engine === 'balance_accounts'" class="section-field">
          <span>{{ t("sections.form.bucketLabel") }}</span>
          <div class="bucket-card-grid">
            <button
              type="button"
              class="bucket-card"
              :class="{ selected: patrimonyBucket === 'liquid' }"
              :aria-pressed="patrimonyBucket === 'liquid'"
              :disabled="busy"
              @click="patrimonyBucket = 'liquid'"
            >
              <strong>{{ t("sections.buckets.liquid") }}</strong>
              <small>{{ t("sections.bucketHints.liquid") }}</small>
            </button>
            <button
              type="button"
              class="bucket-card"
              :class="{ selected: patrimonyBucket === 'invested' }"
              :aria-pressed="patrimonyBucket === 'invested'"
              :disabled="busy"
              @click="patrimonyBucket = 'invested'"
            >
              <strong>{{ t("sections.buckets.invested") }}</strong>
              <small>{{ t("sections.bucketHints.invested") }}</small>
            </button>
          </div>
          <small class="section-field-hint">{{
            t("sections.form.bucketHelp")
          }}</small>
        </div>

        <div v-else-if="engine === 'traded_portfolio'" class="section-field">
          <span>{{ t("sections.form.allowedKindsLabel") }}</span>
          <div class="kind-checkbox-grid">
            <label
              v-for="kind in ALL_INSTRUMENT_KINDS"
              :key="kind"
              class="kind-pill"
              :class="{ selected: allowedInstrumentKinds.includes(kind) }"
            >
              <input
                type="checkbox"
                :value="kind"
                :checked="allowedInstrumentKinds.includes(kind)"
                :disabled="busy"
                @change="toggleInstrumentKind(kind)"
              />
              <span>{{ t(`sections.instrumentKinds.${kind}`) }}</span>
            </label>
          </div>
        </div>

        <label v-else class="section-field">
          <span>{{ t("sections.form.defaultTaxRateLabel") }}</span>
          <input
            v-model="defaultTaxRate"
            type="number"
            min="0"
            max="100"
            step="0.01"
            :disabled="busy"
            :placeholder="t('sections.form.defaultTaxRatePlaceholder')"
          />
        </label>

        <div class="section-appearance-box">
          <div class="section-field">
            <span>{{ t("sections.form.colorLabel") }}</span>
            <div class="color-picker-row">
              <button
                type="button"
                class="color-auto-btn"
                :class="{ selected: color === '' }"
                :aria-pressed="color === ''"
                :disabled="busy"
                @click="color = ''"
              >
                {{ t("sections.form.colorAuto") }}
              </button>
              <button
                v-for="swatch in COLOR_OPTIONS"
                :key="swatch.value"
                type="button"
                class="color-swatch"
                :class="{ selected: color === swatch.value }"
                :style="{ background: swatch.value }"
                :aria-label="
                  t('sections.form.colorChoiceAria', {
                    color: t(`sections.form.colors.${swatch.key}`),
                  })
                "
                :aria-pressed="color === swatch.value"
                :disabled="busy"
                @click="color = swatch.value"
              />
            </div>
          </div>

          <div class="section-field">
            <span>{{ t("sections.form.iconLabel") }}</span>
            <div class="icon-picker-row">
              <button
                type="button"
                class="icon-choice icon-choice-auto"
                :class="{ selected: icon === '' }"
                :aria-pressed="icon === ''"
                :disabled="busy"
                @click="icon = ''"
              >
                {{ t("sections.form.iconAuto") }}
              </button>
              <button
                v-for="option in ICON_OPTIONS"
                :key="option"
                type="button"
                class="icon-choice"
                :class="{ selected: icon === option }"
                :aria-label="
                  t('sections.form.iconChoiceAria', {
                    icon: t(`sections.form.icons.${option}`),
                  })
                "
                :aria-pressed="icon === option"
                :disabled="busy"
                @click="icon = option"
              >
                <NavIcon :name="option" />
              </button>
            </div>
          </div>
        </div>

        <label class="section-checkbox section-overview-toggle">
          <input v-model="includeInNetWorth" type="checkbox" :disabled="busy" />
          <span>{{ t("sections.form.includeInNetWorth") }}</span>
        </label>

        <!-- Progressive disclosure: Advanced options -->
        <div class="section-advanced">
          <button
            type="button"
            class="section-advanced-trigger"
            :aria-expanded="advancedOpen"
            @click="advancedOpen = !advancedOpen"
          >
            <span class="section-advanced-copy">
              <strong>{{ t("sections.form.advancedToggle") }}</strong>
              <small>{{ t("sections.form.advancedHint") }}</small>
            </span>
            <svg
              class="section-advanced-chevron"
              :class="{ open: advancedOpen }"
              viewBox="0 0 20 20"
              aria-hidden="true"
            >
              <path d="m6 8 4 4 4-4" />
            </svg>
          </button>

          <div v-show="advancedOpen" class="section-advanced-body">
            <label class="section-field">
              <span>{{ t("sections.form.slugLabel") }}</span>
              <input
                v-model="slug"
                type="text"
                maxlength="80"
                :disabled="busy"
                :placeholder="t('sections.form.slugPlaceholder')"
              />
              <small class="section-field-hint">{{
                t("sections.form.slugPreview", { slug: slugPreview })
              }}</small>
            </label>

            <template v-if="engine === 'balance_accounts'">
              <div class="section-grid-2">
                <label class="section-field">
                  <span>{{ t("sections.form.terminologyLabel") }}</span>
                  <select v-model="balancePreset" :disabled="busy">
                    <option
                      v-for="preset in BALANCE_PRESETS"
                      :key="preset"
                      :value="preset"
                    >
                      {{ t(`sections.presets.balance_accounts.${preset}`) }}
                    </option>
                  </select>
                </label>
                <label class="section-field">
                  <span>{{ t("sections.form.defaultSubtypeLabel") }}</span>
                  <input
                    v-model="defaultSubtype"
                    type="text"
                    maxlength="80"
                    :disabled="busy"
                    :placeholder="t('sections.form.defaultSubtypePlaceholder')"
                  />
                </label>
              </div>
              <label class="section-checkbox">
                <input
                  v-model="allowContributions"
                  type="checkbox"
                  :disabled="busy"
                />
                <span>{{ t("sections.form.allowContributions") }}</span>
              </label>
            </template>

            <template v-else-if="engine === 'traded_portfolio'">
              <div class="feature-checkbox-grid">
                <label class="section-checkbox">
                  <input
                    v-model="enableTransfers"
                    type="checkbox"
                    :disabled="busy"
                  />
                  <span>{{ t("sections.form.enableTransfers") }}</span>
                </label>
                <label class="section-checkbox">
                  <input
                    v-model="enableSplits"
                    type="checkbox"
                    :disabled="busy"
                  />
                  <span>{{ t("sections.form.enableSplits") }}</span>
                </label>
                <label class="section-checkbox">
                  <input
                    v-model="enableSavebacks"
                    type="checkbox"
                    :disabled="busy"
                  />
                  <span>{{ t("sections.form.enableSavebacks") }}</span>
                </label>
                <label class="section-checkbox">
                  <input
                    v-model="enableCandlesticks"
                    type="checkbox"
                    :disabled="busy"
                  />
                  <span>{{ t("sections.form.enableCandlesticks") }}</span>
                </label>
              </div>

              <label
                v-if="enableSavebacks"
                class="section-checkbox section-suboption"
              >
                <input
                  v-model="excludeSavebacks"
                  type="checkbox"
                  name="exclude-savebacks"
                  :disabled="busy"
                />
                <span>
                  <strong>{{ t("sections.form.excludeSavebacks") }}</strong>
                  <small>{{ t("sections.form.excludeSavebacksHint") }}</small>
                </span>
              </label>
            </template>

            <template v-else>
              <label class="section-field">
                <span>{{ t("sections.form.terminologyLabel") }}</span>
                <select v-model="cashflowPreset" :disabled="busy">
                  <option
                    v-for="preset in CASHFLOW_PRESETS"
                    :key="preset"
                    :value="preset"
                  >
                    {{ t(`sections.presets.cashflow_projects.${preset}`) }}
                  </option>
                </select>
              </label>
            </template>
          </div>
        </div>

        <p v-if="error" class="section-form-error" role="alert">{{ error }}</p>

        <footer class="section-dialog-footer">
          <button
            type="button"
            class="btn-secondary"
            :disabled="busy"
            @click="emit('close')"
          >
            {{ t("common.cancel") }}
          </button>
          <button type="submit" class="btn-primary" :disabled="busy">
            {{
              busy
                ? t("common.saving")
                : isEdit
                  ? t("sections.form.saveSubmit")
                  : t("sections.form.createSubmit")
            }}
          </button>
        </footer>
      </form>
    </div>
  </div>
</template>

<style scoped>
.section-dialog-backdrop {
  position: fixed;
  inset: 0;
  z-index: 120;
  display: grid;
  place-items: center;
  padding: 20px;
  background: rgba(5, 10, 7, 0.5);
  backdrop-filter: blur(6px);
}
.section-dialog {
  width: min(620px, 100%);
  max-height: calc(100dvh - 40px);
  overflow-y: auto;
  padding: 24px;
  border: 1px solid var(--fz-line);
  border-radius: 16px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  box-shadow: 0 24px 72px rgba(0, 0, 0, 0.28);
}
.section-dialog-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 18px;
}
.section-dialog-header h4 {
  margin: 0;
  font-size: 18px;
  font-weight: 680;
  letter-spacing: -0.025em;
}
.section-dialog-close {
  width: 32px;
  height: 32px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--fz-muted);
  font-size: 22px;
  cursor: pointer;
}
.section-dialog-close:hover {
  color: var(--fz-ink);
  background: var(--fz-surface-soft);
}
.section-form {
  display: grid;
  gap: 15px;
}
.section-mode-toggle {
  display: inline-grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
  padding: 4px;
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: var(--fz-surface-soft);
}
.section-mode-toggle button {
  min-height: 34px;
  padding: 0 12px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--fz-muted);
  font: inherit;
  font-size: 12.5px;
  font-weight: 620;
  cursor: pointer;
  transition:
    background-color 0.14s ease,
    color 0.14s ease;
}
.section-mode-toggle button.active {
  background: var(--fz-surface);
  color: var(--fz-ink);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
}
.section-grid-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  align-items: start;
}
.section-field {
  display: grid;
  gap: 6px;
}
.section-field > span {
  font-size: 12px;
  font-weight: 650;
  color: var(--fz-muted);
}
.section-field input:not([type="checkbox"]):not([type="radio"]),
.section-field select {
  width: 100%;
  min-height: 38px;
  padding: 8px 10px;
  border: 1px solid var(--fz-line);
  border-radius: 9px;
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
  font: inherit;
  font-size: 13px;
}
.section-field-hint {
  font-size: 11.5px;
  color: var(--fz-muted);
  line-height: 1.4;
}
.engine-card-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}
.engine-card {
  padding: 11px 12px;
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
  display: grid;
  align-content: start;
  gap: 5px;
  text-align: left;
  font: inherit;
  cursor: pointer;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease;
}
.engine-card:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--fz-ink) 24%, var(--fz-line));
}
.engine-card.selected {
  border-color: var(--fz-accent);
  background: color-mix(in srgb, var(--fz-accent) 10%, var(--fz-surface));
}
.engine-card-head {
  display: flex;
  align-items: center;
  gap: 7px;
  color: var(--fz-ink);
}
.engine-card.selected .engine-card-head {
  color: var(--fz-accent);
}
.engine-card-head strong {
  font-size: 12.5px;
  font-weight: 680;
  color: var(--fz-ink);
}
.engine-card small {
  font-size: 11px;
  color: var(--fz-muted);
  line-height: 1.35;
}
.bucket-card-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
.bucket-card {
  padding: 10px 12px;
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
  display: grid;
  gap: 2px;
  text-align: left;
  font: inherit;
  cursor: pointer;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease;
}
.bucket-card:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--fz-ink) 24%, var(--fz-line));
}
.bucket-card.selected {
  border-color: var(--fz-accent);
  background: color-mix(in srgb, var(--fz-accent) 10%, var(--fz-surface));
}
.bucket-card strong {
  font-size: 13px;
  font-weight: 660;
}
.bucket-card small {
  font-size: 11.5px;
  color: var(--fz-muted);
}
.section-readonly-engine {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid var(--fz-line);
  border-radius: 9px;
  background: var(--fz-surface-soft);
  font-size: 12.5px;
}
.section-readonly-engine span,
.section-readonly-engine small {
  color: var(--fz-muted);
}
.section-appearance-box {
  display: grid;
  gap: 12px;
  padding: 12px 14px;
  border: 1px solid var(--fz-line);
  border-radius: 11px;
  background: color-mix(in srgb, var(--fz-surface-soft) 45%, var(--fz-surface));
}
.color-picker-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
}
.icon-picker-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
}
.color-auto-btn,
.icon-choice {
  height: 30px;
  padding: 0 9px;
  border: 1px solid var(--fz-line);
  border-radius: 8px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  font: inherit;
  font-size: 11.5px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease,
    color 0.14s ease;
}
.icon-choice:not(.icon-choice-auto) {
  width: 30px;
  padding: 0;
}
.color-auto-btn.selected,
.icon-choice.selected {
  border-color: var(--fz-accent);
  background: var(--fz-accent-soft);
  color: var(--fz-accent);
  font-weight: 700;
}
.color-swatch {
  width: 22px;
  height: 22px;
  border: 2px solid transparent;
  border-radius: 50%;
  cursor: pointer;
  padding: 0;
  transition: transform 0.14s ease;
}
.color-swatch:hover:not(:disabled) {
  transform: scale(1.1);
}
.color-swatch.selected {
  border-color: var(--fz-ink);
  box-shadow: 0 0 0 2px var(--fz-surface) inset;
}
.section-form input[type="checkbox"] {
  width: 15px;
  height: 15px;
  min-height: 0;
  margin: 0;
  padding: 0;
  flex: 0 0 auto;
  accent-color: var(--fz-accent);
  cursor: pointer;
}
.section-checkbox {
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 13px;
  color: var(--fz-ink);
  cursor: pointer;
}
.section-overview-toggle {
  padding: 11px 14px;
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: var(--fz-surface);
  font-weight: 560;
}
.kind-checkbox-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}
.kind-pill {
  min-height: 36px;
  padding: 6px 10px;
  display: flex;
  align-items: center;
  gap: 8px;
  border: 1px solid var(--fz-line);
  border-radius: 9px;
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
  font-size: 12.5px;
  font-weight: 560;
  cursor: pointer;
  transition:
    border-color 0.14s ease,
    background-color 0.14s ease;
}
.kind-pill:hover {
  border-color: color-mix(in srgb, var(--fz-ink) 22%, var(--fz-line));
}
.kind-pill.selected {
  border-color: color-mix(in srgb, var(--fz-accent) 55%, var(--fz-line));
  background: color-mix(in srgb, var(--fz-accent) 10%, var(--fz-surface));
  font-weight: 640;
}
.section-advanced {
  border: 1px solid var(--fz-line);
  border-radius: 11px;
  overflow: hidden;
}
.section-advanced-trigger {
  width: 100%;
  padding: 11px 14px;
  border: 0;
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  text-align: left;
  font: inherit;
  cursor: pointer;
}
.section-advanced-copy {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 6px 10px;
}
.section-advanced-copy strong {
  font-size: 12.5px;
  font-weight: 660;
}
.section-advanced-copy small {
  font-size: 11.5px;
  color: var(--fz-muted);
}
.section-advanced-chevron {
  width: 16px;
  height: 16px;
  flex: 0 0 auto;
  fill: none;
  stroke: var(--fz-muted);
  stroke-width: 1.9;
  stroke-linecap: round;
  stroke-linejoin: round;
  transition: transform 0.18s ease;
}
.section-advanced-chevron.open {
  transform: rotate(180deg);
}
.section-advanced-body {
  padding: 14px;
  border-top: 1px solid var(--fz-line);
  display: grid;
  gap: 12px;
  background: var(--fz-surface);
}
.section-suboption {
  align-items: flex-start;
  padding: 10px 12px;
  border: 1px solid var(--fz-line);
  border-left: 3px solid var(--fz-accent);
  border-radius: 9px;
  background: var(--fz-surface-soft);
}
.section-suboption input {
  margin-top: 2px;
}
.section-suboption span {
  display: grid;
  gap: 2px;
}
.section-suboption strong {
  font-size: 12.5px;
  font-weight: 620;
  color: var(--fz-ink);
}
.section-suboption small {
  font-size: 11.5px;
  color: var(--fz-muted);
  line-height: 1.4;
}
.feature-checkbox-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 14px;
}
.section-form-error {
  margin: 0;
  padding: 10px 12px;
  border-left: 3px solid var(--fz-negative);
  background: color-mix(in srgb, var(--fz-negative) 8%, var(--fz-surface));
  color: var(--fz-negative);
  font-size: 12.5px;
}
.section-dialog-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 6px;
}
.btn-secondary,
.btn-primary {
  min-height: 38px;
  padding: 0 15px;
  border-radius: 8px;
  font: inherit;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
}
.btn-secondary {
  border: 1px solid var(--fz-line);
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
}
.btn-primary {
  border: 0;
  background: var(--fz-accent);
  color: var(--fz-surface);
}
.btn-secondary:disabled,
.btn-primary:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
@media (max-width: 600px) {
  .section-grid-2,
  .engine-card-grid,
  .bucket-card-grid,
  .feature-checkbox-grid {
    grid-template-columns: 1fr;
  }
  .kind-checkbox-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
