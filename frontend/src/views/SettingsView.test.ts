import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import SettingsView from "./SettingsView.vue";
import { useSessionStore } from "../stores/session";
import { i18n, registerMessages } from "../i18n";
import { coreMessages } from "../i18n/coreMessages";

registerMessages(coreMessages);

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (key: string) => storage.get(key) ?? null,
  setItem: (key: string, value: string) => storage.set(key, value),
});

const catalog = [
  {
    slug: "kraken_spot",
    display_name: "KrakenPro Spot Trades",
    target: "crypto_orders",
    target_label: "Crypto",
    description: "Importa compras y ventas spot.",
    source_instructions: "Exporta el informe Spot Trades.",
    input_kind: "records",
    accepted_extensions: [".csv"],
    required_fields: ["txid", "pair"],
    formats: [
      {
        extension: ".csv",
        label: "CSV de Spot Trades",
        description: "CSV UTF-8.",
      },
    ],
    fields: [
      {
        name: "txid",
        label: "ID de transacción",
        description: "Identificador único.",
        example: "THVRQM-6JXWD",
        required: true,
        position: null,
      },
      {
        name: "pair",
        label: "Par",
        description: "Par negociado.",
        example: "XBT/EUR",
        required: true,
        position: null,
      },
    ],
    rules: ["Solo se importan pares cotizados en EUR."],
  },
  {
    slug: "trade_republic",
    display_name: "Trade Republic Transactions",
    target: "stock_orders",
    target_label: "Acciones y ETF",
    description: "Importa compras y ventas de acciones.",
    source_instructions: "Exporta el historial de transacciones.",
    input_kind: "records",
    accepted_extensions: [".csv"],
    required_fields: ["transaction_id"],
    formats: [
      {
        extension: ".csv",
        label: "CSV de transacciones",
        description: "CSV UTF-8.",
      },
    ],
    fields: [
      {
        name: "transaction_id",
        label: "ID de transacción",
        description: "Identificador único.",
        example: "7f21c4",
        required: true,
        position: null,
      },
    ],
    rules: ["Se admiten activos STOCK y ETF."],
  },
];

describe("SettingsView", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    useSessionStore().user = {
      id: "user-1",
      email: "admin@finanzr.local",
      display_name: "Admin",
      role: "admin",
      language: "es-ES",
      preferred_language: "es-ES",
      default_language: "es-ES",
      active_workspace_id: "workspace-1",
      workspaces: [
        {
          id: "workspace-1",
          name: "Personal",
          slug: "personal",
          base_currency: "EUR",
          role: "owner",
        },
      ],
    };
    localStorage.setItem("finanzr-language", "es-ES");
    i18n.global.locale.value = "es-ES";
  });

  it("shows the published contract for each importer", async () => {
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => catalog,
    }));
    vi.stubGlobal("fetch", fetchMock);

    const wrapper = mount(SettingsView, {
      attachTo: document.body,
    });
    await flushPromises();

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/importers",
      expect.any(Object),
    );
    expect(wrapper.get(".settings-primary button").text()).toContain(
      "Importadores",
    );
    expect(wrapper.findAll(".importer-group")).toHaveLength(2);
    expect(
      wrapper.findAll(".importer-group > header h3").map((item) => item.text()),
    ).toEqual(["Acciones y ETF", "Crypto"]);
    expect(wrapper.findAll(".importer-group > button")).toHaveLength(2);
    expect(wrapper.get(".importer-count").text()).toBe(
      "2 importadores activos",
    );
    expect(wrapper.find(".settings-primary footer").exists()).toBe(false);
    expect(wrapper.text()).toContain("KrakenPro Spot Trades");
    expect(wrapper.text()).toContain("CSV de Spot Trades");
    expect(wrapper.text()).toContain("ID de transacción");
    expect(wrapper.text()).toContain("Solo se importan pares cotizados en EUR");
    expect(wrapper.get(".fields-section header").text()).toContain(
      "2 campos · 2 obligatorios",
    );

    expect(wrapper.find(".importer-guide").exists()).toBe(false);
    expect(wrapper.get(".importer-guide-trigger").text()).toBe(
      "¿Cómo añadir un importador?",
    );

    await wrapper.get(".importer-guide-trigger").trigger("click");
    expect(wrapper.find(".importer-document").exists()).toBe(false);
    expect(wrapper.get(".importer-guide-trigger").classes()).toContain(
      "active",
    );
    const guide = wrapper.get("article.importer-guide");
    expect(guide.get("h3").text()).toBe("¿Cómo añadir un importador?");
    expect(guide.findAll(".step-row")).toHaveLength(4);
    expect(guide.findAll(".target-grid > div")).toHaveLength(3);
    expect(guide.text()).toContain("Animamos a la comunidad");
    expect(guide.get("a").attributes("href")).toBe(
      "https://github.com/peroanjo/finanzr/blob/main/docs/create-importer.md",
    );

    await wrapper.findAll(".importer-group > button")[0].trigger("click");
    expect(wrapper.find(".importer-guide").exists()).toBe(false);
    expect(wrapper.get(".document-header h3").text()).toBe(
      "Trade Republic Transactions",
    );
    expect(wrapper.text()).toContain("Se admiten activos STOCK y ETF");
    expect(wrapper.get(".importer-group button.active").text()).toBe(
      "Trade Republic Transactions",
    );
    expect(
      wrapper.get<HTMLSelectElement>(".settings-secondary select").element
        .value,
    ).toBe("trade_republic");
    await wrapper.get(".settings-secondary select").setValue("__guide__");
    expect(wrapper.get("article.importer-guide h3").text()).toBe(
      "¿Cómo añadir un importador?",
    );
    await wrapper.get(".settings-secondary select").setValue("kraken_spot");
    expect(wrapper.get(".document-header h3").text()).toBe(
      "KrakenPro Spot Trades",
    );
    await wrapper.get(".settings-primary select").setValue("interface");
    expect(wrapper.get(".settings-primary button.active").text()).toBe(
      "Interfaz",
    );
    expect(wrapper.find(".importer-guide").exists()).toBe(false);

    await wrapper.get(".settings-modal-header button").trigger("click");
    expect(wrapper.emitted("close")).toHaveLength(1);
  });

  it.each([200, 503])(
    "shows the importer guide when the catalogue has no entries (HTTP %s)",
    async (status) => {
      vi.stubGlobal(
        "fetch",
        vi.fn(async () => ({
          ok: status === 200,
          status,
          json: async () => (status === 200 ? [] : {}),
        })),
      );

      const wrapper = mount(SettingsView);
      await flushPromises();

      const guide = wrapper.get("article.importer-guide");
      expect(guide.get("h3").text()).toBe("¿Cómo añadir un importador?");
      expect(guide.text()).toContain("Animamos a la comunidad");
      expect(guide.get("a").attributes("href")).toBe(
        "https://github.com/peroanjo/finanzr/blob/main/docs/create-importer.md",
      );
      expect(wrapper.get(".importer-guide-trigger").classes()).toContain(
        "active",
      );
      expect(wrapper.find(".importer-document").exists()).toBe(false);
      expect(wrapper.find(".settings-error").exists()).toBe(status === 503);

      wrapper.unmount();
    },
  );

  it("shows Account to admins and users, but not to Demo", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        status: 200,
        json: async () => catalog,
      })),
    );

    const wrapper = mount(SettingsView);
    await flushPromises();
    expect(
      wrapper.findAll(".settings-primary > button").map((item) => item.text()),
    ).toEqual(
      expect.arrayContaining([
        expect.stringContaining("Importadores"),
        expect.stringContaining("Secciones"),
        expect.stringContaining("Interfaz"),
        expect.stringContaining("Cuenta"),
        expect.stringContaining("Administración"),
      ]),
    );

    const accountButton = wrapper
      .findAll(".settings-primary > button")
      .find((item) => item.text().includes("Cuenta"));
    await accountButton!.trigger("click");
    expect(wrapper.get(".account-document h3").text()).toBe("Tu cuenta");
    expect(wrapper.get(".account-document-header > span").text()).toBe(
      "Administrador",
    );
    expect(
      (wrapper.get('input[autocomplete="name"]').element as HTMLInputElement)
        .value,
    ).toBe("Admin");
    expect(
      (wrapper.get('input[type="email"]').element as HTMLInputElement).value,
    ).toBe("admin@finanzr.local");

    wrapper.unmount();
    const session = useSessionStore();
    session.user = { ...session.user!, role: "user" };
    const userWrapper = mount(SettingsView);
    await flushPromises();
    expect(userWrapper.get(".settings-primary").text()).toContain("Cuenta");
    expect(userWrapper.get(".settings-primary").text()).not.toContain(
      "Administración",
    );
    userWrapper.unmount();

    session.user = { ...session.user!, role: "demo" };
    const demoWrapper = mount(SettingsView);
    await flushPromises();
    expect(demoWrapper.findAll(".settings-primary > button")).toHaveLength(3);
    expect(demoWrapper.text()).toContain("Interfaz");
    expect(demoWrapper.text()).toContain("Secciones");
    expect(demoWrapper.get(".settings-primary").text()).not.toContain("Cuenta");
  });

  it("shows Language inside Interface with flags and visual selection", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        status: 200,
        json: async () => catalog,
      })),
    );
    const session = useSessionStore();
    const updateLanguage = vi
      .spyOn(session, "updateLanguage")
      .mockImplementation(async (language) => {
        session.user = {
          ...session.user!,
          language: language === "en" ? "en" : "es-ES",
          preferred_language: language,
        };
        i18n.global.locale.value = session.user.language;
        return session.user;
      });

    const wrapper = mount(SettingsView);
    await flushPromises();
    const interfaceButton = wrapper
      .findAll(".settings-primary > button")
      .find((item) => item.text().includes("Interfaz"));
    await interfaceButton!.trigger("click");

    expect(wrapper.find(".settings-secondary").exists()).toBe(false);
    expect(wrapper.get(".interface-document-header h3").text()).toBe(
      i18n.global.t("settings.interfaceLanguageTitle"),
    );
    expect(
      wrapper.findAll(".language-flag").map((item) => item.text()),
    ).toEqual(["🌐", "🇪🇸", "🇬🇧"]);
    expect(wrapper.get(".language-choice.selected").text()).toContain(
      "Español",
    );

    const english = wrapper
      .findAll(".language-choice")
      .find((item) => item.text().includes("English"));
    await english!.trigger("click");
    await flushPromises();

    expect(updateLanguage).toHaveBeenCalledWith("en");
    expect(wrapper.get(".effective-language strong").text()).toBe("English");
  });

  it("configures personal-income tax and default starter kit through Sections -> Installation", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.includes("/section-templates")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            templates: [],
            starter_kits: [
              {
                key: "classic",
                name: "Clásico",
                description: "Las secciones originales de Finanzr.",
                template_keys: ["savings"],
              },
              {
                key: "simple_saver",
                name: "Ahorro sencillo",
                description: "Saldos de ahorro y efectivo.",
                template_keys: ["savings", "checking_liquidity"],
              },
            ],
          }),
        };
      }
      if (url.includes("/sections?include_archived=1")) {
        return {
          ok: true,
          status: 200,
          json: async () => [],
        };
      }
      if (
        url.includes("/installation/preferences") &&
        init?.method === "PATCH"
      ) {
        const body = JSON.parse(String(init.body));
        return {
          ok: true,
          status: 200,
          json: async () => ({
            default_language: "es-ES",
            default_crowdfunding_tax_rate:
              body.default_crowdfunding_tax_rate ?? 19,
            default_starter_kit: body.default_starter_kit ?? "classic",
            language: "es-ES",
          }),
        };
      }
      return {
        ok: true,
        status: 200,
        json: async () => catalog,
      };
    });
    vi.stubGlobal("fetch", fetchMock);

    const wrapper = mount(SettingsView);
    await flushPromises();

    const sectionsButton = wrapper
      .findAll(".settings-primary > button")
      .find((item) => item.text().includes("Secciones"));
    expect(sectionsButton).toBeDefined();
    await sectionsButton!.trigger("click");
    await flushPromises();

    const installationButton = wrapper
      .findAll(".settings-secondary > button")
      .find((item) => item.text().includes("Instalación"));
    await installationButton!.trigger("click");
    await flushPromises();
    expect(wrapper.get(".settings-secondary .active strong").text()).toBe(
      "Instalación",
    );

    expect(wrapper.get(".interface-document-header h3").text()).toBe(
      "Predeterminados de la instalación",
    );
    expect(wrapper.get(".effective-language strong").text()).toBe("Clásico");
    expect(wrapper.find(".tax-rate-field").exists()).toBe(false);

    // Update starter kit
    await wrapper.get(".starter-kit-field select").setValue("simple_saver");
    await wrapper
      .get('form[aria-label="Kit inicial predeterminado"]')
      .trigger("submit");
    await flushPromises();
    expect(wrapper.text()).toContain("Kit inicial predeterminado actualizado");
    expect(useSessionStore().user?.default_starter_kit).toBe("simple_saver");
  });

  it("preserves account and installation drafts while navigating between sections", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => ({
        ok: true,
        status: 200,
        json: async () =>
          url.includes("/section-templates")
            ? {
                templates: [],
                starter_kits: [
                  {
                    key: "classic",
                    name: "Clásico",
                    description: "Las secciones originales de Finanzr.",
                    template_keys: ["savings"],
                  },
                  {
                    key: "simple_saver",
                    name: "Ahorro sencillo",
                    description: "Saldos de ahorro y efectivo.",
                    template_keys: ["savings"],
                  },
                ],
              }
            : url.includes("/sections?include_archived=1")
              ? []
              : catalog,
      })),
    );

    const wrapper = mount(SettingsView);
    await flushPromises();

    const primaryButton = (label: string) =>
      wrapper
        .findAll(".settings-primary > button")
        .find((item) => item.text().includes(label));
    const accountButton = primaryButton("Cuenta")!;
    await accountButton.trigger("click");
    await wrapper.get('input[autocomplete="name"]').setValue("Draft user");
    await wrapper
      .get('input[autocomplete="current-password"]')
      .setValue("draft-current");
    await wrapper
      .findAll('input[autocomplete="new-password"]')[0]
      .setValue("draft-password-123");
    await wrapper
      .findAll('input[autocomplete="new-password"]')[1]
      .setValue("draft-password-123");

    await primaryButton("Interfaz")!.trigger("click");
    await wrapper
      .get('input[name="installation-language"][value="en"]')
      .setValue();
    expect(
      (
        wrapper.get('input[name="installation-language"][value="en"]')
          .element as HTMLInputElement
      ).checked,
    ).toBe(true);

    await primaryButton("Secciones")!.trigger("click");
    await wrapper
      .findAll(".settings-secondary > button")
      .find((item) => item.text().includes("Instalación"))!
      .trigger("click");
    await flushPromises();
    await wrapper
      .get<HTMLSelectElement>(".starter-kit-field select")
      .setValue("simple_saver");

    await primaryButton("Cuenta")!.trigger("click");
    expect(
      (wrapper.get('input[autocomplete="name"]').element as HTMLInputElement)
        .value,
    ).toBe("Draft user");
    expect(
      (
        wrapper.get('input[autocomplete="current-password"]')
          .element as HTMLInputElement
      ).value,
    ).toBe("draft-current");
    expect(
      (
        wrapper.findAll('input[autocomplete="new-password"]')[0]
          .element as HTMLInputElement
      ).value,
    ).toBe("draft-password-123");

    await primaryButton("Secciones")!.trigger("click");
    await wrapper
      .findAll(".settings-secondary > button")
      .find((item) => item.text().includes("Instalación"))!
      .trigger("click");
    expect(
      (wrapper.get(".starter-kit-field select").element as HTMLSelectElement)
        .value,
    ).toBe("simple_saver");

    await primaryButton("Interfaz")!.trigger("click");
    expect(
      (
        wrapper.get('input[name="installation-language"][value="en"]')
          .element as HTMLInputElement
      ).checked,
    ).toBe(true);
  });

  it("supports listbox keyboard navigation and preserves focus after transfer", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => ({
        ok: true,
        status: 200,
        json: async () =>
          url.includes("/section-templates")
            ? { templates: [], starter_kits: [] }
            : url.includes("/sections?include_archived=1")
              ? []
              : catalog,
      })),
    );
    const wrapper = mount(SettingsView, {
      attachTo: document.body,
    });
    await flushPromises();
    const sectionsButton = wrapper
      .findAll(".settings-primary > button")
      .find((item) => item.text().includes("Secciones"));
    await sectionsButton!.trigger("click");
    await flushPromises();
    await wrapper
      .findAll(".settings-secondary > button")
      .find((item) => item.text().includes("Resumen"))!
      .trigger("click");
    expect(wrapper.get(".settings-secondary .active strong").text()).toBe(
      "Resumen",
    );
    expect(wrapper.get(".settings-secondary .active small").text()).toBe(
      "Fuentes del resumen",
    );
    const available = wrapper
      .findAll('[role="listbox"]')[0]
      .findAll('[role="option"]');
    expect(available.length).toBeGreaterThan(3);

    await available[0].trigger("focus");
    await available[0].trigger("keydown", { key: "ArrowDown" });
    await flushPromises();
    expect(document.activeElement).toBe(available[1].element);
    await available[1].trigger("keydown", { key: "End" });
    await flushPromises();
    expect(document.activeElement).toBe(available.at(-1)!.element);
    await available.at(-1)!.trigger("keydown", { key: "Home" });
    await flushPromises();
    expect(document.activeElement).toBe(available[0].element);

    await available[0].trigger("click");
    const include = wrapper.find(
      '[aria-label="Incluir fuentes seleccionadas"]',
    );
    expect(include.attributes("disabled")).toBeUndefined();
    await include.trigger("click");
    await flushPromises();
    const included = wrapper
      .findAll('[role="listbox"]')[1]
      .findAll('[role="option"]');
    const moved = included.find((item) => item.text().includes("Fondos"));
    expect(document.activeElement).toBe(moved!.element);
    expect(wrapper.findAll("svg")).not.toHaveLength(0);
    wrapper.unmount();
  });

  it("routes initialTab='portfolio' to the unified Overview sources panel and saves preferences", async () => {
    const session = useSessionStore();
    session.user = {
      ...session.user!,
      sections: [
        {
          id: "sec-1",
          workspace_id: "workspace-1",
          name: "Ahorro",
          slug: "savings",
          engine: "balance_accounts",
          template_key: "savings",
          patrimony_bucket: "liquid",
          icon: "wallet",
          color: "#148a62",
          sort_order: 0,
          include_in_net_worth: true,
          include_in_portfolio: false,
          archived_at: null,
          owned_resource_count: 1,
          incoming_share_count: 0,
          config: { terminology_preset: "savings", allow_contributions: true },
        },
      ],
      overview_section_ids: [],
      overview_include_manual_assets: true,
      overview_preference_scope: "workspace_default",
    };
    const updateOverview = vi
      .spyOn(session, "updateOverviewPreferences")
      .mockResolvedValue(session.user);
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        status: 200,
        json: async () => catalog,
      })),
    );

    const wrapper = mount(SettingsView, {
      props: { initialArea: "sections", initialTab: "portfolio" },
    });
    await flushPromises();

    expect(wrapper.get(".settings-secondary .active strong").text()).toBe(
      "Resumen",
    );
    expect(wrapper.get(".settings-secondary").text()).not.toContain(
      "Portfolio",
    );
    await wrapper.findAll('input[type="checkbox"]')[0].setValue(true);
    await wrapper.get(".summary-sources-save").trigger("click");
    await flushPromises();

    expect(updateOverview).toHaveBeenCalledWith(["sec-1"], true);
    wrapper.unmount();
  });
  it.each(["user", "demo"] as const)(
    "hides version settings for %s accounts",
    async (role) => {
      useSessionStore().user!.role = role;
      const fetchMock = vi.fn(async (_url: string) => ({
        ok: true,
        status: 200,
        json: async () => catalog,
      }));
      vi.stubGlobal("fetch", fetchMock);
      const wrapper = mount(SettingsView);
      await flushPromises();
      expect(
        wrapper
          .findAll(".settings-primary > button")
          .some((button) => button.text().includes("Versión")),
      ).toBe(false);
      expect(
        fetchMock.mock.calls.some((args) =>
          String(args[0]).includes("installation/version"),
        ),
      ).toBe(false);
      wrapper.unmount();
    },
  );

  it("opens the Git panel for administrators only on navigation", async () => {
    const fetchMock = vi.fn(async (url: string) => ({
      ok: true,
      status: 200,
      json: async () =>
        url.includes("installation/version")
          ? {
              installed_version: "1.0.0",
              installed_commit: null,
              installed_branch: "dev",
              checked_at: "2026-01-01T00:00:00Z",
              repository_url: "https://github.com/example/synthetic",
              release_status: "available",
              release_update: "unknown",
              releases: [],
              branch_comparison: null,
            }
          : catalog,
    }));
    vi.stubGlobal("fetch", fetchMock);
    const wrapper = mount(SettingsView);
    await flushPromises();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const button = wrapper
      .findAll(".settings-primary > button")
      .find((item) => item.text().includes("Versión"));
    await button!.trigger("click");
    await flushPromises();
    expect(wrapper.find(".settings-secondary").exists()).toBe(false);
    expect(wrapper.get(".version-panel header p").text()).toContain("Git");
    expect(wrapper.text()).toContain("Versión instalada");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/installation/version",
      expect.any(Object),
    );
    wrapper.unmount();
  });
  it("keeps workspace management selected while reloading the newly active workspace", async () => {
    const session = useSessionStore();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => ({
        ok: true,
        status: 200,
        json: async () =>
          url.includes("workspaces/settings")
            ? {
                id: session.user!.active_workspace_id,
                name: session.user!.active_workspace_id,
                is_personal: false,
                role: "owner",
                members: [],
                invitations: [],
              }
            : url.includes("workspaces/shares")
              ? { resources: [], targets: [], incoming: [], outgoing: [] }
              : catalog,
      })),
    );
    const wrapper = mount(SettingsView);
    await flushPromises();
    const button = wrapper
      .findAll(".settings-primary > button")
      .find((item) => item.text().includes("Espacios"))!;
    await button.trigger("click");
    await flushPromises();
    expect(wrapper.get(".workspace-panel").text()).toContain("workspace-1");
    session.user!.active_workspace_id = "workspace-2";
    await flushPromises();
    expect(wrapper.get(".settings-primary > button.active").text()).toContain(
      "Espacios",
    );
    expect(wrapper.get(".workspace-panel").text()).toContain("workspace-2");
    expect(wrapper.get(".workspace-panel").text()).not.toContain("workspace-1");
    wrapper.unmount();
  });
});
