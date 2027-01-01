import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../../api/client";
import { i18n, registerMessages } from "../../i18n";
import { coreMessages } from "../../i18n/coreMessages";
import { sectionsMessages } from "../../i18n/sectionsMessages";
import { useSessionStore } from "../../stores/session";
import type {
  SectionTemplatesResponse,
  UserSession,
  WorkspaceSection,
} from "../../types/api";
import SettingsSectionsPanel from "./SettingsSectionsPanel.vue";

registerMessages(coreMessages);
registerMessages(sectionsMessages);

vi.mock("../../api/client", () => ({
  api: vi.fn(),
  json: (method: string, body: unknown) => ({
    method,
    body: JSON.stringify(body),
  }),
  isWorkspaceContextChangedError: () => false,
}));

const mockApi = vi.mocked(api);

const templatesCatalog: SectionTemplatesResponse = {
  templates: [
    {
      key: "savings",
      name: "Ahorro",
      description: "Registra saldos de ahorro.",
      engine: "balance_accounts",
      patrimony_bucket: "liquid",
      include_in_net_worth: true,
      include_in_portfolio: false,
      config: {
        terminology_preset: "savings",
        allow_contributions: true,
        default_subtype: "",
      },
    },
    {
      key: "stocks_etfs",
      name: "Acciones y ETF",
      description: "Registra acciones cotizadas y ETF.",
      engine: "traded_portfolio",
      patrimony_bucket: "invested",
      include_in_net_worth: false,
      include_in_portfolio: true,
      config: {
        terminology_preset: "stocks",
        allowed_instrument_kinds: ["stock", "etf"],
        enable_transfers: false,
        enable_splits: true,
        enable_savebacks: true,
        enable_candlesticks: true,
      },
    },
  ],
  starter_kits: [],
};

function makeSections(): WorkspaceSection[] {
  return [
    {
      id: "sec-savings",
      workspace_id: "ws-1",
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
      owned_resource_count: 2,
      incoming_share_count: 1,
      config: {
        terminology_preset: "savings",
        allow_contributions: true,
        default_subtype: "",
      },
    },
    {
      id: "sec-liquidity",
      workspace_id: "ws-1",
      name: "Liquidez",
      slug: "liquidity",
      engine: "balance_accounts",
      template_key: "checking_liquidity",
      patrimony_bucket: "liquid",
      icon: "landmark",
      color: "#3b679e",
      sort_order: 1,
      include_in_net_worth: true,
      include_in_portfolio: false,
      archived_at: null,
      owned_resource_count: 0,
      incoming_share_count: 0,
      config: {
        terminology_preset: "liquidity",
        allow_contributions: true,
        default_subtype: "",
      },
    },
    {
      id: "sec-archived",
      workspace_id: "ws-1",
      name: "Antigua",
      slug: "old-projects",
      engine: "cashflow_projects",
      template_key: "real_estate_crowdfunding",
      patrimony_bucket: "invested",
      icon: "building",
      color: "#b96b54",
      sort_order: 2,
      include_in_net_worth: true,
      include_in_portfolio: true,
      archived_at: "2026-01-10T00:00:00Z",
      owned_resource_count: 0,
      incoming_share_count: 0,
      config: {
        terminology_preset: "crowdfunding",
        default_tax_rate: "19",
      },
    },
  ];
}

function setSessionRole(role: "owner" | "editor" | "viewer") {
  const session = useSessionStore();
  session.user = {
    id: "user-1",
    email: "owner@example.com",
    display_name: "Owner",
    role: "user",
    language: "es-ES",
    preferred_language: "es-ES",
    default_language: "es-ES",
    active_workspace_id: "ws-1",
    sections: makeSections().filter((s) => !s.archived_at),
    workspaces: [
      {
        id: "ws-1",
        name: "Personal",
        slug: "personal",
        base_currency: "EUR",
        role,
      },
    ],
  } as UserSession;
  vi.spyOn(session, "reloadSections").mockResolvedValue([]);
  return session;
}

describe("SettingsSectionsPanel", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    i18n.global.locale.value = "es-ES";
    vi.clearAllMocks();
  });

  it("renders active sections in order, reveals archived on toggle, and blocks non-owners", async () => {
    setSessionRole("editor");
    mockApi.mockImplementation(async (path) => {
      if (path === "/sections?include_archived=1") return makeSections();
      if (path === "/section-templates") return templatesCatalog;
      return [];
    });

    const wrapper = mount(SettingsSectionsPanel);
    await flushPromises();

    expect(wrapper.findAll(".section-row")).toHaveLength(2);
    expect(wrapper.text()).toContain("Ahorro");
    expect(wrapper.text()).toContain("/s/savings");
    expect(wrapper.text()).toContain("Liquidez");
    expect(wrapper.text()).not.toContain("Antigua");
    expect(wrapper.find(".sections-owner-notice").exists()).toBe(true);
    expect(wrapper.find(".sections-new-btn").exists()).toBe(false);
    expect(wrapper.find(".section-row-actions").exists()).toBe(false);

    await wrapper
      .get('.sections-archived-toggle input[type="checkbox"]')
      .setValue(true);
    expect(wrapper.findAll(".section-row")).toHaveLength(3);
    expect(wrapper.text()).toContain("Antigua");
    wrapper.unmount();
  });

  it("creates sections from template and custom engine, dispatching sections-updated", async () => {
    const session = setSessionRole("owner");
    const sectionsData = makeSections();
    const updatedSpy = vi.fn();
    window.addEventListener("finanzr:sections-updated", updatedSpy);

    mockApi.mockImplementation(async (path, init) => {
      if (path === "/sections?include_archived=1") return sectionsData;
      if (path === "/section-templates") return templatesCatalog;
      if (path === "/sections" && init?.method === "POST") {
        const body = JSON.parse(String(init.body));
        return {
          ...sectionsData[0],
          id: "sec-new",
          name: body.name,
          slug: body.slug ?? "new-section",
          engine: body.engine ?? "balance_accounts",
        };
      }
      return [];
    });

    const wrapper = mount(SettingsSectionsPanel);
    await flushPromises();

    // 1. Create from template
    await wrapper.get(".sections-new-btn").trigger("click");
    await wrapper
      .get(".section-form input[required]")
      .setValue("Fondo reserva");
    await wrapper.get(".section-form").trigger("submit");
    await flushPromises();

    expect(mockApi).toHaveBeenCalledWith(
      "/sections",
      expect.objectContaining({
        method: "POST",
        body: expect.stringContaining('"template_key":"savings"'),
      }),
    );
    expect(session.reloadSections).toHaveBeenCalledTimes(1);
    expect(updatedSpy).toHaveBeenCalledTimes(1);

    // 2. Create custom cashflow_projects section with decimal string default_tax_rate
    await wrapper.get(".sections-new-btn").trigger("click");
    const modeButtons = wrapper.findAll(".section-mode-toggle button");
    await modeButtons[1].trigger("click");
    await wrapper
      .get('button[data-engine="cashflow_projects"]')
      .trigger("click");
    await wrapper.get(".section-form input[required]").setValue("Préstamos");
    await wrapper.get('.section-form input[type="number"]').setValue("21.5");
    await wrapper.get(".section-form").trigger("submit");
    await flushPromises();

    const postCalls = mockApi.mock.calls.filter(
      ([path, init]) => path === "/sections" && init?.method === "POST",
    );
    const customPayload = JSON.parse(String(postCalls[1][1]?.body));
    expect(customPayload.engine).toBe("cashflow_projects");
    expect(customPayload.config.default_tax_rate).toBe("21.5");
    expect(customPayload.template_key).toBeUndefined();

    window.removeEventListener("finanzr:sections-updated", updatedSpy);
    wrapper.unmount();
  });

  it("edits a section and surfaces backend validation errors", async () => {
    setSessionRole("owner");
    mockApi.mockImplementation(async (path, init) => {
      if (path === "/sections?include_archived=1") return makeSections();
      if (path === "/section-templates") return templatesCatalog;
      if (path === "/sections/sec-savings" && init?.method === "PATCH") {
        throw new Error("The section does not allow every instrument");
      }
      return [];
    });

    const wrapper = mount(SettingsSectionsPanel);
    await flushPromises();

    const firstRow = wrapper.findAll(".section-row")[0];
    const editBtn = firstRow
      .findAll("button")
      .find((b) => b.text() === "Editar")!;
    await editBtn.trigger("click");
    await wrapper
      .get(".section-form input[required]")
      .setValue("Ahorro editado");
    await wrapper.get(".section-form").trigger("submit");
    await flushPromises();

    expect(wrapper.get(".section-form-error").text()).toContain(
      "The section does not allow every instrument",
    );
    wrapper.unmount();
  });

  it("reorders sections via Move Up / Move Down buttons", async () => {
    const session = setSessionRole("owner");
    mockApi.mockImplementation(async (path, init) => {
      if (path === "/sections?include_archived=1") return makeSections();
      if (path === "/section-templates") return templatesCatalog;
      if (path === "/sections/reorder" && init?.method === "POST") {
        return makeSections();
      }
      return [];
    });

    const wrapper = mount(SettingsSectionsPanel);
    await flushPromises();

    await wrapper.get('button[aria-label="Bajar Ahorro"]').trigger("click");
    await flushPromises();

    expect(mockApi).toHaveBeenCalledWith(
      "/sections/reorder",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          section_ids: ["sec-liquidity", "sec-savings"],
        }),
      }),
    );
    expect(session.reloadSections).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });

  it("moves owned resources (excluding shared) into a compatible active section", async () => {
    const session = setSessionRole("owner");
    mockApi.mockImplementation(async (path, init) => {
      if (path === "/sections?include_archived=1") return makeSections();
      if (path === "/section-templates") return templatesCatalog;
      if (path === "/sections/sec-savings/accounts") {
        return [
          {
            id: "acc-owned",
            section_id: "sec-savings",
            name: "Cuenta propia",
            platform: "Banco A",
            subtype: "",
            currency: "EUR",
            tracking_mode: "balance",
            workspace_id: "ws-1",
            workspace_name: "Personal",
            is_shared: false,
            can_edit: true,
            can_delete: true,
            allow_contributions: true,
          },
          {
            id: "acc-shared",
            section_id: "sec-savings",
            name: "Cuenta compartida",
            platform: "Banco B",
            subtype: "",
            currency: "EUR",
            tracking_mode: "balance",
            workspace_id: "ws-other",
            workspace_name: "Otro",
            is_shared: true,
            can_edit: false,
            can_delete: false,
            allow_contributions: true,
          },
        ];
      }
      if (
        path === "/sections/sec-liquidity/move-resource" &&
        init?.method === "POST"
      ) {
        return makeSections()[1];
      }
      return [];
    });

    const wrapper = mount(SettingsSectionsPanel);
    await flushPromises();

    const firstRow = wrapper.findAll(".section-row")[0];
    await firstRow.get(".section-menu-trigger").trigger("click");
    const moveBtn = firstRow
      .findAll('[role="menuitem"]')
      .find((b) => b.text().includes("Mover recursos"))!;
    await moveBtn.trigger("click");
    await flushPromises();

    expect(wrapper.findAll(".move-resource-row")).toHaveLength(1);
    expect(wrapper.text()).toContain("Cuenta propia");
    expect(wrapper.text()).not.toContain("Cuenta compartida");

    await wrapper.get(".move-resource-btn").trigger("click");
    await flushPromises();

    expect(mockApi).toHaveBeenCalledWith(
      "/sections/sec-liquidity/move-resource",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ kind: "account", resource_id: "acc-owned" }),
      }),
    );
    expect(session.reloadSections).toHaveBeenCalled();
    wrapper.unmount();
  });

  it("warns with resource counts before archiving non-empty section, allows unarchiving, and gates delete to empty sections", async () => {
    const session = setSessionRole("owner");
    mockApi.mockImplementation(async (path, init) => {
      if (path === "/sections?include_archived=1") return makeSections();
      if (path === "/section-templates") return templatesCatalog;
      if (path.startsWith("/sections/") && init?.method === "PATCH") {
        return makeSections()[0];
      }
      if (path.startsWith("/sections/") && init?.method === "DELETE") {
        return undefined;
      }
      return [];
    });

    const wrapper = mount(SettingsSectionsPanel);
    await flushPromises();

    const rows = wrapper.findAll(".section-row");
    // Non-empty section: Delete item in menu must be disabled
    await rows[0].get(".section-menu-trigger").trigger("click");
    const nonEmptyDelete = rows[0]
      .findAll('[role="menuitem"]')
      .find((b) => b.text().includes("Eliminar"))!;
    expect(nonEmptyDelete.attributes("disabled")).toBeDefined();

    // Non-empty section: Archiving shows warning with owned (2) and shared (1) counts before PATCH
    const nonEmptyArchive = rows[0]
      .findAll('[role="menuitem"]')
      .find((b) => b.text().includes("Archivar"))!;
    await nonEmptyArchive.trigger("click");
    expect(wrapper.get(".section-inline-confirm.warning").text()).toContain(
      "2 recursos propios y 1 compartidos",
    );
    expect(
      mockApi.mock.calls.filter(([, init]) => init?.method === "PATCH"),
    ).toHaveLength(0);

    await wrapper.get(".confirm-warn").trigger("click");
    await flushPromises();
    expect(mockApi).toHaveBeenCalledWith(
      "/sections/sec-savings",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ archived: true }),
      }),
    );

    // Empty section: Delete enabled with two-step confirmation
    await rows[1].get(".section-menu-trigger").trigger("click");
    const emptyDelete = rows[1]
      .findAll('[role="menuitem"]')
      .find((b) => b.text().includes("Eliminar"))!;
    expect(emptyDelete.attributes("disabled")).toBeUndefined();
    await emptyDelete.trigger("click");
    expect(wrapper.find(".section-inline-confirm.danger").exists()).toBe(true);
    await wrapper.get(".confirm-danger").trigger("click");
    await flushPromises();
    expect(mockApi).toHaveBeenCalledWith("/sections/sec-liquidity", {
      method: "DELETE",
    });

    // Reveal archived section and unarchive
    await wrapper
      .get('.sections-archived-toggle input[type="checkbox"]')
      .setValue(true);
    const archivedRow = wrapper.findAll(".section-row")[2];
    await archivedRow.get(".section-menu-trigger").trigger("click");
    const unarchiveBtn = archivedRow
      .findAll('[role="menuitem"]')
      .find((b) => b.text().includes("Desarchivar"))!;
    await unarchiveBtn.trigger("click");
    await flushPromises();
    expect(mockApi).toHaveBeenCalledWith(
      "/sections/sec-archived",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ archived: false }),
      }),
    );
    expect(session.reloadSections).toHaveBeenCalledTimes(3);
    wrapper.unmount();
  });

  it("captures Escape on nested dialogs without closing outer SettingsView and manages focus", async () => {
    setSessionRole("owner");
    mockApi.mockImplementation(async (path) => {
      if (path === "/sections?include_archived=1") return makeSections();
      if (path === "/section-templates") return templatesCatalog;
      if (path === "/sections/sec-savings/accounts") return [];
      return [];
    });

    const outerEscapeSpy = vi.fn();
    const outerKeydown = (event: KeyboardEvent) => {
      if (event.key === "Escape") outerEscapeSpy();
    };
    window.addEventListener("keydown", outerKeydown);

    const wrapper = mount(SettingsSectionsPanel, {
      attachTo: document.body,
    });
    try {
      await flushPromises();

      // 1. SectionFormDialog: focus moves inside, localized ARIA labels & aria-pressed exist, Escape closes only nested dialog and restores focus
      const newBtn = wrapper.get(".sections-new-btn");
      (newBtn.element as HTMLButtonElement).focus();
      await newBtn.trigger("click");
      await flushPromises();

      const formDialog = wrapper.get(".section-dialog");
      expect(formDialog.element.contains(document.activeElement)).toBe(true);
      expect(wrapper.get(".color-auto-btn").attributes("aria-pressed")).toBe(
        "true",
      );
      expect(wrapper.get(".color-swatch").attributes("aria-label")).toContain(
        "Color de acento:",
      );
      expect(
        wrapper.findAll(".icon-choice")[1].attributes("aria-label"),
      ).toContain("Icono:");

      window.dispatchEvent(
        new KeyboardEvent("keydown", { key: "Escape", cancelable: true }),
      );
      await flushPromises();

      expect(wrapper.find(".section-dialog").exists()).toBe(false);
      expect(outerEscapeSpy).not.toHaveBeenCalled();
      expect(document.activeElement).toBe(newBtn.element);

      // 2. SectionMoveResourcesDialog: focus moves inside, Escape closes only nested dialog and restores focus
      const firstRowEl = wrapper.findAll(".section-row")[0];
      const menuTrigger = firstRowEl.get(".section-menu-trigger");
      await menuTrigger.trigger("click");
      const moveBtn = firstRowEl
        .findAll('[role="menuitem"]')
        .find((b) => b.text().includes("Mover recursos"))!;
      (moveBtn.element as HTMLButtonElement).focus();
      await moveBtn.trigger("click");
      await flushPromises();

      const moveDialog = wrapper.get(".move-dialog");
      expect(moveDialog.element.contains(document.activeElement)).toBe(true);

      window.dispatchEvent(
        new KeyboardEvent("keydown", { key: "Escape", cancelable: true }),
      );
      await flushPromises();

      expect(wrapper.find(".move-dialog").exists()).toBe(false);
      expect(outerEscapeSpy).not.toHaveBeenCalled();
    } finally {
      window.removeEventListener("keydown", outerKeydown);
      wrapper.unmount();
    }
  });

  it("ignores stale responses from Section A when Section B opens in SectionMoveResourcesDialog", async () => {
    setSessionRole("owner");
    const sectionA = makeSections()[0];
    const sectionB: WorkspaceSection = {
      ...makeSections()[1],
      owned_resource_count: 1,
    };

    let resolveA!: (value: unknown) => void;
    const promiseA = new Promise((resolve) => {
      resolveA = resolve;
    });

    mockApi.mockImplementation((path) => {
      if (path === "/sections?include_archived=1")
        return Promise.resolve([sectionA, sectionB]);
      if (path === "/section-templates")
        return Promise.resolve(templatesCatalog);
      if (path === "/sections/sec-savings/accounts") return promiseA;
      if (path === "/sections/sec-liquidity/accounts") {
        return Promise.resolve([
          {
            id: "acc-b",
            section_id: "sec-liquidity",
            name: "Cuenta B",
            platform: "Banco B",
            subtype: "",
            currency: "EUR",
            tracking_mode: "balance",
            workspace_id: "ws-1",
            workspace_name: "Personal",
            is_shared: false,
            can_edit: true,
            can_delete: true,
            allow_contributions: true,
          },
        ]);
      }
      return Promise.resolve([]);
    });

    const wrapper = mount(SettingsSectionsPanel);
    await flushPromises();

    // Open dialog for Section A (request stays pending)
    const rows = wrapper.findAll(".section-row");
    await rows[0].get(".section-menu-trigger").trigger("click");
    const moveBtnA = rows[0]
      .findAll('[role="menuitem"]')
      .find((b) => b.text().includes("Mover recursos"))!;
    await moveBtnA.trigger("click");
    await flushPromises();
    expect(wrapper.find(".move-dialog").exists()).toBe(true);

    // Close Section A and open Section B
    await wrapper.get(".move-dialog-close").trigger("click");
    await flushPromises();
    await rows[1].get(".section-menu-trigger").trigger("click");
    const moveBtnB = rows[1]
      .findAll('[role="menuitem"]')
      .find((b) => b.text().includes("Mover recursos"))!;
    await moveBtnB.trigger("click");
    await flushPromises();

    expect(wrapper.get(".move-dialog").text()).toContain("Cuenta B");

    // Late response from Section A arrives -> must NOT overwrite Section B
    resolveA([
      {
        id: "acc-a",
        section_id: "sec-savings",
        name: "Cuenta A obsoleta",
        platform: "Banco A",
        subtype: "",
        currency: "EUR",
        tracking_mode: "balance",
        workspace_id: "ws-1",
        workspace_name: "Personal",
        is_shared: false,
        can_edit: true,
        can_delete: true,
        allow_contributions: true,
      },
    ]);
    await flushPromises();

    expect(wrapper.get(".move-dialog").text()).toContain("Cuenta B");
    expect(wrapper.get(".move-dialog").text()).not.toContain(
      "Cuenta A obsoleta",
    );
    wrapper.unmount();
  });

  it("surfaces non-context reload errors during syncAfterMutation", async () => {
    setSessionRole("owner");
    let listCalls = 0;
    mockApi.mockImplementation(async (path, init) => {
      if (path === "/sections?include_archived=1") {
        listCalls += 1;
        if (listCalls > 1) throw new Error("Reload failed");
        return makeSections();
      }
      if (path === "/section-templates") return templatesCatalog;
      if (path === "/sections/reorder" && init?.method === "POST") {
        return makeSections();
      }
      return [];
    });

    const wrapper = mount(SettingsSectionsPanel);
    await flushPromises();

    await wrapper.get('button[aria-label="Bajar Ahorro"]').trigger("click");
    await flushPromises();

    expect(wrapper.get(".language-feedback.error").text()).toContain(
      "Reload failed",
    );
    wrapper.unmount();
  });

  it("persists exclude_savebacks in traded_portfolio section configuration", async () => {
    setSessionRole("owner");
    const tradedSection: WorkspaceSection = {
      id: "sec-stocks",
      workspace_id: "ws-1",
      name: "Acciones",
      slug: "stocks",
      engine: "traded_portfolio",
      template_key: "stocks_etfs",
      patrimony_bucket: "invested",
      icon: "stocks",
      color: "#d08a32",
      sort_order: 0,
      include_in_net_worth: false,
      include_in_portfolio: true,
      archived_at: null,
      owned_resource_count: 1,
      incoming_share_count: 0,
      config: {
        terminology_preset: "stocks",
        allowed_instrument_kinds: ["stock", "etf"],
        enable_transfers: false,
        enable_splits: true,
        enable_savebacks: true,
        exclude_savebacks: false,
        enable_candlesticks: true,
      },
    };
    mockApi.mockImplementation(async (path, init) => {
      if (path === "/sections?include_archived=1") return [tradedSection];
      if (path === "/section-templates") return templatesCatalog;
      if (path === "/sections/sec-stocks" && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body));
        return { ...tradedSection, config: body.config };
      }
      return [];
    });

    const wrapper = mount(SettingsSectionsPanel);
    await flushPromises();

    const editBtn = wrapper
      .findAll(".section-row button")
      .find((b) => b.text() === "Editar")!;
    await editBtn.trigger("click");

    const excludeBox = wrapper.get<HTMLInputElement>(
      'input[name="exclude-savebacks"]',
    );
    expect(excludeBox.element.checked).toBe(false);
    await excludeBox.setValue(true);
    await wrapper.get(".section-form").trigger("submit");
    await flushPromises();

    const patchCall = mockApi.mock.calls.find(
      ([path, init]) =>
        path === "/sections/sec-stocks" && init?.method === "PATCH",
    );
    expect(patchCall).toBeDefined();
    const payload = JSON.parse(String(patchCall?.[1]?.body));
    expect(payload.config.enable_savebacks).toBe(true);
    expect(payload.config.exclude_savebacks).toBe(true);
    expect(payload.config.terminology_preset).toBe("mixed");
    wrapper.unmount();
  });

  it("infers traded_portfolio terminology automatically from selected instrument kinds", async () => {
    setSessionRole("owner");
    mockApi.mockImplementation(async (path, init) => {
      if (path === "/sections?include_archived=1") return makeSections();
      if (path === "/section-templates") return templatesCatalog;
      if (path === "/sections" && init?.method === "POST") {
        const body = JSON.parse(String(init.body));
        return {
          ...makeSections()[0],
          id: "sec-crypto",
          name: body.name,
          slug: "crypto-wallet",
          engine: "traded_portfolio",
          config: body.config,
        };
      }
      return [];
    });

    const wrapper = mount(SettingsSectionsPanel);
    await flushPromises();

    await wrapper.get(".sections-new-btn").trigger("click");
    await wrapper.findAll(".section-mode-toggle button")[1].trigger("click");
    await wrapper
      .get('button[data-engine="traded_portfolio"]')
      .trigger("click");
    await wrapper.get(".section-form input[required]").setValue("Cripto");

    // Traded portfolio automatically uses invested bucket without showing bucket cards
    expect(wrapper.find(".bucket-card-grid").exists()).toBe(false);

    // Uncheck default stock + etf and select only crypto
    await wrapper
      .get('.kind-checkbox-grid input[value="stock"]')
      .setValue(false);
    await wrapper.get('.kind-checkbox-grid input[value="etf"]').setValue(false);
    await wrapper
      .get('.kind-checkbox-grid input[value="crypto"]')
      .setValue(true);
    await wrapper.get(".section-form").trigger("submit");
    await flushPromises();

    const postCall = mockApi.mock.calls.find(
      ([path, init]) => path === "/sections" && init?.method === "POST",
    );
    const payload = JSON.parse(String(postCall?.[1]?.body));
    expect(payload.patrimony_bucket).toBe("invested");
    expect(payload.config.allowed_instrument_kinds).toEqual(["crypto"]);
    expect(payload.config.terminology_preset).toBe("crypto");
    wrapper.unmount();
  });
});
