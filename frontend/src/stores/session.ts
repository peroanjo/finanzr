import { defineStore, getActivePinia, type Pinia } from "pinia";
import { getCurrentInstance } from "vue";
import { api, json, setWorkspaceContext } from "../api/client";
import type { UserSession, Workspace, WorkspaceSection } from "../types/api";
import { applyLocale, applyReportingCurrency } from "../i18n";

function applyWorkspaceCurrency(user: UserSession) {
  const active = user.workspaces.find(
    (item) => item.id === user.active_workspace_id,
  );
  applyReportingCurrency(active?.base_currency);
}

export const useSessionStore = defineStore("session", {
  state: () => ({
    user: null as UserSession | null,
    loading: true,
    needsSetup: false,
    switchingWorkspace: false,
  }),
  getters: {
    activeWorkspace(state): Workspace | null {
      return (
        state.user?.workspaces.find(
          (item) => item.id === state.user?.active_workspace_id,
        ) ??
        state.user?.workspaces[0] ??
        null
      );
    },
    activeRole(): Workspace["role"] | null {
      return this.activeWorkspace?.role ?? null;
    },
    isActiveOwner(): boolean {
      return this.activeRole === "owner" && this.user?.role !== "demo";
    },
    activeSections(state): WorkspaceSection[] {
      return [...(state.user?.sections ?? [])]
        .filter((section) => !section.archived_at)
        .sort((a, b) => a.sort_order - b.sort_order);
    },
  },
  actions: {
    applySession(user: UserSession) {
      this.user = user;
      setWorkspaceContext(user.active_workspace_id);
      applyLocale(user.language);
      applyWorkspaceCurrency(user);
    },
    async checkSetupStatus() {
      try {
        const status = await api<{ needs_setup?: boolean }>("/auth/setup");
        this.needsSetup = status?.needs_setup === true;
      } catch {
        this.needsSetup = false;
      }
      return this.needsSetup;
    },
    async restore() {
      try {
        this.applySession(await api<UserSession>("/auth/me"));
        this.needsSetup = false;
      } catch (reason) {
        if (
          reason instanceof Error &&
          ["WorkspaceContextChangedError", "AbortError"].includes(reason.name)
        )
          return;
        this.user = null;
        setWorkspaceContext(null);
        await this.checkSetupStatus();
      } finally {
        this.loading = false;
      }
    },
    async completeSetup(payload: {
      display_name: string;
      email: string;
      base_currency: string;
      password: string;
      password_confirmation: string;
      language?: "es-ES" | "en";
    }) {
      this.user = await api<UserSession>("/auth/setup", json("POST", payload));
      this.needsSetup = false;
      this.applySession(this.user);
    },
    async login(email: string, password: string) {
      this.user = await api<UserSession>(
        "/auth/login",
        json("POST", { email, password }),
      );
      this.needsSetup = false;
      this.applySession(this.user);
    },
    async logout() {
      await api("/auth/logout", { method: "POST" });
      this.user = null;
      setWorkspaceContext(null);
      applyReportingCurrency("EUR");
    },
    async selectWorkspace(workspace_id: string) {
      if (this.switchingWorkspace) return;
      this.switchingWorkspace = true;
      try {
        this.applySession(
          await api<UserSession>(
            "/workspaces/current",
            json("PUT", { workspace_id }),
          ),
        );
        localStorage.setItem("finanzr-workspace-revision", String(Date.now()));
      } finally {
        this.switchingWorkspace = false;
      }
    },
    async updateAccount(
      display_name: string,
      email: string,
      current_password: string,
    ) {
      this.applySession(
        await api<UserSession>(
          "/auth/account",
          json("PATCH", { display_name, email, current_password }),
        ),
      );
    },
    async updateLanguage(language: "es-ES" | "en" | null) {
      this.applySession(
        await api<UserSession>(
          "/auth/preferences",
          json("PATCH", { language }),
        ),
      );
      return this.user;
    },
    async updateSummarySources(
      summary_sources: UserSession["summary_sources"],
    ) {
      this.applySession(
        await api<UserSession>(
          "/auth/preferences",
          json("PATCH", { summary_sources }),
        ),
      );
      window.dispatchEvent(new CustomEvent("finanzr:summary-sources-updated"));
      return this.user;
    },
    async updateOverviewPreferences(
      overview_section_ids: string[] | null,
      overview_include_manual_assets?: boolean,
    ) {
      const payload: Record<string, unknown> = { overview_section_ids };
      if (overview_include_manual_assets !== undefined) {
        payload.overview_include_manual_assets = overview_include_manual_assets;
      }
      this.applySession(
        await api<UserSession>("/auth/preferences", json("PATCH", payload)),
      );
      window.dispatchEvent(
        new CustomEvent("finanzr:overview-preferences-updated"),
      );
      return this.user;
    },
    async updatePortfolioPreferences(
      portfolio_section_ids: string[] | null,
      portfolio_include_manual_assets?: boolean,
    ) {
      const payload: Record<string, unknown> = { portfolio_section_ids };
      if (portfolio_include_manual_assets !== undefined) {
        payload.portfolio_include_manual_assets =
          portfolio_include_manual_assets;
      }
      this.applySession(
        await api<UserSession>("/auth/preferences", json("PATCH", payload)),
      );
      window.dispatchEvent(
        new CustomEvent("finanzr:portfolio-preferences-updated"),
      );
      return this.user;
    },
    async applyStarterKit(starter_kit: string) {
      const created = await api<WorkspaceSection[]>(
        "/sections/apply-starter-kit",
        json("POST", { starter_kit }),
      );
      await this.restore();
      window.dispatchEvent(new CustomEvent("finanzr:sections-updated"));
      return created;
    },
    async reloadSections() {
      await this.restore();
      return this.activeSections;
    },
    async changePassword(
      current_password: string,
      password: string,
      password_confirmation: string,
    ) {
      await api(
        "/auth/password",
        json("POST", {
          current_password,
          password,
          password_confirmation,
        }),
      );
    },
  },
});

export function useOptionalSessionStore() {
  const instance = getCurrentInstance();
  const appPinia = instance?.appContext.config.globalProperties.$pinia as
    Pinia | undefined;
  if (appPinia) return useSessionStore(appPinia);
  if (!instance) {
    const active = getActivePinia();
    return active ? useSessionStore(active) : null;
  }
  return null;
}
