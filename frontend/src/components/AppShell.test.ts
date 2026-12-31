import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { reactive } from "vue";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import AppShell from "./AppShell.vue";
import { useSessionStore } from "../stores/session";
import { i18n, registerMessages } from "../i18n";
import { coreMessages } from "../i18n/coreMessages";
import { shellMessages } from "../i18n/shellMessages";
import type { UserSession, WorkspaceSection } from "../types/api";

registerMessages(coreMessages);
registerMessages(shellMessages);

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  clear: () => storage.clear(),
  getItem: (key: string) => storage.get(key) ?? null,
  setItem: (key: string, value: string) => storage.set(key, value),
});

const routeMock = reactive({
  meta: { titleKey: "navigation.overview" } as Record<string, unknown>,
  params: {} as Record<string, string>,
  path: "/",
  fullPath: "/",
});
const routerPushMock = vi.fn();
const routerReplaceMock = vi.fn();

vi.mock("vue-router", () => ({
  useRoute: () => routeMock,
  useRouter: () => ({ push: routerPushMock, replace: routerReplaceMock }),
}));

const stubs = {
  RouterLink: {
    props: ["to"],
    template: '<a :href="to"><slot /></a>',
  },
  RouterView: { template: "<div />" },
  NavIcon: { template: "<svg />" },
};

const sampleSections: WorkspaceSection[] = [
  {
    id: "sec-funds",
    workspace_id: "private",
    name: "Fondos indexados",
    slug: "fondos-indexados",
    engine: "traded_portfolio",
    template_key: "funds",
    patrimony_bucket: "invested",
    icon: "funds",
    color: "#2e8b8b",
    sort_order: 2,
    include_in_net_worth: false,
    include_in_portfolio: true,
    archived_at: null,
    owned_resource_count: 1,
    incoming_share_count: 0,
    config: {
      terminology_preset: "funds",
      allowed_instrument_kinds: ["fund"],
      enable_transfers: true,
      enable_splits: false,
      enable_savebacks: false,
      enable_candlesticks: false,
    },
  },
  {
    id: "sec-savings",
    workspace_id: "private",
    name: "Ahorro familiar",
    slug: "ahorro-familiar",
    engine: "balance_accounts",
    template_key: "savings",
    patrimony_bucket: "liquid",
    icon: "wallet",
    color: "#148a62",
    sort_order: 0,
    include_in_net_worth: true,
    include_in_portfolio: false,
    archived_at: null,
    owned_resource_count: 2,
    incoming_share_count: 0,
    config: { terminology_preset: "savings", allow_contributions: true },
  },
];

function makeSession(
  role: "owner" | "editor" | "viewer" = "owner",
  sections: WorkspaceSection[] = sampleSections,
): UserSession {
  return {
    id: "synthetic-user",
    email: "synthetic@example.com",
    display_name: "Synthetic",
    role: "user",
    active_workspace_id: "private",
    language: "es-ES",
    preferred_language: null,
    default_language: "es-ES",
    sections,
    workspaces: [
      {
        id: "private",
        name: "Synthetic private",
        slug: "private",
        base_currency: "EUR",
        role,
        is_shared: false,
      },
      {
        id: "shared",
        name: "Synthetic shared",
        slug: "shared",
        base_currency: "EUR",
        role: "editor",
        is_shared: true,
      },
    ],
  };
}

const mountedWrappers: Array<{ unmount: () => void }> = [];

function mountAppShell() {
  const wrapper = mount(AppShell, { global: { stubs } });
  mountedWrappers.push(wrapper);
  return wrapper;
}

describe("AppShell", () => {
  afterEach(() => {
    while (mountedWrappers.length) {
      mountedWrappers.pop()?.unmount();
    }
  });

  beforeEach(() => {
    setActivePinia(createPinia());
    localStorage.clear();
    localStorage.setItem("finanzr-theme", "light");
    localStorage.setItem("finanzr-sidebar-collapsed", "false");
    vi.stubGlobal("innerWidth", 1440);
    i18n.global.locale.value = "es-ES";
    routeMock.meta = { titleKey: "navigation.overview" };
    routeMock.params = {};
    routeMock.path = "/";
    routeMock.fullPath = "/";
    routerPushMock.mockReset();
    routerReplaceMock.mockReset();
  });

  it("starts with the icon rail and allows expanding it", async () => {
    storage.delete("finanzr-sidebar-collapsed");
    const wrapper = mountAppShell();
    await flushPromises();
    expect(wrapper.get(".app-shell").classes()).toContain("sidebar-collapsed");
    expect(wrapper.find(".app-topbar .workspace-picker").exists()).toBe(true);
    await wrapper.get(".sidebar-collapse-button").trigger("click");
    expect(wrapper.get(".app-shell").classes()).not.toContain(
      "sidebar-collapsed",
    );
    expect(localStorage.getItem("finanzr-sidebar-collapsed")).toBe("false");
  });

  it("collapses navigation and preserves the preference", async () => {
    const wrapper = mountAppShell();
    await flushPromises();

    const toggle = wrapper.get(".sidebar-collapse-button");
    expect(toggle.attributes("aria-expanded")).toBe("true");

    await toggle.trigger("click");

    expect(wrapper.get(".app-shell").classes()).toContain("sidebar-collapsed");
    expect(toggle.attributes("aria-expanded")).toBe("false");
    expect(localStorage.getItem("finanzr-sidebar-collapsed")).toBe("true");
  });

  it("shows the Finanzr mark alongside the sidebar wordmark", async () => {
    const wrapper = mountAppShell();
    await flushPromises();

    const mark = wrapper.get(".app-brand-mark");
    expect(mark.attributes("src")).toMatch(/\/finanzr-logo\.svg$/);
    expect(mark.attributes("alt")).toBe("");
    expect(wrapper.get(".app-brand-name").text()).toBe("finanzr.");
  });

  it("shows collapsed navigation labels outside the rail and dismisses them", async () => {
    useSessionStore().user = makeSession("owner");
    localStorage.setItem("finanzr-sidebar-collapsed", "true");
    const wrapper = mountAppShell();
    await flushPromises();

    const firstSection = wrapper.findAll(".app-nav-sections a")[0];
    await firstSection.get("svg").trigger("pointerover");
    expect(wrapper.get(".app-nav-tooltip").text()).toBe("Ahorro familiar");
    expect(wrapper.find(".app-sidebar .app-nav-tooltip").exists()).toBe(false);
    expect(firstSection.attributes("aria-label")).toBe("Ahorro familiar");
    expect(firstSection.attributes("title")).toBeUndefined();

    await wrapper.get(".app-sidebar").trigger("pointerleave");
    expect(wrapper.find(".app-nav-tooltip").exists()).toBe(false);

    await wrapper.get(".sidebar-settings-button svg").trigger("pointerover");
    expect(wrapper.get(".app-nav-tooltip").text()).toBe("Configuración");
    window.dispatchEvent(new Event("scroll"));
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".app-nav-tooltip").exists()).toBe(false);
    wrapper.unmount();
  });

  it("supports keyboard labels on the responsive icon rail, but not expanded or mobile navigation", async () => {
    const wrapper = mountAppShell();
    await flushPromises();
    const overview = wrapper.get(".app-nav-primary");
    await overview.trigger("focusin");
    expect(wrapper.find(".app-nav-tooltip").exists()).toBe(false);

    vi.stubGlobal("innerWidth", 1000);
    await overview.trigger("focusin");
    expect(wrapper.get(".app-nav-tooltip").text()).toBe("Resumen");
    await overview.trigger("keydown", { key: "Escape" });
    expect(wrapper.find(".app-nav-tooltip").exists()).toBe(false);

    await overview.trigger("focusin");
    await overview.trigger("focusout");
    expect(wrapper.find(".app-nav-tooltip").exists()).toBe(false);
    await overview.trigger("focusin");
    window.dispatchEvent(new Event("resize"));
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".app-nav-tooltip").exists()).toBe(false);

    vi.stubGlobal("innerWidth", 390);
    await overview.trigger("focusin");
    expect(wrapper.find(".app-nav-tooltip").exists()).toBe(false);
    wrapper.unmount();
  });

  it("groups sidebar navigation into overview, framed manual accounts & other sections with icon-only edit button, and tools", async () => {
    useSessionStore().user = makeSession("owner");
    const wrapper = mountAppShell();
    await flushPromises();

    expect(wrapper.get(".app-nav-overview .app-nav-primary").text()).toBe(
      "Resumen",
    );
    expect(
      wrapper.findAll(".app-nav-group-label").map((label) => label.text()),
    ).toEqual(["General", "Secciones", "Herramientas"]);
    expect(
      wrapper.findAll(".app-nav-subgroup-label").map((label) => label.text()),
    ).toEqual(["Cuentas", "Inversiones"]);

    const accountLinks = wrapper.findAll(".app-nav-accounts a");
    expect(accountLinks.map((link) => link.text())).toEqual([
      "Ahorro familiar",
    ]);
    expect(accountLinks.map((link) => link.attributes("href"))).toEqual([
      "/s/ahorro-familiar",
    ]);

    const otherLinks = wrapper.findAll(".app-nav-investments a");
    expect(otherLinks.map((link) => link.text())).toEqual(["Fondos indexados"]);
    expect(otherLinks.map((link) => link.attributes("href"))).toEqual([
      "/s/fondos-indexados",
    ]);

    const manageButton = wrapper.get(
      ".app-nav-sections-header .app-nav-manage-sections",
    );
    expect(manageButton.text()).toBe("");
    expect(manageButton.attributes("aria-label")).toBe("Editar secciones");
    expect(manageButton.find("svg").exists()).toBe(true);

    const toolLinks = wrapper.findAll(".app-nav-tools a");
    expect(toolLinks.map((link) => link.text())).toEqual([
      "Divisas",
      "Análisis",
    ]);
    wrapper.unmount();
  });

  it("hides the manage sections action for non-owner workspace roles", async () => {
    useSessionStore().user = makeSession("viewer");
    const wrapper = mountAppShell();
    await flushPromises();

    expect(wrapper.findAll(".app-nav-sections a")).toHaveLength(2);
    expect(wrapper.find(".app-nav-manage-sections").exists()).toBe(false);
    wrapper.unmount();
  });

  it("uses the active dynamic section name as page title and redirects to overview on workspace switch when missing", async () => {
    const session = useSessionStore();
    session.user = makeSession("owner");
    routeMock.meta = { dynamicSection: true };
    routeMock.params = { slug: "ahorro-familiar" };
    routeMock.path = "/s/ahorro-familiar";
    routeMock.fullPath = "/s/ahorro-familiar";

    const selectWorkspaceSpy = vi
      .spyOn(session, "selectWorkspace")
      .mockImplementation(async (workspaceId: string) => {
        session.user = {
          ...session.user!,
          active_workspace_id: workspaceId,
          sections: [],
        };
      });

    const wrapper = mountAppShell();
    await flushPromises();

    expect(wrapper.get(".app-topbar h1").text()).toBe("Ahorro familiar");
    expect(document.title).toBe("Ahorro familiar · Finanzr");

    await wrapper.get(".workspace-picker select").setValue("shared");
    await flushPromises();

    expect(selectWorkspaceSpy).toHaveBeenCalledWith("shared");
    expect(routerReplaceMock).toHaveBeenCalledWith("/");
    wrapper.unmount();
  });

  it("restores compact mode when the application mounts", async () => {
    localStorage.setItem("finanzr-sidebar-collapsed", "true");
    const wrapper = mountAppShell();
    await flushPromises();

    expect(wrapper.get(".app-shell").classes()).toContain("sidebar-collapsed");
    expect(wrapper.get(".sidebar-collapse-button").attributes("title")).toBe(
      "Expandir navegación",
    );
  });

  it("updates navigation and the title when switching to English", async () => {
    useSessionStore().user = makeSession("owner");
    const wrapper = mountAppShell();
    i18n.global.locale.value = "en";
    await wrapper.vm.$nextTick();

    expect(wrapper.get(".app-topbar h1").text()).toBe("Overview");
    expect(wrapper.get(".app-nav").text()).toContain("General");
    expect(wrapper.get(".app-nav").text()).toContain("Sections");
    expect(wrapper.get(".app-nav").text()).toContain("Accounts");
    expect(wrapper.get(".app-nav").text()).toContain("Investments");
    expect(
      wrapper.get(".app-nav-manage-sections").attributes("aria-label"),
    ).toBe("Edit sections");
    expect(wrapper.get(".app-nav").text()).not.toContain("Portfolio");
    expect(wrapper.get(".app-nav").text()).toContain("Currencies");
    expect(wrapper.get(".app-nav").text()).toContain("Analytics");
    expect(wrapper.get(".logout-button").text()).toContain("Sign out");
  });

  it("shows the active workspace visibility and distinguishes selector options", async () => {
    useSessionStore().user = makeSession("owner");
    const wrapper = mountAppShell();
    await flushPromises();
    expect(wrapper.get(".workspace-picker .workspace-visibility").text()).toBe(
      "Privado",
    );
    expect(
      wrapper.get(".workspace-picker .workspace-visibility").classes(),
    ).toContain("private");
    expect(wrapper.get(".workspace-picker select").text()).toContain(
      "Synthetic shared · Compartido",
    );
    useSessionStore().user!.active_workspace_id = "shared";
    await flushPromises();
    expect(wrapper.get(".workspace-picker .workspace-visibility").text()).toBe(
      "Compartido",
    );
    expect(
      wrapper.get(".workspace-picker .workspace-visibility").classes(),
    ).toContain("shared");
    wrapper.unmount();
  });

  it("redirects to overview when closing Settings after the active /s/:slug section was archived, deleted, or renamed", async () => {
    const session = useSessionStore();
    session.user = makeSession("owner");
    routeMock.meta = { dynamicSection: true };
    routeMock.params = { slug: "ahorro-familiar" };
    routeMock.path = "/s/ahorro-familiar";
    routeMock.fullPath = "/s/ahorro-familiar";

    const wrapper = mount(AppShell, {
      global: {
        stubs: {
          ...stubs,
          SettingsView: {
            name: "SettingsView",
            emits: ["close"],
            template:
              '<button data-testid="close-settings" @click="$emit(\'close\')">Close</button>',
          },
        },
      },
    });
    mountedWrappers.push(wrapper);
    await flushPromises();

    await wrapper.get(".sidebar-settings-button").trigger("click");
    await flushPromises();
    expect(wrapper.find('[data-testid="close-settings"]').exists()).toBe(true);

    // Simulate archiving/renaming the currently viewed section while Settings is open
    session.user = {
      ...session.user,
      sections: [sampleSections[0]],
    };

    await wrapper.get('[data-testid="close-settings"]').trigger("click");
    await flushPromises();

    expect(routerReplaceMock).toHaveBeenCalledWith("/");
    wrapper.unmount();
  });

  it("refreshes the active /s/:slug RouterView when finanzr:sections-updated fires", async () => {
    const session = useSessionStore();
    session.user = makeSession("owner");
    routeMock.meta = { dynamicSection: true };
    routeMock.params = { slug: "ahorro-familiar" };
    routeMock.path = "/s/ahorro-familiar";
    routeMock.fullPath = "/s/ahorro-familiar";

    let mountCount = 0;
    const wrapper = mount(AppShell, {
      global: {
        stubs: {
          ...stubs,
          RouterView: {
            mounted() {
              mountCount += 1;
            },
            template: '<div data-testid="rv" />',
          },
        },
      },
    });
    mountedWrappers.push(wrapper);
    await flushPromises();
    expect(mountCount).toBe(1);

    window.dispatchEvent(new CustomEvent("finanzr:sections-updated"));
    await flushPromises();
    expect(mountCount).toBe(2);

    // Non-section routes should not remount on finanzr:sections-updated
    routeMock.meta = { titleKey: "navigation.overview" };
    routeMock.params = {};
    routeMock.path = "/";
    routeMock.fullPath = "/";
    await flushPromises();
    const countOnOverview = mountCount;
    window.dispatchEvent(new CustomEvent("finanzr:sections-updated"));
    await flushPromises();
    expect(mountCount).toBe(countOnOverview);
    wrapper.unmount();
  });
});
