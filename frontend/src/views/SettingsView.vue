<script setup lang="ts">
import {
  computed,
  defineComponent,
  h,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import { useI18n } from "vue-i18n";
import { api, json } from "../api/client";
import type { ImporterCatalogItem, SummarySourceKey } from "../types/api";
import AdminUsersPanel from "../components/settings/AdminUsersPanel.vue";
import SettingsWorkspacePanel from "../components/settings/SettingsWorkspacePanel.vue";
import { workspaceMessages } from "../i18n/workspaceMessages";
import SettingsVersionPanel from "../components/settings/SettingsVersionPanel.vue";
import SettingsAccountPanel from "../components/settings/SettingsAccountPanel.vue";
import SettingsImporterDocument from "../components/settings/SettingsImporterDocument.vue";
import SettingsImporterGuide from "../components/settings/SettingsImporterGuide.vue";
import SettingsInstallationPreferencesPanel from "../components/settings/SettingsInstallationPreferencesPanel.vue";
import SettingsLanguagePanel from "../components/settings/SettingsLanguagePanel.vue";
import SettingsPortfolioSourcesPanel from "../components/settings/SettingsPortfolioSourcesPanel.vue";
import SettingsSectionsPanel from "../components/settings/SettingsSectionsPanel.vue";
import SettingsSummarySourcesPanel from "../components/settings/SettingsSummarySourcesPanel.vue";
import { useSessionStore } from "../stores/session";
import { useLocalePreference, registerMessages } from "../i18n";
import { overviewSourcesMessages } from "../i18n/overviewSourcesMessages";
import { sectionsMessages } from "../i18n/sectionsMessages";
import { settingsMessages } from "../i18n/settingsMessages";
import { versionMessages } from "../i18n/versionMessages";

registerMessages(settingsMessages);
registerMessages(sectionsMessages);
registerMessages(overviewSourcesMessages);
registerMessages(versionMessages);
registerMessages(workspaceMessages);

const props = defineProps<{
  initialArea?:
    | "importers"
    | "sections"
    | "interface"
    | "account"
    | "workspace"
    | "administration"
    | "version";
  initialTab?: string;
}>();
const emit = defineEmits<{ close: [] }>();
const settingsPanelPlaceholder = defineComponent({
  name: "SettingsPanelPlaceholder",
  emits: [
    "update",
    "save",
    "save-sections",
    "reset-sections",
    "reset",
    "save-language",
    "save-installation-language",
    "save-starter-kit",
    "save-identity",
    "save-password",
  ],
  setup() {
    return () => h("span", { "aria-hidden": "true" });
  },
});
const session = useSessionStore();
const { t } = useI18n();
const { locale, supportedLocales } = useLocalePreference();
const canManageAccount = computed(() =>
  Boolean(session.user && session.user.role !== "demo"),
);
const canAdminister = computed(() => session.user?.role === "admin");
const settingsAreas = computed(() =>
  (
    [
      { key: "importers", label: t("settings.importers"), visible: true },
      { key: "sections", label: t("settings.sections"), visible: true },
      { key: "interface", label: t("settings.interface"), visible: true },
      {
        key: "account",
        label: t("settings.account"),
        visible: canManageAccount.value,
      },
      {
        key: "workspace",
        label: t("workspace.title"),
        visible: canManageAccount.value,
      },
      {
        key: "administration",
        label: t("settings.administration"),
        visible: canAdminister.value,
      },
      {
        key: "version",
        label: t("version.title"),
        visible: canAdminister.value,
      },
    ] as const
  ).filter((area) => area.visible),
);
const activeSection = ref<(typeof settingsAreas.value)[number]["key"]>(
  props.initialArea ?? "importers",
);
const content = ref<HTMLElement>();
type SectionsSubTab = "manage" | "summary" | "portfolio" | "crowdfunding";
function normalizeSectionsTab(tab?: string): SectionsSubTab {
  if (tab === "summary") return "summary";
  if (tab === "portfolio") return "portfolio";
  if (tab === "crowdfunding" || tab === "installation") return "crowdfunding";
  return "manage";
}
const activeProductSection = ref<SectionsSubTab>(
  normalizeSectionsTab(props.initialTab),
);

watch(
  [() => props.initialArea, () => props.initialTab],
  ([area, tab]) => {
    if (area && settingsAreas.value.some((item) => item.key === area)) {
      activeSection.value = area;
    }
    if (tab) {
      activeProductSection.value = normalizeSectionsTab(tab);
    } else if (area === "sections") {
      activeProductSection.value = "manage";
    }
  },
  { immediate: true },
);
const IMPORTER_GUIDE_SLUG = "__guide__";
const importers = ref<ImporterCatalogItem[]>([]);
const selectedSlug = ref("");
const loading = ref(true);
const error = ref("");
const closeButton = ref<HTMLButtonElement>();
const showingImporterGuide = computed(
  () =>
    selectedSlug.value === IMPORTER_GUIDE_SLUG ||
    (!loading.value && importers.value.length === 0),
);
const selectedImporter = computed(() =>
  showingImporterGuide.value
    ? null
    : (importers.value.find((item) => item.slug === selectedSlug.value) ??
      importers.value[0] ??
      null),
);
const importerGroups = computed(() => {
  const preferredOrder = ["fund_orders", "stock_orders", "crypto_orders"];
  const grouped = new Map<string, ImporterCatalogItem[]>();
  for (const importer of importers.value) {
    const group = grouped.get(importer.target_label) ?? [];
    group.push(importer);
    grouped.set(importer.target_label, group);
  }
  return [...grouped.entries()]
    .map(([label, items]) => ({ label, items, target: items[0]?.target ?? "" }))
    .sort((left, right) => {
      const leftIndex = preferredOrder.indexOf(left.target);
      const rightIndex = preferredOrder.indexOf(right.target);
      if (leftIndex === -1 && rightIndex === -1)
        return left.label.localeCompare(right.label);
      if (leftIndex === -1) return 1;
      if (rightIndex === -1) return -1;
      return leftIndex - rightIndex;
    });
});
const activeImporterLabel = computed(() =>
  importers.value.length === 1
    ? t("settings.importerActive")
    : t("settings.importersActive", { count: importers.value.length }),
);
const activeSettingsPanel = computed(() => {
  if (activeSection.value === "sections") {
    if (activeProductSection.value === "manage") return SettingsSectionsPanel;
    if (activeProductSection.value === "summary")
      return SettingsSummarySourcesPanel;
    if (activeProductSection.value === "portfolio")
      return SettingsPortfolioSourcesPanel;
    return SettingsInstallationPreferencesPanel;
  }
  if (activeSection.value === "workspace" && canManageAccount.value)
    return SettingsWorkspacePanel;
  if (activeSection.value === "interface") return SettingsLanguagePanel;
  if (activeSection.value === "account") return SettingsAccountPanel;
  if (activeSection.value === "version" && canAdminister.value)
    return SettingsVersionPanel;
  return null;
});
const activeSettingsPanelProps = computed(() => {
  if (activeSettingsPanel.value === SettingsSummarySourcesPanel) {
    return {
      summarySources: summarySources.value,
      summarySourceKeys,
      sections: session.activeSections,
      includedSectionIds: session.user?.overview_section_ids ?? [],
      includeManualAssets:
        session.user?.overview_include_manual_assets ?? false,
      preferenceScope:
        session.user?.overview_preference_scope ?? "workspace_default",
      scopeLabel: summaryScopeLabel.value,
      canManage: canManageAccount.value,
      busy: summarySourcesBusy.value,
      error: summarySourcesError.value,
      success: summarySourcesSuccess.value,
    };
  }
  if (activeSettingsPanel.value === SettingsPortfolioSourcesPanel) {
    return {
      sections: session.activeSections,
      includedSectionIds: session.user?.portfolio_section_ids ?? [],
      includeManualAssets:
        session.user?.portfolio_include_manual_assets ?? true,
      scope: session.user?.portfolio_preference_scope ?? "workspace_default",
      canManage: canManageAccount.value,
      busy: portfolioSourcesBusy.value,
      error: portfolioSourcesError.value,
      success: portfolioSourcesSuccess.value,
    };
  }
  if (activeSettingsPanel.value === SettingsLanguagePanel) {
    return {
      effectiveLanguage: effectiveLanguage.value,
      effectiveLanguageName: effectiveLanguageName.value,
      effectiveLanguageFlag: effectiveLanguageFlag.value,
      preferredLanguage: session.user?.preferred_language ?? null,
      canManage: canManageAccount.value,
      canAdminister: canAdminister.value,
      languageBusy: languageBusy.value,
      languageError: languageError.value,
      languageSuccess: languageSuccess.value,
      installationLanguage: sessionDefaultLanguage.value,
      supportedLocales,
      installationBusy: installationLanguageBusy.value,
      installationError: installationLanguageError.value,
      installationSuccess: installationLanguageSuccess.value,
    };
  }
  if (activeSettingsPanel.value === SettingsInstallationPreferencesPanel) {
    return {
      mode: "crowdfunding" as const,
      canAdminister: canAdminister.value,
      defaultStarterKit: session.user?.default_starter_kit ?? "classic",
      starterKitBusy: starterKitBusy.value,
      starterKitError: starterKitError.value,
      starterKitSuccess: starterKitSuccess.value,
    };
  }
  if (activeSettingsPanel.value === SettingsAccountPanel) {
    return {
      initialDisplayName: session.user?.display_name ?? "",
      initialEmail: session.user?.email ?? "",
      roleLabel: accountRoleLabel.value,
      identityBusy: identityBusy.value,
      identityError: identityError.value,
      identitySuccess: identitySuccess.value,
      passwordBusy: passwordBusy.value,
      passwordError: passwordError.value,
      passwordSuccess: passwordSuccess.value,
    };
  }
  return {};
});
const accountRoleLabel = computed(() =>
  session.user?.role === "admin"
    ? t("settings.administrator")
    : t("settings.user"),
);
const identityBusy = ref(false);
const identityError = ref("");
const identitySuccess = ref("");
const passwordBusy = ref(false);
const passwordError = ref("");
const passwordSuccess = ref("");
const languageBusy = ref(false);
const languageError = ref("");
const languageSuccess = ref("");
const installationLanguageBusy = ref(false);
const installationLanguageError = ref("");
const installationLanguageSuccess = ref("");
const starterKitBusy = ref(false);
const starterKitError = ref("");
const starterKitSuccess = ref("");
const summarySources = ref<SummarySourceKey[]>([]);
const summarySourcesBusy = ref(false);
const summarySourcesError = ref("");
const summarySourcesSuccess = ref("");
const portfolioSourcesBusy = ref(false);
const portfolioSourcesError = ref("");
const portfolioSourcesSuccess = ref("");
const summarySourceKeys: SummarySourceKey[] = [
  "savings",
  "manual_investments",
  "funds",
  "stocks",
  "crypto",
  "crowdfunding",
  "manual_assets",
];
const summaryScopeLabel = computed(() =>
  session.user?.summary_sources_scope === "personal"
    ? t("settings.summarySourcesScopePersonal")
    : t("settings.summarySourcesScopeInstallation"),
);
let previousBodyOverflow = "";

const sessionDefaultLanguage = computed(
  () =>
    (
      session.user as typeof session.user & {
        default_language?: "es-ES" | "en";
      }
    )?.default_language,
);
const effectiveLanguage = computed(
  () => session.user?.language ?? locale.value,
);
const effectiveLanguageName = computed(() =>
  effectiveLanguage.value === "en"
    ? t("locales.english")
    : t("locales.spanish"),
);
const effectiveLanguageFlag = computed(() =>
  effectiveLanguage.value === "en" ? "🇬🇧" : "🇪🇸",
);

watch([activeSection, activeProductSection, selectedSlug], () => {
  if (content.value) content.value.scrollTop = 0;
});

watch(importers, (items) => {
  if (selectedSlug.value === IMPORTER_GUIDE_SLUG) return;
  if (!items.some((item) => item.slug === selectedSlug.value)) {
    selectedSlug.value = items[0]?.slug ?? "";
  }
});
watch(
  () => [session.user?.active_workspace_id, session.user?.summary_sources],
  () => {
    const next = (session.user?.summary_sources ??
      session.user?.default_summary_sources ?? [
        "savings",
        "manual_investments",
        "crowdfunding",
      ]) as SummarySourceKey[];
    summarySources.value = summarySourceKeys.filter((key) =>
      next.includes(key),
    );
  },
  { deep: true, immediate: true },
);

async function load() {
  loading.value = true;
  error.value = "";
  try {
    importers.value = await api<ImporterCatalogItem[]>("/importers");
  } catch (reason) {
    error.value =
      reason instanceof Error ? reason.message : t("settings.catalogLoadError");
  } finally {
    loading.value = false;
  }
}

async function saveIdentity(payload: {
  displayName: string;
  email: string;
  password: string;
}) {
  identityError.value = "";
  identitySuccess.value = "";
  identityBusy.value = true;
  try {
    await session.updateAccount(
      payload.displayName,
      payload.email,
      payload.password,
    );
    identitySuccess.value = t("settings.profileUpdated");
  } catch (reason) {
    identityError.value =
      reason instanceof Error
        ? reason.message
        : t("settings.profileUpdateError");
  } finally {
    identityBusy.value = false;
  }
}

async function savePassword(payload: {
  currentPassword: string;
  newPassword: string;
  confirmation: string;
}) {
  passwordError.value = "";
  passwordSuccess.value = "";
  if (payload.newPassword !== payload.confirmation) {
    passwordError.value = t("settings.passwordMismatch");
    return;
  }
  passwordBusy.value = true;
  try {
    await session.changePassword(
      payload.currentPassword,
      payload.newPassword,
      payload.confirmation,
    );
    passwordSuccess.value = t("settings.passwordUpdated");
  } catch (reason) {
    passwordError.value =
      reason instanceof Error
        ? reason.message
        : t("settings.passwordUpdateError");
  } finally {
    passwordBusy.value = false;
  }
}

async function saveInstallationLanguage(language: "es-ES" | "en") {
  if (!canAdminister.value || installationLanguageBusy.value) return;
  installationLanguageError.value = "";
  installationLanguageSuccess.value = "";
  installationLanguageBusy.value = true;
  try {
    const result = await api<{
      default_language: "es-ES" | "en";
      language: "es-ES" | "en";
    }>(
      "/installation/preferences",
      json("PATCH", { default_language: language }),
    );
    if (session.user) {
      Object.assign(session.user, {
        default_language: result.default_language,
      });
      if (session.user.preferred_language === null) {
        session.user.language = result.language;
        locale.value = result.language;
      }
    }
    installationLanguageSuccess.value = t("settings.installationLanguageSaved");
  } catch (reason) {
    installationLanguageError.value =
      reason instanceof Error
        ? reason.message
        : t("settings.installationLanguageError");
  } finally {
    installationLanguageBusy.value = false;
  }
}

async function saveStarterKit(starterKit: string) {
  if (!canAdminister.value || starterKitBusy.value) return;
  starterKitError.value = "";
  starterKitSuccess.value = "";
  starterKitBusy.value = true;
  try {
    const result = await api<{
      default_starter_kit: string;
      default_crowdfunding_tax_rate: number;
      default_language: "es-ES" | "en";
      language: "es-ES" | "en";
    }>(
      "/installation/preferences",
      json("PATCH", {
        default_starter_kit: starterKit,
      }),
    );
    if (session.user) {
      session.user.default_starter_kit = result.default_starter_kit;
    }
    starterKitSuccess.value = t("settings.starterKitSaved");
  } catch (reason) {
    starterKitError.value =
      reason instanceof Error ? reason.message : t("settings.starterKitError");
  } finally {
    starterKitBusy.value = false;
  }
}

async function saveLanguage(value: "es-ES" | "en" | "") {
  if (languageBusy.value || !canManageAccount.value) return;
  languageBusy.value = true;
  languageError.value = "";
  languageSuccess.value = "";
  try {
    await session.updateLanguage(value || null);
    languageSuccess.value = t("settings.languageSaved");
  } catch (reason) {
    languageError.value =
      reason instanceof Error ? reason.message : t("settings.languageError");
  } finally {
    languageBusy.value = false;
  }
}

async function saveSummarySources(nextSources = summarySources.value) {
  if (summarySourcesBusy.value || !canManageAccount.value) return;
  summarySourcesBusy.value = true;
  summarySourcesError.value = "";
  summarySourcesSuccess.value = "";
  try {
    await session.updateSummarySources(nextSources);
    summarySourcesSuccess.value = t("settings.summarySourcesSaved");
  } catch (reason) {
    summarySourcesError.value =
      reason instanceof Error
        ? reason.message
        : t("settings.summarySourcesError");
  } finally {
    summarySourcesBusy.value = false;
  }
}

async function saveOverviewSections(
  sectionIds: string[],
  includeManualAssets: boolean,
) {
  if (summarySourcesBusy.value || !canManageAccount.value) return;
  summarySourcesBusy.value = true;
  summarySourcesError.value = "";
  summarySourcesSuccess.value = "";
  try {
    await session.updateOverviewPreferences(sectionIds, includeManualAssets);
    summarySourcesSuccess.value = t("settings.summarySourcesSaved");
  } catch (reason) {
    summarySourcesError.value =
      reason instanceof Error
        ? reason.message
        : t("settings.summarySourcesError");
  } finally {
    summarySourcesBusy.value = false;
  }
}

async function resetOverviewSections() {
  if (summarySourcesBusy.value || !canManageAccount.value) return;
  summarySourcesBusy.value = true;
  summarySourcesError.value = "";
  summarySourcesSuccess.value = "";
  try {
    await session.updateOverviewPreferences(null);
    summarySourcesSuccess.value = t("settings.summarySectionsResetSaved");
  } catch (reason) {
    summarySourcesError.value =
      reason instanceof Error
        ? reason.message
        : t("settings.summarySourcesError");
  } finally {
    summarySourcesBusy.value = false;
  }
}

async function savePortfolioSections(
  sectionIds: string[],
  includeManualAssets: boolean,
) {
  if (portfolioSourcesBusy.value || !canManageAccount.value) return;
  portfolioSourcesBusy.value = true;
  portfolioSourcesError.value = "";
  portfolioSourcesSuccess.value = "";
  try {
    await session.updatePortfolioPreferences(sectionIds, includeManualAssets);
    portfolioSourcesSuccess.value = t("settings.portfolioSourcesSaved");
  } catch (reason) {
    portfolioSourcesError.value =
      reason instanceof Error
        ? reason.message
        : t("settings.portfolioSourcesError");
  } finally {
    portfolioSourcesBusy.value = false;
  }
}

async function resetPortfolioSections() {
  if (portfolioSourcesBusy.value || !canManageAccount.value) return;
  portfolioSourcesBusy.value = true;
  portfolioSourcesError.value = "";
  portfolioSourcesSuccess.value = "";
  try {
    await session.updatePortfolioPreferences(null);
    portfolioSourcesSuccess.value = t("settings.portfolioSourcesResetSaved");
  } catch (reason) {
    portfolioSourcesError.value =
      reason instanceof Error
        ? reason.message
        : t("settings.portfolioSourcesError");
  } finally {
    portfolioSourcesBusy.value = false;
  }
}

function handlePanelSave(
  first: SummarySourceKey[] | string[],
  second?: boolean,
) {
  if (activeSettingsPanel.value === SettingsPortfolioSourcesPanel) {
    void savePortfolioSections(first as string[], Boolean(second));
    return;
  }
  void saveSummarySources(first as SummarySourceKey[]);
}

function updateSummarySources(nextSources: SummarySourceKey[]) {
  summarySources.value = nextSources;
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === "Escape") emit("close");
}

onMounted(async () => {
  previousBodyOverflow = document.body.style.overflow;
  document.body.style.overflow = "hidden";
  window.addEventListener("keydown", onKeydown);
  await Promise.all([load(), nextTick()]);
  closeButton.value?.focus();
});
onBeforeUnmount(() => {
  document.body.style.overflow = previousBodyOverflow;
  window.removeEventListener("keydown", onKeydown);
});
</script>

<template>
  <div class="settings-overlay" @mousedown.self="emit('close')">
    <section
      class="settings-modal"
      role="dialog"
      aria-modal="true"
      aria-labelledby="settings-title"
    >
      <header class="settings-modal-header">
        <h2 id="settings-title">{{ t("settings.title") }}</h2>
        <button
          ref="closeButton"
          type="button"
          :aria-label="t('settings.closeAria')"
          @click="emit('close')"
        >
          ×
        </button>
      </header>

      <div class="settings-layout">
        <nav class="settings-primary" :aria-label="t('settings.areasAria')">
          <button
            v-for="area in settingsAreas"
            :key="area.key"
            type="button"
            :aria-current="activeSection === area.key ? 'page' : undefined"
            :class="{ active: activeSection === area.key }"
            @click="activeSection = area.key"
          >
            {{ area.label }}
          </button>
          <select v-model="activeSection" :aria-label="t('settings.areasAria')">
            <option
              v-for="area in settingsAreas"
              :key="area.key"
              :value="area.key"
            >
              {{ area.label }}
            </option>
          </select>
        </nav>

        <nav
          v-if="activeSection === 'importers'"
          class="settings-secondary importers-secondary"
          :aria-label="t('settings.configuredImportersAria')"
        >
          <select
            v-if="importers.length"
            v-model="selectedSlug"
            :aria-label="t('settings.configuredImportersAria')"
          >
            <optgroup
              v-for="group in importerGroups"
              :key="group.label"
              :label="group.label"
            >
              <option
                v-for="item in group.items"
                :key="item.slug"
                :value="item.slug"
              >
                {{ item.display_name }}
              </option>
            </optgroup>
            <optgroup :label="t('settings.importerGuide.groupLabel')">
              <option :value="IMPORTER_GUIDE_SLUG">
                {{ t("settings.importerGuide.title") }}
              </option>
            </optgroup>
          </select>
          <div v-if="loading" class="importer-nav-loading"><i /><i /><i /></div>
          <div v-else class="importer-groups">
            <section
              v-for="group in importerGroups"
              :key="group.label"
              class="importer-group"
            >
              <header>
                <h3>{{ group.label }}</h3>
              </header>
              <button
                v-for="item in group.items"
                :key="item.slug"
                type="button"
                :class="{ active: selectedImporter?.slug === item.slug }"
                :aria-pressed="selectedImporter?.slug === item.slug"
                @click="selectedSlug = item.slug"
              >
                {{ item.display_name }}
                <svg
                  v-if="selectedImporter?.slug === item.slug"
                  aria-hidden="true"
                  viewBox="0 0 16 16"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.7"
                >
                  <path d="m2 8 4 4 8-8" />
                </svg>
              </button>
            </section>
          </div>
          <footer class="importer-nav-footer">
            <p class="importer-count">{{ activeImporterLabel }}</p>
            <button
              type="button"
              class="importer-guide-trigger"
              :class="{ active: showingImporterGuide }"
              :aria-pressed="showingImporterGuide"
              @click="selectedSlug = IMPORTER_GUIDE_SLUG"
            >
              {{ t("settings.importerGuide.title") }}
              <svg
                v-if="showingImporterGuide"
                aria-hidden="true"
                viewBox="0 0 16 16"
                fill="none"
                stroke="currentColor"
                stroke-width="1.7"
              >
                <path d="m2 8 4 4 8-8" />
              </svg>
            </button>
          </footer>
        </nav>
        <nav
          v-else-if="activeSection === 'sections'"
          class="settings-secondary account-secondary"
          :aria-label="t('settings.sectionsOptionsAria')"
        >
          <button
            type="button"
            :class="{ active: activeProductSection === 'manage' }"
            :aria-current="
              activeProductSection === 'manage' ? 'page' : undefined
            "
            @click="activeProductSection = 'manage'"
          >
            <p>
              <strong>{{ t("settings.sectionsManageTab") }}</strong
              ><small>{{ t("settings.sectionsManageSubtitle") }}</small>
            </p>
          </button>
          <button
            type="button"
            :class="{ active: activeProductSection === 'summary' }"
            :aria-current="
              activeProductSection === 'summary' ? 'page' : undefined
            "
            @click="activeProductSection = 'summary'"
          >
            <p>
              <strong>{{ t("settings.overviewSection") }}</strong
              ><small>{{ t("settings.summarySources") }}</small>
            </p>
          </button>
          <button
            type="button"
            :class="{ active: activeProductSection === 'portfolio' }"
            :aria-current="
              activeProductSection === 'portfolio' ? 'page' : undefined
            "
            @click="activeProductSection = 'portfolio'"
          >
            <p>
              <strong>{{ t("settings.portfolioSection") }}</strong
              ><small>{{ t("settings.portfolioSources") }}</small>
            </p>
          </button>
          <button
            type="button"
            :class="{ active: activeProductSection === 'crowdfunding' }"
            :aria-current="
              activeProductSection === 'crowdfunding' ? 'page' : undefined
            "
            @click="activeProductSection = 'crowdfunding'"
          >
            <p>
              <strong>{{ t("settings.installationSection") }}</strong
              ><small>{{ t("settings.installationDefaultsSubtitle") }}</small>
            </p>
          </button>
        </nav>

        <main ref="content" class="settings-content">
          <KeepAlive :key="session.user?.active_workspace_id ?? undefined">
            <component
              :is="activeSettingsPanel ?? settingsPanelPlaceholder"
              v-bind="activeSettingsPanelProps"
              @update="updateSummarySources"
              @save="handlePanelSave"
              @save-sections="saveOverviewSections"
              @reset-sections="resetOverviewSections"
              @reset="resetPortfolioSections"
              @save-language="saveLanguage"
              @save-installation-language="saveInstallationLanguage"
              @save-starter-kit="saveStarterKit"
              @save-identity="saveIdentity"
              @save-password="savePassword"
            />
          </KeepAlive>
          <div
            v-if="!activeSettingsPanel && activeSection === 'administration'"
            class="administration-document"
          >
            <AdminUsersPanel />
          </div>
          <template v-else-if="activeSection === 'importers'">
            <div
              v-if="loading && !showingImporterGuide"
              class="content-loading"
              :aria-label="t('settings.loadingImportersAria')"
            >
              <i /><i /><i />
            </div>
            <template v-else>
              <article
                v-if="error && !selectedImporter"
                class="settings-error"
                role="alert"
              >
                <div>
                  <strong>{{ t("settings.catalogLoadError") }}</strong>
                  <p>{{ error }}</p>
                </div>
                <button type="button" @click="load">
                  {{ t("common.retry") }}
                </button>
              </article>
              <SettingsImporterGuide v-if="showingImporterGuide" />
              <SettingsImporterDocument
                v-else-if="selectedImporter"
                :selected-importer="selectedImporter"
              />
            </template>
          </template>
        </main>
      </div>
    </section>
  </div>
</template>

<style scoped>
.settings-overlay {
  position: fixed;
  z-index: 100;
  inset: 0;
  display: grid;
  place-items: center;
  background: rgba(5, 10, 7, 0.42);
  backdrop-filter: blur(7px);
}
.settings-modal {
  --gutter: clamp(22px, 3vw, 40px);
  --selected: color-mix(in srgb, var(--fz-accent) 76%, var(--fz-ink));
  width: min(1160px, 100vw - 64px);
  height: min(820px, 100dvh - 64px);
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  border: 1px solid var(--fz-line);
  border-radius: 16px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  overflow: hidden;
  box-shadow: 0 24px 80px #06150d33;
}
.settings-modal-header {
  padding: 22px var(--gutter) 8px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}
h2 {
  margin: 0;
  font-size: 25px;
  letter-spacing: -0.04em;
  font-weight: 680;
}
.settings-modal-header button,
nav button {
  color: var(--fz-muted);
  background: transparent;
  cursor: pointer;
  border: 0;
  padding: 0;
}
.settings-modal-header button {
  font: 26px/1 system-ui;
  width: 36px;
  height: 36px;
  margin-right: -8px;
}
.settings-modal-header button:hover,
nav button:hover {
  color: var(--fz-ink);
}
.settings-layout {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  grid-template-rows: auto minmax(0, 1fr);
}
.settings-primary {
  grid-column: 1/-1;
  display: flex;
  padding: 0 var(--gutter);
  gap: clamp(16px, 2.4vw, 32px);
  border-bottom: 1px solid var(--fz-line);
  overflow-x: auto;
}
.settings-primary button {
  font-size: 13px;
  font-weight: 600;
  min-height: 48px;
  white-space: nowrap;
  border-bottom: 2px solid transparent;
}
.settings-primary button.active {
  border-color: var(--fz-accent);
  color: var(--selected);
}
nav button:focus-visible {
  outline: 2px solid var(--fz-accent);
  outline-offset: -2px;
}
nav select {
  display: none;
}
.settings-secondary {
  width: clamp(230px, 25vw, 300px);
  padding: 30px 22px 22px var(--gutter);
  display: flex;
  flex-direction: column;
  overflow-y: auto;
  border-right: 1px solid var(--fz-line);
  background: color-mix(in srgb, var(--fz-surface-soft) 42%, var(--fz-surface));
}
.importers-secondary {
  padding: 0;
  overflow: hidden;
}
.importer-groups,
.importer-nav-loading {
  flex: 1 1 auto;
  overflow-y: auto;
  padding: 30px 22px 24px var(--gutter);
}
.importer-group + .importer-group {
  margin-top: 24px;
}
.importer-group h3 {
  font-size: 12px;
  margin: 0 0 6px;
  color: var(--fz-muted);
  font-weight: 550;
}
.settings-secondary button {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: 38px;
  padding: 8px 0;
  width: 100%;
  color: var(--fz-ink);
  text-align: left;
  font-size: 13px;
  line-height: 1.5;
  font-weight: 540;
  overflow-wrap: anywhere;
}
.settings-secondary button:hover,
.settings-secondary button.active {
  color: var(--selected);
}
.settings-secondary button.active {
  font-weight: 750;
}
.settings-secondary svg {
  flex: 0 0 16px;
  height: 16px;
}
.settings-secondary p {
  margin: 0;
}
.settings-secondary strong {
  font-weight: inherit;
}
.settings-secondary small {
  display: block;
  font-size: 12px;
  color: var(--fz-muted);
  font-weight: 500;
}
.importer-nav-footer {
  flex: 0 0 auto;
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 18px 22px 20px var(--gutter);
  border-top: 1px solid var(--fz-line);
}
.settings-secondary .importer-count {
  margin: 0;
  color: var(--fz-muted);
  font-size: 12px;
  font-weight: 550;
  line-height: 1.4;
}
.settings-secondary .importer-guide-trigger {
  min-height: 32px;
  padding: 4px 0;
}
.settings-content {
  grid-column: 2;
  min-width: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.settings-primary + .settings-content {
  grid-column: 1/-1;
  width: min(100%, 980px);
  justify-self: center;
}
.settings-error {
  margin: 28px var(--gutter) 0;
  padding-bottom: 20px;
  border-bottom: 1px solid var(--fz-line);
  font-size: 14px;
}
.settings-error p {
  color: var(--fz-muted);
  overflow-wrap: anywhere;
}
.settings-error button {
  cursor: pointer;
  color: var(--selected);
  background: transparent;
  padding: 8px 0;
  border: none;
}
.content-loading {
  padding: var(--gutter);
}
.importer-nav-loading i,
.content-loading i {
  display: block;
  height: 14px;
  margin-bottom: 18px;
  background: var(--fz-surface-soft);
}
.content-loading i:first-child {
  width: 50%;
  height: 28px;
}
@media (prefers-reduced-motion: no-preference) {
  .settings-modal {
    animation: section-in 0.22s ease-out;
  }
  nav button {
    transition:
      color 0.16s ease,
      border-color 0.16s ease;
  }
}
@media (max-width: 850px) {
  .settings-modal {
    --gutter: 18px;
    width: 100vw;
    height: 100dvh;
    border: 0;
    border-radius: 0;
  }
  .settings-modal-header {
    padding-block: 12px 4px;
  }
  h2 {
    font-size: 21px;
  }
  .settings-layout {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: auto auto minmax(0, 1fr);
  }
  .settings-primary,
  .settings-secondary {
    width: auto;
    padding: 8px var(--gutter);
    border: 0;
    background: transparent;
    overflow: visible;
  }
  .settings-primary button,
  .importer-nav-footer,
  .importer-groups,
  .importer-nav-loading {
    display: none;
  }
  nav select {
    display: block;
    width: 100%;
    min-width: 0;
    height: 42px;
    padding: 0 10px;
    font-size: 14px;
    color: var(--fz-ink);
    background: var(--fz-surface);
    border: 1px solid var(--fz-line);
    border-radius: 6px;
  }
  .settings-secondary {
    padding-top: 0;
  }
  .account-secondary {
    flex-direction: row;
    flex-wrap: wrap;
    gap: 16px;
  }
  .account-secondary button {
    width: auto;
    min-height: 40px;
  }
  .account-secondary small {
    display: none;
  }
  .settings-layout .settings-content {
    grid-column: 1;
    grid-row: 3;
    border-top: 1px solid var(--fz-line);
  }
}
</style>
