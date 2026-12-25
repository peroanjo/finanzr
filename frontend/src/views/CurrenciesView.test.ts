import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { applyLocale, applyReportingCurrency } from "../i18n";
import { useSessionStore } from "../stores/session";
import type {
  FxConvertResult,
  FxExposureResponse,
  FxRateChartResponse,
  FxRateItem,
} from "../types/api";
import CurrenciesView from "./CurrenciesView.vue";

vi.mock("../api/client", () => ({
  api: vi.fn(),
  json: vi.fn((method: string, body: unknown) => ({
    method,
    body: JSON.stringify(body),
  })),
}));

vi.mock("../components/CurrencyRateChart.vue", () => ({
  default: {
    name: "CurrencyRateChart",
    props: [
      "points",
      "fromCurrency",
      "toCurrency",
      "averageRate",
      "averageLabel",
      "changeLabel",
    ],
    template:
      '<div class="mock-fx-chart" :data-pair="`${fromCurrency}/${toCurrency}`" :data-avg="averageRate" />',
  },
}));

const mockedApi = vi.mocked(api);

const sampleRates: FxRateItem[] = [
  {
    id: "rate-eur-usd-old",
    quote_currency: "EUR",
    base_currency: "USD",
    rate_date: "2026-08-13",
    rate: 1.1528,
    source: "yahoo",
    scope: "provider",
  },
  {
    id: "rate-usd-eur-new",
    quote_currency: "USD",
    base_currency: "EUR",
    rate_date: "2026-12-22",
    rate: 0.9341,
    source: "yahoo",
    scope: "provider",
  },
  {
    id: "rate-chf-eur-manual",
    quote_currency: "CHF",
    base_currency: "EUR",
    rate_date: "2026-12-20",
    rate: 1.0725,
    source: "manual",
    scope: "workspace",
  },
];

const sampleExposure: FxExposureResponse = {
  base_currency: "EUR",
  total_value: 10000,
  foreign_value: 2500,
  foreign_share: 0.25,
  currencies: [
    {
      currency: "EUR",
      value: 7500,
      share: 0.75,
      is_base: true,
      impact_5pct: 0,
      position_count: 3,
      sources: [{ source: "savings", value: 7500, count: 3 }],
    },
    {
      currency: "USD",
      value: 2500,
      share: 0.25,
      is_base: false,
      impact_5pct: 125,
      position_count: 2,
      sources: [{ source: "stocks", value: 2500, count: 2 }],
    },
  ],
};

function setupDefaultApi() {
  mockedApi.mockImplementation(async (path: string) => {
    if (path === "/fx-rates") return sampleRates;
    if (path === "/fx-rates/exposure") return sampleExposure;
    if (path.startsWith("/fx-rates/chart")) {
      const params = new URLSearchParams(path.split("?")[1] ?? "");
      const from = params.get("from") ?? "USD";
      const to = params.get("to") ?? "EUR";
      const response: FxRateChartResponse = {
        from_currency: from,
        to_currency: to,
        range: "1y",
        data: [
          { fecha: "2026-01-10", rate: from === "EUR" ? 1.05 : 0.9 },
          { fecha: "2026-06-15", rate: from === "EUR" ? 1.12 : 0.96 },
          { fecha: "2026-12-24", rate: from === "EUR" ? 1.07 : 0.9341 },
        ],
      };
      return response;
    }
    if (path.startsWith("/fx-rates/convert")) {
      const params = new URLSearchParams(path.split("?")[1] ?? "");
      const from = params.get("from") ?? "USD";
      const to = params.get("to") ?? "EUR";
      const amount = Number(params.get("amount") ?? "1000");
      const rate = from === "USD" && to === "EUR" ? 0.9341 : 1.0705;
      const result: FxConvertResult = {
        from_currency: from,
        to_currency: to,
        original_amount: amount,
        converted_amount: amount * rate,
        rate,
        rate_date: params.get("date") ?? "2026-12-25",
        source: "yahoo",
      };
      return result;
    }
    return {};
  });
}

describe("CurrenciesView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setActivePinia(createPinia());
    applyLocale("es-ES", false);
    applyReportingCurrency("EUR");
    setupDefaultApi();
  });

  it("deduplicates inverse pairs into canonical base-oriented quotes and supports inversion", async () => {
    const wrapper = mount(CurrenciesView);
    await flushPromises();

    // EUR/USD and USD/EUR collapse into a single USD/EUR pill + CHF/EUR
    const pairPills = wrapper.findAll(".fx-pair-pill");
    expect(pairPills).toHaveLength(2);
    expect(pairPills[0].text()).toContain("USD/EUR");
    expect(pairPills[1].text()).toContain("CHF/EUR");

    expect(wrapper.get(".mock-fx-chart").attributes("data-pair")).toBe(
      "USD/EUR",
    );

    // Clicking Invert flips Hero & Chart to EUR/USD without changing stored pairs
    await wrapper.get(".fx-invert-btn").trigger("click");
    await flushPromises();
    expect(wrapper.get(".mock-fx-chart").attributes("data-pair")).toBe(
      "EUR/USD",
    );
  });

  it("keeps converter date on today when switching pairs and renders portfolio FX exposure", async () => {
    const wrapper = mount(CurrenciesView);
    await flushPromises();

    const today = new Date().toISOString().slice(0, 10);
    const dateInput = wrapper.get<HTMLInputElement>(
      '.fx-date-field input[type="date"]',
    );
    expect(dateInput.element.value).toBe(today);

    // Switching to CHF/EUR does NOT overwrite the converter date with 2026-12-20
    await wrapper.findAll(".fx-pair-pill")[1].trigger("click");
    await flushPromises();
    expect(dateInput.element.value).toBe(today);

    // Portfolio FX exposure card shows foreign share and ±5% impact
    const text = wrapper.text().replaceAll("\u00a0", " ");
    expect(text).toContain("Exposición por divisa");
    expect(text).toContain("25,00 %");
    expect(text).toContain("125,00 €");
  });

  it("separates manual workspace overrides into their own tab and respects viewer role", async () => {
    const session = useSessionStore();
    session.user = {
      id: "u1",
      email: "viewer@example.com",
      display_name: "Viewer",
      language: "es-ES",
      preferred_language: "es-ES",
      default_language: "es-ES",
      role: "user",
      active_workspace_id: "w1",
      workspaces: [
        {
          id: "w1",
          name: "Shared",
          slug: "shared",
          role: "viewer",
          base_currency: "EUR",
          is_personal: false,
        },
      ],
    };

    const wrapper = mount(CurrenciesView);
    await flushPromises();

    // Viewer cannot see edit/add controls
    expect(wrapper.find(".fx-context-bar .fx-btn-primary").exists()).toBe(
      false,
    );
    expect(wrapper.find(".fx-row-btn").exists()).toBe(false);

    // Switching to Manual overrides tab shows only the workspace override (CHF/EUR)
    const tabs = wrapper.findAll(".fx-tab-btn");
    expect(tabs[1].text()).toContain("1");
    await tabs[1].trigger("click");

    const manualRows = wrapper.findAll(
      ".fx-tabs-bar ~ .fx-table-scroll tbody tr",
    );
    expect(manualRows).toHaveLength(1);
    expect(manualRows[0].text()).toContain("CHF / EUR");
  });
});
