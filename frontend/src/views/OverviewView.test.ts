import { flushPromises, mount, RouterLinkStub } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setWorkspaceContext } from "../api/client";
import type { MonthlyPulseSeries } from "../components/overview/MonthlyPulseChart.vue";
import { applyLocale, registerMessages } from "../i18n";
import { viewMessagesA } from "../i18n/viewMessagesA";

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
      if (path === "/api/real-estate") return okResponse([]);
      throw new Error(`Unexpected path: ${path}`);
    });
  });

  afterEach(() => {
    setWorkspaceContext(null);
  });

  it("renders consolidated net worth, attribution math, allocation ledger, and period recalculation using two GET requests", async () => {
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    await flushPromises();

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls.map(([path]) => path)).toEqual([
      "/api/overview",
      "/api/real-estate",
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
      if (path === "/api/real-estate") return okResponse([]);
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
      if (path === "/api/real-estate") return okResponse([]);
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
    expect(fetchMock).toHaveBeenCalledTimes(2);

    window.dispatchEvent(new CustomEvent("finanzr:summary-sources-updated"));
    await flushPromises();
    expect(refreshCount).toBe(2);
    expect(fetchMock).toHaveBeenCalledTimes(4);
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
      if (path === "/api/real-estate") return okResponse([]);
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

    expect(wrapper.find(".ov-error").exists()).toBe(false);
    expect(normalizeSpace(wrapper.get(".ov-net-worth").text())).toContain(
      "2700,00 €",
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
      if (path === "/api/real-estate") return Promise.resolve(okResponse([]));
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
      if (path === "/api/real-estate") return projectsRequest.promise;
      throw new Error(`Unexpected path: ${path}`);
    });

    setWorkspaceContext("synthetic-private");
    const { default: OverviewView } = await import("./OverviewView.vue");
    const wrapper = mount(OverviewView, { global: { stubs: chartStubs } });
    try {
      expect(signals).toHaveLength(2);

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

      expect(wrapper.find(".ov-loading").exists()).toBe(true);
      expect(wrapper.find(".ov-error").exists()).toBe(false);
      expect(wrapper.text()).not.toContain("9999,00");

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

      expect(wrapper.find(".ov-loading").exists()).toBe(true);
      expect(wrapper.find(".ov-error").exists()).toBe(false);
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
      if (path === "/api/real-estate") return okResponse([]);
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

      expect(wrapper.find(".ov-loading").exists()).toBe(false);
      expect(wrapper.find(".ov-error").exists()).toBe(false);
      expect(normalizeSpace(wrapper.get(".ov-net-worth").text())).toContain(
        "2700,00 €",
      );
      expect(wrapper.find(".ca-maturity").exists()).toBe(false);
    } finally {
      wrapper.unmount();
    }
  });
});
