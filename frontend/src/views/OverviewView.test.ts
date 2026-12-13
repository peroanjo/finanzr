import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setWorkspaceContext } from "../api/client";
import type { MonthlyVariationSeries } from "../components/MonthlyVariationChart.vue";
import { applyLocale, registerMessages } from "../i18n";
import { viewMessagesA } from "../i18n/viewMessagesA";

registerMessages(viewMessagesA);

const { fetchMock } = vi.hoisted(() => ({ fetchMock: vi.fn() }));
vi.stubGlobal("fetch", fetchMock);
const chartStubs = {
  LineChart: {
    name: "LineChart",
    props: ["labels", "values", "series", "totalLabel", "ariaLabel"],
    template:
      '<div data-testid="line-chart" :data-series="series?.length ?? 0">{{ values.length }}</div>',
  },
  MonthlyVariationChart: {
    name: "MonthlyVariationChart",
    props: [
      "labels",
      "values",
      "label",
      "series",
      "selectedIndex",
      "selectedMonth",
    ],
    emits: ["select", "preview"],
    template:
      '<button data-testid="monthly-variation-chart" @click="$emit(\'select\', 0)">{{ values.join(",") }}</button>',
  },
};

const history = Array.from({ length: 30 }, (_, index) => {
  const date = new Date(2025, index, 1);
  return {
    fecha: `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`,
    ahorro: 600 + index * 60,
    ahorro_intereses: 10,
    balances: 400 + index * 40,
    balance_aportes: 30,
    inversiones: 400 + index * 40,
    total: 1000 + index * 100,
    inv_aportes: 30,
  };
});

const defaultSummary = {
  total_savings: 1800,
  total_investments: 700,
  total_real_estate: 200,
  net_worth: 2700,
  net_worth_change: 200,
  total_interest: 45,
};

function okResponse(data: unknown) {
  return {
    ok: true,
    status: 200,
    json: async () => data,
  };
}

function createDeferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("OverviewView", () => {
  beforeEach(() => {
    setWorkspaceContext(null);
    fetchMock.mockReset();
    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview")
        return okResponse({ summary: defaultSummary, history });
      if (path === "/api/real-estate") return okResponse([]);
      throw new Error(`Unexpected path: ${path}`);
    });
  });

  afterEach(() => {
    setWorkspaceContext(null);
  });

  it("renders live API totals using two GET requests and recalculates the selected period", async () => {
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls.map(([path]) => path)).toEqual([
      "/api/overview",
      "/api/real-estate",
    ]);
    expect(fetchMock).not.toHaveBeenCalledWith(
      "/api/summary",
      expect.anything(),
    );
    expect(fetchMock).not.toHaveBeenCalledWith(
      "/api/net-worth-history",
      expect.anything(),
    );
    expect(wrapper.text()).toContain("2700,00");
    expect(wrapper.text()).toContain("Ahorro");
    expect(wrapper.get(".net-worth-info-tooltip").text()).toContain(
      "Calculado con cuentas de ahorro manuales, balances manuales y crowdfunding",
    );
    expect(wrapper.text()).not.toContain("Al excluir P&L se sustituyen");
    expect(wrapper.text()).not.toContain("Tu patrimonio, sin ruido.");
    expect(wrapper.text()).not.toContain("Posición consolidada");
    expect(wrapper.find(".overview-hero .period-control").exists()).toBe(true);
    expect(wrapper.findAll(".trend-panel")).toHaveLength(1);
    expect(wrapper.findAll(".trend-panel .period-control button")).toHaveLength(
      4,
    );
    expect(
      wrapper
        .findAll(".trend-panel .period-control button")
        .map((button) => button.text()),
    ).toEqual(["6 meses", "1 año", "2 años", "Todo"]);
    expect(wrapper.findAll(".allocation-pie-legend button")).toHaveLength(3);
    expect(wrapper.findAll(".allocation-pie-slice")).toHaveLength(3);
    expect(
      wrapper.get('.period-control button[aria-pressed="true"]').text(),
    ).toBe("2 años");
    expect(wrapper.get('[data-testid="line-chart"]').text()).toBe("25");
    await wrapper
      .findAll(".trend-panel .period-control button")[1]
      .trigger("click");
    expect(wrapper.get('[data-testid="line-chart"]').text()).toBe("13");
    expect(
      wrapper.get('[data-testid="line-chart"]').attributes("data-series"),
    ).toBe("2");
    expect(wrapper.find(".hero-history-summary").exists()).toBe(false);
    expect(wrapper.findAll(".hero-legend li")).toHaveLength(3);
    expect(wrapper.get(".hero-legend").text()).toContain("Patrimonio total");
    expect(
      wrapper.get('[data-testid="monthly-variation-chart"]').text().split(","),
    ).toHaveLength(12);
    expect(
      wrapper.get('[data-testid="monthly-variation-chart"]').text(),
    ).toContain("100");
    expect(wrapper.text()).toContain("+1200,00");
    expect(wrapper.get(".largest-block-insight dd").text()).toBe("Ahorro");
    expect(wrapper.get(".largest-block-insight small").text()).toContain(
      "del patrimonio",
    );
    expect(wrapper.get(".upcoming-project-insight dd").text()).toBe("Ninguno");
    expect(wrapper.get(".upcoming-project-insight small").text()).toBe(
      "Próximos 3 meses",
    );
    expect(wrapper.find(".monthly-insight-copy").exists()).toBe(false);
    expect(wrapper.get("#monthly-breakdown-title").text()).toBe(
      "junio de 2027",
    );
    const previousMonth = wrapper.get('button[aria-label="Mes anterior"]');
    const nextMonth = wrapper.get('button[aria-label="Mes siguiente"]');
    expect(nextMonth.attributes("disabled")).toBeDefined();
    await previousMonth.trigger("click");
    expect(wrapper.get("#monthly-breakdown-title").text()).toBe("mayo de 2027");
    await nextMonth.trigger("click");
    expect(
      wrapper
        .getComponent({ name: "MonthlyVariationChart" })
        .props("selectedIndex"),
    ).toBe(11);
    expect(
      wrapper
        .get(".monthly-breakdown-total strong")
        .text()
        .replaceAll("\u00a0", " "),
    ).toBe("+100,00 €");
    expect(
      wrapper
        .findAll(".monthly-breakdown-list dd")
        .map((item) => item.text().replaceAll("\u00a0", " ")),
    ).toEqual(["+80,00 €", "+10,00 €", "+10,00 €"]);

    await wrapper
      .get('[data-testid="monthly-variation-chart"]')
      .trigger("click");
    expect(wrapper.get("#monthly-breakdown-title").text()).toBe(
      "julio de 2026",
    );
    expect(
      wrapper
        .getComponent({ name: "MonthlyVariationChart" })
        .props("selectedIndex"),
    ).toBe(0);
    expect(previousMonth.attributes("disabled")).toBeDefined();

    const excludePnl = wrapper.get('[data-series="pnl"] input');
    await excludePnl.setValue(false);
    expect(
      wrapper.get('[data-testid="monthly-variation-chart"]').text(),
    ).toContain("90");
    expect(excludePnl.element).toHaveProperty("checked", false);
    expect(wrapper.get("#monthly-breakdown-title").text()).toBe(
      "julio de 2026",
    );
    expect(
      wrapper
        .get(".monthly-breakdown-total strong")
        .text()
        .replaceAll("\u00a0", " "),
    ).toBe("+90,00 €");
    expect(wrapper.get('[data-series="pnl"]').classes()).toContain("excluded");

    const sixMonths = wrapper
      .findAll("button")
      .find((button) => button.text() === "6 meses");
    expect(sixMonths).toBeDefined();
    await sixMonths!.trigger("click");

    expect(wrapper.get('[data-testid="line-chart"]').text()).toBe("7");
    expect(
      wrapper.get('[data-testid="monthly-variation-chart"]').text().split(","),
    ).toHaveLength(6);
    expect(wrapper.text()).toContain("+600,00");

    const twoYears = wrapper
      .findAll("button")
      .find((button) => button.text() === "2 años");
    expect(twoYears).toBeDefined();
    await twoYears!.trigger("click");

    expect(wrapper.get('[data-testid="line-chart"]').text()).toBe("25");
    expect(
      wrapper.get('[data-testid="monthly-variation-chart"]').text().split(","),
    ).toHaveLength(24);
    expect(wrapper.text()).toContain("+2400,00");
    wrapper.unmount();
  });

  it("previews a month in the breakdown and returns to the selected month", async () => {
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    const chart = wrapper.getComponent({ name: "MonthlyVariationChart" });
    const title = wrapper.get("#monthly-breakdown-title");
    expect(title.text()).toBe("junio de 2027");

    chart.vm.$emit("preview", 0);
    await wrapper.vm.$nextTick();
    expect(title.text()).toBe("julio de 2025");
    expect(chart.props("selectedIndex")).toBe(23);
    expect(chart.props("selectedMonth")).toBe("junio de 2027");

    chart.vm.$emit("preview", null);
    await wrapper.vm.$nextTick();
    expect(title.text()).toBe("junio de 2027");
    wrapper.unmount();
  });

  it("filters each chart component and recovers from an empty selection", async () => {
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    const chart = () => wrapper.getComponent({ name: "MonthlyVariationChart" });
    const keys = () =>
      (chart().props("series") as MonthlyVariationSeries[]).map(
        ({ key }) => key,
      );
    const savings = wrapper.get('[data-series="savings"] input');
    const interest = wrapper.get('[data-series="interest"] input');
    const pnl = wrapper.get('[data-series="pnl"] input');
    const plot = wrapper.get(".monthly-variation-plot").element;

    await savings.setValue(false);
    expect(keys()).toEqual(["interest", "pnl"]);
    expect(chart().props("values")[0]).toBe(20);
    await interest.setValue(false);
    expect(keys()).toEqual(["pnl"]);
    expect(chart().props("values")[0]).toBe(10);
    const lastAmount = wrapper.get(".monthly-breakdown-total strong").text();
    await pnl.setValue(false);
    expect(wrapper.get(".monthly-series-empty").text()).toBe(
      "Activa un elemento de la leyenda para ver el gráfico.",
    );
    expect(wrapper.get(".monthly-variation-plot").element).toBe(plot);
    expect(wrapper.get(".monthly-amount-empty").text()).toBe("—");
    expect(wrapper.get(".monthly-breakdown-amount .is-hidden").text()).toBe(
      lastAmount,
    );
    await savings.setValue(true);
    expect(wrapper.get(".monthly-variation-plot").element).toBe(plot);
    expect(keys()).toEqual(["savings"]);
    expect(chart().props("values")[0]).toBe(80);
    expect(chart().props("selectedIndex")).toBe(23);
    wrapper.unmount();
  });

  it("includes real-estate transfers without presenting them as separate gains", async () => {
    const propertyHistory = [
      {
        fecha: "2025-08",
        ahorro: 10234.64,
        ahorro_intereses: 9.91,
        balances: 34687.51,
        balance_aportes: 2850,
        inversiones: 34687.51,
        total: 44922.15,
        inv_aportes: 2850,
      },
      {
        fecha: "2025-09",
        ahorro: 10055.55,
        ahorro_intereses: 9.06,
        balances: 32221.64,
        balance_aportes: -2673,
        inversiones: 35221.64,
        total: 45277.19,
        inv_aportes: 327,
      },
    ];
    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview") {
        return okResponse({
          summary: {
            total_savings: 10055.55,
            total_investments: 32221.64,
            total_real_estate: 3000,
            net_worth: 45277.19,
            net_worth_change: 355.04,
            total_interest: 18.97,
          },
          history: propertyHistory,
        });
      }
      if (path === "/api/real-estate") return okResponse([]);
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    expect(
      wrapper
        .getComponent({ name: "MonthlyVariationChart" })
        .props("values")[0],
    ).toBeCloseTo(355.04, 2);
    expect(
      wrapper
        .get(".monthly-breakdown-total strong")
        .text()
        .replaceAll("\u00a0", " "),
    ).toBe("+355,04 €");
    expect(wrapper.text()).toContain("Ahorro y movimientos netos");
    expect(wrapper.text()).not.toContain("Aportación inmobiliaria");

    const monthlyChart = wrapper.getComponent({
      name: "MonthlyVariationChart",
    });
    const components: MonthlyVariationSeries[] = monthlyChart.props("series");
    expect(components.map((item) => item.key)).toEqual([
      "savings",
      "interest",
      "pnl",
    ]);
    expect(
      components.reduce((total, item) => total + item.values[0], 0),
    ).toBeCloseTo(355.04, 2);
    await wrapper.get('[data-series="pnl"] input').setValue(false);
    expect(monthlyChart.props("series")).toEqual(components.slice(0, 2));

    expect(
      wrapper
        .getComponent({ name: "MonthlyVariationChart" })
        .props("values")[0],
    ).toBeCloseTo(147.91, 2);
    expect(
      wrapper
        .get(".monthly-breakdown-total strong")
        .text()
        .replaceAll("\u00a0", " "),
    ).toBe("+147,91 €");
    wrapper.unmount();
  });

  it("refreshes after source preferences change and describes the dynamic composition", async () => {
    let refreshCount = 0;
    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview") {
        refreshCount += 1;
        return okResponse({
          summary: {
            total_savings: 0,
            total_investments: 0,
            total_real_estate: 0,
            net_worth: refreshCount,
            net_worth_change: 0,
            total_interest: 0,
            summary_sources: ["stocks"],
            source_breakdown: [
              { key: "stocks", value: refreshCount, included: true },
            ],
          },
          history,
        });
      }
      if (path === "/api/real-estate") return okResponse([]);
      throw new Error(`Unexpected path: ${path}`);
    });
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();
    expect(wrapper.get(".net-worth-info-tooltip").text()).toContain(
      "Calculado con Acciones y ETF",
    );
    const essentials = wrapper.get(
      'section[aria-labelledby="essentials-title"]',
    );
    expect(essentials.get("h2").text()).toBe("Lo esencial");
    expect(essentials.findAll(".insight-card")).toHaveLength(4);
    expect(essentials.get(".upcoming-project-insight dd").text()).toBe(
      "Sin datos",
    );
    expect(essentials.get(".upcoming-project-insight small").text()).toBe(
      "Crowdfunding fuera del resumen",
    );
    expect(refreshCount).toBe(1);
    expect(fetchMock).toHaveBeenCalledTimes(2);

    window.dispatchEvent(new CustomEvent("finanzr:summary-sources-updated"));
    await flushPromises();
    expect(refreshCount).toBe(2);
    expect(fetchMock).toHaveBeenCalledTimes(4);
    expect(wrapper.text()).toContain("2,00");
    wrapper.unmount();
  });

  it("shows the historical composition supplied for each source", async () => {
    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview") {
        return okResponse({
          summary: {
            total_savings: 500,
            total_investments: 700,
            total_real_estate: 0,
            net_worth: 1200,
            net_worth_change: 200,
            total_interest: 10,
            summary_sources: ["savings", "stocks", "crypto"],
            source_breakdown: [
              { key: "savings", value: 500, included: true },
              { key: "stocks", value: 420, included: true },
              { key: "crypto", value: 280, included: true },
            ],
          },
          history: [
            {
              ...history[0],
              total: 1000,
              source_totals: { savings: 450, stocks: 350, crypto: 200 },
            },
            {
              ...history[1],
              total: 1200,
              source_totals: { savings: 500, stocks: 420, crypto: 280 },
            },
          ],
        });
      }
      if (path === "/api/real-estate") return okResponse([]);
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    const chart = wrapper.getComponent({ name: "LineChart" });
    expect(chart.props("totalLabel")).toBe("Patrimonio total");
    expect(chart.props("series")).toEqual([
      expect.objectContaining({
        key: "savings",
        values: [450, 500],
        currentValue: 500,
      }),
      expect.objectContaining({
        key: "stocks",
        values: [350, 420],
        currentValue: 420,
      }),
      expect.objectContaining({
        key: "crypto",
        values: [200, 280],
        currentValue: 280,
      }),
    ]);
    wrapper.unmount();
  });

  it("highlights the next active crowdfunding project maturing within three months", async () => {
    const maturity = new Date();
    maturity.setMonth(maturity.getMonth() + 2);
    const maturityDate = [
      maturity.getFullYear(),
      String(maturity.getMonth() + 1).padStart(2, "0"),
      String(maturity.getDate()).padStart(2, "0"),
    ].join("-");
    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview") {
        return okResponse({
          summary: {
            total_savings: 1800,
            total_investments: 700,
            total_real_estate: 1000,
            net_worth: 3500,
            net_worth_change: 200,
            total_interest: 45,
          },
          history,
        });
      }
      if (path === "/api/real-estate") {
        return okResponse([
          {
            id: "11111111-1111-4111-8111-111111111111",
            name: "Madrid Norte",
            platform: "Urbanitae",
            status: "active",
            initial_capital: 1000,
            new_capital: 1000,
            returned_capital: 0,
            realized_profit: 0,
            net_realized_profit: 0,
            expected_profit: 100,
            net_expected_profit: 81,
            expected_irr_percent: 10,
            expected_term_months: 12,
            start_date: "2025-01-01",
            maturity_date: maturityDate,
            return_date: null,
            movements: [],
            origin: "",
            tax_rate: null,
            currency: "EUR",
          },
        ]);
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    expect(wrapper.get(".upcoming-project-insight dd").text()).toBe(
      "Madrid Norte",
    );
    expect(wrapper.get(".upcoming-project-insight small").text()).toContain(
      "Finaliza el",
    );
    wrapper.unmount();
  });

  it("renders English text and formats", async () => {
    applyLocale("en");
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    expect(wrapper.text()).toContain("Net worth");
    expect(wrapper.text()).toContain("€2,700.00");
    expect(
      wrapper
        .findAll(".trend-panel .period-control button")
        .map((button) => button.text()),
    ).toEqual(["6 months", "1 year", "2 years", "All"]);
    wrapper.unmount();
  });

  it("keeps overview data visible when /api/real-estate fails", async () => {
    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview")
        return okResponse({ summary: defaultSummary, history });
      if (path === "/api/real-estate")
        return {
          ok: false,
          status: 500,
          json: async () => ({ detail: "Real estate unavailable" }),
        };
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    expect(wrapper.find(".overview-error").exists()).toBe(false);
    expect(wrapper.text()).toContain("2700,00");
    expect(wrapper.get(".upcoming-project-insight dd").text()).toBe("Ninguno");
    wrapper.unmount();
  });

  it("ignores stale responses, errors, and loading transitions after a preference reload", async () => {
    const firstOverview = createDeferred<ReturnType<typeof okResponse>>();
    const secondOverview = createDeferred<ReturnType<typeof okResponse>>();
    let overviewCalls = 0;

    fetchMock.mockImplementation((path: string) => {
      if (path === "/api/overview") {
        overviewCalls += 1;
        return overviewCalls === 1
          ? firstOverview.promise
          : secondOverview.promise;
      }
      if (path === "/api/real-estate") return Promise.resolve(okResponse([]));
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    expect(wrapper.find(".overview-loading").exists()).toBe(true);

    window.dispatchEvent(new CustomEvent("finanzr:summary-sources-updated"));
    await flushPromises();
    expect(overviewCalls).toBe(2);

    // Late rejection from the superseded load must not show an error or clear loading.
    firstOverview.reject(new Error("Stale load failed"));
    await flushPromises();
    expect(wrapper.find(".overview-loading").exists()).toBe(true);
    expect(wrapper.find(".overview-error").exists()).toBe(false);

    secondOverview.resolve(
      okResponse({
        summary: { ...defaultSummary, net_worth: 4200 },
        history,
      }),
    );
    await flushPromises();
    expect(wrapper.find(".overview-loading").exists()).toBe(false);
    expect(wrapper.text()).toContain("4200,00");

    // Start a third load whose response arrives before a fourth load finishes;
    // late success from the superseded load must not overwrite the latest load.
    const thirdOverview = createDeferred<ReturnType<typeof okResponse>>();
    const fourthOverview = createDeferred<ReturnType<typeof okResponse>>();
    fetchMock.mockImplementation((path: string) => {
      if (path === "/api/overview") {
        overviewCalls += 1;
        return overviewCalls === 3
          ? thirdOverview.promise
          : fourthOverview.promise;
      }
      if (path === "/api/real-estate") return Promise.resolve(okResponse([]));
      throw new Error(`Unexpected path: ${path}`);
    });

    window.dispatchEvent(new CustomEvent("finanzr:summary-sources-updated"));
    window.dispatchEvent(new CustomEvent("finanzr:summary-sources-updated"));
    await flushPromises();

    fourthOverview.resolve(
      okResponse({
        summary: { ...defaultSummary, net_worth: 5100 },
        history,
      }),
    );
    await flushPromises();
    expect(wrapper.text()).toContain("5100,00");

    thirdOverview.resolve(
      okResponse({
        summary: { ...defaultSummary, net_worth: 1111 },
        history,
      }),
    );
    await flushPromises();
    expect(wrapper.text()).toContain("5100,00");
    expect(wrapper.text()).not.toContain("1111,00");
    wrapper.unmount();
  });

  it("discards in-flight workspace responses and preserves client abort signals", async () => {
    const overviewRequest = createDeferred<ReturnType<typeof okResponse>>();
    const projectsRequest = createDeferred<ReturnType<typeof okResponse>>();
    const signals: Array<AbortSignal | undefined> = [];

    fetchMock.mockImplementation((path: string, init?: RequestInit) => {
      signals.push(init?.signal ?? undefined);
      if (path === "/api/overview") return overviewRequest.promise;
      if (path === "/api/real-estate") return projectsRequest.promise;
      throw new Error(`Unexpected path: ${path}`);
    });

    setWorkspaceContext("synthetic-private");
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    try {
      expect(signals).toHaveLength(2);

      // Even if /api/overview already resolved before the workspace switch,
      // switching workspaces while /api/real-estate is pending must abort it
      // and discard both results without showing stale data or an error.
      overviewRequest.resolve(
        okResponse({
          summary: { ...defaultSummary, net_worth: 9999 },
          history,
        }),
      );
      await flushPromises();

      setWorkspaceContext("synthetic-shared");
      expect(signals[1]?.aborted).toBe(true);

      projectsRequest.resolve(okResponse([]));
      await flushPromises();

      expect(wrapper.find(".overview-loading").exists()).toBe(true);
      expect(wrapper.find(".overview-error").exists()).toBe(false);
      expect(wrapper.text()).not.toContain("9999,00");

      // Reloading in the new workspace and switching again while both requests
      // are still pending must abort both client signals and ignore stale data.
      const nextOverview = createDeferred<ReturnType<typeof okResponse>>();
      const nextProjects = createDeferred<ReturnType<typeof okResponse>>();
      fetchMock.mockImplementation((path: string, init?: RequestInit) => {
        signals.push(init?.signal ?? undefined);
        if (path === "/api/overview") return nextOverview.promise;
        if (path === "/api/real-estate") return nextProjects.promise;
        throw new Error(`Unexpected path: ${path}`);
      });

      window.dispatchEvent(new CustomEvent("finanzr:summary-sources-updated"));
      expect(signals).toHaveLength(4);

      setWorkspaceContext("synthetic-third");
      expect(signals[2]?.aborted).toBe(true);
      expect(signals[3]?.aborted).toBe(true);

      nextOverview.resolve(
        okResponse({
          summary: { ...defaultSummary, net_worth: 7777 },
          history,
        }),
      );
      nextProjects.resolve(okResponse([]));
      await flushPromises();

      expect(wrapper.find(".overview-loading").exists()).toBe(true);
      expect(wrapper.find(".overview-error").exists()).toBe(false);
      expect(wrapper.text()).not.toContain("7777,00");
    } finally {
      wrapper.unmount();
    }
  });

  it("ignores late responses after unmount and stops listening for reloads", async () => {
    const overviewRequest = createDeferred<ReturnType<typeof okResponse>>();
    const projectsRequest = createDeferred<ReturnType<typeof okResponse>>();

    fetchMock.mockImplementation((path: string) => {
      if (path === "/api/overview") return overviewRequest.promise;
      if (path === "/api/real-estate") return projectsRequest.promise;
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    expect(fetchMock).toHaveBeenCalledTimes(2);

    wrapper.unmount();
    overviewRequest.resolve(
      okResponse({
        summary: { ...defaultSummary, net_worth: 8888 },
        history,
      }),
    );
    projectsRequest.reject(new Error("Late failure after unmount"));
    await flushPromises();

    window.dispatchEvent(new CustomEvent("finanzr:summary-sources-updated"));
    await flushPromises();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("ignores real fetch AbortErrors triggered by a workspace switch", async () => {
    const firstOverview = createDeferred<ReturnType<typeof okResponse>>();
    let overviewCalls = 0;

    fetchMock.mockImplementation((path: string, init?: RequestInit) => {
      const abortOnSignal = new Promise<never>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          reject(new DOMException("The operation was aborted.", "AbortError"));
        });
      });
      if (path === "/api/overview") {
        overviewCalls += 1;
        return overviewCalls === 1
          ? Promise.race([firstOverview.promise, abortOnSignal])
          : abortOnSignal;
      }
      if (path === "/api/real-estate") return abortOnSignal;
      throw new Error(`Unexpected path: ${path}`);
    });

    setWorkspaceContext("synthetic-private");
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    try {
      firstOverview.resolve(
        okResponse({
          summary: { ...defaultSummary, net_worth: 9999 },
          history,
        }),
      );
      await flushPromises();

      setWorkspaceContext("synthetic-shared");
      await flushPromises();

      expect(wrapper.find(".overview-loading").exists()).toBe(true);
      expect(wrapper.find(".overview-error").exists()).toBe(false);
      expect(wrapper.text()).not.toContain("9999,00");

      window.dispatchEvent(new CustomEvent("finanzr:summary-sources-updated"));
      setWorkspaceContext("synthetic-third");
      await flushPromises();

      expect(wrapper.find(".overview-loading").exists()).toBe(true);
      expect(wrapper.find(".overview-error").exists()).toBe(false);
    } finally {
      wrapper.unmount();
    }
  });

  it("exits loading and shows a retryable error when /api/overview aborts without a workspace change", async () => {
    let attempt = 0;
    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview") {
        attempt += 1;
        if (attempt === 1) {
          throw new DOMException("The operation was aborted.", "AbortError");
        }
        return okResponse({ summary: defaultSummary, history });
      }
      if (path === "/api/real-estate") return okResponse([]);
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    try {
      await flushPromises();

      expect(wrapper.find(".overview-loading").exists()).toBe(false);
      expect(wrapper.find(".overview-error").exists()).toBe(true);

      await wrapper.get(".overview-error button").trigger("click");
      await flushPromises();

      expect(wrapper.find(".overview-loading").exists()).toBe(false);
      expect(wrapper.find(".overview-error").exists()).toBe(false);
      expect(wrapper.text()).toContain("2700,00");
    } finally {
      wrapper.unmount();
    }
  });

  it("degrades /api/real-estate to an empty list when it aborts without a workspace change", async () => {
    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview")
        return okResponse({ summary: defaultSummary, history });
      if (path === "/api/real-estate") {
        throw new DOMException("The operation was aborted.", "AbortError");
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    try {
      await flushPromises();

      expect(wrapper.find(".overview-loading").exists()).toBe(false);
      expect(wrapper.find(".overview-error").exists()).toBe(false);
      expect(wrapper.text()).toContain("2700,00");
      expect(wrapper.get(".upcoming-project-insight dd").text()).toBe(
        "Ninguno",
      );
    } finally {
      wrapper.unmount();
    }
  });
});
