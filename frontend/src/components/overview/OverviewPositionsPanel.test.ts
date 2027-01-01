import { flushPromises, mount, RouterLinkStub } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../../api/client";
import { applyLocale, registerMessages } from "../../i18n";
import { viewMessagesA } from "../../i18n/viewMessagesA";
import { useSessionStore } from "../../stores/session";
import OverviewPositionsPanel from "./OverviewPositionsPanel.vue";

registerMessages(viewMessagesA);

vi.mock("../../api/client", () => ({
  api: vi.fn(),
  isWorkspaceContextChangedError: () => false,
  json: (method: string, body: unknown) => ({
    method,
    body: JSON.stringify(body),
  }),
}));

const apiMock = vi.mocked(api);
const response = {
  total: 6300,
  items: [
    {
      id: "fund:1:AAA",
      nombre: "Fondo global",
      identificador: "AAA",
      clase: "Renta Variable",
      subtipo: "Fondo indexado",
      cuenta: "Cartera Indexada",
      cuenta_id: "fund:11111111-1111-4111-8111-111111111111",
      plataforma: "MyInvestor",
      valor: 3000,
      peso: 3000 / 6300,
      origen: "fund" as const,
      patrimony_bucket: "invested" as const,
    },
    {
      id: "stock:1:BBB",
      nombre: "NVIDIA",
      identificador: "BBB",
      clase: "Acciones y ETF",
      subtipo: "Acción o ETF",
      cuenta: "Trade Republic",
      cuenta_id: "stock:22222222-2222-4222-8222-222222222222",
      plataforma: "Trade Republic",
      valor: 1500,
      peso: 1500 / 6300,
      origen: "stock" as const,
      patrimony_bucket: "invested" as const,
    },
    {
      id: "balance:1",
      nombre: "Cuenta remunerada",
      identificador: "",
      clase: "Ahorro",
      subtipo: "Ahorro",
      cuenta: "Cuenta remunerada",
      cuenta_id: "balance:44444444-4444-4444-8444-444444444444",
      plataforma: "Synthetic Bank",
      valor: 1000,
      peso: 1000 / 6300,
      origen: "balance_account" as const,
      patrimony_bucket: "liquid" as const,
      section_id: "sec-bal",
      section_name: "Ahorro",
    },
    {
      id: "crypto:1:BTC",
      nombre: "Bitcoin",
      identificador: "BTC",
      clase: "Crypto",
      subtipo: "Criptomoneda",
      cuenta: "KrakenPro",
      cuenta_id: "crypto:33333333-3333-4333-8333-333333333333",
      plataforma: "KrakenPro",
      valor: 800,
      peso: 800 / 6300,
      origen: "crypto" as const,
      patrimony_bucket: "invested" as const,
    },
  ],
  section_breakdown: [
    {
      section_id: "sec-bal",
      slug: "ahorro",
      name: "Ahorro",
      engine: "balance_accounts" as const,
      patrimony_bucket: "liquid" as const,
      icon: "wallet",
      color: "#148a62",
      value: 1000,
      included: true,
    },
  ],
};

const manualId = "550e8400-e29b-41d4-a716-446655440000";
const responseWithManual = {
  total: 6400,
  items: [
    ...response.items,
    {
      id: `manual:${manualId}`,
      nombre: "Native reserve",
      identificador: "",
      clase: "Cash",
      subtipo: "Liquid",
      cuenta: "Synthetic bank",
      cuenta_id: `manual:${manualId}`,
      plataforma: "Synthetic bank",
      valor: 100,
      peso: 100 / 6400,
      origen: "manual" as const,
      patrimony_bucket: "invested" as const,
    },
  ],
};

function normalizeSpace(value: string) {
  return value.replaceAll("\u00a0", " ").replace(/\s+/g, " ").trim();
}

const mountedWrappers: Array<{ unmount: () => void }> = [];

function mountPanel(
  props: {
    scope?: "overview" | "portfolio";
    bucketScope?: "all" | "invested" | "liquid";
  } = {},
) {
  const pinia = createPinia();
  setActivePinia(pinia);
  const wrapper = mount(OverviewPositionsPanel, {
    props,
    global: { plugins: [pinia], stubs: { RouterLink: RouterLinkStub } },
  });
  mountedWrappers.push(wrapper);
  return { wrapper, pinia };
}

describe("OverviewPositionsPanel", () => {
  afterEach(() => {
    while (mountedWrappers.length) {
      mountedWrappers.pop()?.unmount();
    }
  });

  beforeEach(() => {
    applyLocale("es-ES");
    HTMLDialogElement.prototype.showModal = vi.fn(function (
      this: HTMLDialogElement,
    ) {
      this.setAttribute("open", "");
    });
    HTMLDialogElement.prototype.close = vi.fn(function (
      this: HTMLDialogElement,
    ) {
      this.removeAttribute("open");
    });
    apiMock.mockReset();
    apiMock.mockImplementation(async (path) => {
      if (path === "/portfolio-analysis?scope=overview") return response;
      throw new Error(`Unexpected path: ${path}`);
    });
  });

  it("loads overview-scoped positions, supports bucket scopes, and switches classification lenses", async () => {
    const { wrapper } = mountPanel();
    await flushPromises();

    expect(apiMock).toHaveBeenCalledWith("/portfolio-analysis?scope=overview");
    expect(wrapper.emitted("bucketsAvailable")?.at(-1)).toEqual([true]);
    expect(normalizeSpace(wrapper.get(".pf-total").text())).toBe("6300,00 €");
    expect(wrapper.findAll(".pf-position-row")).toHaveLength(4);

    // Filter to invested bucket only -> excludes 1000 € liquid account
    await wrapper.setProps({ bucketScope: "invested" });
    expect(normalizeSpace(wrapper.get(".pf-total").text())).toBe("5300,00 €");
    expect(wrapper.findAll(".pf-position-row")).toHaveLength(3);
    expect(wrapper.get("#portfolio-value-title").text()).toBe(
      "Capital invertido",
    );

    // Filter to liquid bucket only -> shows only liquid account
    await wrapper.setProps({ bucketScope: "liquid" });
    expect(normalizeSpace(wrapper.get(".pf-total").text())).toBe("1000,00 €");
    expect(wrapper.findAll(".pf-position-row")).toHaveLength(1);
    expect(wrapper.get("#portfolio-value-title").text()).toBe("Liquidez");

    // Back to all and switch grouping to platform
    await wrapper.setProps({ bucketScope: "all" });
    const platformLens = wrapper
      .findAll(".pf-lens-group button")
      .find((b) => b.text() === "Plataforma")!;
    await platformLens.trigger("click");
    expect(wrapper.get(".pd-center-label").text()).toBe("Plataforma");
  });

  it("drills down when clicking an exposure row and toggles the filter off on second click", async () => {
    const { wrapper } = mountPanel();
    await flushPromises();

    const rows = wrapper.findAll(".pd-row");
    const stocksRow = rows.find((r) => r.text().includes("Acciones y ETF"))!;
    await stocksRow.trigger("click");

    expect(wrapper.findAll(".pf-position-row")).toHaveLength(1);
    expect(normalizeSpace(wrapper.get(".pf-total").text())).toBe("1500,00 €");

    await wrapper
      .findAll(".pd-row")
      .find((r) => r.text().includes("Acciones y ETF"))!
      .trigger("click");

    expect(wrapper.findAll(".pf-position-row")).toHaveLength(4);
    expect(normalizeSpace(wrapper.get(".pf-total").text())).toBe("6300,00 €");
  });

  it("links balance_account rows to their section slug and reloads on overview preference events", async () => {
    const { wrapper } = mountPanel();
    await flushPromises();

    const balanceRow = wrapper
      .findAll(".pf-position-row")
      .find((row) => row.text().includes("Cuenta remunerada"))!;
    expect(balanceRow.getComponent(RouterLinkStub).props("to")).toBe(
      "/s/ahorro",
    );

    const callsBefore = apiMock.mock.calls.length;
    window.dispatchEvent(
      new CustomEvent("finanzr:overview-preferences-updated"),
    );
    await flushPromises();
    expect(apiMock.mock.calls.length).toBeGreaterThan(callsBefore);
  });

  it("creates, edits, and deletes manual positions and auto-enables manual assets in overview preferences", async () => {
    let manualExists = false;
    apiMock.mockImplementation(async (path, options) => {
      if (path === "/portfolio-analysis?scope=overview") {
        return manualExists ? responseWithManual : response;
      }
      if (path === "/portfolio" && options?.method === "POST") {
        manualExists = true;
        return responseWithManual.items.at(-1);
      }
      if (path === `/portfolio/${manualId}` && options?.method === "PUT") {
        return responseWithManual.items.at(-1);
      }
      if (path === `/portfolio/${manualId}` && options?.method === "DELETE") {
        manualExists = false;
        return { ok: true };
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    const { wrapper } = mountPanel();
    const session = useSessionStore();
    session.user = {
      id: "u-1",
      email: "synthetic@example.com",
      display_name: "Synthetic",
      role: "user",
      active_workspace_id: "ws-1",
      workspaces: [],
      language: "es-ES",
      preferred_language: null,
      default_language: "es-ES",
      overview_section_ids: ["sec-bal"],
      overview_include_manual_assets: false,
    };
    const updateOverviewSpy = vi
      .spyOn(session, "updateOverviewPreferences")
      .mockResolvedValue(session.user);

    await flushPromises();

    // Open create dialog via exposed method
    wrapper.vm.openManualCreate();
    await wrapper.vm.$nextTick();
    const inputs = wrapper.findAll(".pf-dialog input");
    await inputs[0].setValue("Native reserve");
    await inputs[1].setValue("Cash");
    await inputs[2].setValue("Liquid");
    await inputs[3].setValue("Synthetic bank");
    await inputs[4].setValue("100");
    await wrapper.get(".pf-dialog form").trigger("submit");
    await flushPromises();

    expect(updateOverviewSpy).toHaveBeenCalledWith(["sec-bal"], true);
    expect(wrapper.emitted("manualUpdated")).toHaveLength(1);
    expect(wrapper.findAll(".pf-position-row")).toHaveLength(5);

    // Edit manual position
    await wrapper.get(".pf-edit-btn").trigger("click");
    await wrapper.get(".pf-dialog form").trigger("submit");
    await flushPromises();
    expect(
      apiMock.mock.calls.some(
        ([path, options]) =>
          path === `/portfolio/${manualId}` && options?.method === "PUT",
      ),
    ).toBe(true);

    // Two-step delete
    await wrapper.get(".pf-edit-btn").trigger("click");
    await wrapper.get(".pf-dialog .danger").trigger("click");
    await wrapper.get(".pf-dialog .danger").trigger("click");
    await flushPromises();
    expect(
      apiMock.mock.calls.some(
        ([path, options]) =>
          path === `/portfolio/${manualId}` && options?.method === "DELETE",
      ),
    ).toBe(true);
  });

  it("offers configure sources in empty state when active sections are excluded from overview", async () => {
    apiMock.mockResolvedValueOnce({
      total: 0,
      items: [],
      section_breakdown: [
        {
          section_id: "sec-funds",
          slug: "fondos",
          name: "Fondos",
          engine: "traded_portfolio",
          patrimony_bucket: "invested",
          icon: "funds",
          color: "",
          value: 0,
          included: false,
        },
      ],
    });
    const { wrapper } = mountPanel();
    await flushPromises();

    const configureBtn = wrapper
      .findAll(".pf-empty-actions button")
      .find((b) => b.text() === "Configurar fuentes")!;
    expect(configureBtn).toBeTruthy();
    await configureBtn.trigger("click");
    expect(wrapper.emitted("configureSources")).toHaveLength(1);
  });
});
