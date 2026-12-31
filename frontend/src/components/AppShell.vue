<script setup lang="ts">
import {
  onMounted,
  onBeforeUnmount,
  computed,
  defineAsyncComponent,
  ref,
  watch,
} from "vue";
import { useRoute, useRouter } from "vue-router";
import { useI18n } from "vue-i18n";
import NavIcon from "./NavIcon.vue";
import WorkspaceVisibilityBadge from "./WorkspaceVisibilityBadge.vue";
import { useSessionStore } from "../stores/session";
import { buildLabel } from "../buildInfo";
import { useLocalePreference } from "../i18n";
import { sectionIcon } from "../domain/sections";

type Theme = "light" | "dark";
type SettingsArea =
  | "importers"
  | "sections"
  | "interface"
  | "account"
  | "workspace"
  | "administration"
  | "version";

const SettingsView = defineAsyncComponent(
  () => import("../views/SettingsView.vue"),
);

const session = useSessionStore();
const route = useRoute();
const router = useRouter();
const { t } = useI18n();
const { locale } = useLocalePreference();
const theme = ref<Theme>("light");
const settingsOpen = ref(false);
const settingsInitialArea = ref<SettingsArea | undefined>(undefined);
const settingsInitialTab = ref<string | undefined>(undefined);
const sectionContentRevision = ref(0);
const sidebarCollapsed = ref(true);
const navigationTooltip = ref<{
  label: string;
  left: number;
  top: number;
} | null>(null);

function openSettings(area?: SettingsArea, tab?: string) {
  settingsInitialArea.value = area;
  settingsInitialTab.value = tab;
  settingsOpen.value = true;
}

function closeSettings() {
  settingsOpen.value = false;
  settingsInitialArea.value = undefined;
  settingsInitialTab.value = undefined;
  ensureActiveSectionExists();
}

function handleSectionsUpdated() {
  if (route.meta?.dynamicSection) {
    sectionContentRevision.value += 1;
  }
}

function handleOpenSettingsEvent(event: Event) {
  const detail = (
    event as CustomEvent<{ area?: SettingsArea; tab?: string } | undefined>
  ).detail;
  openSettings(detail?.area, detail?.tab);
}

function hideNavigationTooltip() {
  navigationTooltip.value = null;
}

function showNavigationTooltip(event: Event) {
  if (
    window.innerWidth <= 720 ||
    (!sidebarCollapsed.value && window.innerWidth > 1100)
  ) {
    hideNavigationTooltip();
    return;
  }
  const control =
    event.target instanceof Element
      ? event.target.closest<HTMLElement>(
          ".app-nav a, .app-nav .app-nav-button, .sidebar-settings-button, .logout-button",
        )
      : null;
  const label = control?.getAttribute("aria-label");
  if (!control || !label) {
    hideNavigationTooltip();
    return;
  }
  const bounds = control.getBoundingClientRect();
  const sidebarBounds = control
    .closest(".app-sidebar")!
    .getBoundingClientRect();
  navigationTooltip.value = {
    label,
    left: sidebarBounds.right + 10,
    top: Math.max(
      24,
      Math.min(window.innerHeight - 24, bounds.top + bounds.height / 2),
    ),
  };
}

watch(
  [sidebarCollapsed, settingsOpen, locale, () => route.fullPath],
  hideNavigationTooltip,
);
onMounted(() => {
  window.addEventListener("resize", hideNavigationTooltip);
  window.addEventListener("scroll", hideNavigationTooltip, true);
  window.addEventListener("blur", hideNavigationTooltip);
  window.addEventListener("finanzr:open-settings", handleOpenSettingsEvent);
  window.addEventListener("finanzr:sections-updated", handleSectionsUpdated);
});
onBeforeUnmount(() => {
  window.removeEventListener("resize", hideNavigationTooltip);
  window.removeEventListener("scroll", hideNavigationTooltip, true);
  window.removeEventListener("blur", hideNavigationTooltip);
  window.removeEventListener("finanzr:open-settings", handleOpenSettingsEvent);
  window.removeEventListener("finanzr:sections-updated", handleSectionsUpdated);
});
const logoUrl = `${import.meta.env.BASE_URL}finanzr-logo.svg`;
const overviewLink = computed(() => ({
  to: "/",
  label: t("navigation.overview"),
  icon: "home",
}));
const sectionLinks = computed(() =>
  session.activeSections.map((section) => ({
    id: section.id,
    engine: section.engine,
    to: `/s/${section.slug}`,
    label: section.name,
    icon: sectionIcon(section),
    color: section.color?.trim() || "",
  })),
);
const manualAccountLinks = computed(() =>
  sectionLinks.value.filter((item) => item.engine === "balance_accounts"),
);
const otherSectionLinks = computed(() =>
  sectionLinks.value.filter((item) => item.engine !== "balance_accounts"),
);
const canManageSections = computed(() => session.isActiveOwner);
const toolLinks = computed(() => [
  { to: "/portfolio", label: t("navigation.portfolio"), icon: "briefcase" },
  { to: "/divisas", label: t("navigation.currencies"), icon: "currency" },
  { to: "/analisis", label: t("navigation.analytics"), icon: "analytics" },
]);
const settingsLink = computed(() => ({
  label: t("navigation.settings"),
  icon: "settings",
}));
const activeSection = computed(() => {
  if (!route.meta?.dynamicSection) return null;
  const slug = String(route.params?.slug ?? "");
  return session.activeSections.find((item) => item.slug === slug) ?? null;
});
const pageTitle = computed(() => {
  if (route.meta?.dynamicSection) {
    return activeSection.value?.name ?? t("shell.sectionFallback");
  }
  const titleKey = route.meta?.titleKey;
  return typeof titleKey === "string" ? t(titleKey) : "Finanzr";
});
const dateLabel = computed(() =>
  new Intl.DateTimeFormat(locale.value, {
    weekday: "long",
    day: "numeric",
    month: "long",
  }).format(new Date()),
);
const initials = computed(() => {
  const source =
    session.user?.display_name ||
    session.user?.email ||
    t("shell.userFallback");
  return source
    .split(/[\s@._-]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");
});
function syncWorkspace(event: StorageEvent) {
  if (event.key === "finanzr-workspace-revision" && session.user)
    void session.restore();
}
onMounted(() => window.addEventListener("storage", syncWorkspace));
onBeforeUnmount(() => window.removeEventListener("storage", syncWorkspace));

const activeWorkspace = computed(() => session.activeWorkspace);

function ensureActiveSectionExists() {
  if (!route.meta?.dynamicSection) return;
  const slug = String(route.params?.slug ?? "");
  if (!slug) return;
  const exists = session.activeSections.some((item) => item.slug === slug);
  if (!exists) {
    void router.replace("/");
  }
}

async function selectWorkspace(workspaceId: string) {
  await session.selectWorkspace(workspaceId);
  ensureActiveSectionExists();
}

watch(
  () => session.user?.active_workspace_id,
  (nextId, previousId) => {
    if (previousId && nextId && nextId !== previousId) {
      ensureActiveSectionExists();
    }
  },
);

watch(
  pageTitle,
  (title) => {
    document.title = `${title} · Finanzr`;
  },
  { immediate: true },
);

function toggleTheme() {
  theme.value = theme.value === "light" ? "dark" : "light";
  localStorage.setItem("finanzr-theme", theme.value);
}

function toggleSidebar() {
  sidebarCollapsed.value = !sidebarCollapsed.value;
  localStorage.setItem(
    "finanzr-sidebar-collapsed",
    String(sidebarCollapsed.value),
  );
}

async function logout() {
  await session.logout();
  await router.push("/login");
}

onMounted(() => {
  const saved = localStorage.getItem("finanzr-theme");
  theme.value =
    saved === "light" || saved === "dark"
      ? saved
      : window.matchMedia("(prefers-color-scheme: dark)").matches
        ? "dark"
        : "light";
  sidebarCollapsed.value =
    localStorage.getItem("finanzr-sidebar-collapsed") !== "false";
});
</script>

<template>
  <div
    class="app-shell"
    :class="{ 'sidebar-collapsed': sidebarCollapsed }"
    :data-theme="theme"
  >
    <aside
      class="app-sidebar"
      :inert="settingsOpen"
      :aria-hidden="settingsOpen ? 'true' : undefined"
      @pointerover="showNavigationTooltip"
      @pointerleave="hideNavigationTooltip"
      @focusin="showNavigationTooltip"
      @focusout="hideNavigationTooltip"
      @keydown.esc="hideNavigationTooltip"
    >
      <div class="app-sidebar-header">
        <RouterLink class="app-brand" to="/" :aria-label="t('shell.homeLabel')">
          <img
            class="app-brand-mark"
            :src="logoUrl"
            alt=""
            width="30"
            height="30"
          />
          <span class="app-brand-name"
            >finanzr<span class="app-brand-dot" aria-hidden="true"
              >.</span
            ></span
          >
        </RouterLink>
        <button
          class="sidebar-collapse-button"
          type="button"
          :title="
            sidebarCollapsed
              ? t('shell.expandNavigation')
              : t('shell.collapseNavigation')
          "
          :aria-label="
            sidebarCollapsed
              ? t('shell.expandNavigationAria')
              : t('shell.collapseNavigationAria')
          "
          :aria-expanded="!sidebarCollapsed"
          @click="toggleSidebar"
        >
          <svg viewBox="0 0 20 20" aria-hidden="true">
            <path d="m12.5 5-5 5 5 5" />
          </svg>
        </button>
      </div>

      <nav class="app-nav" :aria-label="t('shell.mainSections')">
        <section
          class="app-nav-group app-nav-overview"
          aria-labelledby="nav-group-general"
        >
          <p id="nav-group-general" class="app-nav-group-label">
            {{ t("shell.navigationGroups.general") }}
          </p>
          <div class="app-nav-links">
            <RouterLink
              class="app-nav-primary"
              :to="overviewLink.to"
              exact-active-class="active"
              :aria-label="overviewLink.label"
            >
              <NavIcon :name="overviewLink.icon" />
              <span>{{ overviewLink.label }}</span>
            </RouterLink>
          </div>
        </section>

        <section
          v-if="sectionLinks.length || canManageSections"
          class="app-nav-group app-nav-sections-frame"
          aria-labelledby="nav-group-sections"
        >
          <div class="app-nav-sections-header">
            <p id="nav-group-sections" class="app-nav-group-label">
              {{ t("shell.navigationGroups.sections") }}
            </p>
            <button
              v-if="canManageSections"
              class="app-nav-button app-nav-manage-sections"
              type="button"
              :aria-label="t('shell.manageSections')"
              :title="sidebarCollapsed ? undefined : t('shell.manageSections')"
              @click="openSettings('sections')"
            >
              <NavIcon name="edit" />
            </button>
          </div>

          <div
            v-if="manualAccountLinks.length"
            class="app-nav-subgroup app-nav-sections app-nav-accounts"
            role="group"
            aria-labelledby="nav-group-accounts"
          >
            <p id="nav-group-accounts" class="app-nav-subgroup-label">
              {{ t("shell.navigationGroups.accounts") }}
            </p>
            <div class="app-nav-links">
              <RouterLink
                v-for="link in manualAccountLinks"
                :key="link.id"
                :to="link.to"
                exact-active-class="active"
                :aria-label="link.label"
                :style="
                  link.color ? { '--section-accent': link.color } : undefined
                "
                class="app-nav-section-link"
              >
                <NavIcon :name="link.icon" />
                <span class="app-nav-section-label">
                  <span>{{ link.label }}</span>
                  <i
                    v-if="link.color"
                    class="app-nav-section-dot"
                    :style="{ background: link.color }"
                    aria-hidden="true"
                  />
                </span>
              </RouterLink>
            </div>
          </div>

          <div
            v-if="otherSectionLinks.length"
            class="app-nav-subgroup app-nav-sections app-nav-investments"
            role="group"
            aria-labelledby="nav-group-investments"
          >
            <p id="nav-group-investments" class="app-nav-subgroup-label">
              {{ t("shell.navigationGroups.investments") }}
            </p>
            <div class="app-nav-links">
              <RouterLink
                v-for="link in otherSectionLinks"
                :key="link.id"
                :to="link.to"
                exact-active-class="active"
                :aria-label="link.label"
                :style="
                  link.color ? { '--section-accent': link.color } : undefined
                "
                class="app-nav-section-link"
              >
                <NavIcon :name="link.icon" />
                <span class="app-nav-section-label">
                  <span>{{ link.label }}</span>
                  <i
                    v-if="link.color"
                    class="app-nav-section-dot"
                    :style="{ background: link.color }"
                    aria-hidden="true"
                  />
                </span>
              </RouterLink>
            </div>
          </div>
        </section>

        <section
          class="app-nav-group app-nav-tools"
          aria-labelledby="nav-group-tools"
        >
          <p id="nav-group-tools" class="app-nav-group-label">
            {{ t("shell.navigationGroups.tools") }}
          </p>
          <div class="app-nav-links">
            <RouterLink
              v-for="link in toolLinks"
              :key="link.to"
              :to="link.to"
              exact-active-class="active"
              :aria-label="link.label"
            >
              <NavIcon :name="link.icon" />
              <span>{{ link.label }}</span>
            </RouterLink>
          </div>
        </section>
      </nav>

      <div class="app-sidebar-footer">
        <button
          class="app-nav-button sidebar-settings-button"
          type="button"
          :class="{ active: settingsOpen }"
          :aria-label="settingsLink.label"
          :aria-pressed="settingsOpen"
          @click="openSettings()"
        >
          <NavIcon :name="settingsLink.icon" />
          <span>{{ settingsLink.label }}</span>
        </button>

        <button
          class="logout-button"
          type="button"
          :aria-label="t('shell.logOut')"
          @click="logout"
        >
          <span aria-hidden="true">↗</span><span>{{ t("shell.logOut") }}</span>
        </button>
        <p class="app-build-info" :title="t('shell.deployedVersion')">
          <span>{{ t("shell.version") }}</span> {{ buildLabel }}
        </p>
      </div>
    </aside>

    <main
      class="app-main"
      :inert="settingsOpen"
      :aria-hidden="settingsOpen ? 'true' : undefined"
    >
      <header class="app-topbar">
        <div>
          <p>{{ dateLabel }}</p>
          <h1 :key="route.path">{{ pageTitle }}</h1>
        </div>
        <div class="app-topbar-actions">
          <div id="app-topbar-page-actions"></div>
          <div
            class="workspace-picker"
            :class="{
              'workspace-picker-switchable':
                session.user && session.user.workspaces.length > 1,
            }"
          >
            <span class="avatar" aria-hidden="true">{{ initials }}</span>
            <span class="workspace-copy">
              <span class="workspace-title-row">
                <strong :title="activeWorkspace?.name">{{
                  activeWorkspace?.name ?? t("shell.mySpace")
                }}</strong>
              </span>
              <span class="workspace-identity-row">
                <small
                  :title="session.user?.display_name || session.user?.email"
                  >{{
                    session.user?.display_name || session.user?.email
                  }}</small
                >
                <WorkspaceVisibilityBadge
                  v-if="activeWorkspace"
                  :shared="Boolean(activeWorkspace.is_shared)"
                />
              </span>
            </span>
            <svg
              v-if="session.user && session.user.workspaces.length > 1"
              class="workspace-picker-chevron"
              viewBox="0 0 16 16"
              fill="none"
              aria-hidden="true"
            >
              <path d="m4.5 6.25 3.5 3.5 3.5-3.5" />
            </svg>
            <select
              v-if="session.user && session.user.workspaces.length > 1"
              :disabled="session.switchingWorkspace"
              :value="session.user.active_workspace_id ?? ''"
              :aria-label="t('shell.activeWorkspace')"
              @change="
                selectWorkspace(($event.target as HTMLSelectElement).value)
              "
            >
              <option
                v-for="item in session.user.workspaces"
                :key="item.id"
                :value="item.id"
              >
                {{ item.name }} ·
                {{
                  t(item.is_shared ? "workspace.shared" : "workspace.private")
                }}
              </option>
            </select>
          </div>

          <button
            class="app-theme-toggle"
            type="button"
            :aria-label="
              theme === 'light'
                ? t('shell.enableDarkMode')
                : t('shell.enableLightMode')
            "
            @click="toggleTheme"
          >
            <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <template v-if="theme === 'light'">
                <circle cx="12" cy="12" r="4" />
                <path
                  d="M12 2v2m0 16v2M2 12h2m16 0h2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"
                />
              </template>
              <path
                v-else
                d="M20.5 13.1A8.5 8.5 0 0 1 10.9 3.5a8.5 8.5 0 1 0 9.6 9.6Z"
              />
            </svg>
          </button>
        </div>
      </header>
      <RouterView
        :key="`${route.fullPath}:${session.user?.active_workspace_id ?? ''}:${sectionContentRevision}`"
      />
    </main>
    <span
      v-if="navigationTooltip"
      class="app-nav-tooltip"
      aria-hidden="true"
      :style="{
        left: `${navigationTooltip.left}px`,
        top: `${navigationTooltip.top}px`,
      }"
      >{{ navigationTooltip.label }}</span
    >
    <SettingsView
      v-if="settingsOpen"
      :initial-area="settingsInitialArea"
      :initial-tab="settingsInitialTab"
      @close="closeSettings"
    />
  </div>
</template>

<style scoped>
/* Keep sidebar navigation labels on a single line while expanding/collapsing
   and prevent horizontal overflow during the grid-template-columns transition. */
@media (min-width: 721px) {
  .app-sidebar,
  .app-nav {
    overflow-x: hidden;
  }
}

.app-nav a,
.app-nav-button,
.logout-button {
  white-space: nowrap;
  overflow: hidden;
}

.app-nav a > span,
.app-nav-button > span,
.logout-button > span:last-child {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.app-nav-section-label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
  width: 100%;
}

.app-nav-section-label > span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.app-nav-section-dot {
  width: 6px;
  height: 6px;
  flex: 0 0 6px;
  border-radius: 50%;
  opacity: 0.78;
}

.app-nav-section-link.active .app-nav-section-dot {
  opacity: 1;
}

.app-nav-sections-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 0 4px 0 8px;
}

.app-nav-sections-header .app-nav-group-label {
  margin: 0;
}

.app-nav-manage-sections {
  width: 24px;
  height: 24px;
  min-height: 24px;
  padding: 0;
  display: grid;
  grid-template-columns: 1fr;
  place-items: center;
  flex: 0 0 auto;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: var(--fz-muted);
}

.app-nav-manage-sections :deep(svg) {
  width: 13px;
  height: 13px;
}

.app-nav-manage-sections:hover {
  border-color: var(--fz-line);
  background: var(--fz-surface);
  color: var(--fz-ink);
}
</style>
