import { flushPromises, mount, RouterLinkStub } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setWorkspaceContext } from "../api/client";
import type { MonthlyPulseSeries } from "../components/overview/MonthlyPulseChart.vue";
import { applyLocale, registerMessages } from "../i18n";
import { viewMessagesA } from "../i18n/viewMessagesA";
import { useSessionStore } from "../stores/session";
import type { UserSession, WorkspaceSection } from "../types/api";

registerMessages(viewMessagesA);

const { fetchMock } = vi.hoisted(() => ({ fetchMock: vi.fn() }));
vi.stubGlobal("fetch", fetchMock);

const chartStubs = {
  RouterLink: RouterLinkStub,
  WealthTrajectoryChart: {
    name: "WealthTrajectoryChart",
    props: ["labels", "values", "series", "mode", "totalLabel", "chartLabel"],
    emits: ["hover"],
    template:
      '<div data-testid="trajectory-chart" :data-mode="mode" :data-series="series?.length ?? 0">{{ values.length }}</div>',
  },
  MonthlyPulseChart: {
    name: "MonthlyPulseChart",
    props: [
      "labels",
      "values",
      "series",
      "selectedIndex",
      "selectedMonth",
      "chartLabel",
      "averagePrefix",
    ],
    emits: ["select", "preview"],
    template:
      '<button data-testid="monthly-pulse-chart" @click="$emit(\'select\', 0)">{{ values.join(",") }}</button>',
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

const cashflowSummary = {
  ...defaultSummary,
  total_real_estate: 1000,
  net_worth: 3500,
  has_cashflow_sections: true,
  section_breakdown: [
    {
      section_id: "sec-crowd",
      slug: "crowdfunding",
      name: "Crowdfunding",
      engine: "cashflow_projects",
      patrimony_bucket: "invested",
      icon: "building",
      color: "",
      value: 1000,
      included: true,
    },
  ],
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

function normalizeSpace(value: string) {
  return value.replaceAll("\u00a0", " ").replace(/\s+/g, " ").trim();
}

describe("OverviewView", () => {
  beforeEach(() => {
    applyLocale("es-ES");
    setWorkspaceContext(null);
    fetchMock.mockReset();
    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview")
        return okResponse({ summary: defaultSummary, history });
      throw new Error(`Unexpected path: ${path}`);
    });
  });

  afterEach(() => {
    setWorkspaceContext(null);
    setActivePinia(undefined);
  });

  it("renders consolidated net worth, attribution math, allocation ledger, and period recalculation using one overview GET request", async () => {
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls.map(([path]) => path)).toEqual([
      "/api/overview",
    ]);

    expect(normalizeSpace(wrapper.get(".ov-net-worth").text())).toContain(
      "2700,00 €",
    );
    expect(wrapper.get("#ov-sources-popover").text()).toContain(
      "Calculado con cuentas de ahorro manuales, balances manuales y crowdfunding",
    );

    // Period controls default to 2Y (25 points, 24 monthly intervals)
    const periodButtons = wrapper.findAll(".ov-period-group button");
    expect(periodButtons.map((b) => b.text())).toEqual([
      "6M",
      "1A",
      "2A",
      "Todo",
    ]);
    expect(
      wrapper.get('.ov-period-group button[aria-pressed="true"]').text(),
    ).toBe("2A");
    expect(wrapper.get('[data-testid="trajectory-chart"]').text()).toBe("25");
    expect(
      wrapper.get('[data-testid="trajectory-chart"]').attributes("data-mode"),
    ).toBe("total");

    // Period attribution rail reconciles exactly: 24 * (80 + 10 + 10) = 2400
    const attrValues = wrapper
      .findAll(".ov-attr-value")
      .map((node) => normalizeSpace(node.text()));
    expect(attrValues).toEqual([
      "+1920,00 €",
      "+240,00 €",
      "+240,00 €",
      "+100,00 €",
    ]);

    // Allocation ledger links to each source section and hides empty maturity card
    expect(wrapper.findAll(".ca-row")).toHaveLength(3);
    expect(wrapper.find(".ca-maturity").exists()).toBe(false);
    expect(wrapper.get(".ca-subtitle").text()).toContain("liquidez");
    expect(wrapper.get(".ca-subtitle").text()).toContain("invertido");

    // Switch chart mode to composition
    const modeButtons = wrapper.findAll(".ov-mode-toggle button");
    await modeButtons[1].trigger("click");
    expect(
      wrapper.get('[data-testid="trajectory-chart"]').attributes("data-mode"),
    ).toBe("composition");
    expect(wrapper.findAll(".ov-composition-legend li")).toHaveLength(2);

    // Switch period to 1Y (13 points, 12 monthly deltas)
    await periodButtons[1].trigger("click");
    expect(wrapper.get('[data-testid="trajectory-chart"]').text()).toBe("13");
    expect(
      wrapper.get('[data-testid="monthly-pulse-chart"]').text().split(","),
    ).toHaveLength(12);
    expect(normalizeSpace(wrapper.get(".ov-delta-badge").text())).toContain(
      "+1200,00 €",
    );

    // Monthly pulse stepper & chart selection
    expect(wrapper.get("#ov-monthly-breakdown-title").text()).toBe(
      "Junio de 2027",
    );
    const previousMonth = wrapper.get('button[aria-label="Mes anterior"]');
    const nextMonth = wrapper.get('button[aria-label="Mes siguiente"]');
    expect(nextMonth.attributes("disabled")).toBeDefined();
    await previousMonth.trigger("click");
    expect(wrapper.get("#ov-monthly-breakdown-title").text()).toBe(
      "Mayo de 2027",
    );
    await nextMonth.trigger("click");
    expect(
      wrapper
        .getComponent({ name: "MonthlyPulseChart" })
        .props("selectedIndex"),
    ).toBe(11);
    expect(normalizeSpace(wrapper.get(".ov-pulse-total").text())).toBe(
      "+100,00 €",
    );
    expect(
      wrapper
        .findAll(".ov-series-chip-value")
        .map((node) => normalizeSpace(node.text())),
    ).toEqual(["+80,00 €", "+10,00 €", "+10,00 €"]);

    await wrapper.get('[data-testid="monthly-pulse-chart"]').trigger("click");
    expect(wrapper.get("#ov-monthly-breakdown-title").text()).toBe(
      "Julio de 2026",
    );
    expect(previousMonth.attributes("disabled")).toBeDefined();

    // Exclude P&L via switch chip
    const pnlChip = wrapper.get('[data-series="pnl"]');
    await pnlChip.trigger("click");
    expect(pnlChip.attributes("aria-checked")).toBe("false");
    expect(pnlChip.classes()).toContain("is-off");
    expect(normalizeSpace(wrapper.get(".ov-pulse-total").text())).toBe(
      "+90,00 €",
    );
    expect(wrapper.get('[data-testid="monthly-pulse-chart"]').text()).toContain(
      "90",
    );

    // Switch to 6M
    await periodButtons[0].trigger("click");
    expect(wrapper.get('[data-testid="trajectory-chart"]').text()).toBe("7");
    expect(
      wrapper.get('[data-testid="monthly-pulse-chart"]').text().split(","),
    ).toHaveLength(6);
    wrapper.unmount();
  });

  it("scrubs the hero net worth and date when hovering points on the trajectory chart", async () => {
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    const chart = wrapper.getComponent({ name: "WealthTrajectoryChart" });
    expect(normalizeSpace(wrapper.get(".ov-net-worth").text())).toContain(
      "2700,00 €",
    );

    // Hover index 0 (start of 2Y window = history[5], total = 1500)
    chart.vm.$emit("hover", 0);
    await wrapper.vm.$nextTick();
    expect(normalizeSpace(wrapper.get(".ov-net-worth").text())).toContain(
      "1500,00 €",
    );
    expect(wrapper.get(".ov-delta-badge").text()).toBe("Inicio del periodo");

    // Hover index 2 (history[7], total = 1700, delta = +200)
    chart.vm.$emit("hover", 2);
    await wrapper.vm.$nextTick();
    expect(normalizeSpace(wrapper.get(".ov-net-worth").text())).toContain(
      "1700,00 €",
    );
    expect(normalizeSpace(wrapper.get(".ov-delta-badge").text())).toContain(
      "+200,00 €",
    );

    // Leave chart -> snaps back to live summary net worth
    chart.vm.$emit("hover", null);
    await wrapper.vm.$nextTick();
    expect(normalizeSpace(wrapper.get(".ov-net-worth").text())).toContain(
      "2700,00 €",
    );
    wrapper.unmount();
  });

  it("previews a month in the monthly pulse and restores the selected month", async () => {
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    const chart = wrapper.getComponent({ name: "MonthlyPulseChart" });
    const title = wrapper.get("#ov-monthly-breakdown-title");
    expect(title.text()).toBe("Junio de 2027");

    chart.vm.$emit("preview", 0);
    await wrapper.vm.$nextTick();
    expect(title.text()).toBe("Julio de 2025");
    expect(chart.props("selectedIndex")).toBe(23);

    chart.vm.$emit("preview", null);
    await wrapper.vm.$nextTick();
    expect(title.text()).toBe("Junio de 2027");
    wrapper.unmount();
  });

  it("filters each monthly pulse series and recovers cleanly from an empty selection", async () => {
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    const chart = () => wrapper.getComponent({ name: "MonthlyPulseChart" });
    const keys = () =>
      (chart().props("series") as MonthlyPulseSeries[]).map(({ key }) => key);

    await wrapper.get('[data-series="savings"]').trigger("click");
    expect(keys()).toEqual(["interest", "pnl"]);
    expect(chart().props("values")[0]).toBe(20);

    await wrapper.get('[data-series="interest"]').trigger("click");
    expect(keys()).toEqual(["pnl"]);
    expect(chart().props("values")[0]).toBe(10);

    await wrapper.get('[data-series="pnl"]').trigger("click");
    expect(wrapper.get(".ov-pulse-empty-selection").text()).toBe(
      "Activa un elemento de la leyenda para ver el gráfico.",
    );
    expect(wrapper.get(".ov-pulse-total").text()).toBe("—");

    await wrapper.get('[data-series="savings"]').trigger("click");
    expect(keys()).toEqual(["savings"]);
    expect(chart().props("values")[0]).toBe(80);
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
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    const monthlyChart = wrapper.getComponent({ name: "MonthlyPulseChart" });
    expect(monthlyChart.props("values")[0]).toBeCloseTo(355.04, 2);
    expect(normalizeSpace(wrapper.get(".ov-pulse-total").text())).toBe(
      "+355,04 €",
    );

    const components: MonthlyPulseSeries[] = monthlyChart.props("series");
    expect(components.map((item) => item.key)).toEqual([
      "savings",
      "interest",
      "pnl",
    ]);
    expect(
      components.reduce((total, item) => total + item.values[0], 0),
    ).toBeCloseTo(355.04, 2);

    await wrapper.get('[data-series="pnl"]').trigger("click");
    expect(monthlyChart.props("values")[0]).toBeCloseTo(147.91, 2);
    expect(normalizeSpace(wrapper.get(".ov-pulse-total").text())).toBe(
      "+147,91 €",
    );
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
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    expect(wrapper.get("#ov-sources-popover").text()).toContain(
      "Calculado con Acciones y ETF",
    );
    expect(wrapper.find(".ca-maturity").exists()).toBe(false);
    expect(refreshCount).toBe(1);
    expect(fetchMock).toHaveBeenCalledTimes(1);

    window.dispatchEvent(new CustomEvent("finanzr:summary-sources-updated"));
    await flushPromises();
    expect(refreshCount).toBe(2);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(normalizeSpace(wrapper.get(".ov-net-worth").text())).toContain(
      "2,00 €",
    );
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
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    const chart = wrapper.getComponent({ name: "WealthTrajectoryChart" });
    expect(chart.props("totalLabel")).toBe("Patrimonio total");
    expect(chart.props("series")).toEqual([
      expect.objectContaining({ key: "savings", values: [450, 500] }),
      expect.objectContaining({ key: "stocks", values: [350, 420] }),
      expect.objectContaining({ key: "crypto", values: [200, 280] }),
    ]);

    // Per-source period deltas appear in the allocation ledger
    const deltas = wrapper
      .findAll(".ca-delta")
      .map((node) => normalizeSpace(node.text()));
    expect(deltas).toEqual(["+50,00 €", "+70,00 €", "+80,00 €"]);
    wrapper.unmount();
  });

  it("shows the contextual upcoming maturity callout when an active crowdfunding project matures within 3 months", async () => {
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
          summary: cashflowSummary,
          history,
        });
      }
      if (path === "/api/sections/sec-crowd/projects") {
        return okResponse([
          {
            id: "11111111-1111-4111-8111-111111111111",
            section_id: "sec-crowd",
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
            effective_default_tax_rate: 19,
            currency: "EUR",
          },
        ]);
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    expect(wrapper.find(".ca-maturity").exists()).toBe(true);
    expect(wrapper.get(".ca-maturity-name").text()).toBe("Madrid Norte");
    expect(wrapper.get(".ca-maturity-meta").text()).toContain("Vence el");
    expect(wrapper.get(".ca-maturity-meta").text()).toContain("Urbanitae");
    expect(normalizeSpace(wrapper.get(".ca-maturity-amount").text())).toBe(
      "1000,00 €",
    );
    wrapper.unmount();
  });

  it("renders English text and formats", async () => {
    applyLocale("en");
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    expect(wrapper.text()).toContain("Net worth");
    expect(normalizeSpace(wrapper.get(".ov-net-worth").text())).toContain(
      "€2,700.00",
    );
    expect(
      wrapper.findAll(".ov-period-group button").map((button) => button.text()),
    ).toEqual(["6M", "1Y", "2Y", "All"]);
    wrapper.unmount();
  });

  it("keeps overview data visible when a cashflow section projects request fails", async () => {
    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview")
        return okResponse({ summary: cashflowSummary, history });
      if (path === "/api/sections/sec-crowd/projects")
        return {
          ok: false,
          status: 500,
          json: async () => ({ detail: "Projects unavailable" }),
        };
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    expect(wrapper.find(".ov-error").exists()).toBe(false);
    expect(normalizeSpace(wrapper.get(".ov-net-worth").text())).toContain(
      "3500,00 €",
    );
    expect(wrapper.find(".ca-maturity").exists()).toBe(false);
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
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    expect(wrapper.find(".ov-loading").exists()).toBe(true);

    window.dispatchEvent(new CustomEvent("finanzr:summary-sources-updated"));
    await flushPromises();
    expect(overviewCalls).toBe(2);

    firstOverview.reject(new Error("Stale load failed"));
    await flushPromises();
    expect(wrapper.find(".ov-loading").exists()).toBe(true);
    expect(wrapper.find(".ov-error").exists()).toBe(false);

    secondOverview.resolve(
      okResponse({
        summary: { ...defaultSummary, net_worth: 4200 },
        history,
      }),
    );
    await flushPromises();
    expect(wrapper.find(".ov-loading").exists()).toBe(false);
    expect(normalizeSpace(wrapper.get(".ov-net-worth").text())).toContain(
      "4200,00 €",
    );

    const thirdOverview = createDeferred<ReturnType<typeof okResponse>>();
    const fourthOverview = createDeferred<ReturnType<typeof okResponse>>();
    fetchMock.mockImplementation((path: string) => {
      if (path === "/api/overview") {
        overviewCalls += 1;
        return overviewCalls === 3
          ? thirdOverview.promise
          : fourthOverview.promise;
      }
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
    expect(normalizeSpace(wrapper.get(".ov-net-worth").text())).toContain(
      "5100,00 €",
    );

    thirdOverview.resolve(
      okResponse({
        summary: { ...defaultSummary, net_worth: 1111 },
        history,
      }),
    );
    await flushPromises();
    expect(normalizeSpace(wrapper.get(".ov-net-worth").text())).toContain(
      "5100,00 €",
    );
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
      if (path === "/api/sections/sec-crowd/projects")
        return projectsRequest.promise;
      throw new Error(`Unexpected path: ${path}`);
    });

    setWorkspaceContext("synthetic-private");
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    try {
      expect(signals).toHaveLength(1);

      overviewRequest.resolve(
        okResponse({
          summary: { ...cashflowSummary, net_worth: 9999 },
          history,
        }),
      );
      await flushPromises();
      expect(signals).toHaveLength(2);

      setWorkspaceContext("synthetic-shared");
      expect(signals[1]?.aborted).toBe(true);

      projectsRequest.resolve(okResponse([]));
      await flushPromises();

      expect(wrapper.find(".ov-loading").exists()).toBe(true);
      expect(wrapper.find(".ov-error").exists()).toBe(false);
      expect(wrapper.text()).not.toContain("9999,00");

      const nextOverview = createDeferred<ReturnType<typeof okResponse>>();
      fetchMock.mockImplementation((path: string, init?: RequestInit) => {
        signals.push(init?.signal ?? undefined);
        if (path === "/api/overview") return nextOverview.promise;
        throw new Error(`Unexpected path: ${path}`);
      });

      window.dispatchEvent(new CustomEvent("finanzr:summary-sources-updated"));
      expect(signals).toHaveLength(3);

      setWorkspaceContext("synthetic-third");
      expect(signals[2]?.aborted).toBe(true);

      nextOverview.resolve(
        okResponse({
          summary: { ...defaultSummary, net_worth: 7777 },
          history,
        }),
      );
      await flushPromises();

      expect(wrapper.find(".ov-loading").exists()).toBe(true);
      expect(wrapper.find(".ov-error").exists()).toBe(false);
      expect(wrapper.text()).not.toContain("7777,00");
    } finally {
      wrapper.unmount();
    }
  });

  it("ignores late responses after unmount and stops listening for reloads", async () => {
    const overviewRequest = createDeferred<ReturnType<typeof okResponse>>();

    fetchMock.mockImplementation((path: string) => {
      if (path === "/api/overview") return overviewRequest.promise;
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    expect(fetchMock).toHaveBeenCalledTimes(1);

    wrapper.unmount();
    overviewRequest.resolve(
      okResponse({
        summary: { ...defaultSummary, net_worth: 8888 },
        history,
      }),
    );
    await flushPromises();

    window.dispatchEvent(new CustomEvent("finanzr:summary-sources-updated"));
    await flushPromises();
    expect(fetchMock).toHaveBeenCalledTimes(1);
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
      if (path === "/api/sections/sec-crowd/projects") return abortOnSignal;
      throw new Error(`Unexpected path: ${path}`);
    });

    setWorkspaceContext("synthetic-private");
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    try {
      firstOverview.resolve(
        okResponse({
          summary: { ...cashflowSummary, net_worth: 9999 },
          history,
        }),
      );
      await flushPromises();

      setWorkspaceContext("synthetic-shared");
      await flushPromises();

      expect(wrapper.find(".ov-loading").exists()).toBe(true);
      expect(wrapper.find(".ov-error").exists()).toBe(false);
      expect(wrapper.text()).not.toContain("9999,00");

      window.dispatchEvent(new CustomEvent("finanzr:summary-sources-updated"));
      setWorkspaceContext("synthetic-third");
      await flushPromises();

      expect(wrapper.find(".ov-loading").exists()).toBe(true);
      expect(wrapper.find(".ov-error").exists()).toBe(false);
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
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    try {
      await flushPromises();

      expect(wrapper.find(".ov-loading").exists()).toBe(false);
      expect(wrapper.find(".ov-error").exists()).toBe(true);

      await wrapper.get(".ov-error button").trigger("click");
      await flushPromises();

      expect(wrapper.find(".ov-loading").exists()).toBe(false);
      expect(wrapper.find(".ov-error").exists()).toBe(false);
      expect(normalizeSpace(wrapper.get(".ov-net-worth").text())).toContain(
        "2700,00 €",
      );
    } finally {
      wrapper.unmount();
    }
  });

  it("degrades section projects to an empty list when it aborts without a workspace change", async () => {
    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview")
        return okResponse({ summary: cashflowSummary, history });
      if (path === "/api/sections/sec-crowd/projects") {
        throw new DOMException("The operation was aborted.", "AbortError");
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    try {
      await flushPromises();

      expect(wrapper.find(".ov-loading").exists()).toBe(false);
      expect(wrapper.find(".ov-error").exists()).toBe(false);
      expect(normalizeSpace(wrapper.get(".ov-net-worth").text())).toContain(
        "3500,00 €",
      );
      expect(wrapper.find(".ca-maturity").exists()).toBe(false);
    } finally {
      wrapper.unmount();
    }
  });

  it("renders dynamic section_breakdown with liquid/invested totals and skips /api/real-estate when has_cashflow_sections is false", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const sections: WorkspaceSection[] = [
      {
        id: "sec-cash",
        workspace_id: "ws-1",
        name: "Colchón",
        slug: "colchon",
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
      {
        id: "sec-etfs",
        workspace_id: "ws-1",
        name: "ETF globales",
        slug: "etf-globales",
        engine: "traded_portfolio",
        template_key: "etfs_only",
        patrimony_bucket: "invested",
        icon: "layers",
        color: "#2e8b8b",
        sort_order: 1,
        include_in_net_worth: true,
        include_in_portfolio: true,
        archived_at: null,
        owned_resource_count: 1,
        incoming_share_count: 0,
        config: {
          terminology_preset: "etfs",
          allowed_instrument_kinds: ["etf"],
          enable_transfers: false,
          enable_splits: true,
          enable_savebacks: true,
          enable_candlesticks: true,
        },
      },
    ];
    useSessionStore().user = {
      id: "u1",
      email: "synthetic@example.com",
      display_name: "Synthetic",
      role: "user",
      active_workspace_id: "ws-1",
      workspaces: [
        {
          id: "ws-1",
          name: "Personal",
          slug: "personal",
          base_currency: "EUR",
          role: "owner",
        },
      ],
      language: "es-ES",
      preferred_language: "es-ES",
      default_language: "es-ES",
      sections,
    } as UserSession;

    let overviewCalls = 0;
    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview") {
        overviewCalls += 1;
        return okResponse({
          summary: {
            ...defaultSummary,
            net_worth: 3000,
            total_liquid: 1000,
            total_invested: 2000,
            has_cashflow_sections: false,
            overview_include_manual_assets: true,
            manual_assets_value: 250,
            section_breakdown: [
              {
                section_id: "sec-cash",
                slug: "colchon",
                name: "Colchón",
                engine: "balance_accounts",
                patrimony_bucket: "liquid",
                icon: "wallet",
                color: "#148a62",
                value: 1000,
                included: true,
              },
              {
                section_id: "sec-etfs",
                slug: "etf-globales",
                name: "ETF globales",
                engine: "traded_portfolio",
                patrimony_bucket: "invested",
                icon: "layers",
                color: "#2e8b8b",
                value: 1750,
                included: true,
              },
            ],
          },
          history,
        });
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, {
      global: { plugins: [pinia], stubs: chartStubs },
    });
    await flushPromises();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls.map(([p]) => p)).toEqual(["/api/overview"]);

    const links = wrapper.findAllComponents(RouterLinkStub);
    expect(links.map((link) => link.props("to"))).toEqual([
      "/s/etf-globales",
      "/s/colchon",
      "/?tab=positions",
    ]);
    expect(normalizeSpace(wrapper.get(".ca-buckets").text())).toContain(
      "1000,00 €",
    );
    expect(normalizeSpace(wrapper.get(".ca-buckets").text())).toContain(
      "2000,00 €",
    );
    expect(wrapper.find(".ca-maturity").exists()).toBe(false);

    window.dispatchEvent(new CustomEvent("finanzr:sections-updated"));
    window.dispatchEvent(
      new CustomEvent("finanzr:overview-preferences-updated"),
    );
    await flushPromises();
    expect(overviewCalls).toBe(3);
    wrapper.unmount();
  });

  it("fetches maturities from included cashflow_projects sections and links to the section route", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const maturity = new Date();
    maturity.setMonth(maturity.getMonth() + 1);
    const maturityDate = [
      maturity.getFullYear(),
      String(maturity.getMonth() + 1).padStart(2, "0"),
      String(maturity.getDate()).padStart(2, "0"),
    ].join("-");

    useSessionStore().user = {
      id: "u1",
      email: "synthetic@example.com",
      display_name: "Synthetic",
      role: "user",
      active_workspace_id: "ws-1",
      workspaces: [
        {
          id: "ws-1",
          name: "Personal",
          slug: "personal",
          base_currency: "EUR",
          role: "owner",
        },
      ],
      language: "es-ES",
      preferred_language: "es-ES",
      default_language: "es-ES",
      sections: [
        {
          id: "sec-cf",
          workspace_id: "ws-1",
          name: "Préstamos P2P",
          slug: "prestamos-p2p",
          engine: "cashflow_projects",
          template_key: "crowdlending_p2p",
          patrimony_bucket: "invested",
          icon: "handshake",
          color: "",
          sort_order: 0,
          include_in_net_worth: true,
          include_in_portfolio: true,
          archived_at: null,
          owned_resource_count: 1,
          incoming_share_count: 0,
          config: {
            terminology_preset: "crowdlending",
            default_tax_rate: null,
          },
        },
      ],
    };

    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview") {
        return okResponse({
          summary: {
            ...defaultSummary,
            has_cashflow_sections: true,
            section_breakdown: [
              {
                section_id: "sec-cf",
                slug: "prestamos-p2p",
                name: "Préstamos P2P",
                engine: "cashflow_projects",
                patrimony_bucket: "invested",
                icon: "handshake",
                color: "",
                value: 1500,
                included: true,
              },
            ],
          },
          history,
        });
      }
      if (path === "/api/sections/sec-cf/projects") {
        return okResponse([
          {
            id: "proj-1",
            section_id: "sec-cf",
            name: "Proyecto Solar",
            platform: "Mintos",
            status: "active",
            initial_capital: 1500,
            new_capital: 1500,
            returned_capital: 0,
            realized_profit: 0,
            net_realized_profit: 0,
            expected_profit: 120,
            net_expected_profit: 97.2,
            expected_irr_percent: 8,
            expected_term_months: 12,
            start_date: "2025-01-01",
            maturity_date: maturityDate,
            return_date: null,
            movements: [],
            origin: "",
            tax_rate: null,
            effective_default_tax_rate: 19,
            currency: "EUR",
            workspace_id: "ws-1",
            workspace_name: "Personal",
            is_shared: false,
            can_edit: true,
            can_delete: true,
          },
        ]);
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, {
      global: { plugins: [pinia], stubs: chartStubs },
    });
    await flushPromises();

    expect(fetchMock.mock.calls.map(([p]) => p)).toEqual([
      "/api/overview",
      "/api/sections/sec-cf/projects",
    ]);
    const maturityLink = wrapper
      .findAllComponents(RouterLinkStub)
      .find((link) => link.classes().includes("ca-maturity"));
    expect(maturityLink?.props("to")).toBe("/s/prestamos-p2p");
    expect(wrapper.get(".ca-maturity-name").text()).toBe("Proyecto Solar");
    wrapper.unmount();
  });

  it("renders StarterKitOnboarding when the workspace has zero sections and no history", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    useSessionStore().user = {
      id: "u1",
      email: "synthetic@example.com",
      display_name: "Synthetic",
      role: "user",
      active_workspace_id: "ws-1",
      workspaces: [
        {
          id: "ws-1",
          name: "Personal",
          slug: "personal",
          base_currency: "EUR",
          role: "owner",
        },
      ],
      language: "es-ES",
      preferred_language: "es-ES",
      default_language: "es-ES",
      sections: [],
    };

    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview") {
        return okResponse({
          summary: {
            total_savings: 0,
            total_investments: 0,
            total_real_estate: 0,
            net_worth: 0,
            net_worth_change: 0,
            total_interest: 0,
            has_cashflow_sections: false,
            section_breakdown: [],
          },
          history: [],
        });
      }
      if (path === "/api/section-templates") {
        return okResponse({ templates: [], starter_kits: [] });
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, {
      global: { plugins: [pinia], stubs: chartStubs },
    });
    await flushPromises();

    expect(wrapper.find(".sk-card").exists()).toBe(true);
    expect(wrapper.find(".ov-hero").exists()).toBe(false);
    wrapper.unmount();
  });

  it("uses authoritative needs_onboarding flag to hide onboarding on non-empty workspaces with zero active sections", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    useSessionStore().user = {
      id: "u1",
      email: "synthetic@example.com",
      display_name: "Synthetic",
      role: "user",
      active_workspace_id: "ws-1",
      workspaces: [
        {
          id: "ws-1",
          name: "Personal",
          slug: "personal",
          base_currency: "EUR",
          role: "owner",
        },
      ],
      language: "es-ES",
      preferred_language: "es-ES",
      default_language: "es-ES",
      sections: [],
      needs_onboarding: false,
    };

    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview") {
        return okResponse({
          summary: {
            total_savings: 0,
            total_investments: 0,
            total_real_estate: 0,
            net_worth: 0,
            net_worth_change: 0,
            total_interest: 0,
            has_cashflow_sections: false,
            section_breakdown: [],
            manual_assets_value: 0,
          },
          history: [],
        });
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, {
      global: { plugins: [pinia], stubs: chartStubs },
    });
    await flushPromises();

    expect(wrapper.find(".sk-card").exists()).toBe(false);
    expect(wrapper.find(".ov-hero").exists()).toBe(true);
    wrapper.unmount();
  });

  it("fires only one /api/overview fetch on updateOverviewPreferences and on StarterKitOnboarding apply", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const session = useSessionStore();
    const emptyUser: UserSession = {
      id: "u1",
      email: "synthetic@example.com",
      display_name: "Synthetic",
      role: "user",
      active_workspace_id: "ws-1",
      workspaces: [
        {
          id: "ws-1",
          name: "Personal",
          slug: "personal",
          base_currency: "EUR",
          role: "owner",
        },
      ],
      language: "es-ES",
      preferred_language: "es-ES",
      default_language: "es-ES",
      sections: [],
      needs_onboarding: true,
    };
    const populatedUser: UserSession = {
      ...emptyUser,
      needs_onboarding: false,
      sections: [
        {
          id: "sec-1",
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
          owned_resource_count: 0,
          incoming_share_count: 0,
          config: { terminology_preset: "savings", allow_contributions: true },
        },
      ],
    };
    session.user = emptyUser;

    let overviewCalls = 0;
    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/auth/csrf") {
        return okResponse({ csrfToken: "synthetic-csrf" });
      }
      if (path === "/api/overview") {
        overviewCalls += 1;
        return okResponse({
          summary: {
            total_savings: 0,
            total_investments: 0,
            total_real_estate: 0,
            net_worth: 0,
            net_worth_change: 0,
            total_interest: 0,
            has_cashflow_sections: false,
            section_breakdown: [],
          },
          history: [],
        });
      }
      if (path === "/api/section-templates") {
        return okResponse({
          templates: [
            {
              key: "savings",
              name: "Ahorro",
              description: "Ahorro",
              engine: "balance_accounts",
              patrimony_bucket: "liquid",
              include_in_net_worth: true,
              include_in_portfolio: false,
              config: { terminology_preset: "savings" },
            },
          ],
          starter_kits: [
            {
              key: "simple_saver",
              name: "Ahorro sencillo",
              description: "Ahorro",
              template_keys: ["savings"],
            },
          ],
        });
      }
      if (path === "/api/sections/apply-starter-kit") {
        return okResponse(populatedUser.sections);
      }
      if (path === "/api/auth/me") {
        return okResponse(populatedUser);
      }
      if (path === "/api/auth/preferences") {
        return okResponse(populatedUser);
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, {
      global: { plugins: [pinia], stubs: chartStubs },
    });
    await flushPromises();
    expect(overviewCalls).toBe(1);

    // Apply starter kit -> should fire exactly 1 additional /api/overview fetch
    await wrapper.get(".sk-apply-btn").trigger("click");
    await flushPromises();
    expect(overviewCalls).toBe(2);

    // Save overview preferences -> should fire exactly 1 additional /api/overview fetch
    await session.updateOverviewPreferences(["sec-1"], true);
    await flushPromises();
    expect(overviewCalls).toBe(3);
    wrapper.unmount();
  });

  it("switches between Evolution and Positions tabs, loads overview-scoped positions lazily, and opens summary sources settings", async () => {
    const portfolioPayload = {
      total: 2700,
      items: [
        {
          id: "balance:1",
          nombre: "Cuenta ahorro",
          identificador: "",
          clase: "Ahorro",
          subtipo: "Ahorro",
          cuenta: "Cuenta ahorro",
          cuenta_id: "balance:1",
          plataforma: "Synthetic Bank",
          valor: 1800,
          peso: 1800 / 2700,
          origen: "balance_account",
          patrimony_bucket: "liquid",
        },
        {
          id: "fund:1:AAA",
          nombre: "Fondo global",
          identificador: "AAA",
          clase: "Fondos",
          subtipo: "Fondo de inversión",
          cuenta: "Cartera",
          cuenta_id: "fund:1",
          plataforma: "MyInvestor",
          valor: 900,
          peso: 900 / 2700,
          origen: "fund",
          patrimony_bucket: "invested",
        },
      ],
    };

    fetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/overview") {
        return okResponse({ summary: defaultSummary, history });
      }
      if (path === "/api/portfolio-analysis?scope=overview") {
        return okResponse(portfolioPayload);
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    const settingsEvents: Array<unknown> = [];
    const onOpenSettings = (event: Event) => {
      settingsEvents.push((event as CustomEvent).detail);
    };
    window.addEventListener("finanzr:open-settings", onOpenSettings);

    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, {
      global: { stubs: chartStubs },
    });
    await flushPromises();

    // Evolution tab active by default; portfolio-analysis not called yet
    expect(wrapper.get("#ov-tab-evolution").attributes("aria-selected")).toBe(
      "true",
    );
    expect(fetchMock.mock.calls.map(([p]) => p)).toEqual(["/api/overview"]);

    // Click Configure sources inside popover -> opens unified sections -> summary
    await wrapper.get(".ov-sources-trigger").trigger("click");
    await wrapper.get(".ov-sources-config-link").trigger("click");
    expect(settingsEvents).toEqual([{ area: "sections", tab: "summary" }]);

    // Bridge button in CapitalAllocationCard switches to Positions tab
    await wrapper.get(".ca-positions-bridge").trigger("click");
    await vi.dynamicImportSettled();
    await flushPromises();

    expect(wrapper.get("#ov-tab-positions").attributes("aria-selected")).toBe(
      "true",
    );
    expect(
      fetchMock.mock.calls.some(
        ([p]) => p === "/api/portfolio-analysis?scope=overview",
      ),
    ).toBe(true);
    expect(normalizeSpace(wrapper.get(".pf-total").text())).toBe("2700,00 €");

    // Scope toggle appears because both liquid & invested buckets exist
    const scopeButtons = wrapper.findAll(".ov-scope-group button");
    expect(scopeButtons.map((b) => b.text())).toEqual([
      "Todo",
      "Invertido",
      "Liquidez",
    ]);
    await scopeButtons[1].trigger("click");
    expect(normalizeSpace(wrapper.get(".pf-total").text())).toBe("900,00 €");

    window.removeEventListener("finanzr:open-settings", onOpenSettings);
    wrapper.unmount();
  });
});
