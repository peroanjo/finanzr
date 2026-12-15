import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { instrumentTicker } from "../domain/instruments";
import ImportStatementDialog from "../components/ImportStatementDialog.vue";
import { applyLocale, applyReportingCurrency, registerMessages } from "../i18n";
import { stocksMessages } from "../i18n/stocksMessages";
import {
  defineImporterCatalogResilienceTests,
  testSavedAssetAccountSwitch,
} from "../test/importerCatalogResilience";
import type { StockInstrument, StockOrder, StockSplit } from "../types/api";
import StocksView from "./StocksView.vue";

registerMessages(stocksMessages);

vi.mock("../api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/client")>()),
  api: vi.fn(),
}));
vi.mock("../components/CryptoCandlestickChart.vue", () => ({
  default: {
    props: [
      "points",
      "operations",
      "averagePrice",
      "operationMarkerShape",
      "densityMode",
    ],
    template:
      '<div data-testid="stock-chart" :data-marker-shape="operationMarkerShape" :data-density-mode="densityMode" :data-first-quantity="operations[0]?.quantity" :data-first-unit-price="operations[0]?.unit_price" :data-first-adjustment="operations[0]?.chartAdjustment?.id">{{ points.length }}-{{ operations.length }}</div>',
  },
}));
vi.mock("../components/FundPerformanceChart.vue", () => ({
  default: {
    props: ["points", "mode"],
    template:
      '<div data-testid="stock-performance-chart">{{ points.length }}-{{ mode }}</div>',
  },
}));
vi.mock("../components/ImportPanel.vue", () => ({
  default: { template: '<div data-testid="stock-import" />' },
}));

const apiMock = vi.mocked(api);
const stockImporter = {
  slug: "trade_republic",
  display_name: "Trade Republic Transactions",
  target: "stock_orders",
  target_label: "Acciones y ETF",
  description: "Importa transacciones.",
  source_instructions: "",
  input_kind: "records",
  accepted_extensions: [".csv"],
  required_fields: [],
  formats: [
    { extension: ".csv", label: "CSV de transacciones", description: "" },
  ],
  fields: [],
  rules: [],
};
const accountOneId = "00000000-0000-0000-0000-000000000001";
const accountTwoId = "00000000-0000-0000-0000-000000000002";
const account = {
  id: accountOneId,
  name: "Trade Republic",
  platform: "Trade Republic",
  type: "",
  currency: "EUR",
  importer_slug: "trade_republic",
  importer_name: "Trade Republic Transactions",
};
const secondAccount = {
  id: accountTwoId,
  name: "Second account",
  platform: "Broker Two",
  type: "",
  currency: "EUR",
  importer_slug: "trade_republic",
  importer_name: "Trade Republic Transactions",
};
const primaryIsin = "US67066G1040";
const secondAccountIsin = "SECOND";
const position = {
  instrument_id: "00000000-0000-0000-0000-000000000603",
  kind: "stock" as const,
  name: "NVIDIA",
  quantity: 1,
  cost: 100,
  current_price: 185,
  current_value: 185,
  unrealized_pnl: 85,
  realized_pnl: 10,
  currency: "EUR",
  base_currency: "EUR",
};
const secondAccountPosition = {
  ...position,
  instrument_id: "00000000-0000-0000-0000-000000000602",
  name: "Second account stock",
  current_value: 275,
  current_price: 275,
  unrealized_pnl: 25,
};
const stockPositions = [
  position,
  ...[170, 160, 150, 140, 130].map((value, index) => ({
    instrument_id: `00000000-0000-0000-0000-0000000006${String(10 + index).padStart(2, "0")}`,
    kind: "stock" as const,
    name: `Test stock ${index}`,
    quantity: 1,
    cost: value - 10,
    current_price: value,
    current_value: value,
    unrealized_pnl: 10,
    realized_pnl: 0,
    currency: "EUR",
    base_currency: "EUR",
  })),
];
const order: StockOrder = {
  id: "stock-1",
  trade_date: "2026-05-02",
  settlement_date: null,
  quantity: 1,
  net_amount: 100,
  fee: 1,
  account_id: accountOneId,
  account_name: "Trade Republic",
  platform: "Trade Republic",
  operation_type: "buy",
  cash_flow_type: "none",
  isin: primaryIsin,
  asset_name: "NVIDIA",
  unit_price: 100,
  is_saveback: true,
  currency: "EUR",
  base_currency: "EUR",
  base_unit_price: 100,
  base_net_amount: 100,
  base_fee: 1,
  fx_rate_to_base: 1,
  fx_rate_date: "2026-05-02",
  fx_source: "identity",
  market: "",
  provider_operation_type: "Compra",
};
const stockOrders = [
  order,
  ...Array.from({ length: 15 }, (_, index) => ({
    ...order,
    id: `stock-${index + 2}`,
    trade_date: `2026-04-${String(index + 1).padStart(2, "0")}`,
    isin: `TEST${index}`,
    asset_name: `Test stock ${index}`,
    is_saveback: false,
  })),
];
const stockSplits: StockSplit[] = [
  {
    id: "split-dashboard",
    instrument_id: position.instrument_id,
    effective_date: "2026-06-01",
    ratio: 3,
    source: "synthetic-test",
  },
];
const closedPosition = {
  instrument_id: "00000000-0000-0000-0000-000000000601",
  kind: "stock" as const,
  name: "Closed stock",
  quantity: 0,
  cost: 100,
  current_price: 120,
  current_value: 0,
  unrealized_pnl: 0,
  realized_pnl: 20,
  currency: "EUR",
  base_currency: "EUR",
};
const closedInstrument: StockInstrument = {
  id: "00000000-0000-0000-0000-000000000601",
  kind: "stock",
  name: closedPosition.name,
  quote_currency: "EUR",
  identifiers: [
    { scheme: "isin", value: "CLOSED", venue: "", is_primary: true },
    { scheme: "yahoo", value: "CLOSED", venue: "", is_primary: true },
  ],
  asset_class: null,
  subtype: null,
  is_active: true,
};
const secondAccountInstrument: StockInstrument = {
  id: "00000000-0000-0000-0000-000000000602",
  kind: "stock",
  name: secondAccountPosition.name,
  quote_currency: "EUR",
  identifiers: [
    {
      scheme: "isin",
      value: secondAccountIsin,
      venue: "",
      is_primary: true,
    },
    { scheme: "yahoo", value: "SECOND", venue: "", is_primary: true },
  ],
  asset_class: null,
  subtype: null,
  is_active: true,
};
const primaryInstrument: StockInstrument = {
  id: position.instrument_id,
  kind: "stock",
  name: position.name,
  quote_currency: "EUR",
  identifiers: [
    { scheme: "isin", value: primaryIsin, venue: "", is_primary: true },
    { scheme: "yahoo", value: "NVDA", venue: "", is_primary: true },
  ],
  asset_class: null,
  subtype: null,
  is_active: true,
};
const performance = {
  range: "1y",
  account_id: "all",
  base_currency: "EUR",
  data: [
    {
      date: "2026-01-01",
      value: 800,
      invested: 800,
      pnl: 0,
      pnl_percent: 0,
    },
    {
      date: "2026-07-01",
      value: 935,
      invested: 800,
      pnl: 135,
      pnl_percent: 16.875,
    },
  ],
};
let positionsOverride: typeof stockPositions | null = null;
let ordersOverride: StockOrder[] | null = null;
let instrumentsOverride: StockInstrument[] | null = null;

describe("StocksView", () => {
  beforeEach(() => {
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
    vi.stubGlobal("localStorage", {
      getItem: vi.fn(() => null),
      setItem: vi.fn(),
      removeItem: vi.fn(),
      clear: vi.fn(),
    });
    applyReportingCurrency("EUR");
    applyLocale("es-ES");
    positionsOverride = null;
    ordersOverride = null;
    instrumentsOverride = null;
    apiMock.mockClear();
    window.history.replaceState({}, "", "/app/acciones");
    apiMock.mockImplementation(async (path, init) => {
      if (path === "/stock-accounts") return [account, secondAccount];
      if (path === "/importers") return [stockImporter];
      if (
        path === "/stock-analysis?ignore_savebacks=true" ||
        path ===
          `/stock-analysis?account_id=${accountOneId}&ignore_savebacks=true`
      )
        return positionsOverride ?? stockPositions;
      if (
        path ===
        `/stock-analysis?account_id=${accountTwoId}&ignore_savebacks=true`
      )
        return [secondAccountPosition];
      if (
        path === "/stock-orders" ||
        path === `/stock-orders?account_id=${accountOneId}`
      )
        return ordersOverride ?? stockOrders;
      if (path === `/stock-orders?account_id=${accountTwoId}`)
        return [
          {
            ...order,
            id: "second-account-1",
            account_id: secondAccount.id,
            account_name: secondAccount.name,
            isin: secondAccountIsin,
            asset_name: secondAccountPosition.name,
          },
        ];
      if (path === "/stocks")
        return (
          instrumentsOverride ?? [
            primaryInstrument,
            closedInstrument,
            secondAccountInstrument,
          ]
        );
      if (path === "/stock-prices")
        return [
          {
            id: "00000000-0000-0000-0000-000000000604",
            instrument_id: "00000000-0000-0000-0000-000000000603",
            quoted_at: "2026-07-21T00:00:00+00:00",
            close: 185,
            currency: "EUR",
            base_close: 185,
            base_currency: "EUR",
            fx_rate_to_base: 1,
            fx_rate_date: "2026-07-21",
            fx_source: "identity",
            source: "yahoo",
          },
        ];
      if (path === "/stock-splits") return stockSplits;
      if (path.startsWith("/stock-chart/00000000-0000-0000-0000-000000000603?"))
        return {
          instrument_id: "00000000-0000-0000-0000-000000000603",
          ticker: "NVDA",
          currency: "EUR",
          base_currency: "EUR",
          range: "1y",
          data: [
            {
              date: "2026-01-01",
              open: 99,
              high: 102,
              low: 98,
              close: 100,
            },
            {
              date: "2026-07-01",
              open: 180,
              high: 188,
              low: 179,
              close: 185,
            },
          ],
        };
      if (path.startsWith("/stock-chart/00000000-0000-0000-0000-000000000601?"))
        return {
          instrument_id: closedInstrument.id,
          ticker: instrumentTicker(closedInstrument),
          currency: "EUR",
          base_currency: "EUR",
          range: "1y",
          data: [
            {
              date: "2026-01-01",
              open: 99,
              high: 102,
              low: 98,
              close: 100,
            },
          ],
        };
      if (path.startsWith("/stock-chart/00000000-0000-0000-0000-000000000602?"))
        return {
          instrument_id: secondAccountInstrument.id,
          ticker: instrumentTicker(secondAccountInstrument),
          currency: "EUR",
          base_currency: "EUR",
          range: "1y",
          data: [
            {
              date: "2026-01-01",
              open: 249,
              high: 252,
              low: 248,
              close: 250,
            },
          ],
        };
      if (
        path === `/stocks/00000000-0000-0000-0000-000000000603` &&
        init?.method === "PUT"
      )
        return {
          id: "00000000-0000-0000-0000-000000000603",
          kind: "stock",
          name: position.name,
          quote_currency: "EUR",
          identifiers: [
            {
              scheme: "isin",
              value: primaryIsin,
              venue: "",
              is_primary: true,
            },
            { scheme: "yahoo", value: "NVDA", venue: "", is_primary: true },
          ],
          asset_class: null,
          subtype: null,
          is_active: true,
        } satisfies StockInstrument;
      if (path === `/stocks/${closedInstrument.id}` && init?.method === "PUT")
        return closedInstrument;
      if (path.startsWith("/investment-performance/stock?")) return performance;
      throw new Error(`Unexpected path: ${path}`);
    });
  });

  it("uses the canonical investment structure and expands one stock row on demand", async () => {
    const wrapper = mount(StocksView);
    await flushPromises();

    expect(wrapper.text()).toContain("Principales activos");
    expect(wrapper.text()).not.toContain("Editar activo");
    expect(
      wrapper.findAll('button[aria-label="Editar activo"]').length,
    ).toBeGreaterThan(0);
    const addAssetButton = wrapper.get('button[aria-label="Añadir activo"]');
    expect(addAssetButton.text()).toContain("Añadir activo");
    expect(addAssetButton.attributes("title")).toBe("Añadir activo");
    expect(addAssetButton.get("svg path").attributes("d")).toBe(
      "M10 4v12M4 10h12",
    );
    expect(wrapper.text()).toContain("KPIs de cartera");
    expect(wrapper.text()).toContain("Evolución de inversiones");
    expect(wrapper.text()).toContain("Movimientos");
    expect(wrapper.find(".position-table-scroll").exists()).toBe(true);
    expect(wrapper.findAll(".fund-asset-row")).toHaveLength(5);
    expect(wrapper.find('[data-testid="stock-chart"]').exists()).toBe(false);
    const firstRow = wrapper.get('[aria-label="Mostrar histórico de NVIDIA"]');
    await firstRow.trigger("click");
    await flushPromises();
    expect(
      apiMock.mock.calls.filter(([path]) =>
        String(path).startsWith(
          "/stock-chart/00000000-0000-0000-0000-000000000603?",
        ),
      ),
    ).toHaveLength(1);
    expect(wrapper.get('[data-testid="stock-chart"]').text()).toBe("2-1");
    expect(
      wrapper
        .get('[data-testid="stock-chart"]')
        .attributes("data-marker-shape"),
    ).toBe("pin");
    expect(wrapper.get(".asset-return-value").text()).toContain("85");
    await wrapper
      .get('[aria-label="Mostrar pérdidas y ganancias"]')
      .trigger("click");
    expect(wrapper.get(".asset-return-value").text()).toContain("P&L");
    expect(wrapper.get(".asset-return-value").text()).toContain("85,00");
    expect(wrapper.find(".cashback-control").exists()).toBe(false);
    expect(wrapper.findComponent(ImportStatementDialog).exists()).toBe(false);
    expect(
      wrapper.get('button[aria-label="Editar movimiento de NVIDIA"]'),
    ).toBeDefined();
    expect(
      wrapper.get('button[aria-label="Eliminar movimiento de NVIDIA"]'),
    ).toBeDefined();
    expect(wrapper.get(".operation-pill small").text()).toBe("Cashback");

    await wrapper
      .get('select[aria-label="Cuenta de acciones"]')
      .setValue(accountOneId);
    await flushPromises();

    expect(apiMock).toHaveBeenCalledWith(
      `/stock-analysis?account_id=${accountOneId}&ignore_savebacks=true`,
    );
    expect(wrapper.get(".cashback-control").text()).toContain(
      "Cashback como beneficio",
    );
    expect(wrapper.findComponent(ImportStatementDialog).exists()).toBe(true);
    expect(apiMock).toHaveBeenCalledWith(
      `/investment-performance/stock?account_id=${accountOneId}&range=1y&ignore_savebacks=true`,
    );
    expect(window.location.search).toBe(`?account=${accountOneId}`);

    const importButton = wrapper
      .findAll(".scope-actions > button")
      .find((button) => button.text() === "Importar extracto");
    expect(importButton).toBeDefined();
    await importButton!.trigger("click");
    expect(
      document.body
        .querySelector(".import-statement-dialog")
        ?.hasAttribute("open"),
    ).toBe(true);
    expect(wrapper.find(".movement-pagination").exists()).toBe(true);
  });

  it("shows the canonical ISIN when a stock has no Yahoo ticker", async () => {
    instrumentsOverride = [
      {
        ...primaryInstrument,
        identifiers: [
          {
            scheme: "isin",
            value: primaryIsin,
            venue: "",
            is_primary: true,
          },
        ],
      },
      closedInstrument,
      secondAccountInstrument,
    ];

    const wrapper = mount(StocksView);
    await flushPromises();

    const row = wrapper
      .get('[aria-label="Mostrar histórico de NVIDIA"]')
      .element.closest("tr");
    expect(row?.querySelectorAll("td")[1]?.textContent).toBe(primaryIsin);
    expect(wrapper.text()).not.toContain(position.instrument_id);
  });

  it("keeps a closed position expanded after editing its asset metadata", async () => {
    positionsOverride = [...stockPositions, closedPosition];
    const wrapper = mount(StocksView);
    await flushPromises();

    const closedRow = wrapper
      .findAll(".fund-position-row")
      .find((row) => row.text().includes("Closed stock"));
    expect(closedRow).toBeDefined();
    await closedRow!.get('button[aria-label="Editar activo"]').trigger("click");
    const editor = wrapper.get(".asset-editor-dialog");
    await editor.get("form").trigger("submit");
    await flushPromises();

    expect(apiMock).toHaveBeenCalledWith(
      `/stocks/${closedInstrument.id}`,
      expect.objectContaining({ method: "PUT" }),
    );
    expect(apiMock).toHaveBeenCalledWith(
      "/stock-chart/00000000-0000-0000-0000-000000000601?range=1y&interval=1wk",
    );
    expect(wrapper.get('[data-testid="stock-chart"]').text()).toBe("1-0");
    expect(wrapper.get(".fund-position-row.active").text()).toContain(
      "Closed stock",
    );
    expect(
      apiMock.mock.calls.filter(([path]) =>
        String(path).startsWith(
          "/stock-chart/00000000-0000-0000-0000-000000000601?",
        ),
      ),
    ).toHaveLength(1);
  });

  it("matches the fund expand and collapse indicators", async () => {
    const wrapper = mount(StocksView);
    await flushPromises();

    const positionsButton = wrapper.get(
      '[aria-controls="stock-positions-content"]',
    );
    const movementsButton = wrapper.get(
      '[aria-controls="stock-movements-content"]',
    );

    expect(positionsButton.get("svg").attributes("data-direction")).toBe("up");
    expect(movementsButton.get("svg").attributes("data-direction")).toBe("up");

    await positionsButton.trigger("click");
    await movementsButton.trigger("click");

    expect(positionsButton.classes()).toContain("collapsed");
    expect(positionsButton.attributes("aria-expanded")).toBe("false");
    expect(positionsButton.get("svg").attributes("data-direction")).toBe(
      "down",
    );
    expect(movementsButton.classes()).toContain("collapsed");
    expect(movementsButton.attributes("aria-expanded")).toBe("false");
    expect(movementsButton.get("svg").attributes("data-direction")).toBe(
      "down",
    );
  });

  it("loads one chart when editing an open position", async () => {
    const wrapper = mount(StocksView);
    await flushPromises();

    const nvidiaRow = wrapper
      .findAll(".fund-position-row")
      .find((row) => row.text().includes("NVIDIA"));
    expect(nvidiaRow).toBeDefined();
    await nvidiaRow!.get('button[aria-label="Editar activo"]').trigger("click");
    await wrapper.get(".asset-editor-dialog form").trigger("submit");
    await flushPromises();

    expect(
      apiMock.mock.calls.filter(([path]) =>
        String(path).startsWith(
          "/stock-chart/00000000-0000-0000-0000-000000000603?",
        ),
      ),
    ).toHaveLength(1);
    expect(wrapper.get('[data-testid="stock-chart"]').text()).toBe("2-1");
  });

  it("applies the workspace split to the selected chart operation", async () => {
    const wrapper = mount(StocksView);
    await flushPromises();

    await wrapper
      .get('[aria-label="Mostrar histórico de NVIDIA"]')
      .trigger("click");
    await flushPromises();

    const chart = wrapper.get('[data-testid="stock-chart"]');
    expect(chart.attributes("data-first-quantity")).toBe("3");
    expect(chart.attributes("data-first-unit-price")).toBe(String(100 / 3));
    expect(chart.attributes("data-first-adjustment")).toBe(
      "stock-splits:split-dashboard",
    );
  });

  it("requests canonical ranges, keeps the candle range when switching rows, and commits custom dates", async () => {
    const wrapper = mount(StocksView);
    await flushPromises();

    const performanceRanges = wrapper.get(
      ".stock-performance-panel .fund-range-control",
    );
    await performanceRanges
      .findAll("button")
      .find((button) => button.text() === "6M")!
      .trigger("click");
    await flushPromises();
    expect(apiMock).toHaveBeenCalledWith(
      "/investment-performance/stock?account_id=all&range=6m&ignore_savebacks=true",
    );

    await wrapper
      .get('[aria-label="Mostrar histórico de NVIDIA"]')
      .trigger("click");
    await flushPromises();
    const detail = wrapper.get(".fund-inline-price-panel");
    await detail
      .findAll(".fund-range-control button")
      .find((button) => button.text() === "2A")!
      .trigger("click");
    await flushPromises();
    expect(apiMock).toHaveBeenCalledWith(
      "/stock-chart/00000000-0000-0000-0000-000000000603?range=2y&interval=1wk",
    );

    await wrapper
      .get('[aria-label="Mostrar histórico de Test stock 0"]')
      .trigger("click");
    await flushPromises();
    expect(wrapper.findAll(".fund-inline-price-panel")).toHaveLength(1);
    expect(
      wrapper
        .get(".fund-inline-price-panel .fund-range-control button.active")
        .text(),
    ).toBe("2A");

    const customPerformance = performanceRanges
      .findAll("button")
      .find((button) => button.text() === "Calendario")!;
    await customPerformance.trigger("click");
    const performanceDialog = wrapper.findAll("dialog.stock-dialog")[0];
    await performanceDialog
      .findAll('input[type="date"]')[0]
      .setValue("2026-01-01");
    await performanceDialog
      .findAll('input[type="date"]')[1]
      .setValue("2026-06-30");
    await performanceDialog.find("form").trigger("submit");
    await flushPromises();
    expect(apiMock).toHaveBeenCalledWith(
      "/investment-performance/stock?account_id=all&start=2026-01-01&end=2026-06-30&ignore_savebacks=true",
    );
  });

  it("uses Auto by default and reloads exact candles for a manual duration", async () => {
    const wrapper = mount(StocksView);
    await flushPromises();
    await wrapper
      .get('[aria-label="Mostrar histórico de NVIDIA"]')
      .trigger("click");
    await flushPromises();

    const interval = wrapper.get(
      '.fund-inline-price-panel select[aria-label="Duración de las velas"]',
    );
    expect((interval.element as HTMLSelectElement).value).toBe("auto");
    expect(apiMock).toHaveBeenCalledWith(
      "/stock-chart/00000000-0000-0000-0000-000000000603?range=1y&interval=1wk",
    );

    await interval.setValue("1d");
    await flushPromises();
    expect(apiMock).toHaveBeenCalledWith(
      "/stock-chart/00000000-0000-0000-0000-000000000603?range=1y&interval=1d",
    );
    expect(
      wrapper
        .get('[data-testid="stock-chart"]')
        .attributes("data-density-mode"),
    ).toBe("manual");
  });

  it("updates translated labels, formats, and accessible names in English", async () => {
    const wrapper = mount(StocksView);
    await flushPromises();

    applyLocale("en");
    await wrapper.vm.$nextTick();

    expect(wrapper.text()).toContain("Top assets");
    expect(wrapper.text()).toContain("Portfolio KPIs");
    expect(wrapper.text()).toContain("Investment journey");
    expect(wrapper.text()).toContain("Transactions");
    expect(wrapper.text()).toContain("Buy");
    expect(wrapper.text()).toContain("€185.00");
    expect(
      wrapper
        .get('select[aria-label="Stock account"]')
        .attributes("aria-label"),
    ).toBe("Stock account");
    expect(wrapper.get(".fund-range-control").attributes("aria-label")).toBe(
      "Time range",
    );
    expect(
      wrapper.get('button[aria-label="Edit NVIDIA transaction"]'),
    ).toBeDefined();
    expect(
      wrapper.get('button[aria-label="Delete NVIDIA transaction"]'),
    ).toBeDefined();
  });

  it("uses the reporting currency and preserves original non-base amounts", async () => {
    applyLocale("en");
    applyReportingCurrency("USD");
    ordersOverride = [
      {
        ...order,
        currency: "GBP",
        base_net_amount: 80,
        base_unit_price: 80,
        base_fee: 0.8,
      },
      ...stockOrders.slice(1),
    ];
    const wrapper = mount(StocksView);
    await flushPromises();

    expect(wrapper.text()).toContain("Prices in USD");
    const movementTable = wrapper.get(".movement-table");
    expect(movementTable.text()).toContain("Original: £100.00");
    expect(movementTable.text()).toContain("Original fee: £1.00");
    expect(movementTable.text()).toContain("$80.00");
  });

  it("preserves movement filters and pagination through a same-account refresh", async () => {
    const wrapper = mount(StocksView);
    await flushPromises();

    const movementType = wrapper.get('select[aria-label="Filtrar por tipo"]');
    await movementType.setValue("in");
    await wrapper
      .get(".movement-pagination button:last-child")
      .trigger("click");
    expect(movementType.element).toHaveProperty("value", "in");
    expect(wrapper.get(".movement-pagination").text()).toContain(
      "Página 2 de 2",
    );

    await wrapper.get(".fund-action-button").trigger("click");
    await flushPromises();

    expect(
      wrapper.get('select[aria-label="Filtrar por tipo"]').element,
    ).toHaveProperty("value", "in");
    expect(wrapper.get(".movement-pagination").text()).toContain(
      "Página 2 de 2",
    );
  });

  it("names local dialogs and exposes account failures as alerts", async () => {
    const wrapper = mount(StocksView);
    await flushPromises();

    for (const id of [
      "stocks-performance-calendar-title",
      "stocks-candle-calendar-title",
      "stocks-movement-calendar-title",
      "stocks-account-dialog-title",
    ]) {
      const dialog = wrapper.get(`dialog[aria-labelledby="${id}"]`);
      expect(dialog.get(`#${id}`).element.tagName).toBe("H2");
    }

    const fallback = apiMock.getMockImplementation()!;
    apiMock.mockImplementation(async (path, init) => {
      if (path === "/stock-accounts" && init?.method === "POST")
        throw new Error("Account service unavailable");
      return fallback(path, init);
    });
    const add = wrapper
      .findAll(".investment-account-bar button")
      .find((button) => button.text().includes("Añadir cuenta"));
    await add!.trigger("click");
    const dialog = wrapper.get(
      'dialog[aria-labelledby="stocks-account-dialog-title"]',
    );
    const [name, provider] = dialog.findAll("input");
    await name.setValue("Example account");
    await provider.setValue("Example broker");
    await dialog.get("select").setValue("none");
    await dialog.get("form").trigger("submit");
    await flushPromises();
    expect(dialog.get('[role="alert"]').text()).toBe(
      "Account service unavailable",
    );
  });

  it("keeps the newest candle range when an older chart response resolves", async () => {
    const wrapper = mount(StocksView);
    await flushPromises();

    let resolveOldChart: (value: unknown) => void = () => undefined;
    const oldChart = new Promise((resolve) => {
      resolveOldChart = resolve;
    });
    const latestChart = {
      instrument_id: "00000000-0000-0000-0000-000000000603",
      ticker: "NVDA",
      currency: "EUR",
      base_currency: "EUR",
      range: "2y",
      data: [
        {
          date: "2026-07-01",
          open: 180,
          high: 188,
          low: 179,
          close: 185,
        },
      ],
    };
    apiMock.mockImplementation(async (path) => {
      if (
        path.startsWith("/stock-chart/00000000-0000-0000-0000-000000000603?") &&
        path.includes("range=6m")
      )
        return oldChart;
      if (
        path.startsWith("/stock-chart/00000000-0000-0000-0000-000000000603?") &&
        path.includes("range=2y")
      )
        return latestChart;
      if (path.startsWith("/stock-chart/00000000-0000-0000-0000-000000000603?"))
        return latestChart;
      throw new Error(`Unexpected path: ${path}`);
    });

    await wrapper
      .get('[aria-label="Mostrar histórico de NVIDIA"]')
      .trigger("click");
    await flushPromises();
    const chartRanges = wrapper.get(
      ".fund-inline-price-panel .fund-range-control",
    );
    await chartRanges
      .findAll("button")
      .find((button) => button.text() === "6M")!
      .trigger("click");
    await chartRanges
      .findAll("button")
      .find((button) => button.text() === "2A")!
      .trigger("click");
    await flushPromises();

    expect(wrapper.get('[data-testid="stock-chart"]').text()).toBe("1-1");
    resolveOldChart({
      ...latestChart,
      range: "6m",
      data: [...latestChart.data, latestChart.data[0]],
    });
    await flushPromises();
    expect(wrapper.get('[data-testid="stock-chart"]').text()).toBe("1-1");
  });

  it("keeps the newest account dashboard when an older account resolves", async () => {
    const wrapper = mount(StocksView);
    await flushPromises();

    let resolveOldPositions: (value: unknown) => void = () => undefined;
    const oldPositions = new Promise((resolve) => {
      resolveOldPositions = resolve;
    });
    let resolveOldSplits: (value: StockSplit[]) => void = () => undefined;
    const oldSplits = new Promise<StockSplit[]>((resolve) => {
      resolveOldSplits = resolve;
    });
    const latestSplits: StockSplit[] = [
      {
        id: "split-current-dashboard",
        instrument_id: secondAccountInstrument.id,
        effective_date: "2026-01-01",
        ratio: 2,
        source: "synthetic-current",
      },
    ];
    let splitRequests = 0;
    const latestPosition = {
      ...secondAccountPosition,
      name: "Second account current",
    };
    apiMock.mockImplementation(async (path) => {
      if (path === "/stock-accounts") return [account, secondAccount];
      if (path === "/importers") return [stockImporter];
      if (
        path ===
        `/stock-analysis?account_id=${accountOneId}&ignore_savebacks=true`
      )
        return oldPositions;
      if (
        path ===
        `/stock-analysis?account_id=${accountTwoId}&ignore_savebacks=true`
      )
        return [latestPosition];
      if (path === `/stock-orders?account_id=${accountOneId}`)
        return stockOrders;
      if (path === `/stock-orders?account_id=${accountTwoId}`) return [];
      if (path === "/stocks")
        return [
          {
            id: "00000000-0000-0000-0000-000000000603",
            kind: "stock",
            name: position.name,
            quote_currency: "EUR",
            identifiers: [
              {
                scheme: "isin",
                value: primaryIsin,
                venue: "",
                is_primary: true,
              },
              { scheme: "yahoo", value: "NVDA", venue: "", is_primary: true },
            ],
            asset_class: null,
            subtype: null,
            is_active: true,
          },
          secondAccountInstrument,
        ];
      if (path === "/stock-prices") return [];
      if (path === "/stock-splits")
        return ++splitRequests === 1 ? oldSplits : latestSplits;
      if (path.startsWith("/investment-performance/stock?")) {
        return {
          ...performance,
          account_id: new URLSearchParams(path.split("?")[1]).get("account_id"),
        };
      }
      throw new Error(`Unexpected path: ${path}`);
    });

    const accountSelect = wrapper.get(
      'select[aria-label="Cuenta de acciones"]',
    );
    const selectElement = accountSelect.element as HTMLSelectElement;
    selectElement.value = accountOneId;
    selectElement.dispatchEvent(new Event("change", { bubbles: true }));
    await Promise.resolve();
    await Promise.resolve();
    selectElement.value = accountTwoId;
    selectElement.dispatchEvent(new Event("change", { bubbles: true }));
    await flushPromises();

    expect(window.location.search).toBe(`?account=${accountTwoId}`);
    expect(splitRequests).toBe(2);
    expect(wrapper.text()).toContain("Second account current");
    expect(wrapper.text()).not.toContain("Stale account one");
    expect((wrapper.vm as unknown as { splits: StockSplit[] }).splits).toEqual(
      latestSplits,
    );

    resolveOldPositions([{ ...position, name: "Stale account one" }]);
    resolveOldSplits([
      {
        ...latestSplits[0],
        id: "split-stale-dashboard",
        source: "synthetic-stale",
      },
    ]);
    await flushPromises();
    expect(wrapper.text()).toContain("Second account current");
    expect(wrapper.text()).not.toContain("Stale account one");
    expect((wrapper.vm as unknown as { splits: StockSplit[] }).splits).toEqual(
      latestSplits,
    );
  });

  it("keeps the latest performance response when an older range fails", async () => {
    const wrapper = mount(StocksView);
    await flushPromises();

    let rejectOldPerformance: (reason?: unknown) => void = () => undefined;
    const oldPerformance = new Promise<typeof performance>(
      (_resolve, reject) => {
        rejectOldPerformance = reject;
      },
    );
    const latestPerformance = { ...performance, range: "2y", data: [] };
    apiMock.mockImplementation(async (path) => {
      if (
        path.startsWith("/investment-performance/stock?") &&
        path.includes("range=6m")
      )
        return oldPerformance;
      if (
        path.startsWith("/investment-performance/stock?") &&
        path.includes("range=2y")
      )
        return latestPerformance;
      if (path.startsWith("/investment-performance/stock?")) return performance;
      throw new Error(`Unexpected path: ${path}`);
    });

    const performanceRanges = wrapper.get(
      ".stock-performance-panel .fund-range-control",
    );
    await performanceRanges
      .findAll("button")
      .find((button) => button.text() === "6M")!
      .trigger("click");
    await performanceRanges
      .findAll("button")
      .find((button) => button.text() === "2A")!
      .trigger("click");
    await flushPromises();

    expect(wrapper.get(".fund-chart-state").text()).toContain(
      "Histórico insuficiente",
    );
    rejectOldPerformance(new Error("Old performance failed"));
    await flushPromises();
    expect(wrapper.get(".fund-chart-state").text()).toContain(
      "Histórico insuficiente",
    );
    expect(wrapper.text()).not.toContain("Rendimiento no disponible");
  });

  testSavedAssetAccountSwitch(StocksView, apiMock, accountOneId);
  defineImporterCatalogResilienceTests({
    view: StocksView,
    apiMock,
    basePath: "/app/acciones",
    accountOneId,
    accountTwoId,
    secondAccountName: secondAccount.name,
    importer: stockImporter,
    importEndpointFor: (accountId) => `/account-imports/stocks/${accountId}`,
    primaryPositionName: position.name,
    accountOneOnlyPositionName: position.name,
    expectedPositionCount: stockPositions.length,
    secondAccountPositionName: secondAccountPosition.name,
    expectedSecondAccountPositionCount: 1,
    movementTypeSelector: 'select[aria-label="Filtrar por tipo"]',
    movementFilterValue: "in",
    expectedFilteredMovementCount: 15,
    accountDialogSelector:
      'dialog[aria-labelledby="stocks-account-dialog-title"]',
  });
});
