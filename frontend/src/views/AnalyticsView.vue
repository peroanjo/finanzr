<script setup lang="ts">
import {
  computed,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  watch,
} from "vue";
import { useRoute, useRouter } from "vue-router";
import { useI18n } from "vue-i18n";
import { api } from "../api/client";
import { registerMessages } from "../i18n";
import { analyticsMessages } from "../i18n/analyticsMessages";
import { useSessionStore } from "../stores/session";
import AnalyticsWidgetBuilder from "../components/analytics/AnalyticsWidgetBuilder.vue";
import AnalyticsWidgetRenderer from "../components/analytics/AnalyticsWidgetRenderer.vue";
import type {
  AnalyticsBoard,
  AnalyticsBoardExecuteResponse,
  AnalyticsCatalog,
  AnalyticsPreset,
  AnalyticsQueryResult,
  AnalyticsVisibility,
  AnalyticsWidget,
} from "../types/api";
import "./analytics.css";

registerMessages(analyticsMessages);

const { t } = useI18n();
const session = useSessionStore();
const route = useRoute();
const router = useRouter();

const catalog = ref<AnalyticsCatalog | null>(null);
const boards = ref<AnalyticsBoard[]>([]);
const activeBoardId = ref<string | null>(null);
const widgetResults = ref<Record<string, AnalyticsQueryResult>>({});
const boardExecutionCache = new Map<string, AnalyticsBoardExecuteResponse>();
const loading = ref(true);
const executing = ref(false);
const error = ref("");
let executeSeq = 0;

const builderOpen = ref(false);
const builderMode = ref<"explore" | "create" | "edit">("explore");
const editingWidget = ref<AnalyticsWidget | null>(null);
const initialPreset = ref<AnalyticsPreset | null>(null);

const boardDialogOpen = ref(false);
const editingBoard = ref<AnalyticsBoard | null>(null);
const boardSaving = ref(false);
const boardError = ref("");
const boardForm = reactive({
  name: "",
  description: "",
  visibility: "private" as AnalyticsVisibility,
});

type PendingDelete =
  | { kind: "board"; board: AnalyticsBoard }
  | { kind: "widget"; board: AnalyticsBoard; widget: AnalyticsWidget };

const pendingDelete = ref<PendingDelete | null>(null);
const deleting = ref(false);
const deleteError = ref("");
const updatingWidgetMetrics = reactive<Record<string, boolean>>({});
const boardMenuOpen = ref(false);
const boardMenuRef = ref<HTMLElement | null>(null);

const isDemo = computed(() => session.user?.role === "demo");
const canPublish = computed(() => Boolean(catalog.value?.can_publish));
const isSharedWorkspace = computed(() =>
  Boolean(
    session.activeWorkspace?.is_shared ||
    session.activeWorkspace?.is_personal === false,
  ),
);
const hasTopbarTarget = ref(false);

const workspaceBoards = computed(() =>
  boards.value.filter((board) => board.visibility === "workspace"),
);
const privateBoards = computed(() =>
  boards.value.filter((board) => board.visibility === "private"),
);
const orderedBoards = computed(() => [
  ...workspaceBoards.value,
  ...privateBoards.value,
]);
const activeBoard = computed(
  () => boards.value.find((board) => board.id === activeBoardId.value) ?? null,
);

async function loadAll(preferredBoardId?: string | null) {
  loading.value = true;
  error.value = "";
  try {
    const [catRes, boardsRes] = await Promise.all([
      api<AnalyticsCatalog>("/analytics/catalog"),
      api<AnalyticsBoard[]>("/analytics/boards"),
    ]);
    catalog.value = catRes;
    boards.value = boardsRes;

    const routeBoardId =
      typeof route.params.boardId === "string" ? route.params.boardId : null;
    const candidate =
      preferredBoardId ?? routeBoardId ?? activeBoardId.value ?? null;
    const matched = boardsRes.find((b) => b.id === candidate);
    activeBoardId.value = matched ? matched.id : (boardsRes[0]?.id ?? null);

    if (activeBoardId.value) {
      await executeBoard(activeBoardId.value);
    } else {
      widgetResults.value = {};
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : t("common.error");
  } finally {
    loading.value = false;
  }
}

async function executeBoard(boardId: string, options?: { force?: boolean }) {
  const cached = !options?.force ? boardExecutionCache.get(boardId) : undefined;
  if (cached) {
    widgetResults.value = cached.results;
    const idx = boards.value.findIndex((item) => item.id === boardId);
    if (idx >= 0) boards.value[idx] = cached.board;
    return;
  }

  const seq = ++executeSeq;
  executing.value = true;
  try {
    const res = await api<AnalyticsBoardExecuteResponse>(
      `/analytics/boards/${boardId}/execute`,
    );
    boardExecutionCache.set(boardId, res);
    if (seq !== executeSeq || activeBoardId.value !== boardId) return;
    widgetResults.value = res.results;
    const idx = boards.value.findIndex((item) => item.id === boardId);
    if (idx >= 0) {
      boards.value[idx] = res.board;
    }
  } catch (err) {
    if (seq === executeSeq) {
      error.value = err instanceof Error ? err.message : t("common.error");
    }
  } finally {
    if (seq === executeSeq) {
      executing.value = false;
    }
  }
}

async function selectBoard(boardId: string) {
  boardMenuOpen.value = false;
  if (activeBoardId.value === boardId) return;
  activeBoardId.value = boardId;
  void router.replace(`/analisis/${boardId}`);
  await executeBoard(boardId);
}

function toggleBoardMenu() {
  boardMenuOpen.value = !boardMenuOpen.value;
}

function closeBoardMenu() {
  boardMenuOpen.value = false;
}

function openCreateBoard() {
  closeBoardMenu();
  editingBoard.value = null;
  boardForm.name = "";
  boardForm.description = "";
  boardForm.visibility = "private";
  boardError.value = "";
  boardDialogOpen.value = true;
}

function openEditBoard(board: AnalyticsBoard) {
  closeBoardMenu();
  editingBoard.value = board;
  boardForm.name = board.name;
  boardForm.description = board.description;
  boardForm.visibility = board.visibility;
  boardError.value = "";
  boardDialogOpen.value = true;
}

async function submitBoard() {
  boardError.value = "";
  if (!boardForm.name.trim()) {
    boardError.value = t("common.required");
    return;
  }
  boardSaving.value = true;
  try {
    if (editingBoard.value) {
      const updated = await api<AnalyticsBoard>(
        `/analytics/boards/${editingBoard.value.id}`,
        {
          method: "PATCH",
          body: JSON.stringify({
            name: boardForm.name.trim(),
            description: boardForm.description.trim(),
            visibility: boardForm.visibility,
          }),
        },
      );
      const idx = boards.value.findIndex((b) => b.id === updated.id);
      if (idx >= 0) boards.value[idx] = updated;
      boardDialogOpen.value = false;
    } else {
      const created = await api<AnalyticsBoard>("/analytics/boards", {
        method: "POST",
        body: JSON.stringify({
          name: boardForm.name.trim(),
          description: boardForm.description.trim(),
          visibility: boardForm.visibility,
        }),
      });
      boards.value.push(created);
      boardDialogOpen.value = false;
      activeBoardId.value = created.id;
      widgetResults.value = {};
      await router.replace(`/analisis/${created.id}`);
    }
  } catch (err) {
    boardError.value = err instanceof Error ? err.message : t("common.error");
  } finally {
    boardSaving.value = false;
  }
}

async function toggleBoardVisibility(board: AnalyticsBoard) {
  closeBoardMenu();
  const nextVisibility: AnalyticsVisibility =
    board.visibility === "private" ? "workspace" : "private";
  try {
    const updated = await api<AnalyticsBoard>(`/analytics/boards/${board.id}`, {
      method: "PATCH",
      body: JSON.stringify({ visibility: nextVisibility }),
    });
    const idx = boards.value.findIndex((b) => b.id === updated.id);
    if (idx >= 0) boards.value[idx] = updated;
  } catch (err) {
    error.value = err instanceof Error ? err.message : t("common.error");
  }
}

function requestDeleteBoard(board: AnalyticsBoard) {
  closeBoardMenu();
  deleteError.value = "";
  pendingDelete.value = { kind: "board", board };
}

function recalculateActiveBoard(boardId: string) {
  closeBoardMenu();
  void executeBoard(boardId, { force: true });
}

function requestDeleteWidget(board: AnalyticsBoard, widget: AnalyticsWidget) {
  deleteError.value = "";
  pendingDelete.value = { kind: "widget", board, widget };
}

function closeDeleteDialog() {
  if (deleting.value) return;
  pendingDelete.value = null;
  deleteError.value = "";
}

async function confirmDelete() {
  const target = pendingDelete.value;
  if (!target || deleting.value) return;
  deleting.value = true;
  deleteError.value = "";
  try {
    if (target.kind === "board") {
      const board = target.board;
      await api(`/analytics/boards/${board.id}`, { method: "DELETE" });
      boardExecutionCache.delete(board.id);
      boards.value = boards.value.filter((item) => item.id !== board.id);
      activeBoardId.value = boards.value[0]?.id ?? null;
      pendingDelete.value = null;
      if (activeBoardId.value) {
        void router.replace(`/analisis/${activeBoardId.value}`);
        await executeBoard(activeBoardId.value);
      } else {
        widgetResults.value = {};
        void router.replace("/analisis");
      }
    } else {
      const { board, widget } = target;
      await api(`/analytics/boards/${board.id}/widgets/${widget.id}`, {
        method: "DELETE",
      });
      boardExecutionCache.delete(board.id);
      pendingDelete.value = null;
      await executeBoard(board.id, { force: true });
    }
  } catch (err) {
    deleteError.value = err instanceof Error ? err.message : t("common.error");
  } finally {
    deleting.value = false;
  }
}

function openExplorer(preset?: AnalyticsPreset) {
  builderMode.value = "explore";
  editingWidget.value = null;
  initialPreset.value = preset ?? null;
  builderOpen.value = true;
}

function openAddWidget(preset?: AnalyticsPreset) {
  builderMode.value = "create";
  editingWidget.value = null;
  initialPreset.value = preset ?? null;
  builderOpen.value = true;
}

function openEditWidget(widget: AnalyticsWidget) {
  builderMode.value = "edit";
  editingWidget.value = widget;
  initialPreset.value = null;
  builderOpen.value = true;
}

async function handleWidgetSaved(payload: {
  boardId: string;
  widget: AnalyticsWidget;
}) {
  builderOpen.value = false;
  activeBoardId.value = payload.boardId;
  boardExecutionCache.delete(payload.boardId);
  await executeBoard(payload.boardId, { force: true });
}

async function refreshCatalog() {
  try {
    catalog.value = await api<AnalyticsCatalog>("/analytics/catalog");
  } catch (err) {
    error.value = err instanceof Error ? err.message : t("common.error");
  }
}

async function toggleWidgetSpan(
  board: AnalyticsBoard,
  widget: AnalyticsWidget,
) {
  const prevSpan = widget.layout_span;
  const nextSpan = prevSpan === "full" ? "half" : "full";
  widget.layout_span = nextSpan;
  try {
    const updated = await api<AnalyticsWidget>(
      `/analytics/boards/${board.id}/widgets/${widget.id}`,
      {
        method: "PATCH",
        body: JSON.stringify({ layout_span: nextSpan }),
      },
    );
    widget.layout_span = updated.layout_span;
    const cached = boardExecutionCache.get(board.id);
    if (cached) {
      const cachedWidget = cached.board.widgets.find((w) => w.id === widget.id);
      if (cachedWidget) cachedWidget.layout_span = updated.layout_span;
    }
  } catch (err) {
    widget.layout_span = prevSpan;
    error.value = err instanceof Error ? err.message : t("common.error");
  }
}

async function updateWidgetMetrics(
  board: AnalyticsBoard,
  widget: AnalyticsWidget,
  metrics: string[],
) {
  if (!metrics.length) return;
  updatingWidgetMetrics[widget.id] = true;
  error.value = "";
  const nextDefinition = {
    ...(JSON.parse(
      JSON.stringify(widget.definition),
    ) as AnalyticsWidget["definition"]),
    metrics: [...metrics],
  };
  try {
    if (board.can_edit && !isDemo.value) {
      const updated = await api<AnalyticsWidget>(
        `/analytics/boards/${board.id}/widgets/${widget.id}`,
        {
          method: "PATCH",
          body: JSON.stringify({ definition: nextDefinition }),
        },
      );
      widget.definition = updated.definition;
    } else {
      widget.definition = nextDefinition;
    }
    const freshResult = await api<AnalyticsQueryResult>("/analytics/query", {
      method: "POST",
      body: JSON.stringify(widget.definition),
    });
    widgetResults.value = {
      ...widgetResults.value,
      [widget.id]: freshResult,
    };
    const cached = boardExecutionCache.get(board.id);
    if (cached) {
      cached.results = {
        ...cached.results,
        [widget.id]: freshResult,
      };
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : t("common.error");
  } finally {
    updatingWidgetMetrics[widget.id] = false;
  }
}

async function moveWidget(board: AnalyticsBoard, index: number, delta: -1 | 1) {
  const target = index + delta;
  if (target < 0 || target >= board.widgets.length) return;
  const ids = board.widgets.map((w) => w.id);
  const [moved] = ids.splice(index, 1);
  ids.splice(target, 0, moved);
  try {
    const updated = await api<AnalyticsBoard>(
      `/analytics/boards/${board.id}/widgets/reorder`,
      {
        method: "POST",
        body: JSON.stringify({ widget_ids: ids }),
      },
    );
    const idx = boards.value.findIndex((item) => item.id === updated.id);
    if (idx >= 0) boards.value[idx] = updated;
    const cached = boardExecutionCache.get(board.id);
    if (cached) cached.board = updated;
  } catch (err) {
    error.value = err instanceof Error ? err.message : t("common.error");
  }
}

function handleWindowKeydown(event: KeyboardEvent) {
  if (event.key !== "Escape") return;
  if (boardMenuOpen.value) {
    closeBoardMenu();
  } else if (pendingDelete.value) {
    closeDeleteDialog();
  } else if (boardDialogOpen.value && !boardSaving.value) {
    boardDialogOpen.value = false;
  }
}

function handleDocumentPointerDown(event: Event) {
  if (!boardMenuOpen.value) return;
  const target = event.target as Node | null;
  if (boardMenuRef.value && target && !boardMenuRef.value.contains(target)) {
    closeBoardMenu();
  }
}

onMounted(() => {
  hasTopbarTarget.value = Boolean(
    document.getElementById("app-topbar-page-actions"),
  );
  window.addEventListener("keydown", handleWindowKeydown);
  document.addEventListener("pointerdown", handleDocumentPointerDown);
  void loadAll();
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleWindowKeydown);
  document.removeEventListener("pointerdown", handleDocumentPointerDown);
});

watch(
  () => session.user?.active_workspace_id,
  (nextId, prevId) => {
    if (nextId && prevId && nextId !== prevId) {
      boardExecutionCache.clear();
      activeBoardId.value = null;
      void loadAll(null);
    }
  },
);
</script>

<template>
  <section class="analytics-page" aria-live="polite">
    <Teleport v-if="hasTopbarTarget && !isDemo" to="#app-topbar-page-actions">
      <div class="analytics-topbar-actions">
        <button
          type="button"
          class="analytics-topbar-btn"
          @click="openCreateBoard"
        >
          + {{ t("analytics.newBoard") }}
        </button>
      </div>
    </Teleport>

    <div v-if="!hasTopbarTarget" class="analytics-hero">
      <p class="analytics-subtitle">{{ t("analytics.subtitle") }}</p>
      <div class="analytics-hero-actions">
        <button
          v-if="!isDemo"
          type="button"
          class="analytics-primary-btn"
          @click="openCreateBoard"
        >
          + {{ t("analytics.newBoard") }}
        </button>
      </div>
    </div>

    <p v-if="error" class="analytics-error">{{ error }}</p>
    <p v-if="loading" class="analytics-loading">{{ t("analytics.loading") }}</p>

    <template v-else>
      <div v-if="boards.length" class="analytics-board-bar">
        <div
          class="analytics-board-pills"
          role="group"
          :aria-label="t('analytics.title')"
        >
          <template v-for="(board, idx) in orderedBoards" :key="board.id">
            <span
              v-if="
                isSharedWorkspace &&
                idx > 0 &&
                orderedBoards[idx - 1].visibility === 'workspace' &&
                board.visibility === 'private'
              "
              class="analytics-board-divider"
              aria-hidden="true"
            />
            <button
              type="button"
              class="analytics-board-pill"
              :aria-pressed="board.id === activeBoardId"
              @click="selectBoard(board.id)"
            >
              <span>{{ board.name }}</span>
              <small
                v-if="isSharedWorkspace"
                class="analytics-board-tag"
                :class="`is-${board.visibility}`"
              >
                {{ t(`analytics.boards.visibility.${board.visibility}`) }}
              </small>
            </button>
          </template>
        </div>

        <div v-if="activeBoard" class="analytics-board-actions">
          <button
            v-if="activeBoard.can_edit"
            type="button"
            class="analytics-bar-btn is-primary"
            @click="openAddWidget()"
          >
            + {{ t("analytics.addWidget") }}
          </button>

          <div ref="boardMenuRef" class="analytics-board-menu-wrap">
            <button
              type="button"
              class="analytics-menu-trigger"
              :class="{ active: boardMenuOpen }"
              :aria-label="t('analytics.boardOptions')"
              :title="t('analytics.boardOptions')"
              aria-haspopup="menu"
              :aria-expanded="boardMenuOpen"
              @click="toggleBoardMenu"
            >
              <svg viewBox="0 0 20 20" aria-hidden="true">
                <circle cx="4.5" cy="10" r="1.4" />
                <circle cx="10" cy="10" r="1.4" />
                <circle cx="15.5" cy="10" r="1.4" />
              </svg>
            </button>

            <div
              v-if="boardMenuOpen"
              class="analytics-board-menu"
              role="menu"
              :aria-label="t('analytics.boardOptions')"
            >
              <button
                v-if="activeBoard.can_edit"
                type="button"
                class="analytics-menu-item"
                role="menuitem"
                @click="openEditBoard(activeBoard)"
              >
                <svg viewBox="0 0 20 20" aria-hidden="true">
                  <path
                    d="M13.8 3.6a1.8 1.8 0 0 1 2.6 2.6L7.4 15.2l-3.6.9.9-3.6Z"
                  />
                </svg>
                <span>{{ t("analytics.editBoard") }}</span>
              </button>

              <button
                v-if="
                  isSharedWorkspace &&
                  activeBoard.can_edit &&
                  (activeBoard.visibility === 'workspace' ||
                    activeBoard.can_publish)
                "
                type="button"
                class="analytics-menu-item"
                role="menuitem"
                @click="toggleBoardVisibility(activeBoard)"
              >
                <svg viewBox="0 0 20 20" aria-hidden="true">
                  <circle cx="7.5" cy="7" r="2.6" />
                  <path d="M2.8 15.5c0-2.5 2.1-4.2 4.7-4.2s4.7 1.7 4.7 4.2" />
                  <path
                    d="M13.5 5.2a2.2 2.2 0 0 1 0 4.2M15 11.6c1.5.5 2.5 1.8 2.5 3.9"
                  />
                </svg>
                <span>{{
                  activeBoard.visibility === "private"
                    ? t("analytics.boards.visibility.publishAction")
                    : t("analytics.boards.visibility.unpublishAction")
                }}</span>
              </button>

              <button
                type="button"
                class="analytics-menu-item"
                role="menuitem"
                :disabled="executing"
                @click="recalculateActiveBoard(activeBoard.id)"
              >
                <svg
                  viewBox="0 0 20 20"
                  aria-hidden="true"
                  :class="{ spinning: executing }"
                >
                  <path d="M16 10a6 6 0 1 1-1.5-4M16 4v3.5h-3.5" />
                </svg>
                <span class="analytics-menu-item-copy">
                  <strong>{{ t("analytics.refresh") }}</strong>
                  <small>{{ t("analytics.recalculateHint") }}</small>
                </span>
              </button>

              <template v-if="activeBoard.can_edit">
                <div class="analytics-menu-divider" role="separator" />
                <button
                  type="button"
                  class="analytics-menu-item is-danger"
                  role="menuitem"
                  @click="requestDeleteBoard(activeBoard)"
                >
                  <svg viewBox="0 0 20 20" aria-hidden="true">
                    <path
                      d="M4.5 6h11M8 6V4.2h4V6m-6 0 .7 9.6a1.4 1.4 0 0 0 1.4 1.3h3.8a1.4 1.4 0 0 0 1.4-1.3L14 6"
                    />
                  </svg>
                  <span>{{ t("analytics.deleteBoard") }}</span>
                </button>
              </template>
            </div>
          </div>
        </div>
      </div>

      <section v-if="activeBoard" class="analytics-board-shell">
        <p v-if="activeBoard.description" class="analytics-board-desc">
          {{ activeBoard.description }}
        </p>

        <div v-if="!activeBoard.widgets.length" class="analytics-empty-card">
          <h3>{{ t("analytics.emptyWidgetsTitle") }}</h3>
          <p>{{ t("analytics.emptyWidgetsBody") }}</p>
          <div
            v-if="activeBoard.can_edit && catalog"
            class="analytics-preset-grid"
          >
            <button
              v-for="preset in catalog.presets"
              :key="preset.key"
              type="button"
              class="analytics-preset-card"
              @click="openAddWidget(preset)"
            >
              <strong>{{ t(`analytics.presets.${preset.key}.title`) }}</strong>
              <span>{{
                t(`analytics.presets.${preset.key}.description`)
              }}</span>
            </button>
          </div>
        </div>

        <div v-else class="analytics-widget-grid">
          <article
            v-for="(widget, index) in activeBoard.widgets"
            :key="widget.id"
            class="analytics-widget-card"
            :class="`span-${widget.layout_span}`"
          >
            <header class="analytics-widget-head">
              <div>
                <h3>{{ widget.title }}</h3>
                <p v-if="widget.description">{{ widget.description }}</p>
              </div>
              <div
                v-if="activeBoard.can_edit"
                class="analytics-widget-controls"
              >
                <button
                  type="button"
                  class="analytics-icon-btn"
                  :disabled="index === 0"
                  :title="t('analytics.widget.moveUp')"
                  @click="moveWidget(activeBoard, index, -1)"
                >
                  ←
                </button>
                <button
                  type="button"
                  class="analytics-icon-btn"
                  :disabled="index === activeBoard.widgets.length - 1"
                  :title="t('analytics.widget.moveDown')"
                  @click="moveWidget(activeBoard, index, 1)"
                >
                  →
                </button>
                <button
                  type="button"
                  class="analytics-icon-btn"
                  :title="
                    widget.layout_span === 'full'
                      ? t('analytics.widget.toggleWidthHalf')
                      : t('analytics.widget.toggleWidthFull')
                  "
                  @click="toggleWidgetSpan(activeBoard, widget)"
                >
                  {{ widget.layout_span === "full" ? "½" : "↔" }}
                </button>
                <button
                  type="button"
                  class="analytics-icon-btn"
                  :title="t('analytics.widget.edit')"
                  @click="openEditWidget(widget)"
                >
                  ✎
                </button>
                <button
                  type="button"
                  class="analytics-icon-btn is-danger"
                  :title="t('analytics.widget.delete')"
                  @click="requestDeleteWidget(activeBoard, widget)"
                >
                  ×
                </button>
              </div>
            </header>

            <AnalyticsWidgetRenderer
              v-if="widgetResults[widget.id]"
              :result="widgetResults[widget.id]"
              :title="widget.title"
              :available-metrics="catalog?.metrics"
              :selected-metrics="widget.definition.metrics"
              :has-benchmarks="Boolean(widget.definition.benchmarks?.length)"
              :updating-metrics="Boolean(updatingWidgetMetrics[widget.id])"
              @update-metrics="updateWidgetMetrics(activeBoard, widget, $event)"
            />
          </article>
        </div>
      </section>

      <section v-else class="analytics-empty-card">
        <h3>{{ t("analytics.emptyBoardsTitle") }}</h3>
        <p>{{ t("analytics.emptyBoardsBody") }}</p>
        <div class="analytics-hero-actions">
          <button
            v-if="!isDemo"
            type="button"
            class="analytics-primary-btn"
            @click="openCreateBoard"
          >
            + {{ t("analytics.newBoard") }}
          </button>
          <button
            type="button"
            class="analytics-ghost-btn"
            :disabled="!catalog"
            @click="openExplorer()"
          >
            {{ t("analytics.explore") }}
          </button>
        </div>
        <div v-if="catalog" class="analytics-preset-grid">
          <button
            v-for="preset in catalog.presets"
            :key="preset.key"
            type="button"
            class="analytics-preset-card"
            @click="openExplorer(preset)"
          >
            <strong>{{ t(`analytics.presets.${preset.key}.title`) }}</strong>
            <span>{{ t(`analytics.presets.${preset.key}.description`) }}</span>
          </button>
        </div>
      </section>
    </template>

    <div
      v-if="boardDialogOpen"
      class="analytics-modal-backdrop"
      role="dialog"
      aria-modal="true"
      @mousedown.self="!boardSaving && (boardDialogOpen = false)"
    >
      <div class="analytics-board-dialog">
        <form class="analytics-dialog-form" @submit.prevent="submitBoard">
          <header class="analytics-dialog-head">
            <div class="analytics-dialog-head-copy">
              <p>{{ t("navigation.analytics") }}</p>
              <h2>
                {{
                  editingBoard
                    ? t("analytics.boards.form.editTitle")
                    : t("analytics.boards.form.createTitle")
                }}
              </h2>
            </div>
            <button
              type="button"
              class="analytics-dialog-close"
              :disabled="boardSaving"
              :aria-label="t('common.close')"
              @click="boardDialogOpen = false"
            >
              ×
            </button>
          </header>

          <div class="analytics-dialog-fields">
            <label class="analytics-field">
              <span>{{ t("analytics.boards.form.nameLabel") }}</span>
              <input
                v-model="boardForm.name"
                type="text"
                maxlength="120"
                required
                :placeholder="t('analytics.boards.form.namePlaceholder')"
              />
            </label>

            <label class="analytics-field">
              <span>{{ t("analytics.boards.form.descriptionLabel") }}</span>
              <textarea
                v-model="boardForm.description"
                rows="2"
                maxlength="500"
                :placeholder="t('analytics.boards.form.descriptionPlaceholder')"
              />
            </label>

            <div v-if="isSharedWorkspace" class="analytics-field">
              <span>{{ t("analytics.boards.form.visibilityLabel") }}</span>
              <div class="analytics-vis-choices">
                <label
                  class="analytics-vis-option"
                  :class="{ active: boardForm.visibility === 'private' }"
                >
                  <input
                    v-model="boardForm.visibility"
                    type="radio"
                    value="private"
                  />
                  <div>
                    <strong>{{
                      t("analytics.boards.visibility.private")
                    }}</strong>
                    <small>{{
                      t("analytics.boards.visibility.privateHint")
                    }}</small>
                  </div>
                </label>

                <label
                  class="analytics-vis-option"
                  :class="{
                    active: boardForm.visibility === 'workspace',
                    disabled: !canPublish,
                  }"
                >
                  <input
                    v-model="boardForm.visibility"
                    type="radio"
                    value="workspace"
                    :disabled="!canPublish"
                  />
                  <div>
                    <strong>{{
                      t("analytics.boards.visibility.workspace")
                    }}</strong>
                    <small>{{
                      canPublish
                        ? t("analytics.boards.visibility.workspaceHint")
                        : t("analytics.boards.visibility.viewerOnlyPrivate")
                    }}</small>
                  </div>
                </label>
              </div>
            </div>
          </div>

          <p v-if="boardError" class="analytics-dialog-error" role="alert">
            {{ boardError }}
          </p>

          <footer class="analytics-dialog-footer">
            <button
              type="button"
              class="analytics-dialog-btn"
              :disabled="boardSaving"
              @click="boardDialogOpen = false"
            >
              {{ t("common.cancel") }}
            </button>
            <button
              type="submit"
              class="analytics-dialog-btn is-primary"
              :disabled="boardSaving"
            >
              {{ boardSaving ? t("common.saving") : t("common.save") }}
            </button>
          </footer>
        </form>
      </div>
    </div>

    <div
      v-if="pendingDelete"
      class="analytics-modal-backdrop"
      role="dialog"
      aria-modal="true"
      @mousedown.self="closeDeleteDialog"
    >
      <div class="analytics-confirm-dialog">
        <header class="analytics-dialog-head">
          <div class="analytics-dialog-head-copy">
            <p>{{ t("navigation.analytics") }}</p>
            <h2>
              {{
                pendingDelete.kind === "board"
                  ? t("analytics.boards.form.deleteTitle", {
                      name: pendingDelete.board.name,
                    })
                  : t("analytics.widget.deleteTitle", {
                      title: pendingDelete.widget.title,
                    })
              }}
            </h2>
          </div>
          <button
            type="button"
            class="analytics-dialog-close"
            :disabled="deleting"
            :aria-label="t('common.close')"
            @click="closeDeleteDialog"
          >
            ×
          </button>
        </header>

        <p class="analytics-dialog-warning">
          {{
            pendingDelete.kind === "board"
              ? t("analytics.boards.form.deleteConfirm")
              : t("analytics.widget.deleteConfirm")
          }}
        </p>

        <p v-if="deleteError" class="analytics-dialog-error" role="alert">
          {{ deleteError }}
        </p>

        <footer class="analytics-dialog-footer">
          <button
            type="button"
            class="analytics-dialog-btn"
            :disabled="deleting"
            @click="closeDeleteDialog"
          >
            {{ t("common.cancel") }}
          </button>
          <button
            type="button"
            class="analytics-dialog-btn is-danger"
            :disabled="deleting"
            @click="confirmDelete"
          >
            {{ deleting ? t("common.saving") : t("common.confirmDeletion") }}
          </button>
        </footer>
      </div>
    </div>

    <AnalyticsWidgetBuilder
      v-if="builderOpen && catalog"
      :catalog="catalog"
      :mode="builderMode"
      :boards="boards"
      :initial-board-id="activeBoardId"
      :widget="editingWidget"
      :initial-preset="initialPreset"
      :is-demo="isDemo"
      @close="builderOpen = false"
      @saved="handleWidgetSaved"
      @benchmarks-changed="refreshCatalog"
    />
  </section>
</template>
