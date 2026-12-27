import { flushPromises, mount, RouterLinkStub } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { applyLocale, registerMessages } from "../i18n";
import { viewMessagesA } from "../i18n/viewMessagesA";
import PortfolioView from "./PortfolioView.vue";

registerMessages(viewMessagesA);

vi.mock("../api/client", () => ({
  api: vi.fn(),
  isWorkspaceContextChangedError: () => false,
  json: (method: string, body: unknown) => ({
    method,
    body: JSON.stringify(body),
  }),
}));

const apiMock = vi.mocked(api);
const response = {
  total: 5300,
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
      peso: 3000 / 5300,
      origen: "fund" as const,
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
      peso: 1500 / 5300,
      origen: "stock" as const,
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
      peso: 800 / 5300,
      origen: "crypto" as const,
    },
  ],
};
const manualId = "550e8400-e29b-41d4-a716-446655440000";
const responseWithManual = {
  total: 5400,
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
      peso: 100 / 5400,
      origen: "manual" as const,
    },
  ],
};

function normalizeSpace(value: string) {
  return value.replaceAll("\u00a0", " ").replace(/\s+/g, " ").trim();
}

const mountedWrappers: Array<{ unmount: () => void }> = [];

function mountPortfolio() {
  const wrapper = mount(PortfolioView, {
    global: { stubs: { Teleport: true, RouterLink: RouterLinkStub } },
  });
  mountedWrappers.push(wrapper);
  return wrapper;
}

describe("PortfolioView", () => {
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
      if (path === "/portfolio-analysis") return response;
      throw new Error(`Unexpected path: ${path}`);
    });
  });

  it("shows composition ring, exposure ledger, and reclassifies by account", async () => {
    const wrapper = mountPortfolio();
    await flushPromises();

    expect(wrapper.text()).toContain("Valor de cartera");
    expect(normalizeSpace(wrapper.get(".pf-total").text())).toContain(
      "5300,00 €",
    );
    expect(wrapper.findAll(".pf-position-row")).toHaveLength(3);
    expect(wrapper.findAll(".pd-slice")).toHaveLength(3);
    expect(wrapper.get(".pd-legend").text()).toContain("Renta Variable");

    const firstExposure = wrapper.findAll(".pd-row")[0];
    expect(firstExposure.get(".pd-row-share").text()).toContain("%");
    expect(firstExposure.get(".pd-row-value").text()).toContain("€");
    expect(firstExposure.get(".pd-row-value").text()).not.toContain("%");

    const accountButton = wrapper
      .findAll(".pf-lens-group button")
      .find((button) => button.text().includes("Cuenta"));
    await accountButton!.trigger("click");

    expect(
      wrapper
        .findAll(".pd-row-name")
        .map((node) => node.text())
        .join("|"),
    ).toBe("Cartera Indexada|Trade Republic|KrakenPro");
  });

  it("drills down when clicking an exposure row and toggles the filter off on second click", async () => {
    const wrapper = mountPortfolio();
    await flushPromises();

    const cryptoRow = wrapper
      .findAll(".pd-row")
      .find((row) => row.text().includes("Crypto"));
    await cryptoRow!.trigger("click");

    expect(wrapper.findAll(".pf-position-row")).toHaveLength(1);
    expect(wrapper.get(".pf-position-row").text()).toContain("Bitcoin");
    expect(normalizeSpace(wrapper.get(".pf-total").text())).toContain(
      "800,00 €",
    );

    await wrapper.get(".pd-row").trigger("click");
    expect(wrapper.findAll(".pf-position-row")).toHaveLength(3);
  });

  it("combines search and source filters over the list", async () => {
    const wrapper = mountPortfolio();
    await flushPromises();

    await wrapper.get(".pf-filters select").setValue("crypto");
    expect(wrapper.findAll(".pf-position-row")).toHaveLength(1);
    expect(wrapper.get(".pf-position-row").text()).toContain("Bitcoin");

    await wrapper.get('input[type="search"]').setValue("ethereum");
    expect(wrapper.findAll(".pf-position-row")).toHaveLength(0);
    expect(wrapper.text()).toContain("No hay posiciones con estos filtros");
  });

  it("renders English text and values", async () => {
    applyLocale("en");
    const wrapper = mountPortfolio();
    await flushPromises();

    expect(wrapper.text()).toContain("Portfolio value");
    expect(normalizeSpace(wrapper.get(".pf-total").text())).toContain(
      "€5,300.00",
    );
    expect(wrapper.get('input[type="search"]').attributes("aria-label")).toBe(
      "Search the portfolio",
    );
  });

  it("keeps group colors stable while filters update every summary", async () => {
    const wrapper = mountPortfolio();
    await flushPromises();

    const color = wrapper
      .findAll(".pd-row")
      .find((row) => row.text().includes("Crypto"))!
      .attributes("style");
    await wrapper.get(".pf-filters select").setValue("crypto");
    expect(normalizeSpace(wrapper.get(".pf-total").text())).toContain(
      "800,00 €",
    );
    expect(wrapper.get(".pd-row").attributes("style")).toBe(color);
    expect(wrapper.get(".pf-metrics-rail").text()).toContain("Bitcoin");
    await wrapper.get(".pf-clear-btn").trigger("click");
    expect(wrapper.findAll(".pf-position-row")).toHaveLength(3);
  });

  it("distinguishes an empty portfolio from an empty selection", async () => {
    apiMock.mockResolvedValue({ total: 0, items: [] });
    const wrapper = mountPortfolio();
    await flushPromises();

    expect(wrapper.get(".pf-empty").text()).toContain(
      "Todavía no hay posiciones valoradas",
    );
    expect(wrapper.find(".pf-empty button").exists()).toBe(false);
    expect(wrapper.get(".pf-metrics-rail").text()).not.toContain(
      "Distribución amplia",
    );
  });

  it("creates, edits, and deletes manual assets using UUID native payloads", async () => {
    apiMock.mockImplementation(async (path) => {
      if (path === "/portfolio-analysis") return responseWithManual;
      if (path === "/portfolio") return responseWithManual.items.at(-1);
      if (path === `/portfolio/${manualId}`)
        return responseWithManual.items.at(-1);
      throw new Error(`Unexpected path: ${path}`);
    });

    const wrapper = mountPortfolio();
    await flushPromises();

    await wrapper.get(".pf-manual-action").trigger("click");
    const fields = wrapper.findAll(".pf-dialog-fields input");
    await fields[0].setValue("Native reserve");
    await fields[1].setValue("Cash");
    await fields[2].setValue("Liquid");
    await fields[3].setValue("Synthetic bank");
    await fields[4].setValue("100");
    await wrapper.get(".pf-dialog form").trigger("submit");
    await flushPromises();

    const createCall = apiMock.mock.calls.find(
      ([path]) => path === "/portfolio",
    );
    expect(createCall?.[1]).toEqual({
      method: "POST",
      body: JSON.stringify({
        name: "Native reserve",
        asset_class: "Cash",
        subtype: "Liquid",
        platform: "Synthetic bank",
        value: 100,
      }),
    });

    const manualRow = wrapper
      .findAll(".pf-position-row")
      .find((row) => row.text().includes("Native reserve"));
    await manualRow!.get("button").trigger("click");
    await wrapper.get(".pf-dialog form").trigger("submit");
    await flushPromises();

    const updateCall = apiMock.mock.calls.find(
      ([path, options]) =>
        path === `/portfolio/${manualId}` && options?.method === "PUT",
    );
    expect(updateCall?.[1]).toEqual({
      method: "PUT",
      body: JSON.stringify({
        name: "Native reserve",
        asset_class: "Cash",
        subtype: "Liquid",
        platform: "Synthetic bank",
        value: 100,
      }),
    });

    const reloadedRow = wrapper
      .findAll(".pf-position-row")
      .find((row) => row.text().includes("Native reserve"));
    await reloadedRow!.get("button").trigger("click");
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

  it("renders balance_account items with section links, reloads on preference events, and opens portfolio section settings", async () => {
    let calls = 0;
    apiMock.mockImplementation(async (path) => {
      if (path === "/portfolio-analysis") {
        calls += 1;
        return {
          total: 2500,
          portfolio_section_ids: ["sec-bal"],
          portfolio_include_manual_assets: true,
          portfolio_preference_scope: "personal",
          section_breakdown: [
            {
              section_id: "sec-bal",
              slug: "cuentas-remuneradas",
              name: "Cuentas remuneradas",
              engine: "balance_accounts",
              patrimony_bucket: "liquid",
              icon: "wallet",
              color: "",
              value: 2500,
              included: true,
            },
          ],
          items: [
            {
              id: "balance:acc-1",
              nombre: "Cuenta Remunerada",
              identificador: "",
              clase: "Cuentas remuneradas",
              subtipo: "Cuenta ahorro",
              cuenta: "Cuenta Remunerada",
              cuenta_id: "balance:acc-1",
              plataforma: "Synthetic Bank",
              valor: 2500,
              peso: 1,
              origen: "balance_account" as const,
              section_id: "sec-bal",
              section_name: "Cuentas remuneradas",
            },
          ],
        };
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    const wrapper = mountPortfolio();
    await flushPromises();

    expect(wrapper.get(".pf-position-row").text()).toContain(
      "Cuentas de saldo · Cuentas remuneradas",
    );
    expect(wrapper.getComponent(RouterLinkStub).props("to")).toBe(
      "/s/cuentas-remuneradas",
    );

    const openSettingsSpy = vi.fn();
    window.addEventListener("finanzr:open-settings", openSettingsSpy);
    await wrapper.get(".pf-configure-action").trigger("click");
    expect(openSettingsSpy).toHaveBeenCalledTimes(1);
    expect((openSettingsSpy.mock.calls[0][0] as CustomEvent).detail).toEqual({
      area: "sections",
      tab: "portfolio",
    });
    window.removeEventListener("finanzr:open-settings", openSettingsSpy);

    window.dispatchEvent(new CustomEvent("finanzr:sections-updated"));
    window.dispatchEvent(
      new CustomEvent("finanzr:portfolio-preferences-updated"),
    );
    await flushPromises();
    expect(calls).toBe(3);

    applyLocale("en");
    await flushPromises();
    expect(wrapper.get(".pf-position-row").text()).toContain(
      "Balance accounts · Cuentas remuneradas",
    );
    expect(wrapper.get(".pf-configure-action").text()).toBe(
      "Configure sections",
    );
    wrapper.unmount();
  });
});
