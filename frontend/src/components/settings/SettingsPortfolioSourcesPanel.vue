<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { sectionAccentColor, sectionIcon } from "../../domain/sections";
import { registerMessages } from "../../i18n";
import { sectionsMessages } from "../../i18n/sectionsMessages";
import type { SectionPreferenceScope, WorkspaceSection } from "../../types/api";
import NavIcon from "../NavIcon.vue";

registerMessages(sectionsMessages);

const props = defineProps<{
  sections: WorkspaceSection[];
  includedSectionIds: string[];
  includeManualAssets: boolean;
  scope: SectionPreferenceScope;
  canManage: boolean;
  busy: boolean;
  error: string;
  success: string;
}>();

const emit = defineEmits<{
  save: [sectionIds: string[], includeManualAssets: boolean];
  reset: [];
}>();

const { t } = useI18n();

const draftSectionIds = ref<string[]>([]);
const draftIncludeManualAssets = ref(true);

const activeSections = computed(() =>
  [...props.sections]
    .filter((section) => !section.archived_at)
    .sort((a, b) => a.sort_order - b.sort_order),
);

watch(
  () => [props.includedSectionIds, props.includeManualAssets, props.sections],
  () => {
    const validIds = new Set(activeSections.value.map((item) => item.id));
    draftSectionIds.value = props.includedSectionIds.filter((id) =>
      validIds.has(id),
    );
    draftIncludeManualAssets.value = props.includeManualAssets;
  },
  { deep: true, immediate: true },
);

const scopeLabel = computed(() =>
  props.scope === "personal"
    ? t("settings.summarySourcesScopePersonal")
    : t("settings.summarySourcesScopeWorkspaceDefault"),
);

const totalOptionCount = computed(() => activeSections.value.length + 1);
const selectedOptionCount = computed(
  () => draftSectionIds.value.length + (draftIncludeManualAssets.value ? 1 : 0),
);

function toggleSection(sectionId: string) {
  if (draftSectionIds.value.includes(sectionId)) {
    draftSectionIds.value = draftSectionIds.value.filter(
      (id) => id !== sectionId,
    );
  } else {
    draftSectionIds.value = [...draftSectionIds.value, sectionId];
  }
}

function savePreferences() {
  const orderedIds = activeSections.value
    .map((section) => section.id)
    .filter((id) => draftSectionIds.value.includes(id));
  emit("save", orderedIds, draftIncludeManualAssets.value);
}

function resetPreferences() {
  emit("reset");
}
</script>

<template>
  <article class="interface-document portfolio-sources-document">
    <header class="interface-document-header">
      <div>
        <p>{{ scopeLabel }}</p>
        <h3 id="portfolio-sources-title">
          {{ t("settings.portfolioSources") }}
        </h3>
        <span>{{ t("settings.portfolioSourcesDescription") }}</span>
      </div>
      <div class="effective-language" aria-live="polite">
        <p>
          <small>{{ t("settings.portfolioSourcesAria") }}</small>
          <strong>{{ selectedOptionCount }} / {{ totalOptionCount }}</strong>
        </p>
      </div>
    </header>

    <section
      class="section-prefs-panel"
      aria-labelledby="portfolio-sources-title"
    >
      <p class="document-description">
        {{ t("settings.portfolioSourcesHint") }}
      </p>

      <p v-if="!activeSections.length" class="section-prefs-empty">
        {{ t("settings.portfolioSourcesEmpty") }}
      </p>

      <ul
        class="section-prefs-list"
        :aria-label="t('settings.portfolioSourcesAria')"
      >
        <li
          v-for="(section, index) in activeSections"
          :key="section.id"
          class="section-prefs-item"
          :class="{ selected: draftSectionIds.includes(section.id) }"
        >
          <label class="section-prefs-row">
            <input
              type="checkbox"
              :checked="draftSectionIds.includes(section.id)"
              :disabled="!props.canManage || props.busy"
              @change="toggleSection(section.id)"
            />
            <span class="section-prefs-icon">
              <i
                class="section-prefs-dot"
                :style="{ background: sectionAccentColor(section, index) }"
                aria-hidden="true"
              />
              <NavIcon :name="sectionIcon(section)" />
            </span>
            <span class="section-prefs-copy">
              <strong>{{ section.name }}</strong>
              <small>
                {{ t(`sections.engines.${section.engine}`) }}
                · {{ t(`sections.buckets.${section.patrimony_bucket}`) }}
              </small>
            </span>
            <span
              v-if="section.include_in_portfolio"
              class="section-prefs-default"
            >
              {{ t("settings.workspaceDefaultBadge") }}
            </span>
          </label>
        </li>

        <li
          class="section-prefs-item manual-assets-row"
          :class="{ selected: draftIncludeManualAssets }"
        >
          <label class="section-prefs-row">
            <input
              v-model="draftIncludeManualAssets"
              type="checkbox"
              :disabled="!props.canManage || props.busy"
            />
            <span class="section-prefs-icon">
              <NavIcon name="briefcase" />
            </span>
            <span class="section-prefs-copy">
              <strong>{{ t("settings.manualAssetsLabel") }}</strong>
              <small>{{ t("settings.manualAssetsDescription") }}</small>
            </span>
          </label>
        </li>
      </ul>

      <footer class="section-prefs-footer">
        <div class="section-prefs-messages">
          <p v-if="!props.canManage" class="language-feedback muted">
            {{ t("settings.demoLanguageNotice") }}
          </p>
          <p v-if="props.error" class="language-feedback error" role="alert">
            {{ props.error }}
          </p>
          <p
            v-else-if="props.success"
            class="language-feedback success"
            role="status"
          >
            {{ props.success }}
          </p>
        </div>
        <div class="section-prefs-actions">
          <button
            type="button"
            class="section-prefs-reset"
            :disabled="props.busy || !props.canManage"
            @click="resetPreferences"
          >
            {{ t("settings.summarySectionsReset") }}
          </button>
          <button
            type="button"
            class="section-prefs-save"
            :disabled="props.busy || !props.canManage"
            @click="savePreferences"
          >
            {{
              props.busy
                ? t("common.saving")
                : t("settings.portfolioSourcesSave")
            }}
          </button>
        </div>
      </footer>
    </section>
  </article>
</template>

<style scoped src="./settingsDocument.css"></style>
<style scoped>
.section-prefs-panel {
  margin-top: 20px;
}
.section-prefs-empty {
  margin: 14px 0 0;
  color: var(--fz-muted);
  font-size: 13px;
}
.section-prefs-list {
  list-style: none;
  margin: 18px 0 0;
  padding: 0;
  display: grid;
  gap: 8px;
}
.section-prefs-item {
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: var(--fz-surface);
  transition: border-color 0.14s ease;
}
.section-prefs-item.selected {
  border-color: color-mix(in srgb, var(--fz-accent) 45%, var(--fz-line));
  background: color-mix(in srgb, var(--fz-accent-soft) 45%, var(--fz-surface));
}
.section-prefs-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  cursor: pointer;
}
.section-prefs-icon {
  position: relative;
  width: 32px;
  height: 32px;
  flex: 0 0 32px;
  display: grid;
  place-items: center;
  border-radius: 8px;
  border: 1px solid var(--fz-line);
  background: var(--fz-surface-soft);
}
.section-prefs-dot {
  position: absolute;
  top: -3px;
  right: -3px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  border: 2px solid var(--fz-surface);
}
.section-prefs-copy {
  display: grid;
  gap: 2px;
  flex: 1;
  min-width: 0;
}
.section-prefs-copy strong {
  font-size: 13.5px;
  font-weight: 660;
}
.section-prefs-copy small {
  font-size: 11.5px;
  color: var(--fz-muted);
}
.section-prefs-default {
  font-size: 11px;
  font-weight: 650;
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid var(--fz-line);
  background: var(--fz-surface-soft);
  color: var(--fz-muted);
  white-space: nowrap;
}
.section-prefs-footer {
  margin-top: 20px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.section-prefs-messages {
  flex: 1 1 220px;
}
.section-prefs-messages .language-feedback {
  margin: 0;
}
.section-prefs-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.section-prefs-reset,
.section-prefs-save {
  min-height: 40px;
  padding: 0 15px;
  border-radius: 8px;
  font: inherit;
  font-size: 13px;
  font-weight: 750;
  cursor: pointer;
}
.section-prefs-reset {
  border: 1px solid var(--fz-line);
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
}
.section-prefs-save {
  border: 0;
  background: var(--fz-accent);
  color: var(--fz-surface);
}
.section-prefs-reset:disabled,
.section-prefs-save:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
</style>
