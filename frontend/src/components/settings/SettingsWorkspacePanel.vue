<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from "vue";
import WorkspaceSharingBoard from "./WorkspaceSharingBoard.vue";
import {
  resourceKey,
  type ResourceShare,
  type ShareResource,
  type WorkspaceShares,
} from "./workspaceSharing";
import WorkspaceVisibilityBadge from "../WorkspaceVisibilityBadge.vue";
import { useI18n } from "vue-i18n";
import { registerMessages } from "../../i18n";
import { workspaceMessages } from "../../i18n/workspaceMessages";
import { api, json } from "../../api/client";
import { clearChartCache } from "../../api/chartCache";
import { useSessionStore } from "../../stores/session";
import type { UserSession } from "../../types/api";

interface Member {
  id: string;
  name: string;
  email: string;
  role: string;
  is_self: boolean;
}
interface Settings {
  id: string;
  name: string;
  is_personal: boolean;
  role: string;
  members: Member[];
  invitations: { id: string; email: string; role: string }[];
}
registerMessages(workspaceMessages);
const { t } = useI18n();
const session = useSessionStore();
const settings = ref<Settings>();
const shares = ref<WorkspaceShares>();
const busy = ref(false);
const error = ref("");
const name = ref("");
const dialog = ref<HTMLDialogElement>();
const dialogInput = ref<HTMLInputElement>();
const dialogMode = ref<"create" | "join">("create");
const dialogValue = ref("");
const dialogError = ref("");
const workspaceOptions = computed(
  () =>
    session.user?.workspaces ??
    (settings.value
      ? [
          {
            id: settings.value.id,
            name: settings.value.name,
            is_shared: settings.value.members.length > 1,
          },
        ]
      : []),
);
const selectedWorkspace = computed(() =>
  settings.value
    ? {
        id: settings.value.id,
        name: settings.value.name,
        is_shared: settings.value.members.length > 1,
      }
    : workspaceOptions.value.find(
        (item) => item.id === session.user?.active_workspace_id,
      ),
);
const workspaceInitial = computed(
  () =>
    selectedWorkspace.value?.name.trim().slice(0, 1).toLocaleUpperCase() ?? "",
);
async function openDialog(mode: "create" | "join") {
  dialogMode.value = mode;
  dialogValue.value = "";
  dialogError.value = "";
  dialog.value?.showModal();
  await nextTick();
  dialogInput.value?.focus();
}
function closeDialog() {
  if (!busy.value) dialog.value?.close();
}
async function submitDialog() {
  if (busy.value || !dialogValue.value.trim()) return;
  busy.value = true;
  dialogError.value = "";
  try {
    await apply(
      api<UserSession>(
        dialogMode.value === "create"
          ? "/workspaces"
          : "/workspaces/invitations/accept",
        json(
          "POST",
          dialogMode.value === "create"
            ? { name: dialogValue.value.trim() }
            : { token: dialogValue.value.trim() },
        ),
      ),
    );
    dialog.value?.close();
    await load();
  } catch (reason) {
    dialogError.value =
      reason instanceof Error ? reason.message : t("workspace.failure");
  } finally {
    busy.value = false;
  }
}
const email = ref("");
const inviteRole = ref("editor");
const invitationCode = ref("");
const confirmArchive = ref(false);
const sharingError = ref("");
const sharingStatus = ref("");
async function load() {
  [settings.value, shares.value] = await Promise.all([
    api<Settings>("/workspaces/settings"),
    api<WorkspaceShares>("/workspaces/shares"),
  ]);
  name.value = settings.value.name;
}
async function run(action: () => Promise<unknown>) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await action();
    await load();
  } catch (reason) {
    error.value =
      reason instanceof Error ? reason.message : t("workspace.failure");
  } finally {
    busy.value = false;
  }
}
async function apply(response: Promise<UserSession>) {
  session.applySession(await response);
  localStorage.setItem("finanzr-workspace-revision", String(Date.now()));
}
function rename() {
  return run(() =>
    api("/workspaces/settings", json("PATCH", { name: name.value })).then(() =>
      session.restore(),
    ),
  );
}
function invite() {
  return run(async () => {
    const result = await api<{ token: string }>(
      "/workspaces/invitations",
      json("POST", { email: email.value, role: inviteRole.value }),
    );
    invitationCode.value = result.token;
    email.value = "";
  });
}
function memberRole(member: Member, role: string) {
  return run(() =>
    apply(
      api<UserSession>(
        `/workspaces/members/${member.id}`,
        json("PATCH", { role }),
      ),
    ),
  );
}
function removeMember(member: Member) {
  return run(() =>
    apply(
      api<UserSession>(`/workspaces/members/${member.id}`, {
        method: "DELETE",
      }),
    ),
  );
}
async function updateSharing(action: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  sharingError.value = "";
  sharingStatus.value = "";
  try {
    await action();
  } catch (reason) {
    sharingError.value =
      reason instanceof Error ? reason.message : t("workspace.failure");
  } finally {
    try {
      await load();
    } catch {
      sharingError.value ||= t("workspace.refreshSharingError");
    }
    busy.value = false;
  }
}
function shareResources(
  items: ShareResource[],
  access: string,
  targetSections?: Record<string, string | null>,
) {
  const target = settings.value?.id;
  if (!target || !items.length) return;
  return updateSharing(async () => {
    let completed = 0;
    for (const item of items) {
      const payload: Record<string, unknown> = {
        kind: item.kind,
        resource_id: item.id,
        target_id: target,
        access,
      };
      const targetSectionId = targetSections?.[resourceKey(item)];
      if (targetSectionId) {
        payload.target_section_id = targetSectionId;
      }
      await api("/workspaces/shares", json("POST", payload));
      clearChartCache();
      completed++;
      sharingStatus.value = t("workspace.sharedProgress", {
        count: completed,
        total: items.length,
      });
    }
    window.dispatchEvent(new CustomEvent("finanzr:sections-updated"));
  });
}
function changeSharePermission(share: ResourceShare, access: string) {
  return updateSharing(async () => {
    await api(`/workspaces/shares/${share.id}`, json("PATCH", { access }));
    clearChartCache();
    sharingStatus.value = t("workspace.permissionUpdated", {
      name: share.name,
    });
    window.dispatchEvent(new CustomEvent("finanzr:sections-updated"));
  });
}
function changeShareTargetSection(
  share: ResourceShare,
  targetSectionId: string,
) {
  return updateSharing(async () => {
    await api(
      `/workspaces/shares/${share.id}`,
      json("PATCH", { target_section_id: targetSectionId }),
    );
    clearChartCache();
    sharingStatus.value = t("workspace.targetSectionUpdated", {
      name: share.name,
    });
    window.dispatchEvent(new CustomEvent("finanzr:sections-updated"));
  });
}
function revokeShare(share: ResourceShare) {
  return updateSharing(async () => {
    await api(`/workspaces/shares/${share.id}`, { method: "DELETE" });
    clearChartCache();
    sharingStatus.value = t("workspace.stoppedSharing", { name: share.name });
    window.dispatchEvent(new CustomEvent("finanzr:sections-updated"));
  });
}
onMounted(() => run(async () => {}));
</script>

<template>
  <article class="workspace-panel" :aria-busy="busy">
    <header>
      <p>{{ t("workspace.subtitle") }}</p>
      <h3>{{ t("workspace.title") }}</h3>
    </header>
    <div class="workspace-toolbar">
      <label
        class="workspace-selection"
        :class="{
          'is-shared': selectedWorkspace?.is_shared,
          'is-disabled': busy || session.switchingWorkspace || !settings,
        }"
      >
        <span class="workspace-selection-face" aria-hidden="true">
          <span class="workspace-monogram">{{ workspaceInitial || "·" }}</span>
          <span class="workspace-selection-copy">
            <span class="workspace-selection-caption">{{
              t("workspace.activeSpace")
            }}</span>
            <span class="workspace-selection-name">{{
              selectedWorkspace?.name ?? t("workspace.loading")
            }}</span>
          </span>
          <WorkspaceVisibilityBadge
            v-if="selectedWorkspace"
            :shared="Boolean(selectedWorkspace.is_shared)"
          />
          <svg class="workspace-switch-icon" viewBox="0 0 20 20" fill="none">
            <path d="m7 7 3-3 3 3M7 13l3 3 3-3" />
          </svg>
        </span>
        <select
          :aria-label="t('workspace.configuring')"
          :value="settings?.id ?? session.user?.active_workspace_id ?? ''"
          :disabled="busy || session.switchingWorkspace || !settings"
          @change="
            run(() =>
              session.selectWorkspace(
                ($event.target as HTMLSelectElement).value,
              ),
            )
          "
        >
          <option
            v-for="item in workspaceOptions"
            :key="item.id"
            :value="item.id"
          >
            {{ item.name }} ·
            {{ t(item.is_shared ? "workspace.shared" : "workspace.private") }}
          </option>
        </select>
      </label>
      <div class="workspace-actions">
        <button
          class="workspace-create"
          type="button"
          :disabled="busy"
          @click="openDialog('create')"
        >
          <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
            <path d="M10 4v12M4 10h12" />
          </svg>
          {{ t("workspace.create") }}
        </button>
        <button
          class="workspace-join"
          type="button"
          :disabled="busy"
          @click="openDialog('join')"
        >
          <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
            <path
              d="M11 3h4a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1h-4M3 10h9m-3-3 3 3-3 3"
            />
          </svg>
          {{ t("workspace.join") }}
        </button>
      </div>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="busy" role="status">{{ t("workspace.loading") }}</p>
    <section v-if="settings">
      <h4 class="workspace-heading">
        <span>{{ settings.name }}</span>
        <WorkspaceVisibilityBadge :shared="settings.members.length > 1" />
      </h4>
      <p>{{ t("workspace.scopeHelp") }}</p>
      <form
        v-if="!settings.is_personal && settings.role === 'owner'"
        @submit.prevent="rename"
      >
        <label
          >{{ t("workspace.name")
          }}<input v-model="name" required maxlength="120" /></label
        ><button :disabled="busy">{{ t("workspace.rename") }}</button>
      </form>
      <h4>{{ t("workspace.members") }}</h4>
      <ul>
        <li v-for="member in settings.members" :key="member.id">
          <span
            >{{ member.name || member.email }}
            <small>{{ member.email }}</small></span
          >
          <select
            v-if="!settings.is_personal && settings.role === 'owner'"
            :value="member.role"
            :disabled="busy"
            :aria-label="
              t('workspace.memberRole', { name: member.name || member.email })
            "
            @change="
              memberRole(member, ($event.target as HTMLSelectElement).value)
            "
          >
            <option
              v-for="role in ['owner', 'editor', 'viewer']"
              :key="role"
              :value="role"
            >
              {{ t(`workspace.roles.${role}`) }}
            </option>
          </select>
          <small v-else>{{ t(`workspace.roles.${member.role}`) }}</small>
          <button
            v-if="
              !settings.is_personal &&
              (settings.role === 'owner' || member.is_self)
            "
            type="button"
            :disabled="busy"
            @click="removeMember(member)"
          >
            {{ t(member.is_self ? "workspace.leave" : "workspace.remove") }}
          </button>
        </li>
      </ul>
      <template v-if="!settings.is_personal && settings.role === 'owner'">
        <form @submit.prevent="invite">
          <label
            >{{ t("workspace.inviteEmail")
            }}<input v-model="email" type="email" required /></label
          ><label
            >{{ t("workspace.permission")
            }}<select v-model="inviteRole">
              <option value="editor">{{ t("workspace.roles.editor") }}</option>
              <option value="viewer">{{ t("workspace.roles.viewer") }}</option>
            </select></label
          ><button :disabled="busy">{{ t("workspace.invite") }}</button>
        </form>
        <p v-if="invitationCode" role="status">
          {{ t("workspace.inviteCreated")
          }}<code class="invitation-code">{{ invitationCode }}</code>
        </p>
        <ul>
          <li v-for="invitation in settings.invitations" :key="invitation.id">
            <span
              >{{ invitation.email }} ·
              {{ t(`workspace.roles.${invitation.role}`) }}</span
            ><button
              type="button"
              :disabled="busy"
              @click="
                run(() =>
                  api(`/workspaces/invitations/${invitation.id}`, {
                    method: 'DELETE',
                  }),
                )
              "
            >
              {{ t("workspace.cancelInvite") }}
            </button>
          </li>
        </ul>
      </template>
    </section>
    <WorkspaceSharingBoard
      v-if="shares && settings"
      :data="shares"
      :workspace-id="settings.id"
      :workspace-name="settings.name"
      :busy="busy"
      :error="sharingError"
      :status="sharingStatus"
      @share="shareResources"
      @revoke="revokeShare"
      @permission="changeSharePermission"
      @target-section="changeShareTargetSection"
    />
    <section
      v-if="settings && !settings.is_personal && settings.role === 'owner'"
    >
      <h4>{{ t("workspace.archive") }}</h4>
      <p>{{ t("workspace.archiveHelp") }}</p>
      <label class="confirmation"
        ><input v-model="confirmArchive" type="checkbox" />{{
          t("workspace.archiveConfirm")
        }}</label
      >
      <button
        :disabled="busy || !confirmArchive"
        type="button"
        @click="
          run(() =>
            apply(
              api<UserSession>('/workspaces/settings', { method: 'DELETE' }),
            ),
          )
        "
      >
        {{ t("workspace.archive") }}
      </button>
    </section>
    <dialog
      ref="dialog"
      class="workspace-action-dialog"
      aria-modal="true"
      aria-labelledby="workspace-action-title"
      :aria-busy="busy"
      @cancel.prevent="closeDialog"
      @keydown.stop
      @click.self="closeDialog"
    >
      <div class="workspace-dialog-body">
        <header class="workspace-dialog-header">
          <h3 id="workspace-action-title">
            {{
              t(dialogMode === "create" ? "workspace.create" : "workspace.join")
            }}
          </h3>
          <button
            type="button"
            :disabled="busy"
            :aria-label="t('common.close')"
            @click="closeDialog"
          >
            ×
          </button>
        </header>
        <p id="workspace-action-help">
          {{
            t(
              dialogMode === "create"
                ? "workspace.createHelp"
                : "workspace.joinHelp",
            )
          }}
        </p>
        <form @submit.prevent="submitDialog">
          <label
            >{{
              t(
                dialogMode === "create"
                  ? "workspace.name"
                  : "workspace.invitationCode",
              )
            }}
            <input
              ref="dialogInput"
              v-model="dialogValue"
              :disabled="busy"
              required
              :maxlength="dialogMode === 'create' ? 120 : undefined"
              autocomplete="off"
              aria-describedby="workspace-action-help"
            />
          </label>
          <p v-if="dialogError" role="alert">{{ dialogError }}</p>
          <footer>
            <button type="button" :disabled="busy" @click="closeDialog">
              {{ t("common.cancel") }}
            </button>
            <button type="submit" :disabled="busy || !dialogValue.trim()">
              {{
                t(
                  busy
                    ? "workspace.loading"
                    : dialogMode === "create"
                      ? "workspace.create"
                      : "workspace.join",
                )
              }}
            </button>
          </footer>
        </form>
      </div>
    </dialog>
  </article>
</template>

<style scoped>
.workspace-heading {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.workspace-panel {
  container-type: inline-size;
  padding: 28px var(--gutter) 42px;
  font-size: 13.5px;
  line-height: 1.55;
}
header p {
  margin: 0 0 4px;
  font-size: 11.5px;
  font-weight: 650;
}
header p,
small {
  color: var(--fz-muted);
}
h3 {
  font-size: 21px;
  font-weight: 680;
  line-height: 1.25;
  letter-spacing: -0.03em;
  margin: 0;
}
h4 {
  font-size: 15.5px;
  font-weight: 660;
  letter-spacing: -0.02em;
  margin: 8px 0;
}
section {
  padding-block: 18px;
  border-bottom: 1px solid var(--fz-line);
}
form {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 10px;
  margin-block: 15px;
}
label {
  display: grid;
  gap: 6px;
  flex: 1;
  min-width: 130px;
  color: var(--fz-muted);
  font-size: 12.5px;
  font-weight: 620;
}
input:not([type="checkbox"]),
select {
  max-width: 100%;
  height: 40px;
  padding: 0 12px;
  border: 1px solid var(--fz-line);
  border-radius: 9px;
  background: var(--fz-surface);
  color: var(--fz-ink);
  font: inherit;
  font-size: 13.5px;
  font-weight: 500;
}
button {
  max-width: 100%;
  min-height: 36px;
  padding: 0 13px;
  border: 1px solid var(--fz-line);
  border-radius: 9px;
  background: var(--fz-surface-soft);
  color: var(--fz-ink);
  font: inherit;
  font-size: 12.5px;
  font-weight: 620;
  cursor: pointer;
}
form > button {
  min-height: 40px;
  padding: 0 16px;
  font-size: 13px;
  font-weight: 650;
}
button:disabled {
  opacity: 0.5;
  cursor: default;
}
ul {
  list-style: none;
  padding: 0;
}
li {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding-block: 9px;
}
li > span {
  flex: 1;
  overflow-wrap: anywhere;
}
li > select {
  height: 34px;
  padding: 0 10px;
  font-size: 12.5px;
}
small {
  display: block;
  font-size: 12px;
  font-weight: 400;
}
.invitation-code {
  display: block;
  margin-top: 6px;
  overflow-wrap: anywhere;
  user-select: all;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--fz-surface-soft);
  font-size: 12.5px;
}
.confirmation {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-block: 12px;
  color: var(--fz-ink);
  font-size: 13px;
  font-weight: 500;
}
.confirmation input[type="checkbox"] {
  width: 16px;
  height: 16px;
  margin: 0;
  flex: 0 0 auto;
}
[role="alert"] {
  border-left: 3px solid var(--fz-accent);
  padding: 10px 12px;
  font-size: 13px;
}
@media (max-width: 720px) {
  .workspace-panel {
    padding-block: 20px 32px;
  }
  h3 {
    font-size: 19px;
  }
}
</style>

<style scoped>
.workspace-toolbar {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 16px;
  margin: 22px 0 8px;
  padding: 12px;
  border: 1px solid var(--fz-line);
  border-radius: 14px;
  background: var(--fz-surface-soft);
}
.workspace-selection {
  --selection-accent: var(--fz-accent);
  position: relative;
  min-width: 0;
  border: 1px solid var(--fz-line);
  border-radius: 11px;
  background: var(--fz-surface);
  overflow: hidden;
  transition:
    border-color 0.16s ease,
    box-shadow 0.16s ease;
}
.workspace-selection::before {
  position: absolute;
  inset: 10px auto 10px 0;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: var(--fz-accent);
  content: "";
}
.workspace-selection.is-shared {
  --selection-accent: var(--fz-workspace-shared-ink, #2458a6);
}
.workspace-selection.is-shared::before {
  background: var(--fz-workspace-shared-ink, #2458a6);
}
.workspace-selection-face {
  display: flex;
  align-items: center;
  gap: 11px;
  min-width: 0;
  padding: 12px 14px;
}
.workspace-monogram {
  display: grid;
  place-items: center;
  width: 38px;
  height: 38px;
  flex-shrink: 0;
  border: 1px solid color-mix(in srgb, var(--fz-accent) 18%, var(--fz-line));
  border-radius: 10px;
  background: var(--fz-accent-soft);
  color: var(--fz-accent);
  font-size: 17px;
  font-weight: 750;
  letter-spacing: -0.04em;
}
.is-shared .workspace-monogram {
  background: var(--fz-workspace-shared-bg, #eaf1ff);
  color: var(--fz-workspace-shared-ink, #2458a6);
  border-color: var(--fz-workspace-shared-border, #b8cdf0);
}
.workspace-selection-copy {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 2px;
}
.workspace-selection-caption {
  color: var(--fz-muted);
  font-size: 11.5px;
  font-weight: 620;
  line-height: 1.3;
}
.workspace-selection-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--fz-ink);
  font-size: 15.5px;
  font-weight: 700;
  line-height: 1.35;
  letter-spacing: -0.025em;
}
.workspace-switch-icon {
  width: 18px;
  height: 18px;
  flex-shrink: 0;
  stroke: var(--fz-muted);
  stroke-width: 1.5;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.workspace-selection select {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
}
.workspace-selection:hover:not(.is-disabled) {
  border-color: var(--selection-accent);
}
.workspace-selection:has(select:focus-visible) {
  outline: 3px solid var(--selection-accent);
  outline-offset: 3px;
}
.workspace-selection.is-disabled {
  opacity: 0.6;
}
.workspace-selection select:disabled {
  cursor: default;
}
.workspace-actions {
  display: flex;
  align-items: center;
  gap: 7px;
  padding-left: 16px;
  border-left: 1px solid var(--fz-line);
}
.workspace-actions button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 38px;
  padding: 0 13px;
  border-radius: 9px;
  font-size: 12.5px;
  font-weight: 650;
  line-height: 1.25;
  white-space: nowrap;
}
.workspace-actions svg {
  width: 16px;
  height: 16px;
  stroke: currentColor;
  stroke-width: 1.6;
  stroke-linecap: round;
  stroke-linejoin: round;
  flex-shrink: 0;
}
.workspace-actions .workspace-create {
  background: var(--fz-ink);
  color: var(--fz-surface);
  border-color: var(--fz-ink);
}
.workspace-actions .workspace-join {
  background: transparent;
  color: var(--fz-muted);
  border-color: transparent;
}
.workspace-actions button:hover:not(:disabled) {
  box-shadow: 0 3px 10px rgba(0, 0, 0, 0.1);
}
.workspace-actions .workspace-join:hover:not(:disabled) {
  background: var(--fz-surface);
  color: var(--fz-ink);
  border-color: var(--fz-line);
}
.workspace-action-dialog button[type="submit"] {
  background: var(--fz-accent-soft);
  color: var(--fz-ink);
  border-color: var(--fz-accent);
}
@container (max-width: 590px) {
  .workspace-toolbar {
    grid-template-columns: minmax(0, 1fr);
    gap: 10px;
  }
  .workspace-actions {
    justify-content: flex-end;
    padding: 0;
    border: 0;
  }
}
@container (max-width: 340px) {
  .workspace-selection-face {
    gap: 8px;
    padding: 11px;
  }
  .workspace-monogram {
    width: 32px;
    height: 32px;
    font-size: 17px;
  }
  .workspace-selection-name {
    font-size: 14px;
  }
  .workspace-actions {
    display: grid;
    grid-template-columns: 1fr 1fr;
  }
  .workspace-actions button {
    white-space: normal;
    text-align: left;
    padding: 9px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .workspace-selection {
    transition: none;
  }
}
.workspace-action-dialog {
  width: min(440px, calc(100vw - 32px));
  max-height: calc(100dvh - 32px);
  padding: 0;
  border: 1px solid var(--fz-line);
  border-radius: 20px;
  color: var(--fz-ink);
  background: var(--fz-surface);
  box-shadow: 0 32px 100px rgba(0, 0, 0, 0.3);
}
.workspace-action-dialog::backdrop {
  background: rgba(5, 10, 7, 0.5);
  backdrop-filter: blur(10px) saturate(0.85);
}
.workspace-dialog-body {
  padding: 24px;
}
.workspace-dialog-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.workspace-dialog-header h3 {
  font-size: 19px;
  font-weight: 680;
}
.workspace-dialog-header button {
  width: 34px;
  height: 34px;
  min-height: 34px;
  padding: 0;
  font-size: 20px;
  flex-shrink: 0;
}
.workspace-action-dialog form {
  display: grid;
  gap: 16px;
  margin: 18px 0 0;
}
.workspace-action-dialog input {
  width: 100%;
}
.workspace-action-dialog footer {
  display: flex;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 8px;
}
.workspace-action-dialog p {
  color: var(--fz-muted);
}
.workspace-action-dialog [role="alert"] {
  color: var(--fz-ink);
  margin: 0;
}
</style>
