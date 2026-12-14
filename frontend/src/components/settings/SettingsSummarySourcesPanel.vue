<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import { useI18n } from "vue-i18n";
import type { SummarySourceKey } from "../../types/api";
import { registerMessages } from "../../i18n";
import { overviewSourcesMessages } from "../../i18n/overviewSourcesMessages";

registerMessages(overviewSourcesMessages);

const props = defineProps<{
  summarySources: SummarySourceKey[];
  summarySourceKeys: SummarySourceKey[];
  scopeLabel: string;
  canManage: boolean;
  busy: boolean;
  error: string;
  success: string;
}>();

const emit = defineEmits<{
  update: [sources: SummarySourceKey[]];
  save: [sources: SummarySourceKey[]];
}>();

const { t } = useI18n();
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
        <p>{{ props.scopeLabel }}</p>
        <h3 id="summary-sources-title">{{ t("settings.summarySources") }}</h3>
        <span>{{ t("settings.summarySourcesDescription") }}</span>
      </div>
      <div class="effective-language summary-source-status" aria-live="polite">
        <p>
          <small>{{ t("settings.summarySourcesAria") }}</small
          ><strong
            >{{ props.summarySources.length }} /
            {{ props.summarySourceKeys.length }}</strong
          >
        </p>
      </div>
    </header>

    <section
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
  font-size: 14px;
}
.summary-source-column small {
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
  min-height: 42px;
  text-align: left;
  padding: 8px;
  border: 0;
  background: transparent;
  color: var(--fz-ink);
  font-size: 13px;
  cursor: pointer;
}
.summary-source-option:hover:not(:disabled) {
  background: var(--fz-surface-soft);
}
.summary-source-option.selected {
  color: var(--selected);
  background: var(--fz-accent-soft);
  font-weight: 680;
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
  font-size: 10px;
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
  border-radius: 6px;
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
  min-height: 42px;
  padding: 0 15px;
  border: 0;
  border-radius: 6px;
  background: var(--fz-accent);
  color: var(--fz-surface);
  font: inherit;
  font-size: 13px;
  font-weight: 800;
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
  .summary-sources-save {
    width: 100%;
  }
}
</style>
