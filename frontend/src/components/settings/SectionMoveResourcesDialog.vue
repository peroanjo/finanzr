<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { api, isWorkspaceContextChangedError, json } from "../../api/client";
import { useRequestGuard } from "../../composables/useRequestGuard";
import type {
  BalanceAccount,
  CashflowProject,
  TradedAccount,
  WorkspaceSection,
} from "../../types/api";

interface MovableResource {
  id: string;
  name: string;
  subtitle: string;
}

const props = defineProps<{
  open: boolean;
  sourceSection: WorkspaceSection | null;
  destinationSections: WorkspaceSection[];
}>();

const emit = defineEmits<{
  close: [];
  moved: [];
}>();

const { t } = useI18n();
const loadGuard = useRequestGuard();
const moveGuard = useRequestGuard();

const FOCUSABLE_SELECTOR =
  'input:not([disabled]), select:not([disabled]), textarea:not([disabled]), button:not([disabled]), [tabindex]:not([tabindex="-1"])';

const dialogRef = ref<HTMLElement>();
const resources = ref<MovableResource[]>([]);
const destinations = ref<Record<string, string>>({});
const loading = ref(false);
const movingId = ref<string | null>(null);
const error = ref("");
const status = ref("");

const isDialogVisible = computed(
  () => props.open && props.sourceSection !== null,
);

let previousFocus: HTMLElement | null = null;
let keydownBound = false;

function handleWindowKeydown(event: KeyboardEvent) {
  if (event.key !== "Escape") return;
  event.preventDefault();
  event.stopPropagation();
  event.stopImmediatePropagation();
  if (!movingId.value) {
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
  isDialogVisible,
  async (visible, wasVisible) => {
    if (visible) {
      if (!wasVisible) {
        previousFocus =
          document.activeElement instanceof HTMLElement
            ? document.activeElement
            : null;
      }
      bindDialogEvents();
      await nextTick();
      if (!isDialogVisible.value) return;
      const firstControl =
        dialogRef.value?.querySelector<HTMLElement>(FOCUSABLE_SELECTOR) ??
        dialogRef.value;
      firstControl?.focus();
    } else if (wasVisible) {
      unbindDialogEvents();
      restoreFocus();
    }
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  loadGuard.invalidate();
  moveGuard.invalidate();
  unbindDialogEvents();
  restoreFocus();
});

const resourceKind = computed<"account" | "real_estate">(() =>
  props.sourceSection?.engine === "cashflow_projects"
    ? "real_estate"
    : "account",
);

async function loadOwnedResources() {
  if (!props.open || !props.sourceSection) {
    loadGuard.invalidate();
    loading.value = false;
    return;
  }
  const isCurrent = loadGuard.start();
  const section = props.sourceSection;
  loading.value = true;
  error.value = "";
  status.value = "";
  resources.value = [];
  destinations.value = {};
  let superseded = false;
  try {
    const defaultDest = props.destinationSections[0]?.id ?? "";
    let loaded: MovableResource[];
    if (section.engine === "cashflow_projects") {
      const rows = await api<CashflowProject[]>(
        `/sections/${section.id}/projects`,
      );
      if (!isCurrent()) {
        superseded = true;
        return;
      }
      loaded = rows
        .filter((item) => !item.is_shared)
        .map((item) => ({
          id: item.id,
          name: item.name,
          subtitle: [item.platform, item.currency].filter(Boolean).join(" · "),
        }));
    } else {
      const rows = await api<Array<BalanceAccount | TradedAccount>>(
        `/sections/${section.id}/accounts`,
      );
      if (!isCurrent()) {
        superseded = true;
        return;
      }
      loaded = rows
        .filter((item) => !item.is_shared)
        .map((item) => ({
          id: item.id,
          name: item.name,
          subtitle: [item.platform, item.currency].filter(Boolean).join(" · "),
        }));
    }
    resources.value = loaded;
    const nextMap: Record<string, string> = {};
    for (const item of loaded) {
      nextMap[item.id] = defaultDest;
    }
    destinations.value = nextMap;
  } catch (reason) {
    if (!isCurrent() || isWorkspaceContextChangedError(reason)) {
      superseded = true;
      return;
    }
    error.value =
      reason instanceof Error && reason.message
        ? reason.message
        : t("sections.moveDialog.loadError");
  } finally {
    if (!superseded && isCurrent()) {
      loading.value = false;
    }
  }
}

watch(
  () => [props.open, props.sourceSection?.id],
  ([open, sectionId]) => {
    if (open && sectionId) {
      void loadOwnedResources();
    } else {
      loadGuard.invalidate();
      moveGuard.invalidate();
      loading.value = false;
      movingId.value = null;
    }
  },
  { immediate: true },
);

async function moveResource(item: MovableResource) {
  const destId = destinations.value[item.id];
  if (!destId || movingId.value) return;
  const isCurrent = moveGuard.start();
  movingId.value = item.id;
  error.value = "";
  status.value = "";
  try {
    await api<WorkspaceSection>(
      `/sections/${destId}/move-resource`,
      json("POST", {
        kind: resourceKind.value,
        resource_id: item.id,
      }),
    );
    if (!isCurrent()) return;
    const destName =
      props.destinationSections.find((section) => section.id === destId)
        ?.name ?? "";
    resources.value = resources.value.filter((row) => row.id !== item.id);
    status.value = t("sections.moveDialog.movedSuccess", {
      name: item.name,
      destination: destName,
    });
    emit("moved");
  } catch (reason) {
    if (!isCurrent() || isWorkspaceContextChangedError(reason)) return;
    error.value =
      reason instanceof Error && reason.message
        ? reason.message
        : t("sections.moveDialog.moveError");
  } finally {
    if (isCurrent()) {
      movingId.value = null;
    }
  }
}
</script>

<template>
  <div
    v-if="props.open && props.sourceSection"
    class="move-dialog-backdrop"
    role="presentation"
    @mousedown.self="!movingId && emit('close')"
    @keydown.esc.stop="!movingId && emit('close')"
  >
    <div
      ref="dialogRef"
      class="move-dialog"
      role="dialog"
      aria-modal="true"
      aria-labelledby="move-resources-title"
      tabindex="-1"
    >
      <header class="move-dialog-header">
        <h4 id="move-resources-title">
          {{
            t("sections.moveDialog.title", { name: props.sourceSection.name })
          }}
        </h4>
        <button
          type="button"
          class="move-dialog-close"
          :disabled="movingId !== null"
          :aria-label="t('common.close')"
          @click="emit('close')"
        >
          ×
        </button>
      </header>

      <p class="move-dialog-description">
        {{ t("sections.moveDialog.description") }}
      </p>

      <p v-if="error" class="move-dialog-error" role="alert">{{ error }}</p>
      <p v-if="status" class="move-dialog-status" role="status">{{ status }}</p>

      <p v-if="loading" class="move-dialog-empty">
        {{ t("sections.moveDialog.loading") }}
      </p>
      <p
        v-else-if="!props.destinationSections.length"
        class="move-dialog-empty"
      >
        {{ t("sections.moveDialog.noDestinations") }}
      </p>
      <p v-else-if="!resources.length" class="move-dialog-empty">
        {{ t("sections.moveDialog.noOwnedResources") }}
      </p>
      <ul v-else class="move-resource-list">
        <li v-for="item in resources" :key="item.id" class="move-resource-row">
          <div class="move-resource-meta">
            <strong>{{ item.name }}</strong>
            <small v-if="item.subtitle">{{ item.subtitle }}</small>
          </div>
          <div class="move-resource-actions">
            <select
              v-model="destinations[item.id]"
              :aria-label="
                t('sections.moveDialog.destinationLabel', { name: item.name })
              "
              :disabled="movingId !== null"
            >
              <option
                v-for="dest in props.destinationSections"
                :key="dest.id"
                :value="dest.id"
              >
                {{ dest.name }}
              </option>
            </select>
            <button
              type="button"
              class="move-resource-btn"
              :disabled="movingId !== null || !destinations[item.id]"
              @click="moveResource(item)"
            >
              {{
                movingId === item.id
                  ? t("sections.moveDialog.movingAction")
                  : t("sections.moveDialog.moveAction")
              }}
            </button>
          </div>
        </li>
      </ul>

      <footer class="move-dialog-footer">
        <button
          type="button"
          class="btn-secondary"
          :disabled="movingId !== null"
          @click="emit('close')"
        >
          {{ t("common.close") }}
        </button>
      </footer>
    </div>
  </div>
</template>

<style scoped>
.move-dialog-backdrop {
  position: fixed;
  inset: 0;
  z-index: 120;
  display: grid;
  place-items: center;
  padding: 20px;
  background: rgba(5, 10, 7, 0.5);
  backdrop-filter: blur(6px);
}
.move-dialog {
  width: min(560px, 100%);
  max-height: calc(100dvh - 40px);
  overflow-y: auto;
  padding: 24px;
  border: 1px solid var(--fz-line);
  border-radius: 16px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  box-shadow: 0 24px 72px rgba(0, 0, 0, 0.28);
}
.move-dialog-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.move-dialog-header h4 {
  margin: 0;
  font-size: 18px;
  font-weight: 680;
}
.move-dialog-close {
  width: 32px;
  height: 32px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--fz-muted);
  font-size: 22px;
  cursor: pointer;
}
.move-dialog-description {
  margin: 8px 0 16px;
  color: var(--fz-muted);
  font-size: 13px;
  line-height: 1.5;
}
.move-dialog-error {
  margin: 0 0 12px;
  padding: 10px 12px;
  border-left: 3px solid var(--fz-negative);
  background: color-mix(in srgb, var(--fz-negative) 8%, var(--fz-surface));
  color: var(--fz-negative);
  font-size: 12.5px;
}
.move-dialog-status {
  margin: 0 0 12px;
  padding: 10px 12px;
  border-left: 3px solid var(--fz-accent);
  background: var(--fz-accent-soft);
  color: var(--fz-ink);
  font-size: 12.5px;
}
.move-dialog-empty {
  margin: 16px 0;
  color: var(--fz-muted);
  font-size: 13px;
}
.move-resource-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 8px;
}
.move-resource-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--fz-line);
  border-radius: 10px;
  background: var(--fz-surface-soft);
}
.move-resource-meta {
  display: grid;
  gap: 2px;
  min-width: 0;
}
.move-resource-meta strong {
  font-size: 13px;
}
.move-resource-meta small {
  color: var(--fz-muted);
  font-size: 11.5px;
}
.move-resource-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.move-resource-actions select {
  min-height: 34px;
  padding: 4px 8px;
  border: 1px solid var(--fz-line);
  border-radius: 7px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  font: inherit;
  font-size: 12.5px;
}
.move-resource-btn {
  min-height: 34px;
  padding: 0 12px;
  border: 0;
  border-radius: 7px;
  background: var(--fz-accent);
  color: var(--fz-surface);
  font: inherit;
  font-size: 12.5px;
  font-weight: 700;
  cursor: pointer;
}
.move-resource-btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.move-dialog-footer {
  display: flex;
  justify-content: flex-end;
  margin-top: 18px;
}
.btn-secondary {
  min-height: 36px;
  padding: 0 14px;
  border: 1px solid var(--fz-line);
  border-radius: 8px;
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
  font: inherit;
  font-size: 13px;
  font-weight: 650;
  cursor: pointer;
}
</style>
