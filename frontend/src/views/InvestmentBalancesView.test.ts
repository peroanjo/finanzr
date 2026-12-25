import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { applyLocale, registerMessages } from "../i18n";
import { viewMessagesA } from "../i18n/viewMessagesA";
import InvestmentBalancesView from "./InvestmentBalancesView.vue";

registerMessages(viewMessagesA);

vi.mock("../api/client", () => ({
  api: vi.fn(),
  json: (method: string, body: unknown) => ({
    method,
    body: JSON.stringify(body),
  }),
}));

vi.mock("../components/accounts/AccountTrajectoryChart.vue", () => ({
  default: {
    name: "AccountTrajectoryChart",
    props: ["labels", "series", "values", "breakdown", "mode", "compact"],
    emits: ["hover"],
    template:
      '<div data-testid="account-balance" :data-mode="mode" :data-capital="breakdown?.capitalValues?.join(\',\') ?? \'\'" :data-gains="breakdown?.gainValues?.join(\',\') ?? \'\'">{{ values.join(",") }}</div>',
  },
}));

vi.mock("../components/accounts/AccountMonthlyBars.vue", () => ({
  default: {
    name: "AccountMonthlyBars",
    props: ["series", "values", "labels", "selectedIndex"],
    emits: ["select", "preview"],
    template:
      '<div data-testid="account-pnl">{{ series.length }} · {{ values.join(",") }}</div>',
  },
}));

function normalizeSpace(value: string) {
  return value.replaceAll("\u00a0", " ").replace(/\s+/g, " ").trim();
}

function mountInvestmentBalances() {
  return mount(InvestmentBalancesView, {
    global: { stubs: { Teleport: true } },
  });
}

const apiMock = vi.mocked(api);
const accounts = [
  {
    id: "11111111-1111-1111-1111-111111111111",
    name: "Indexados",
    platform: "MyInvestor",
    type: "Fondos indexados",
    currency: "EUR",
    workspace_id: "33333333-3333-3333-3333-333333333333",
    workspace_name: "Titular de prueba",
  },
  {
    id: "22222222-2222-2222-2222-222222222222",
    name: "Gestionada",
    platform: "Finizens",
    type: "Cartera gestionada",
    currency: "EUR",
    workspace_id: "33333333-3333-3333-3333-333333333333",
    workspace_name: "Titular de prueba",
  },
];
const history = [
  {
    id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
    account_id: "11111111-1111-1111-1111-111111111111",
    date: "2026-05-31",
    value: 2000,
    value_original: 2000,
    contribution: 0,
    contribution_original: 0,
    interest: 40,
    interest_original: 40,
    currency: "EUR",
    base_currency: "EUR",
    exchange_rate: 1,
    exchange_rate_date: "2026-05-31",
    exchange_rate_source: "identity",
  },
  {
    id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
    account_id: "22222222-2222-2222-2222-222222222222",
    date: "2026-05-31",
    value: 3000,
    value_original: 3000,
    contribution: 0,
    contribution_original: 0,
    interest: -20,
    interest_original: -20,
    currency: "EUR",
    base_currency: "EUR",
    exchange_rate: 1,
    exchange_rate_date: "2026-05-31",
    exchange_rate_source: "identity",
  },
  {
    id: "cccccccc-cccc-cccc-cccc-cccccccccccc",
    account_id: "11111111-1111-1111-1111-111111111111",
    date: "2026-06-30",
    value: 2500,
    value_original: 2500,
    contribution: 450,
    contribution_original: 450,
    interest: 50,
    interest_original: 50,
    currency: "EUR",
    base_currency: "EUR",
    exchange_rate: 1,
    exchange_rate_date: "2026-06-30",
    exchange_rate_source: "identity",
  },
  {
    id: "dddddddd-dddd-dddd-dddd-dddddddddddd",
    account_id: "22222222-2222-2222-2222-222222222222",
    date: "2026-06-30",
    value: 3200,
    value_original: 3200,
    contribution: 250,
    contribution_original: 250,
    interest: -50,
    interest_original: -50,
    currency: "EUR",
    base_currency: "EUR",
    exchange_rate: 1,
    exchange_rate_date: "2026-06-30",
    exchange_rate_source: "identity",
  },
];

describe("InvestmentBalancesView", () => {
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
      if (path === "/investments/accounts") return accounts;
      if (path === "/investments/history") return history;
      throw new Error(`Unexpected path: ${path}`);
    });
  });

  it("summarizes balances, contributions, period P&L, and chart modes by platform", async () => {
    const wrapper = mountInvestmentBalances();
    await flushPromises();

    expect(wrapper.text()).toContain("Valor consolidado");
    expect(normalizeSpace(wrapper.get(".ba-total").text())).toContain(
      "5700,00 €",
    );
    expect(wrapper.get(".ba-metrics-rail").text()).toContain("+700,00");
    expect(wrapper.get(".ba-metrics-rail").text()).toContain("+20,00");
    expect(wrapper.findAll(".ba-account-group")).toHaveLength(2);
    expect(wrapper.get('[data-testid="account-balance"]').text()).toBe(
      "5000,5700",
    );
    expect(wrapper.get('[data-testid="account-pnl"]').text()).toBe("2 · 20,0");

    const modeButtons = wrapper.findAll(".ba-mode-toggle button");
    expect(modeButtons).toHaveLength(3);
    await modeButtons[2].trigger("click");
    const balanceChart = wrapper.get('[data-testid="account-balance"]');
    // Cumulative P&L: May=+20, June=+20 -> contributed capital: 4980, 5680
    expect(balanceChart.attributes("data-capital")).toBe("4980,5680");
    expect(balanceChart.attributes("data-gains")).toBe("20,20");
    expect(wrapper.get(".ba-chart-legend").text()).toContain(
      "Capital aportado",
    );
    expect(wrapper.get(".ba-chart-legend").text()).toContain("P&L acumulado");
  });

  it("scrubs the hero value when hovering the trajectory chart", async () => {
    const wrapper = mountInvestmentBalances();
    await flushPromises();

    const chart = wrapper.getComponent({ name: "AccountTrajectoryChart" });
    chart.vm.$emit("hover", 0);
    await wrapper.vm.$nextTick();
    expect(normalizeSpace(wrapper.get(".ba-total").text())).toContain(
      "5000,00 €",
    );
    expect(wrapper.get(".ba-delta-badge").text()).toBe("Inicio del periodo");

    chart.vm.$emit("hover", null);
    await wrapper.vm.$nextTick();
    expect(normalizeSpace(wrapper.get(".ba-total").text())).toContain(
      "5700,00 €",
    );
  });

  it("saves the month-end close and lets Django calculate P&L", async () => {
    const wrapper = mountInvestmentBalances();
    await flushPromises();

    const newClose = wrapper
      .findAll(".ba-topbar-actions button")
      .find((button) => button.text().includes("Registrar cierre"));
    await newClose!.trigger("click");
    await wrapper
      .get('.ba-dialog[open] input[type="month"]')
      .setValue("2028-02");
    await wrapper
      .get('.ba-dialog[open] input[required][type="number"]')
      .setValue("2800");
    await wrapper.get(".ba-dialog[open] form").trigger("submit");
    await flushPromises();

    const saveCall = apiMock.mock.calls.find(
      ([path, init]) =>
        path === "/investments/history" && init?.method === "POST",
    );
    const payload = JSON.parse(String(saveCall?.[1]?.body));
    expect(payload).toMatchObject({
      date: "2028-02-29",
      account_id: accounts[0].id,
      value: 2800,
    });
    expect(payload).not.toHaveProperty("interest");
  });

  it("sorts balances, expands account history, and filters the P&L chart by account", async () => {
    const wrapper = mountInvestmentBalances();
    await flushPromises();

    const names = () =>
      wrapper.findAll(".ba-account-copy strong").map((item) => item.text());
    const balanceHeader = wrapper.get(".ba-table-head .ba-col-balance");
    await balanceHeader.get("button").trigger("click");
    expect(balanceHeader.attributes("aria-sort")).toBe("descending");
    expect(names()).toEqual(["Gestionada", "Indexados"]);
    await balanceHeader.get("button").trigger("click");
    expect(names()).toEqual(["Indexados", "Gestionada"]);

    const firstRow = wrapper.get(".ba-account-group");
    expect(firstRow.get(".ba-tag-owner").text()).toBe("Titular de prueba");
    await firstRow.get(".ba-account-trigger").trigger("click");
    expect(firstRow.findAll(".ba-detail-history button")).toHaveLength(2);

    const [indexados, gestionada] = wrapper.findAll(".ba-filter-chips button");
    await indexados.trigger("click");
    expect(indexados.attributes("aria-pressed")).toBe("false");
    expect(wrapper.get('[data-testid="account-pnl"]').text()).toBe(
      "1 · -20,-50",
    );
    await gestionada.trigger("click");
    expect(wrapper.find('[data-testid="account-pnl"]').exists()).toBe(false);
    await indexados.trigger("click");
    expect(wrapper.get('[data-testid="account-pnl"]').text()).toBe("1 · 40,50");
  });

  it("renders the view in English", async () => {
    applyLocale("en");
    const wrapper = mountInvestmentBalances();
    await flushPromises();

    expect(wrapper.text()).toContain("Consolidated value");
    expect(normalizeSpace(wrapper.get(".ba-total").text())).toContain(
      "€5,700.00",
    );
    expect(wrapper.get(".ba-history-select").attributes("aria-label")).toBe(
      "Filter closes by account",
    );
  });
});
