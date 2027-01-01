<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { api, isWorkspaceContextChangedError } from "../../api/client";
import { useRequestGuard } from "../../composables/useRequestGuard";
import type { SupportedLocale } from "../../i18n";
import type { SectionTemplatesResponse, StarterKitItem } from "../../types/api";

const props = defineProps<{
  mode: "installation" | "crowdfunding";
  canAdminister: boolean;
  supportedLocales?: ReadonlyArray<{ code: SupportedLocale; label: string }>;
  installationLanguage?: SupportedLocale;
  installationBusy?: boolean;
  installationError?: string;
  installationSuccess?: string;
  defaultStarterKit?: string;
  starterKits?: ReadonlyArray<StarterKitItem>;
  starterKitBusy?: boolean;
  starterKitError?: string;
  starterKitSuccess?: string;
}>();

const emit = defineEmits<{
  saveInstallationLanguage: [language: SupportedLocale];
  saveStarterKit: [starterKit: string];
}>();

const { t, locale } = useI18n();
const starterKitsGuard = useRequestGuard();
const installationLanguage = ref<SupportedLocale>(
  props.installationLanguage ?? "es-ES",
);
const starterKit = ref(props.defaultStarterKit ?? "classic");
const loadedStarterKits = ref<StarterKitItem[]>([]);

const effectiveStarterKits = computed<ReadonlyArray<StarterKitItem>>(() =>
  props.starterKits && props.starterKits.length > 0
    ? props.starterKits
    : loadedStarterKits.value,
);

const selectedStarterKitItem = computed(
  () =>
    effectiveStarterKits.value.find((item) => item.key === starterKit.value) ??
    null,
);

watch(
  () => props.installationLanguage,
  (language) => {
    installationLanguage.value = language ?? "es-ES";
  },
);
watch(
  () => props.defaultStarterKit,
  (kit) => {
    if (kit) starterKit.value = kit;
  },
);

async function loadStarterKits() {
  if (
    props.mode !== "crowdfunding" ||
    (props.starterKits && props.starterKits.length > 0)
  ) {
    return;
  }
  const isCurrent = starterKitsGuard.start();
  try {
    const catalog = await api<SectionTemplatesResponse>("/section-templates");
    if (!isCurrent()) return;
    loadedStarterKits.value = catalog.starter_kits ?? [];
  } catch (reason) {
    if (!isCurrent() || isWorkspaceContextChangedError(reason)) return;
  }
}

watch(locale, () => {
  void loadStarterKits();
});

onMounted(() => {
  void loadStarterKits();
});

function saveInstallationLanguage() {
  emit("saveInstallationLanguage", installationLanguage.value);
}

function saveStarterKit() {
  emit("saveStarterKit", starterKit.value);
}
</script>

<template>
  <form
    v-if="props.mode === 'installation' && props.canAdminister"
    class="installation-language-panel"
    @submit.prevent="saveInstallationLanguage"
  >
    <div class="installation-language-copy">
      <div>
        <p>{{ t("settings.installationPreference") }}</p>
        <h4>{{ t("settings.installationLanguageTitle") }}</h4>
        <small>{{ t("settings.installationLanguageHelp") }}</small>
      </div>
    </div>
    <div class="installation-language-actions">
      <label
        v-for="option in props.supportedLocales"
        :key="option.code"
        :class="{ selected: installationLanguage === option.code }"
      >
        <input
          v-model="installationLanguage"
          type="radio"
          name="installation-language"
          :value="option.code"
        />
        <span aria-hidden="true">{{ option.code === "en" ? "🇬🇧" : "🇪🇸" }}</span>
        <strong>{{ option.label }}</strong>
      </label>
      <button type="submit" :disabled="props.installationBusy">
        {{
          props.installationBusy
            ? t("common.saving")
            : t("settings.saveInstallationLanguage")
        }}
      </button>
    </div>
    <p
      v-if="props.installationError"
      class="language-feedback error"
      role="alert"
    >
      {{ props.installationError }}
    </p>
    <p
      v-else-if="props.installationSuccess"
      class="language-feedback success"
      role="status"
    >
      {{ props.installationSuccess }}
    </p>
  </form>

  <article v-else-if="props.mode === 'crowdfunding'" class="interface-document">
    <header class="interface-document-header">
      <div>
        <p>{{ t("settings.installationSection") }}</p>
        <h3>{{ t("settings.installationDefaultsTitle") }}</h3>
        <span>{{ t("settings.installationDefaultsIntro") }}</span>
      </div>
      <div class="effective-language" aria-live="polite">
        <p>
          <small>{{ t("settings.starterKitBadge") }}</small
          ><strong>{{ selectedStarterKitItem?.name ?? starterKit }}</strong>
        </p>
      </div>
    </header>

    <form
      class="language-preference-panel"
      :aria-label="t('settings.starterKitTitle')"
      @submit.prevent="saveStarterKit"
    >
      <header>
        <div>
          <h4>{{ t("settings.starterKitTitle") }}</h4>
        </div>
        <span>{{ t("settings.installationPreference") }}</span>
      </header>
      <p class="document-description">
        {{ t("settings.starterKitHelp") }}
      </p>
      <div class="withholding-form-row">
        <label class="starter-kit-field">
          <span>{{ t("settings.starterKitLabel") }}</span>
          <select
            v-model="starterKit"
            :disabled="!props.canAdminister || props.starterKitBusy"
          >
            <option
              v-for="kit in effectiveStarterKits"
              :key="kit.key"
              :value="kit.key"
            >
              {{ kit.name }}
            </option>
            <option v-if="!effectiveStarterKits.length" :value="starterKit">
              {{ starterKit }}
            </option>
          </select>
        </label>
        <button
          v-if="props.canAdminister"
          type="submit"
          class="starter-kit-save"
          :disabled="props.starterKitBusy"
        >
          {{
            props.starterKitBusy
              ? t("common.saving")
              : t("settings.saveStarterKit")
          }}
        </button>
      </div>
      <p v-if="selectedStarterKitItem" class="starter-kit-description">
        {{ selectedStarterKitItem.description }}
      </p>
      <p v-if="!props.canAdminister" class="language-feedback muted">
        {{ t("settings.adminsOnlyStarterKitNotice") }}
      </p>
      <p
        v-if="props.starterKitError"
        class="language-feedback error"
        role="alert"
      >
        {{ props.starterKitError }}
      </p>
      <p
        v-else-if="props.starterKitSuccess"
        class="language-feedback success"
        role="status"
      >
        {{ props.starterKitSuccess }}
      </p>
    </form>
  </article>
</template>

<style scoped src="./settingsDocument.css"></style>
<style scoped>
.installation-language-panel {
  margin-top: 16px;
  padding: 22px 0;
  display: grid;
  grid-template-columns: minmax(220px, 1fr) auto;
  align-items: center;
  gap: 16px;
  border-top: 1px solid var(--fz-line);
}
.installation-language-copy p {
  margin: 0 0 4px;
  color: var(--fz-muted);
  font-size: 11.5px;
  font-weight: 650;
}
.installation-language-copy h4 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 660;
  letter-spacing: -0.02em;
}
.installation-language-copy small {
  display: block;
  max-width: 500px;
  margin-top: 4px;
  color: var(--fz-muted);
  font-size: 12.5px;
  line-height: 1.5;
}
.installation-language-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.installation-language-actions label {
  height: 40px;
  padding: 0 12px;
  display: flex;
  align-items: center;
  gap: 7px;
  border: 1px solid var(--fz-line);
  border-radius: 9px;
  background: var(--fz-surface);
  font-size: 13px;
  cursor: pointer;
}
.installation-language-actions label.selected {
  border-color: color-mix(in srgb, var(--fz-accent) 55%, var(--fz-line));
  background: color-mix(in srgb, var(--fz-accent-soft) 50%, var(--fz-surface));
}
.installation-language-actions > button {
  height: 40px;
  padding: 0 16px;
  border: 0;
  border-radius: 9px;
  background: var(--fz-accent);
  color: var(--fz-surface);
  font-size: 13px;
  font-weight: 660;
  cursor: pointer;
}
.installation-language-actions > button:disabled {
  opacity: 0.55;
  cursor: wait;
}
.installation-language-panel > .language-feedback {
  grid-column: 1/-1;
  margin: 0;
}
.withholding-form-row {
  margin-top: 20px;
  display: flex;
  align-items: flex-end;
  gap: 14px;
  flex-wrap: wrap;
}
.withholding-form-row label {
  display: grid;
  gap: 6px;
}
.withholding-form-row label > span {
  color: var(--fz-muted);
  font-size: 12.5px;
  font-weight: 620;
}
.starter-kit-field select {
  height: 40px;
  min-width: 240px;
  padding: 0 12px;
  border: 1px solid var(--fz-line);
  border-radius: 9px;
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
  font: inherit;
  font-size: 13.5px;
  font-weight: 600;
}
.starter-kit-description {
  margin: 10px 0 0;
  color: var(--fz-muted);
  font-size: 12.5px;
  line-height: 1.5;
}
.withholding-form-row button {
  height: 40px;
  padding: 0 16px;
  border: 0;
  border-radius: 9px;
  background: var(--fz-accent);
  color: var(--fz-surface);
  font-size: 13px;
  font-weight: 660;
  cursor: pointer;
  transition: opacity 0.15s ease;
}
.withholding-form-row button:disabled {
  opacity: 0.55;
  cursor: wait;
}
@media (max-width: 1100px) {
  .installation-language-panel {
    grid-template-columns: 1fr;
  }
  .installation-language-actions {
    justify-content: flex-start;
  }
}
@media (max-width: 720px) {
  .withholding-form-row {
    flex-wrap: wrap;
  }
  .installation-language-actions {
    flex-wrap: wrap;
  }
  .installation-language-actions > button {
    width: 100%;
  }
}
</style>
