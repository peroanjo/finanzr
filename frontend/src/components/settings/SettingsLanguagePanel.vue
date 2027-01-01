<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { SupportedLocale } from "../../i18n";
import SettingsInstallationPreferencesPanel from "./SettingsInstallationPreferencesPanel.vue";

const props = defineProps<{
  effectiveLanguage: SupportedLocale;
  effectiveLanguageName: string;
  effectiveLanguageFlag: string;
  preferredLanguage: SupportedLocale | null;
  canManage: boolean;
  canAdminister: boolean;
  languageBusy: boolean;
  languageError: string;
  languageSuccess: string;
  installationLanguage: SupportedLocale;
  supportedLocales: ReadonlyArray<{ code: SupportedLocale; label: string }>;
  installationBusy: boolean;
  installationError: string;
  installationSuccess: string;
}>();

const emit = defineEmits<{
  saveLanguage: [language: SupportedLocale | ""];
  saveInstallationLanguage: [language: SupportedLocale];
}>();

const { t } = useI18n();
const installationLanguageName = computed(() =>
  props.installationLanguage === "en"
    ? t("locales.english")
    : t("locales.spanish"),
);
const personalLanguageOptions = computed(() => [
  {
    code: "" as const,
    flag: "🌐",
    title: t("settings.inheritInstallationLanguage"),
    native: t("settings.automaticLanguage"),
    description: t("settings.inheritLanguageDescription", {
      language: installationLanguageName.value,
    }),
  },
  {
    code: "es-ES" as const,
    flag: "🇪🇸",
    title: t("locales.spanish"),
    native: t("locales.spanish"),
    description: t("settings.spanishLanguageDescription"),
  },
  {
    code: "en" as const,
    flag: "🇬🇧",
    title: t("locales.english"),
    native: "English",
    description: t("settings.englishLanguageDescription"),
  },
]);
</script>

<template>
  <article class="interface-document">
    <header class="interface-document-header">
      <div>
        <h3>{{ t("settings.interfaceLanguageTitle") }}</h3>
        <span>{{ t("settings.interfaceLanguageIntro") }}</span>
      </div>
      <div class="effective-language" aria-live="polite">
        <span aria-hidden="true">{{ props.effectiveLanguageFlag }}</span>
        <p>
          <small>{{ t("settings.effectiveLanguage") }}</small
          ><strong>{{ props.effectiveLanguageName }}</strong>
        </p>
      </div>
    </header>

    <section
      class="language-preference-panel"
      aria-labelledby="personal-language-title"
    >
      <header>
        <div>
          <h4 id="personal-language-title">
            {{ t("settings.chooseLanguage") }}
          </h4>
        </div>
        <span>
          {{
            props.preferredLanguage
              ? t("settings.personalOverride")
              : t("settings.followingInstallation")
          }}
        </span>
      </header>
      <div
        class="language-choice-grid"
        role="radiogroup"
        :aria-label="t('settings.languageTitle')"
      >
        <button
          v-for="option in personalLanguageOptions"
          :key="option.code || 'automatic'"
          type="button"
          class="language-choice"
          :class="{ selected: (props.preferredLanguage ?? '') === option.code }"
          :aria-checked="(props.preferredLanguage ?? '') === option.code"
          :disabled="props.languageBusy || !props.canManage"
          role="radio"
          @click="emit('saveLanguage', option.code)"
        >
          <span class="language-flag" aria-hidden="true">{{
            option.flag
          }}</span>
          <span class="language-copy"
            ><strong>{{ option.title }}</strong
            ><small v-if="option.native !== option.title">{{
              option.native
            }}</small></span
          >
          <i class="language-check" aria-hidden="true">✓</i>
          <em>{{ option.description }}</em>
        </button>
      </div>
      <p
        v-if="props.languageError"
        class="language-feedback error"
        role="alert"
      >
        {{ props.languageError }}
      </p>
      <p
        v-else-if="props.languageSuccess"
        class="language-feedback success"
        role="status"
      >
        {{ props.languageSuccess }}
      </p>
      <p v-if="!props.canManage" class="language-feedback muted">
        {{ t("settings.demoLanguageNotice") }}
      </p>
    </section>

    <SettingsInstallationPreferencesPanel
      :mode="'installation'"
      :can-administer="props.canAdminister"
      :supported-locales="props.supportedLocales"
      :installation-language="props.installationLanguage"
      :installation-busy="props.installationBusy"
      :installation-error="props.installationError"
      :installation-success="props.installationSuccess"
      @save-installation-language="emit('saveInstallationLanguage', $event)"
    />
  </article>
</template>

<style scoped src="./settingsDocument.css"></style>
<style scoped>
.language-choice-grid {
  margin-top: 16px;
}
.language-choice {
  display: grid;
  grid-template-columns: 26px minmax(140px, 1fr) 2fr 20px;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 62px;
  padding: 12px 8px;
  color: var(--fz-ink);
  background: transparent;
  border: 0;
  border-top: 1px solid var(--fz-line);
  text-align: left;
  font-size: 13.5px;
  cursor: pointer;
}
.language-choice:hover:not(:disabled) {
  background: var(--fz-surface-soft);
}
.language-choice:disabled {
  cursor: not-allowed;
  opacity: 0.7;
}
.language-flag {
  font-size: 18px;
}
.language-copy {
  display: grid;
}
.language-copy small,
.language-choice em {
  color: var(--fz-muted);
  font-size: 12px;
  font-style: normal;
}
.language-check {
  grid-column: 4;
  grid-row: 1;
  visibility: hidden;
  font-style: normal;
}
.language-choice.selected .language-check {
  visibility: visible;
}
.language-choice.selected strong,
.language-check {
  color: var(--selected);
}
@media (max-width: 600px) {
  .language-choice {
    grid-template-columns: 22px 1fr 20px;
    gap: 4px 12px;
  }
  .language-check {
    grid-column: 3;
  }
  .language-choice em {
    grid-column: 2;
  }
}
</style>
