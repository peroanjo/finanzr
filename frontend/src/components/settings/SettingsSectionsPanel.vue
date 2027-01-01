<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { api, isWorkspaceContextChangedError, json } from "../../api/client";
import { clearChartCache } from "../../api/chartCache";
import { useRequestGuard } from "../../composables/useRequestGuard";
import { sectionAccentColor, sectionIcon } from "../../domain/sections";
import { registerMessages } from "../../i18n";
import { sectionsMessages } from "../../i18n/sectionsMessages";
import { useSessionStore } from "../../stores/session";
import type {
  SectionTemplateItem,
  SectionTemplatesResponse,
  WorkspaceSection,
} from "../../types/api";
import NavIcon from "../NavIcon.vue";
import SectionFormDialog from "./SectionFormDialog.vue";
import SectionMoveResourcesDialog from "./SectionMoveResourcesDialog.vue";

registerMessages(sectionsMessages);

const { t } = useI18n();
const session = useSessionStore();
const loadGuard = useRequestGuard();
const syncGuard = useRequestGuard();

const sections = ref<WorkspaceSection[]>([]);
const templates = ref<SectionTemplateItem[]>([]);
const loading = ref(true);
const loadError = ref("");
const busy = ref(false);
const actionError = ref("");
const actionStatus = ref("");
const showArchived = ref(false);

const formOpen = ref(false);
const editingSection = ref<WorkspaceSection | null>(null);
const moveSourceSection = ref<WorkspaceSection | null>(null);
const archiveConfirmId = ref<string | null>(null);
const deleteConfirmId = ref<string | null>(null);
const openMenuId = ref<string | null>(null);

const isOwner = computed(() => session.isActiveOwner);

const activeSections = computed(() =>
  sections.value
    .filter((item) => !item.archived_at)
    .sort((a, b) => a.sort_order - b.sort_order),
);

const archivedSections = computed(() =>
  sections.value
    .filter((item) => Boolean(item.archived_at))
    .sort((a, b) => a.sort_order - b.sort_order),
);

const visibleSections = computed(() =>
  showArchived.value
    ? [...activeSections.value, ...archivedSections.value]
    : activeSections.value,
);

const moveDestinations = computed(() => {
  const source = moveSourceSection.value;
  if (!source) return [];
  return activeSections.value.filter(
    (item) => item.id !== source.id && item.engine === source.engine,
  );
});

function isEmptySection(section: WorkspaceSection): boolean {
  return (
    section.owned_resource_count === 0 && section.incoming_share_count === 0
  );
}

function hasCompatibleDestinations(section: WorkspaceSection): boolean {
  return activeSections.value.some(
    (item) => item.id !== section.id && item.engine === section.engine,
  );
}

async function loadData() {
  const isCurrent = loadGuard.start();
  loading.value = true;
  loadError.value = "";
  let superseded = false;
  try {
    const [loadedSections, catalog] = await Promise.all([
      api<WorkspaceSection[]>("/sections?include_archived=1"),
      api<SectionTemplatesResponse>("/section-templates"),
    ]);
    if (!isCurrent()) {
      superseded = true;
      return;
    }
    sections.value = Array.isArray(loadedSections) ? loadedSections : [];
    templates.value = Array.isArray(catalog?.templates)
      ? catalog.templates
      : [];
  } catch (reason) {
    if (!isCurrent() || isWorkspaceContextChangedError(reason)) {
      superseded = true;
      return;
    }
    loadError.value =
      reason instanceof Error && reason.message
        ? reason.message
        : t("sections.manage.loadError");
  } finally {
    if (!superseded && isCurrent()) {
      loading.value = false;
    }
  }
}

async function syncAfterMutation() {
  const isCurrent = syncGuard.start();
  loadGuard.invalidate();
  const wasBusy = busy.value;
  busy.value = true;
  clearChartCache();
  try {
    const refreshed = await api<WorkspaceSection[]>(
      "/sections?include_archived=1",
    );
    if (!isCurrent()) return;
    sections.value = Array.isArray(refreshed) ? refreshed : [];
    await session.reloadSections();
    if (!isCurrent()) return;
    window.dispatchEvent(new CustomEvent("finanzr:sections-updated"));
  } catch (reason) {
    if (!isCurrent() || isWorkspaceContextChangedError(reason)) return;
    actionStatus.value = "";
    actionError.value =
      reason instanceof Error && reason.message
        ? reason.message
        : t("sections.manage.loadError");
  } finally {
    if (!wasBusy && isCurrent()) {
      busy.value = false;
    }
  }
}

function toggleRowMenu(sectionId: string) {
  openMenuId.value = openMenuId.value === sectionId ? null : sectionId;
}

function closeRowMenu() {
  openMenuId.value = null;
}

function openCreate() {
  if (!isOwner.value) return;
  closeRowMenu();
  actionError.value = "";
  actionStatus.value = "";
  archiveConfirmId.value = null;
  deleteConfirmId.value = null;
  editingSection.value = null;
  formOpen.value = true;
}

function openEdit(section: WorkspaceSection) {
  if (!isOwner.value) return;
  closeRowMenu();
  actionError.value = "";
  actionStatus.value = "";
  archiveConfirmId.value = null;
  deleteConfirmId.value = null;
  editingSection.value = section;
  formOpen.value = true;
}

async function onFormSaved(section: WorkspaceSection, mode: "create" | "edit") {
  formOpen.value = false;
  editingSection.value = null;
  actionError.value = "";
  actionStatus.value =
    mode === "create"
      ? t("sections.manage.createdStatus", { name: section.name })
      : t("sections.manage.updatedStatus", { name: section.name });
  await syncAfterMutation();
}

function openMoveResources(section: WorkspaceSection) {
  if (!isOwner.value) return;
  closeRowMenu();
  actionError.value = "";
  actionStatus.value = "";
  archiveConfirmId.value = null;
  deleteConfirmId.value = null;
  moveSourceSection.value = section;
}

async function onResourcesMoved() {
  actionStatus.value = t("sections.manage.movedStatus");
  await syncAfterMutation();
}

async function reorder(index: number, delta: -1 | 1) {
  if (!isOwner.value || busy.value) return;
  const list = [...activeSections.value];
  const targetIndex = index + delta;
  if (targetIndex < 0 || targetIndex >= list.length) return;
  const [moved] = list.splice(index, 1);
  list.splice(targetIndex, 0, moved);
  const sectionIds = list.map((item) => item.id);
  busy.value = true;
  actionError.value = "";
  actionStatus.value = "";
  try {
    await api<WorkspaceSection[]>(
      "/sections/reorder",
      json("POST", { section_ids: sectionIds }),
    );
    actionStatus.value = t("sections.manage.reorderedStatus");
    await syncAfterMutation();
  } catch (reason) {
    if (isWorkspaceContextChangedError(reason)) return;
    actionError.value =
      reason instanceof Error && reason.message
        ? reason.message
        : t("sections.manage.mutationError");
  } finally {
    busy.value = false;
  }
}

function requestArchive(section: WorkspaceSection) {
  if (!isOwner.value || busy.value) return;
  closeRowMenu();
  deleteConfirmId.value = null;
  if (!isEmptySection(section)) {
    archiveConfirmId.value = section.id;
    return;
  }
  void setArchived(section, true);
}

async function setArchived(section: WorkspaceSection, archived: boolean) {
  if (!isOwner.value || busy.value) return;
  closeRowMenu();
  busy.value = true;
  actionError.value = "";
  actionStatus.value = "";
  archiveConfirmId.value = null;
  try {
    await api<WorkspaceSection>(
      `/sections/${section.id}`,
      json("PATCH", { archived }),
    );
    actionStatus.value = archived
      ? t("sections.manage.archivedStatus", { name: section.name })
      : t("sections.manage.unarchivedStatus", { name: section.name });
    await syncAfterMutation();
  } catch (reason) {
    if (isWorkspaceContextChangedError(reason)) return;
    actionError.value =
      reason instanceof Error && reason.message
        ? reason.message
        : t("sections.manage.mutationError");
  } finally {
    busy.value = false;
  }
}

function requestDelete(section: WorkspaceSection) {
  if (!isOwner.value || busy.value || !isEmptySection(section)) return;
  closeRowMenu();
  archiveConfirmId.value = null;
  deleteConfirmId.value = section.id;
}

async function confirmDelete(section: WorkspaceSection) {
  if (!isOwner.value || busy.value || !isEmptySection(section)) return;
  busy.value = true;
  actionError.value = "";
  actionStatus.value = "";
  deleteConfirmId.value = null;
  try {
    await api(`/sections/${section.id}`, { method: "DELETE" });
    actionStatus.value = t("sections.manage.deletedStatus", {
      name: section.name,
    });
    await syncAfterMutation();
  } catch (reason) {
    if (isWorkspaceContextChangedError(reason)) return;
    actionError.value =
      reason instanceof Error && reason.message
        ? reason.message
        : t("sections.manage.mutationError");
  } finally {
    busy.value = false;
  }
}

function handleDocumentPointerDown(event: Event) {
  if (!openMenuId.value) return;
  const target = event.target instanceof Element ? event.target : null;
  if (!target?.closest(".section-menu-wrap")) {
    closeRowMenu();
  }
}

function handleWindowKeydown(event: KeyboardEvent) {
  if (event.key === "Escape" && openMenuId.value) {
    event.stopPropagation();
    closeRowMenu();
  }
}

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointerDown);
  window.addEventListener("keydown", handleWindowKeydown, true);
  void loadData();
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointerDown);
  window.removeEventListener("keydown", handleWindowKeydown, true);
});
</script>

<template>
  <article class="interface-document sections-manage-document">
    <header class="interface-document-header">
      <div>
        <p>{{ t("sections.manage.eyebrow") }}</p>
        <h3>{{ t("sections.manage.title") }}</h3>
        <span>{{ t("sections.manage.description") }}</span>
      </div>
      <div class="sections-header-actions">
        <span class="sections-count-badge">
          {{ t("sections.manage.activeCount", activeSections.length) }}
        </span>
        <button
          v-if="isOwner"
          type="button"
          class="sections-new-btn"
          :disabled="busy || loading"
          @click="openCreate"
        >
          {{ t("sections.manage.newSection") }}
        </button>
      </div>
    </header>

    <p v-if="!isOwner" class="sections-owner-notice" role="note">
      {{ t("sections.manage.ownerOnlyNotice") }}
    </p>

    <div class="sections-toolbar">
      <label
        v-if="archivedSections.length > 0 || showArchived"
        class="sections-archived-toggle"
      >
        <input v-model="showArchived" type="checkbox" />
        <span>{{
          t("sections.manage.showArchived", { count: archivedSections.length })
        }}</span>
      </label>
    </div>

    <p v-if="actionError" class="language-feedback error" role="alert">
      {{ actionError }}
    </p>
    <p v-else-if="actionStatus" class="language-feedback success" role="status">
      {{ actionStatus }}
    </p>

    <div
      v-if="loading"
      class="sections-loading"
      :aria-label="t('sections.manage.loading')"
    >
      <div class="sections-skeleton" />
      <div class="sections-skeleton" />
      <div class="sections-skeleton" />
    </div>

    <div v-else-if="loadError" class="sections-error-box" role="alert">
      <p>{{ loadError }}</p>
      <button type="button" @click="loadData">{{ t("common.retry") }}</button>
    </div>

    <p v-else-if="!visibleSections.length" class="sections-empty">
      {{ t("sections.manage.empty") }}
    </p>

    <ul v-else class="sections-list">
      <li
        v-for="(section, index) in visibleSections"
        :key="section.id"
        class="section-row"
        :class="{ 'is-archived': Boolean(section.archived_at) }"
      >
        <div class="section-row-main">
          <div class="section-identity">
            <span
              class="section-icon-wrap"
              :style="{
                '--section-dot': sectionAccentColor(section, index),
              }"
            >
              <i
                class="section-color-dot"
                :style="{ background: sectionAccentColor(section, index) }"
                aria-hidden="true"
              />
              <NavIcon :name="sectionIcon(section)" />
            </span>
            <div class="section-copy">
              <div class="section-title-line">
                <strong>{{ section.name }}</strong>
                <code class="section-slug">/s/{{ section.slug }}</code>
                <span v-if="section.archived_at" class="section-badge archived">
                  {{ t("sections.manage.archivedBadge") }}
                </span>
              </div>
              <div class="section-meta-line">
                <span class="section-badge engine">{{
                  t(`sections.engines.${section.engine}`)
                }}</span>
                <span
                  v-if="section.engine === 'balance_accounts'"
                  class="section-badge bucket"
                >
                  {{ t(`sections.buckets.${section.patrimony_bucket}`) }}
                </span>
                <span
                  v-if="section.include_in_net_worth"
                  class="section-badge inclusion"
                >
                  {{ t("sections.manage.includedInOverview") }}
                </span>
                <span class="section-counts">
                  <template v-if="isEmptySection(section)">
                    {{ t("sections.manage.emptyResources") }}
                  </template>
                  <template v-else>
                    {{
                      t(
                        "sections.manage.ownedCount",
                        section.owned_resource_count,
                      )
                    }}
                    <template v-if="section.incoming_share_count > 0">
                      ·
                      {{
                        t(
                          "sections.manage.sharedCount",
                          section.incoming_share_count,
                        )
                      }}
                    </template>
                  </template>
                </span>
              </div>
            </div>
          </div>

          <div v-if="isOwner" class="section-row-actions">
            <div v-if="!section.archived_at" class="section-reorder-group">
              <button
                type="button"
                class="section-action-icon"
                :aria-label="
                  t('sections.manage.moveUpAria', { name: section.name })
                "
                :disabled="busy || index === 0"
                @click="reorder(index, -1)"
              >
                ↑
              </button>
              <button
                type="button"
                class="section-action-icon"
                :aria-label="
                  t('sections.manage.moveDownAria', { name: section.name })
                "
                :disabled="busy || index === activeSections.length - 1"
                @click="reorder(index, 1)"
              >
                ↓
              </button>
            </div>

            <button
              type="button"
              class="section-action-btn"
              :disabled="busy"
              @click="openEdit(section)"
            >
              {{ t("sections.manage.edit") }}
            </button>

            <div class="section-menu-wrap">
              <button
                type="button"
                class="section-action-icon section-menu-trigger"
                :class="{ active: openMenuId === section.id }"
                :disabled="busy"
                :aria-label="
                  t('sections.manage.moreActionsAria', { name: section.name })
                "
                aria-haspopup="menu"
                :aria-expanded="openMenuId === section.id"
                @click="toggleRowMenu(section.id)"
              >
                <svg viewBox="0 0 20 20" aria-hidden="true">
                  <circle cx="4.5" cy="10" r="1.4" />
                  <circle cx="10" cy="10" r="1.4" />
                  <circle cx="15.5" cy="10" r="1.4" />
                </svg>
              </button>

              <div
                v-if="openMenuId === section.id"
                class="section-row-menu"
                role="menu"
              >
                <button
                  v-if="
                    !section.archived_at &&
                    section.owned_resource_count > 0 &&
                    hasCompatibleDestinations(section)
                  "
                  type="button"
                  class="section-menu-item"
                  role="menuitem"
                  :disabled="busy"
                  @click="openMoveResources(section)"
                >
                  {{ t("sections.manage.moveResources") }}
                </button>

                <button
                  v-if="!section.archived_at"
                  type="button"
                  class="section-menu-item"
                  role="menuitem"
                  :disabled="busy"
                  @click="requestArchive(section)"
                >
                  {{ t("sections.manage.archive") }}
                </button>
                <button
                  v-else
                  type="button"
                  class="section-menu-item"
                  role="menuitem"
                  :disabled="busy"
                  @click="setArchived(section, false)"
                >
                  {{ t("sections.manage.unarchive") }}
                </button>

                <div class="section-menu-divider" role="separator" />

                <button
                  type="button"
                  class="section-menu-item danger"
                  role="menuitem"
                  :disabled="busy || !isEmptySection(section)"
                  :title="
                    !isEmptySection(section)
                      ? t('sections.manage.deleteDisabledHint')
                      : undefined
                  "
                  @click="requestDelete(section)"
                >
                  <span>{{ t("sections.manage.delete") }}</span>
                  <small v-if="!isEmptySection(section)">
                    {{ t("sections.manage.deleteDisabledHint") }}
                  </small>
                </button>
              </div>
            </div>
          </div>
        </div>

        <div
          v-if="archiveConfirmId === section.id"
          class="section-inline-confirm warning"
          role="alert"
        >
          <div>
            <strong>{{
              t("sections.manage.archiveConfirmTitle", { name: section.name })
            }}</strong>
            <p>
              {{
                t("sections.manage.archiveConfirmResources", {
                  owned: section.owned_resource_count,
                  shared: section.incoming_share_count,
                })
              }}
            </p>
          </div>
          <div class="section-inline-confirm-actions">
            <button
              type="button"
              class="section-action-btn"
              :disabled="busy"
              @click="archiveConfirmId = null"
            >
              {{ t("common.cancel") }}
            </button>
            <button
              type="button"
              class="section-action-btn confirm-warn"
              :disabled="busy"
              @click="setArchived(section, true)"
            >
              {{ t("sections.manage.archiveConfirmAction") }}
            </button>
          </div>
        </div>

        <div
          v-if="deleteConfirmId === section.id"
          class="section-inline-confirm danger"
          role="alert"
        >
          <div>
            <strong>{{
              t("sections.manage.deleteConfirmTitle", { name: section.name })
            }}</strong>
            <p>{{ t("sections.manage.deleteConfirmBody") }}</p>
          </div>
          <div class="section-inline-confirm-actions">
            <button
              type="button"
              class="section-action-btn"
              :disabled="busy"
              @click="deleteConfirmId = null"
            >
              {{ t("common.cancel") }}
            </button>
            <button
              type="button"
              class="section-action-btn confirm-danger"
              :disabled="busy"
              @click="confirmDelete(section)"
            >
              {{ t("sections.manage.deleteConfirmAction") }}
            </button>
          </div>
        </div>
      </li>
    </ul>

    <SectionFormDialog
      :open="formOpen"
      :section="editingSection"
      :templates="templates"
      @close="formOpen = false"
      @saved="onFormSaved"
    />

    <SectionMoveResourcesDialog
      :open="moveSourceSection !== null"
      :source-section="moveSourceSection"
      :destination-sections="moveDestinations"
      @close="moveSourceSection = null"
      @moved="onResourcesMoved"
    />
  </article>
</template>

<style scoped src="./settingsDocument.css"></style>
<style scoped>
.sections-header-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}
.sections-count-badge {
  font-size: 12px;
  font-weight: 650;
  color: var(--fz-muted);
}
.sections-new-btn {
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
.sections-new-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.sections-owner-notice {
  margin: 18px 0 0;
  padding: 11px 14px;
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: var(--fz-surface-soft);
  color: var(--fz-muted);
  font-size: 12.5px;
}
.sections-toolbar {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  margin-top: 16px;
}
.sections-archived-toggle {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
  color: var(--fz-muted);
  cursor: pointer;
}
.sections-loading {
  margin-top: 16px;
  display: grid;
  gap: 10px;
}
.sections-skeleton {
  height: 76px;
  border-radius: 12px;
  border: 1px solid var(--fz-line);
  background: var(--fz-surface-soft);
}
.sections-error-box {
  margin-top: 16px;
  padding: 12px 14px;
  border-left: 3px solid var(--fz-negative);
  background: var(--fz-surface-soft);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.sections-error-box p {
  margin: 0;
  font-size: 13px;
  color: var(--fz-negative);
}
.sections-empty {
  margin-top: 20px;
  color: var(--fz-muted);
  font-size: 13.5px;
}
.sections-list {
  list-style: none;
  margin: 16px 0 0;
  padding: 0;
  display: grid;
  gap: 10px;
}
.section-row {
  padding: 14px 16px;
  border: 1px solid var(--fz-line);
  border-radius: 12px;
  background: var(--fz-surface);
  display: grid;
  gap: 10px;
}
.section-row.is-archived {
  opacity: 0.72;
  background: var(--fz-surface-soft);
}
.section-row-main {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
}
.section-identity {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  min-width: 0;
  flex: 1 1 260px;
}
.section-icon-wrap {
  position: relative;
  width: 36px;
  height: 36px;
  flex: 0 0 36px;
  display: grid;
  place-items: center;
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
}
.section-color-dot {
  position: absolute;
  top: -3px;
  right: -3px;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  border: 2px solid var(--fz-surface);
}
.section-copy {
  display: grid;
  gap: 6px;
  min-width: 0;
}
.section-title-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.section-title-line strong {
  font-size: 14px;
  font-weight: 660;
}
.section-slug {
  padding: 2px 6px;
  border-radius: 5px;
  background: var(--fz-surface-soft);
  color: var(--fz-muted);
  font-size: 11.5px;
}
.section-meta-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 12px;
}
.section-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid var(--fz-line);
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
  font-size: 11.5px;
  font-weight: 600;
}
.section-badge.inclusion {
  border-color: color-mix(in srgb, var(--fz-accent) 30%, var(--fz-line));
  background: var(--fz-accent-soft);
  color: var(--selected);
}
.section-badge.archived {
  border-color: color-mix(in srgb, var(--fz-negative) 30%, var(--fz-line));
  color: var(--fz-negative);
}
.section-counts {
  color: var(--fz-muted);
}
.section-row-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.section-reorder-group {
  display: inline-flex;
  gap: 4px;
}
.section-action-icon,
.section-action-btn {
  min-height: 32px;
  padding: 0 11px;
  border: 1px solid var(--fz-line);
  border-radius: 8px;
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
  font: inherit;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
}
.section-action-icon {
  width: 30px;
  padding: 0;
  display: inline-grid;
  place-items: center;
}
.section-menu-wrap {
  position: relative;
}
.section-menu-trigger svg {
  width: 15px;
  height: 15px;
  fill: currentColor;
}
.section-menu-trigger.active {
  border-color: color-mix(in srgb, var(--fz-ink) 26%, var(--fz-line));
  background: var(--fz-surface);
}
.section-row-menu {
  position: absolute;
  top: calc(100% + 6px);
  right: 0;
  z-index: 30;
  min-width: 220px;
  padding: 6px;
  display: grid;
  gap: 2px;
  border: 1px solid var(--fz-line);
  border-radius: 11px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  box-shadow: 0 16px 38px rgba(10, 18, 14, 0.18);
}
.section-menu-item {
  width: 100%;
  padding: 8px 10px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--fz-ink);
  display: grid;
  gap: 2px;
  text-align: left;
  font: inherit;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
}
.section-menu-item:hover:not(:disabled) {
  background: var(--fz-surface-soft);
}
.section-menu-item.danger {
  color: var(--fz-negative);
}
.section-menu-item.danger:hover:not(:disabled) {
  background: color-mix(in srgb, var(--fz-negative) 10%, var(--fz-surface));
}
.section-menu-item:disabled {
  opacity: 0.52;
  cursor: not-allowed;
}
.section-menu-item small {
  font-size: 11.5px;
  font-weight: 500;
  color: var(--fz-muted);
  line-height: 1.35;
}
.section-menu-divider {
  height: 1px;
  margin: 4px 6px;
  background: var(--fz-line);
}
.section-action-btn.danger:not(:disabled) {
  color: var(--fz-negative);
  border-color: color-mix(in srgb, var(--fz-negative) 32%, var(--fz-line));
}
.section-action-icon:disabled,
.section-action-btn:disabled {
  opacity: 0.42;
  cursor: not-allowed;
}
.section-inline-confirm {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding: 12px 14px;
  border-radius: 9px;
  border: 1px solid var(--fz-line);
  background: var(--fz-surface-soft);
  font-size: 12.5px;
}
.section-inline-confirm.warning {
  border-left: 3px solid #c6822c;
}
.section-inline-confirm.danger {
  border-left: 3px solid var(--fz-negative);
}
.section-inline-confirm p {
  margin: 4px 0 0;
  color: var(--fz-muted);
}
.section-inline-confirm-actions {
  display: flex;
  gap: 8px;
}
.section-action-btn.confirm-warn {
  background: #c6822c;
  color: #fff;
  border-color: #c6822c;
}
.section-action-btn.confirm-danger {
  background: var(--fz-negative);
  color: #fff;
  border-color: var(--fz-negative);
}
</style>
