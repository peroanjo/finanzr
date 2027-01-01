<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { sectionAccentColor, sectionIcon } from "../../domain/sections";
import { registerMessages } from "../../i18n";
import { sectionsMessages } from "../../i18n/sectionsMessages";
import type {
  SectionPreferenceScope,
  SummarySourceKey,
  WorkspaceSection,
} from "../../types/api";
import NavIcon from "../NavIcon.vue";

registerMessages(sectionsMessages);

const props = withDefaults(
  defineProps<{
    summarySources?: SummarySourceKey[];
    summarySourceKeys?: SummarySourceKey[];
    sections?: WorkspaceSection[];
    includedSectionIds?: string[];
    includeManualAssets?: boolean;
    preferenceScope?: SectionPreferenceScope;
    scopeLabel: string;
    canManage: boolean;
    busy: boolean;
    error: string;
    success: string;
  }>(),
  {
    summarySources: () => [],
    summarySourceKeys: () => [],
    sections: () => [],
    includedSectionIds: () => [],
    includeManualAssets: false,
    preferenceScope: "workspace_default",
  },
);

const emit = defineEmits<{
  update: [sources: SummarySourceKey[]];
  save: [sources: SummarySourceKey[]];
  saveSections: [sectionIds: string[], includeManualAssets: boolean];
  resetSections: [];
}>();

const { t } = useI18n();

const activeSections = computed(() =>
  [...props.sections]
    .filter((section) => !section.archived_at)
    .sort((a, b) => a.sort_order - b.sort_order),
);
const usesDynamicSections = computed(() => activeSections.value.length > 0);

const draftSectionIds = ref<string[]>([]);
const draftIncludeManualAssets = ref(false);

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

const dynamicScopeLabel = computed(() =>
  props.preferenceScope === "personal"
    ? t("settings.summarySourcesScopePersonal")
    : t("settings.summarySourcesScopeWorkspaceDefault"),
);

const dynamicTotalCount = computed(() => activeSections.value.length + 1);
const dynamicSelectedCount = computed(
  () => draftSectionIds.value.length + (draftIncludeManualAssets.value ? 1 : 0),
);

function toggleDynamicSection(sectionId: string) {
  if (draftSectionIds.value.includes(sectionId)) {
    draftSectionIds.value = draftSectionIds.value.filter(
      (id) => id !== sectionId,
    );
  } else {
    draftSectionIds.value = [...draftSectionIds.value, sectionId];
  }
}

function saveSectionPreferences() {
  const orderedIds = activeSections.value
    .map((section) => section.id)
    .filter((id) => draftSectionIds.value.includes(id));
  emit("saveSections", orderedIds, draftIncludeManualAssets.value);
}

function resetSectionPreferences() {
  emit("resetSections");
}

// Legacy source transfer state (used when workspace has no sections)
const selectedAvailableSources = ref<SummarySourceKey[]>([]);
const selectedIncludedSources = ref<SummarySourceKey[]>([]);
const summarySourceRefs = {
  available: {} as Record<string, HTMLButtonElement>,
  included: {} as Record<string, HTMLButtonElement>,
};
const summaryAvailableSources = computed(() =>
  props.summarySourceKeys.filter((key) => !props.summarySources.includes(key)),
);

function toggleSummarySource(
  side: "available" | "included",
  key: SummarySourceKey,
) {
  const target =
    side === "available" ? selectedAvailableSources : selectedIncludedSources;
  target.value = target.value.includes(key)
    ? target.value.filter((item) => item !== key)
    : [...target.value, key];
}

function setSummarySourceRef(
  side: "available" | "included",
  key: SummarySourceKey,
  element: unknown,
) {
  if (element && typeof (element as { focus?: unknown }).focus === "function") {
    summarySourceRefs[side][key] = element as HTMLButtonElement;
  } else delete summarySourceRefs[side][key];
}

function summarySourceSideKeys(side: "available" | "included") {
  return side === "available"
    ? summaryAvailableSources.value
    : props.summarySources;
}

function focusSummarySource(
  side: "available" | "included",
  index: number,
  keyOverride?: SummarySourceKey,
) {
  const key = keyOverride ?? summarySourceSideKeys(side)[index];
  if (!key) return;
  nextTick(() => {
    const referenced = summarySourceRefs[side][key];
    if (referenced) {
      referenced.focus();
      return;
    }
    document
      .querySelector<HTMLElement>(`[data-summary-source="${key}"]`)
      ?.focus();
  });
}

function onSummarySourceKeydown(
  event: KeyboardEvent,
  side: "available" | "included",
  key: SummarySourceKey,
) {
  const keys = summarySourceSideKeys(side);
  const index = keys.indexOf(key);
  if (index < 0) return;
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    toggleSummarySource(side, key);
    return;
  }
  const nextIndex =
    event.key === "ArrowDown"
      ? Math.min(keys.length - 1, index + 1)
      : event.key === "ArrowUp"
        ? Math.max(0, index - 1)
        : event.key === "Home"
          ? 0
          : event.key === "End"
            ? keys.length - 1
            : -1;
  if (nextIndex >= 0) {
    event.preventDefault();
    focusSummarySource(side, nextIndex);
  }
}

function moveSelectedSummarySources(direction: "in" | "out") {
  const moving =
    direction === "in"
      ? [...selectedAvailableSources.value]
      : [...selectedIncludedSources.value];
  let nextSources = props.summarySources;
  if (direction === "in") {
    const movingKeys = new Set(moving);
    nextSources = props.summarySourceKeys.filter(
      (key) => props.summarySources.includes(key) || movingKeys.has(key),
    );
    selectedAvailableSources.value = [];
  } else {
    const movingKeys = new Set(moving);
    nextSources = props.summarySources.filter((key) => !movingKeys.has(key));
    selectedIncludedSources.value = [];
  }
  emit("update", nextSources);
  const targetSide = direction === "in" ? "included" : "available";
  const targetKeys =
    targetSide === "available"
      ? props.summarySourceKeys.filter((key) => !nextSources.includes(key))
      : nextSources;
  const targetIndex = targetKeys.findIndex((key) => key === moving[0]);
  if (targetIndex >= 0) focusSummarySource(targetSide, targetIndex, moving[0]);
}

function saveSummarySources() {
  emit("save", [...props.summarySources]);
}
</script>

<template>
  <article class="interface-document summary-sources-document">
    <header class="interface-document-header">
      <div>
        <p>{{ usesDynamicSections ? dynamicScopeLabel : props.scopeLabel }}</p>
        <h3 id="summary-sources-title">{{ t("settings.summarySources") }}</h3>
        <span>{{ t("settings.summarySourcesDescription") }}</span>
      </div>
      <div class="effective-language summary-source-status" aria-live="polite">
        <p>
          <small>{{ t("settings.summarySourcesAria") }}</small>
          <strong v-if="usesDynamicSections"
            >{{ dynamicSelectedCount }} / {{ dynamicTotalCount }}</strong
          >
          <strong v-else
            >{{ props.summarySources.length }} /
            {{ props.summarySourceKeys.length }}</strong
          >
        </p>
      </div>
    </header>

    <section
      v-if="usesDynamicSections"
      class="summary-sources-panel summary-sections-panel"
      aria-labelledby="summary-sources-title"
    >
      <p class="document-description">
        {{ t("settings.summarySectionsHint") }}
      </p>

      <ul
        class="section-prefs-list"
        :aria-label="t('settings.summarySourcesAria')"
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
              @change="toggleDynamicSection(section.id)"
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
              v-if="section.include_in_net_worth"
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

      <footer class="summary-sources-footer">
        <div class="summary-sources-messages">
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
        <div class="summary-sources-actions">
          <button
            type="button"
            class="summary-sources-reset"
            :disabled="props.busy || !props.canManage"
            @click="resetSectionPreferences"
          >
            {{ t("settings.summarySectionsReset") }}
          </button>
          <button
            type="button"
            class="summary-sources-save"
            :disabled="props.busy || !props.canManage"
            @click="saveSectionPreferences"
          >
            {{
              props.busy ? t("common.saving") : t("settings.summarySourcesSave")
            }}
          </button>
        </div>
      </footer>
    </section>

    <section
      v-else
      class="summary-sources-panel"
      aria-labelledby="summary-sources-title"
    >
      <p class="document-description">{{ t("settings.summarySourcesHint") }}</p>
      <div
        class="summary-transfer"
        :aria-label="t('settings.summarySourcesAria')"
      >
        <section class="summary-source-column">
          <header>
            <strong>{{ t("settings.summarySourcesAvailable") }}</strong
            ><small>{{ summaryAvailableSources.length }}</small>
          </header>
          <div
            class="summary-source-list"
            role="listbox"
            :aria-label="t('settings.summarySourcesAvailableAria')"
            aria-multiselectable="true"
          >
            <button
              v-for="key in summaryAvailableSources"
              :key="key"
              type="button"
              role="option"
              class="summary-source-option"
              :data-summary-source="key"
              :class="{ selected: selectedAvailableSources.includes(key) }"
              :aria-selected="selectedAvailableSources.includes(key)"
              :disabled="!props.canManage || props.busy"
              :ref="(element) => setSummarySourceRef('available', key, element)"
              @keydown="onSummarySourceKeydown($event, 'available', key)"
              @click="toggleSummarySource('available', key)"
            >
              <span>{{ t(`overview.sources.${key}`) }}</span>
            </button>
            <p
              v-if="!summaryAvailableSources.length"
              class="summary-source-empty"
            >
              {{ t("common.noData") }}
            </p>
          </div>
        </section>
        <div class="summary-transfer-actions">
          <button
            type="button"
            class="summary-transfer-button"
            :aria-label="t('settings.summarySourcesMoveIn')"
            :title="t('settings.summarySourcesMoveIn')"
            :disabled="
              !selectedAvailableSources.length || !props.canManage || props.busy
            "
            @click="moveSelectedSummarySources('in')"
          >
            <svg viewBox="0 0 24 24"><path d="M5 12h13m-5-5 5 5-5 5" /></svg>
          </button>
          <button
            type="button"
            class="summary-transfer-button"
            :aria-label="t('settings.summarySourcesMoveOut')"
            :title="t('settings.summarySourcesMoveOut')"
            :disabled="
              !selectedIncludedSources.length || !props.canManage || props.busy
            "
            @click="moveSelectedSummarySources('out')"
          >
            <svg viewBox="0 0 24 24"><path d="M19 12H6m5-5-5 5 5 5" /></svg>
          </button>
        </div>
        <section class="summary-source-column included">
          <header>
            <strong>{{ t("settings.summarySourcesIncluded") }}</strong
            ><small>{{ props.summarySources.length }}</small>
          </header>
          <div
            class="summary-source-list"
            role="listbox"
            :aria-label="t('settings.summarySourcesIncludedAria')"
            aria-multiselectable="true"
          >
            <button
              v-for="key in props.summarySources"
              :key="key"
              type="button"
              role="option"
              class="summary-source-option"
              :data-summary-source="key"
              :class="{ selected: selectedIncludedSources.includes(key) }"
              :aria-selected="selectedIncludedSources.includes(key)"
              :disabled="!props.canManage || props.busy"
              :ref="(element) => setSummarySourceRef('included', key, element)"
              @keydown="onSummarySourceKeydown($event, 'included', key)"
              @click="toggleSummarySource('included', key)"
            >
              <span>{{ t(`overview.sources.${key}`) }}</span>
            </button>
            <p v-if="!props.summarySources.length" class="summary-source-empty">
              {{ t("common.noData") }}
            </p>
          </div>
        </section>
      </div>
      <footer class="summary-sources-footer">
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
        <button
          type="button"
          class="summary-sources-save"
          :disabled="props.busy || !props.canManage"
          @click="saveSummarySources"
        >
          {{
            props.busy ? t("common.saving") : t("settings.summarySourcesSave")
          }}
        </button>
      </footer>
    </section>
  </article>
</template>

<style scoped src="./settingsDocument.css"></style>
<style scoped>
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
  font-weight: 650;
}
.section-prefs-copy small {
  font-size: 12px;
  color: var(--fz-muted);
  line-height: 1.4;
}
.section-prefs-default {
  font-size: 11.5px;
  font-weight: 620;
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid var(--fz-line);
  background: var(--fz-surface-soft);
  color: var(--fz-muted);
  white-space: nowrap;
}
.summary-sources-messages {
  flex: 1 1 220px;
}
.summary-sources-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.summary-sources-reset {
  min-height: 38px;
  padding: 0 15px;
  border: 1px solid var(--fz-line);
  border-radius: 9px;
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
  font: inherit;
  font-size: 13px;
  font-weight: 620;
  cursor: pointer;
}
.summary-sources-reset:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.summary-transfer {
  position: relative;
  margin-top: 22px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 54px minmax(0, 1fr);
  gap: 14px;
  align-items: stretch;
}
.summary-source-column {
  min-width: 0;
}
.summary-source-column > header {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  border-bottom: 1px solid var(--fz-line);
  padding: 10px 0;
  font-size: 13.5px;
}
.summary-source-column small {
  font-size: 12px;
  color: var(--fz-muted);
}
.summary-source-list {
  min-height: 180px;
  padding-top: 6px;
}
.summary-source-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  min-height: 40px;
  text-align: left;
  padding: 8px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--fz-ink);
  font-size: 13.5px;
  cursor: pointer;
}
.summary-source-option:hover:not(:disabled) {
  background: var(--fz-surface-soft);
}
.summary-source-option.selected {
  color: var(--selected);
  background: var(--fz-accent-soft);
  font-weight: 660;
}
.summary-source-option.selected::after {
  content: "✓";
}
.summary-source-option:disabled {
  opacity: 0.62;
  cursor: not-allowed;
}
.summary-source-empty {
  align-self: center;
  margin: 0;
  padding: 12px;
  color: var(--fz-muted);
  font-size: 12px;
  text-align: center;
}
.summary-transfer-actions {
  display: grid;
  align-self: center;
  justify-self: center;
  gap: 10px;
}
.summary-transfer-button {
  width: 38px;
  height: 38px;
  display: grid;
  place-items: center;
  border: 1px solid var(--fz-line);
  border-radius: 9px;
  background: var(--fz-surface);
  color: var(--selected);
  cursor: pointer;
}
.summary-transfer-button:hover:not(:disabled) {
  background: var(--fz-accent-soft);
}
.summary-transfer-button:focus-visible {
  outline: 0;
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--fz-accent) 24%, transparent);
}
.summary-transfer-button:disabled {
  opacity: 0.38;
  cursor: not-allowed;
  box-shadow: none;
}
.summary-transfer-button svg {
  width: 17px;
  height: 17px;
  fill: none;
  stroke: currentColor;
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-width: 1.8;
}
.summary-sources-footer {
  margin-top: 18px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.summary-sources-footer .language-feedback {
  margin: 0;
  flex: 1 1 220px;
}
.summary-sources-save {
  min-height: 38px;
  padding: 0 16px;
  border: 0;
  border-radius: 9px;
  background: var(--fz-accent);
  color: var(--fz-surface);
  font: inherit;
  font-size: 13px;
  font-weight: 660;
  cursor: pointer;
}
.summary-sources-save:focus-visible {
  outline: 0;
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--fz-accent) 25%, transparent);
}
.summary-sources-save:disabled {
  opacity: 0.55;
  cursor: wait;
}
@media (max-width: 900px) {
  .summary-transfer {
    grid-template-columns: 1fr;
    gap: 10px;
  }
  .summary-transfer-actions {
    display: flex;
  }
  .summary-source-list {
    min-height: 70px;
  }
  .summary-transfer-button:first-child svg {
    transform: rotate(90deg);
  }
  .summary-transfer-button:last-child svg {
    transform: rotate(-90deg);
  }
  .summary-sources-footer {
    align-items: stretch;
    display: grid;
  }
  .summary-sources-save,
  .summary-sources-reset {
    width: 100%;
  }
}
</style>
