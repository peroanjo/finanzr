import {
  enableAutoUnmount,
  flushPromises,
  mount,
  type VueWrapper,
} from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import InvestmentAccountBar from "../components/investments/InvestmentAccountBar.vue";
import InvestmentHeroCard from "../components/investments/InvestmentHeroCard.vue";
import InvestmentAllocationStrip from "../components/investments/InvestmentAllocationStrip.vue";
import { applyLocale } from "../i18n";
import { useSessionStore } from "../stores/session";
import type {
  InstrumentKind,
  TradedAccount,
  TradedAnalysisResponse,
  TradedChartResponse,
  TradedInstrument,
  TradedPosition,
  TradedPrice,
  TradedSectionConfig,
  TradedSectionImporter,
  TradedTransaction,
  WorkspaceSection,
} from "../types/api";
import TradedPortfolioSection from "./TradedPortfolioSection.vue";

vi.mock("../api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/client")>()),
  api: vi.fn(),
}));
const apiMock = vi.mocked(api);
enableAutoUnmount(afterEach);

function section(
  id = "portfolio",
  config: Partial<TradedSectionConfig> = {},
): Extract<WorkspaceSection, { engine: "traded_portfolio" }> {
  return {
    id,
    workspace_id: "workspace",
    name: `Synthetic ${id}`,
    slug: id,
    template_key: "",
    icon: "",
    color: "",
    sort_order: 0,
    engine: "traded_portfolio",
    patrimony_bucket: "invested",
    include_in_net_worth: true,
    include_in_portfolio: true,
    archived_at: null,
    owned_resource_count: 0,
    incoming_share_count: 0,
    config: {
      terminology_preset: "mixed",
      allowed_instrument_kinds: ["fund", "stock", "etf", "crypto"],
      enable_transfers: true,
      enable_splits: true,
      enable_savebacks: true,
      enable_candlesticks: true,
      ...config,
    },
  };
}

function account(
  id = "primary",
  overrides: Partial<TradedAccount> = {},
): TradedAccount {
  return {
    id,
    section_id: "portfolio",
    name: `Synthetic ${id}`,
    platform: "Synthetic custodian",
    subtype: "",
    currency: "EUR",
    tracking_mode: "traded",
    workspace_id: "workspace",
    workspace_name: "Synthetic owner",
    is_shared: false,
    can_edit: true,
    can_delete: true,
    importer_slug: "",
    ...overrides,
  };
}

function instrument(kind: InstrumentKind): TradedInstrument {
  return {
    id: kind,
    kind,
    name: `Synthetic ${kind}`,
    quote_currency: "EUR",
    identifiers: [],
    ticker: "SYN",
    isin: kind === "crypto" ? "" : `SYNTHETIC-${kind}`,
    symbol: kind === "crypto" ? "SYN" : "",
    provider: null,
    is_active: true,
    asset_class: null,
    subtype: null,
  };
}

function position(item: TradedInstrument): TradedPosition {
  return {
    instrument_id: item.id,
    instrument_kind: item.kind,
    name: item.name,
    identifier: item.isin || item.symbol,
    ticker: item.ticker,
    quantity: 2,
    cost: 100,
    average_price: 50,
    current_price: 60,
    current_value: 120,
    unrealized_pnl: 20,
    realized_pnl: 5,
    return_percent: 0.2,
    currency: "EUR",
    quote_currency: "EUR",
    base_currency: "EUR",
    asset_class: null,
    subtype: null,
  };
}

function trade(item: TradedInstrument, owner = account()): TradedTransaction {
  return {
    id: `trade-${item.id}`,
    account_id: owner.id,
    account_name: owner.name,
    platform: owner.platform,
    asset_name: item.name,
    instrument_id: item.id,
    instrument_kind: item.kind,
    isin: item.isin,
    symbol: item.symbol,
    trade_date: "2025-01-02",
    settlement_date: null,
    operation_type: "buy",
    cash_flow_type: "contribution",
    quantity: "0.123456789012345678",
    unit_price: 50,
    net_amount: 6,
    fee: 0,
    currency: "EUR",
    base_currency: "EUR",
    base_unit_price: 50,
    base_net_amount: 6,
    base_fee: 0,
    fx_rate_to_base: 1,
    fx_rate_date: "2025-01-02",
    fx_source: "synthetic",
    market: "",
    provider_operation_type: "",
  };
}

const importer: TradedSectionImporter = {
  slug: "synthetic",
  display_name: "Synthetic CSV importer",
  target: "fund_orders",
  target_label: "Funds",
  input_kind: "text",
  accepted_extensions: [".csv"],
  required_fields: [],
  formats: [],
  fields: [],
  rules: [],
  source_instructions: "",
  description: "",
};

const assets = ["fund", "stock", "etf", "crypto"].map((kind) =>
  instrument(kind as InstrumentKind),
);

function mockPortfolio(
  current: WorkspaceSection,
  options: {
    accounts?: TradedAccount[];
    instruments?: TradedInstrument[];
    transactions?: TradedTransaction[];
    prices?: TradedPrice[];
    importers?: TradedSectionImporter[];
    analysis?: TradedAnalysisResponse;
    splitsError?: Error;
    chartData?: TradedChartResponse["data"];
  } = {},
) {
  const available =
    options.instruments ??
    assets.filter(
      (item) =>
        current.engine === "traded_portfolio" &&
        current.config.allowed_instrument_kinds.includes(item.kind),
    );
  apiMock.mockImplementation(async (path, init) => {
    if (init?.method) {
      if (path.endsWith("/prices/fetch"))
        return {
          results: [
            { instrument_id: "fund", error: null },
            { instrument_id: "etf", error: "Synthetic quote failure" },
          ],
        };
      if (path.includes("/imports/"))
        return { imported: 2, skipped: 0, total: 2 };
      return { id: "created" };
    }
    const route = path.split("?")[0].split("/")[3];
    switch (route) {
      case "accounts":
        return options.accounts ?? [account()];
      case "instruments":
        return available;
      case "transactions":
        return options.transactions ?? available.map((item) => trade(item));
      case "prices":
        return options.prices ?? [];
      case "splits":
        if (options.splitsError) throw options.splitsError;
        return [
          {
            id: "split-etf",
            instrument_id: "etf",
            effective_date: "2025-02-01",
            ratio: 2,
            source: "manual",
          },
        ];
      case "importers":
        return options.importers ?? [];
      case "analysis":
        return options.analysis ?? analysisFor(available);
      case "performance":
        return {
          range: "1y",
          account_id: "all",
          base_currency: "EUR",
          data: [
            {
              date: "2025-01-02",
              value: 100,
              invested: 100,
              pnl: 0,
              pnl_percent: 0,
            },
            {
              date: "2025-02-02",
              value: 120,
              invested: 100,
              pnl: 20,
              pnl_percent: 20,
            },
          ],
        };
      case "chart":
        return {
          instrument_id: path.split("?")[0].split("/").at(-1),
          ticker: "SYN",
          currency: "EUR",
          base_currency: "EUR",
          range: "1y",
          data: options.chartData ?? [
            { date: "2025-02-02", open: 55, high: 62, low: 54, close: 60 },
          ],
        };
      default:
        throw new Error(`Unexpected request: ${path}`);
    }
  });
}

function analysisFor(items: TradedInstrument[]): TradedAnalysisResponse {
  return {
    positions: items.map(position),
    realized_pnl: items.length * 5,
    realized_pnl_by_kind: { fund: 5, stock: 5, etf: 5, crypto: 5 },
    base_currency: "EUR",
    allowed_instrument_kinds: items.map((item) => item.kind),
  };
}

function mountSection(
  current: WorkspaceSection,
  readOnly = false,
  teleport = false,
) {
  return mount(TradedPortfolioSection, {
    props: { section: current, readOnly },
    global: {
      stubs: {
        Teleport: !teleport,
        FundPerformanceChart: {
          props: ["points"],
          template: '<div data-chart="performance">{{ points.length }}</div>',
        },
        FundPriceChart: {
          props: ["points"],
          template: '<div data-chart="line">{{ points[0]?.price }}</div>',
        },
        CryptoCandlestickChart: {
          props: ["operations"],
          template:
            '<div data-chart="candles">{{ operations[0]?.quantity }}</div>',
        },
      },
    },
  });
}

function matchingButton(wrapper: VueWrapper, label: string) {
  return wrapper
    .findAll("button")
    .find(
      (item) =>
        !item.element.closest("dialog:not([open])") &&
        (item.text() === label || item.attributes("aria-label") === label),
    );
}

function button(wrapper: VueWrapper, label: string) {
  const result = matchingButton(wrapper, label);
  if (!result) throw new Error(`Missing button: ${label}`);
  return result;
}

function hasButton(wrapper: VueWrapper, label: string) {
  return Boolean(matchingButton(wrapper, label));
}

function accountPill(wrapper: VueWrapper, name: string) {
  const pill = wrapper
    .findAll(".inv-account-pill")
    .find((item) => item.text().startsWith(name));
  if (!pill) throw new Error(`Missing account pill: ${name}`);
  return pill;
}

function expectMutation(
  path: string,
  method: string,
  payload?: Record<string, unknown>,
) {
  const request = apiMock.mock.calls.find(
    ([url, options]) =>
      url === `/sections/portfolio/${path}` && options?.method === method,
  );
  expect(request, `missing ${method} ${path}`).toBeDefined();
  if (payload)
    expect(JSON.parse(String(request?.[1]?.body))).toEqual(
      expect.objectContaining(payload),
    );
  return request?.[1];
}

async function submitDialog(wrapper: VueWrapper) {
  await wrapper.get("dialog[open] form").trigger("submit");
  await flushPromises();
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((settle) => {
    resolve = settle;
  });
  return { promise, resolve };
}

beforeEach(() => {
  setActivePinia(createPinia());
  applyLocale("en", false);
  apiMock.mockReset();
  HTMLDialogElement.prototype.showModal = vi.fn(function (
    this: HTMLDialogElement,
  ) {
    this.setAttribute("open", "");
  });
  HTMLDialogElement.prototype.close = vi.fn(function (this: HTMLDialogElement) {
    this.removeAttribute("open");
  });
});

afterEach(() => {
  applyLocale("es-ES", false);
  vi.restoreAllMocks();
});

describe("TradedPortfolioSection", () => {
  it.each([
    {
      kind: "fund",
      preset: "funds",
      assetCol: "Fund",
      qtyCol: "Units",
      add: "Add fund",
    },
    {
      kind: "stock",
      preset: "stocks",
      assetCol: "Stock",
      qtyCol: "Shares",
      add: "Add stock",
    },
    {
      kind: "etf",
      preset: "etfs",
      assetCol: "ETF",
      qtyCol: "Shares",
      add: "Add ETF",
    },
    {
      kind: "crypto",
      preset: "crypto",
      assetCol: "Crypto asset",
      qtyCol: "Quantity",
      add: "Add crypto asset",
    },
  ] as const)(
    "uses $preset terminology for single-kind sections",
    async ({ kind, preset, assetCol, qtyCol, add }) => {
      const current = section("portfolio", {
        terminology_preset: preset,
        allowed_instrument_kinds: [kind],
      });
      mockPortfolio(current);
      const wrapper = mountSection(current);
      await flushPromises();
      expect(hasButton(wrapper, "Positions")).toBe(true);
      expect(hasButton(wrapper, "Catalog")).toBe(false);
      expect(hasButton(wrapper, add)).toBe(true);
      expect(wrapper.find(".inv-inactive").exists()).toBe(false);
      expect(
        wrapper
          .findAll("table.inv-ledger thead th")
          .map((th) => th.text().replace(/[↓↑]/g, "").trim()),
      ).toEqual([assetCol, qtyCol, "Price", "Cost", "Value", "Result"]);
      expect(wrapper.find(".traded-kind-filters").exists()).toBe(false);
      expect(wrapper.find(".traded-kind-breakdown").exists()).toBe(false);
      expect(wrapper.find(".traded-kind").exists()).toBe(false);
      expect(wrapper.get('[data-chart="performance"]').text()).toBe("2");
      expect(apiMock.mock.calls.some(([url]) => url.endsWith("/splits"))).toBe(
        kind === "stock" || kind === "etf",
      );
    },
  );

  it("hides redundant kind chrome when a stocks/etfs section holds only one kind", async () => {
    const current = section("stocks", {
      terminology_preset: "stocks",
      allowed_instrument_kinds: ["stock", "etf"],
    });
    mockPortfolio(current, { instruments: [instrument("stock")] });
    const wrapper = mountSection(current);
    await flushPromises();
    expect(wrapper.find(".traded-kind-filters").exists()).toBe(false);
    expect(wrapper.find(".traded-kind-breakdown").exists()).toBe(false);
    expect(wrapper.find(".traded-kind").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("1 of 1 open positions have prices");
  });

  it("restores the investment shell and opens a prefetched chart inline in the ledger", async () => {
    const current = section();
    mockPortfolio(current);
    const wrapper = mountSection(current);

    expect(wrapper.find(".inv-skeleton-ledger").exists()).toBe(true);
    await flushPromises();

    const accountBar = wrapper.getComponent(InvestmentAccountBar);
    expect(accountBar.text()).toContain("Synthetic primary");
    expect(accountBar.find(".inv-workspace-tag").exists()).toBe(false);
    expect(
      wrapper.getComponent(InvestmentHeroCard).find(".inv-hero-top").exists(),
    ).toBe(true);
    expect(
      wrapper
        .getComponent(InvestmentAllocationStrip)
        .findAll(".fund-position-allocation-segment"),
    ).toHaveLength(4);
    expect(button(wrapper, "Positions").get(".inv-tab-count").text()).toBe("4");
    expect(button(wrapper, "Movements").get(".inv-tab-count").text()).toBe("4");

    const disclosure = button(wrapper, "Synthetic fund");
    const row = disclosure.element.closest("tr");
    expect(disclosure.attributes("aria-expanded")).toBe("false");
    await disclosure.trigger("focus");
    await flushPromises();
    expect(apiMock).toHaveBeenCalledWith(
      "/sections/portfolio/chart/fund?range=1y&interval=1d",
    );
    expect(wrapper.find("tr.inv-detail-row").exists()).toBe(false);

    await disclosure.trigger("click");
    await flushPromises();
    const detail = wrapper.get(".inv-ledger tr.inv-detail-row");
    expect(detail.element.previousElementSibling).toBe(row);
    expect(detail.find('[data-chart="line"]').exists()).toBe(true);
    expect(detail.text()).toContain("Recent operations");
    expect(detail.text()).toContain("Set manual price");
    expect(
      apiMock.mock.calls.filter(([url]) => url.includes("/chart/fund")),
    ).toHaveLength(1);
    expect(disclosure.attributes("aria-expanded")).toBe("true");
    await disclosure.trigger("click");
    expect(wrapper.find("tr.inv-detail-row").exists()).toBe(false);
  });

  it("teleports the movement action and uses the selected account's allowed importer", async () => {
    const current = section();
    const importAccount = account("broker", {
      importer_slug: importer.slug,
      allowed_importer_slugs: [importer.slug],
    });
    const blockedAccount = account("blocked", {
      importer_slug: importer.slug,
      allowed_importer_slugs: [],
    });
    mockPortfolio(current, {
      accounts: [importAccount, blockedAccount],
      importers: [importer],
    });
    const topbar = document.createElement("div");
    topbar.id = "app-topbar-page-actions";
    document.body.append(topbar);
    const wrapper = mountSection(current, false, true);
    try {
      await flushPromises();
      expect(wrapper.find(".inv-topbar-action").exists()).toBe(false);
      const addMovement =
        topbar.querySelector<HTMLButtonElement>(".inv-topbar-action")!;
      expect(addMovement.textContent).toContain("+ Add movement");
      addMovement.click();
      await wrapper.vm.$nextTick();
      expect(wrapper.find("dialog[open]").exists()).toBe(true);
      await button(wrapper, "Cancel").trigger("click");

      await accountPill(wrapper, blockedAccount.name).trigger("click");
      expect(hasButton(wrapper, "Import statement")).toBe(false);
      await accountPill(wrapper, importAccount.name).trigger("click");
      expect(
        accountPill(wrapper, importAccount.name).attributes("aria-pressed"),
      ).toBe("true");
      expect(hasButton(wrapper, "Edit account")).toBe(true);
      await button(wrapper, "Import statement").trigger("click");
      await flushPromises();
      expect(document.querySelector("dialog[open]")?.textContent).toContain(
        importAccount.name,
      );
    } finally {
      wrapper.unmount();
      topbar.remove();
    }
  });

  it("applies custom ranges through the section API for performance and the inline candle chart", async () => {
    const current = section();
    mockPortfolio(current);
    const wrapper = mountSection(current);
    await flushPromises();

    async function applyRange() {
      const dialog = wrapper.get("dialog[open]");
      const dates = dialog.findAll('input[type="date"]');
      await dates[0].setValue("2025-01-01");
      await dates[1].setValue("2025-01-05");
      await submitDialog(wrapper);
    }

    await button(wrapper, "Custom").trigger("click");
    await applyRange();
    expect(apiMock).toHaveBeenCalledWith(
      "/sections/portfolio/performance?account_id=all&range=custom&start=2025-01-01&end=2025-01-05",
    );

    await button(wrapper, "Synthetic etf").trigger("click");
    await flushPromises();
    const customChart = wrapper
      .get(".inv-detail-row [aria-label='Price history period']")
      .findAll("button")
      .at(-1)!;
    await customChart.trigger("click");
    await applyRange();
    expect(apiMock).toHaveBeenCalledWith(
      "/sections/portfolio/chart/etf?range=custom&start=2025-01-01&end=2025-01-05&interval=15m",
    );
    expect(customChart.attributes("aria-pressed")).toBe("true");
  });

  it("discards a chart response after switching to a different section", async () => {
    const first = section("first");
    const second = section("second");
    const lateChart = deferred<TradedChartResponse>();
    mockPortfolio(second, { chartData: [{ date: "2025-02-02", close: 60 }] });
    const baseImpl = apiMock.getMockImplementation()!;
    apiMock.mockImplementation((path, init) => {
      if (path === "/sections/first/chart/fund?range=1y&interval=1d")
        return lateChart.promise;
      return baseImpl(
        path.replace("/sections/first/", "/sections/second/"),
        init,
      );
    });

    const wrapper = mountSection(first);
    await flushPromises();
    await button(wrapper, "Synthetic fund").trigger("click");
    expect(apiMock).toHaveBeenCalledWith(
      "/sections/first/chart/fund?range=1y&interval=1d",
    );
    await wrapper.setProps({ section: second });
    await flushPromises();
    expect(wrapper.find(".inv-detail-row").exists()).toBe(false);

    await button(wrapper, "Synthetic fund").trigger("click");
    await flushPromises();
    const chart = wrapper.get('.inv-detail-row [data-chart="line"]');
    expect(chart.text()).toBe("60");

    lateChart.resolve({
      instrument_id: "fund",
      ticker: "SYN",
      currency: "EUR",
      base_currency: "EUR",
      range: "1y",
      data: [{ date: "2025-02-02", close: 42 }],
    });
    await flushPromises();
    expect(chart.text()).toBe("60");
  });

  it("searches and filters the redesigned movements ledger", async () => {
    const current = section();
    mockPortfolio(current);
    const wrapper = mountSection(current);
    await flushPromises();
    await button(wrapper, "Movements").trigger("click");
    expect(
      wrapper.findAll(".inv-mov-table thead th").map((th) => th.text().trim()),
    ).toEqual([
      "Date",
      "Operation",
      "Asset / account",
      "Qty × price",
      "Net amount",
      "",
    ]);
    expect(wrapper.findAll(".inv-mov-table tbody tr")).toHaveLength(4);
    await wrapper.get('input[type="search"]').setValue("CRYPTO");
    expect(wrapper.findAll(".inv-mov-table tbody tr")).toHaveLength(1);
    expect(wrapper.get("tbody").text()).toContain("Synthetic crypto");
    await wrapper.get('[aria-label="Filter by operation"]').setValue("sell");
    expect(wrapper.find(".inv-mov-table").exists()).toBe(false);
    expect(wrapper.text()).toContain("No movements match this selection.");
  });

  it("filters mixed positions, inactive assets and movements while retaining the combined chart", async () => {
    const current = section();
    mockPortfolio(current);
    const wrapper = mountSection(current);
    await flushPromises();
    expect(wrapper.findAll("tbody .traded-kind")).toHaveLength(4);
    await button(wrapper, "ETF").trigger("click");
    expect(
      wrapper.findAll("tbody .traded-kind").map((item) => item.text()),
    ).toEqual(["ETF"]);
    expect(wrapper.get('[data-chart="performance"]').text()).toBe("2");

    await button(wrapper, "Synthetic etf").trigger("click");
    await flushPromises();
    expect(wrapper.find('[data-chart="candles"]').exists()).toBe(true);
    await wrapper.get('select[name="candle-interval"]').setValue("1d");
    await flushPromises();
    expect(apiMock).toHaveBeenCalledWith(
      "/sections/portfolio/chart/etf?range=1y&interval=1d",
    );

    await button(wrapper, "Movements").trigger("click");
    expect(
      wrapper.findAll("tbody .traded-kind").map((item) => item.text()),
    ).toEqual(["ETF"]);
    expect(wrapper.text()).not.toContain("Synthetic fund");
  });

  it("localizes preset terminology and mixed asset controls in Spanish", async () => {
    applyLocale("es-ES", false);
    const current = section();
    mockPortfolio(current);
    const wrapper = mountSection(current);
    await flushPromises();
    expect(
      wrapper.get('[aria-label="Filtrar por tipo de activo"]').text(),
    ).toContain("Todos los activos");
    expect(
      wrapper.find('[aria-label="Evolución de la cartera"]').exists(),
    ).toBe(true);
    expect(hasButton(wrapper, "Añadir instrumento")).toBe(true);
  });

  it("reloads analysis and combined performance for the selected account and persistent saveback config", async () => {
    const current = section("portfolio", {
      enable_savebacks: true,
      exclude_savebacks: false,
    });
    mockPortfolio(current, { accounts: [account(), account("secondary")] });
    const wrapper = mountSection(current);
    await flushPromises();
    expect(wrapper.find('[name="ignore-savebacks"]').exists()).toBe(false);
    await accountPill(wrapper, "Synthetic secondary").trigger("click");
    await wrapper.setProps({
      section: {
        ...current,
        config: { ...current.config, exclude_savebacks: true },
      },
    });
    await flushPromises();
    expect(apiMock).toHaveBeenCalledWith(
      "/sections/portfolio/analysis?account_id=secondary&ignore_savebacks=true",
    );
    expect(apiMock).toHaveBeenCalledWith(
      "/sections/portfolio/performance?account_id=secondary&ignore_savebacks=true&range=1y",
    );
  });

  it("discards stale collection and analysis responses after switching section id", async () => {
    const first = section("first");
    const second = section("second");
    const third = section("third");
    const oldAccounts = deferred<TradedAccount[]>();
    const oldAnalysis = deferred<TradedAnalysisResponse>();
    mockPortfolio(third, {
      accounts: [account("current")],
      instruments: [instrument("crypto")],
    });
    const response = apiMock.getMockImplementation()!;
    apiMock.mockImplementation((path, init) => {
      if (path === "/sections/first/accounts") return oldAccounts.promise;
      if (path === "/sections/second/analysis?account_id=all")
        return oldAnalysis.promise;
      return response(path, init);
    });

    const wrapper = mountSection(first);
    await wrapper.setProps({ section: second });
    await flushPromises();
    expect(apiMock).toHaveBeenCalledWith(
      "/sections/second/analysis?account_id=all",
    );
    await wrapper.setProps({ section: third });
    await flushPromises();
    oldAccounts.resolve([account("stale")]);
    oldAnalysis.resolve(analysisFor([instrument("fund")]));
    await flushPromises();
    expect(wrapper.get("h1").text()).toBe("Synthetic third");
    expect(wrapper.get("tbody").text()).toContain("Synthetic crypto");
    expect(wrapper.text()).not.toContain("Synthetic fund");
    expect(wrapper.get(".investment-account-bar").text()).toContain(
      "Synthetic current",
    );
    expect(wrapper.text()).not.toContain("Synthetic stale");
    expect(apiMock).not.toHaveBeenCalledWith(
      "/sections/first/analysis?account_id=all",
    );
  });

  it("creates, edits and deletes accounts and uses only the section importer catalog for uploads", async () => {
    const current = section();
    mockPortfolio(current, {
      accounts: [
        account("primary", { importer_slug: importer.slug }),
        account("manual"),
      ],
      importers: [importer],
    });
    const wrapper = mountSection(current);
    await flushPromises();
    expect(hasButton(wrapper, "Accounts")).toBe(false);
    await button(wrapper, "Add account").trigger("click");
    const editor = wrapper.get("dialog[open]");
    expect(
      editor
        .get('select[name="importer_slug"]')
        .findAll("option")
        .map((item) => item.text()),
    ).toEqual(["Manual entry", importer.display_name]);
    await editor.get('input[name="name"]').setValue("Synthetic new");
    await editor.get('select[name="importer_slug"]').setValue(importer.slug);
    await submitDialog(wrapper);
    expectMutation("accounts", "POST", {
      name: "Synthetic new",
      importer_slug: importer.slug,
    });

    await accountPill(wrapper, "Synthetic manual").trigger("click");
    expect(hasButton(wrapper, "Import statement")).toBe(false);
    await accountPill(wrapper, "Synthetic primary").trigger("click");
    await button(wrapper, "Edit account").trigger("click");
    await wrapper
      .get('dialog[open] input[name="name"]')
      .setValue("Synthetic edited");
    await submitDialog(wrapper);
    const patch = expectMutation("accounts/primary", "PATCH", {
      name: "Synthetic edited",
    });
    expect(JSON.parse(String(patch?.body))).not.toHaveProperty("importer_slug");

    await button(wrapper, "Import statement").trigger("click");
    const input = wrapper.get<HTMLInputElement>(
      'dialog[open] input[type="file"]',
    );
    expect(input.attributes("accept")).toBe(".csv");
    const file = new File(["synthetic"], "synthetic.csv", { type: "text/csv" });
    Object.defineProperty(input.element, "files", { value: [file] });
    await input.trigger("change");
    await submitDialog(wrapper);
    const upload = expectMutation("imports/primary", "POST");
    expect(upload?.body).toBeInstanceOf(FormData);
    expect((upload?.body as FormData).get("file")).toBe(file);
    expect((upload?.body as FormData).has("account_id")).toBe(false);
    expect(wrapper.get('dialog[open] [role="status"]').text()).toContain("2");
    await button(wrapper, "Close import dialog").trigger("click");

    await button(wrapper, "Edit account").trigger("click");
    await button(wrapper, "Delete account").trigger("click");
    await submitDialog(wrapper);
    expectMutation("accounts/primary", "DELETE");
  });

  it("creates and edits allowed kinds and deletes an unused instrument by UUID", async () => {
    const current = section("portfolio", {
      allowed_instrument_kinds: ["fund", "etf"],
    });
    mockPortfolio(current, {
      transactions: [],
      analysis: {
        positions: [],
        realized_pnl: 0,
        realized_pnl_by_kind: {},
        base_currency: "EUR",
        allowed_instrument_kinds: ["fund", "etf"],
      },
    });
    const wrapper = mountSection(current);
    await flushPromises();
    expect(wrapper.get(".inv-inactive").attributes("open")).toBeDefined();
    expect(wrapper.get(".inv-inactive").text()).toContain("No movements");

    await button(wrapper, "Add instrument").trigger("click");
    const editor = wrapper.get("dialog[open]");
    expect(
      editor
        .get('select[name="kind"]')
        .findAll("option")
        .map((item) => item.attributes("value")),
    ).toEqual(["fund", "etf"]);
    await editor.get('select[name="kind"]').setValue("etf");
    await editor.get('input[name="name"]').setValue("Synthetic new ETF");
    await editor.get('input[name="identity"]').setValue("XS0000000000");
    await submitDialog(wrapper);
    expectMutation("instruments", "POST", {
      name: "Synthetic new ETF",
      kind: "etf",
      identifiers: [
        { scheme: "isin", value: "XS0000000000", is_primary: true },
      ],
    });

    await button(wrapper, "Edit").trigger("click");
    expect(
      wrapper.get('dialog[open] input[name="identity"]').attributes("readonly"),
    ).toBeDefined();
    await wrapper
      .get('dialog[open] input[name="name"]')
      .setValue("Synthetic renamed");
    await submitDialog(wrapper);
    const patch = expectMutation("instruments/fund", "PATCH", {
      name: "Synthetic renamed",
    });
    expect(JSON.parse(String(patch?.body))).not.toHaveProperty("kind");

    await button(wrapper, "Delete").trigger("click");
    await submitDialog(wrapper);
    expectMutation("instruments/fund", "DELETE");
  });

  it("adapts trade fields across kinds, preserves crypto decimal strings, and edits and deletes trades", async () => {
    const current = section();
    mockPortfolio(current);
    const wrapper = mountSection(current);
    await flushPromises();
    await button(wrapper, "Movements").trigger("click");
    await button(wrapper, "Add movement").trigger("click");
    const editor = wrapper.get("dialog[open]");
    const instrumentSelect = editor.get('select[name="instrument_id"]');
    expect(editor.find('[name="settlement_date"]').exists()).toBe(true);
    expect(editor.get('[name="operation_type"]').text()).toContain(
      "Transfer in",
    );
    expect(editor.find('[name="is_saveback"]').exists()).toBe(false);
    await editor.get('select[name="operation_type"]').setValue("transfer_in");
    await instrumentSelect.setValue("etf");
    expect(editor.find('[name="settlement_date"]').exists()).toBe(false);
    expect(
      editor.get<HTMLSelectElement>('[name="operation_type"]').element.value,
    ).toBe("buy");
    expect(editor.find('[name="is_saveback"]').exists()).toBe(true);
    await editor.get('[name="is_saveback"]').setValue(true);
    await instrumentSelect.setValue("crypto");
    expect(editor.find('[name="is_saveback"]').exists()).toBe(false);
    expect(editor.text()).toContain("18 decimal places");
    const decimals = editor.findAll('input[type="number"]');
    expect(decimals.map((item) => item.attributes("step"))).toEqual([
      "any",
      "any",
      "any",
      "any",
    ]);
    await editor.get('input[name="quantity"]').setValue("0.123456789012345678");
    await editor.get('input[name="unit_price"]').setValue("50.1234567890");
    await editor.get('input[name="net_amount"]').setValue("6.12345678");
    await submitDialog(wrapper);
    const post = expectMutation("transactions", "POST", {
      instrument_id: "crypto",
      account_id: "primary",
      operation_type: "buy",
      quantity: "0.123456789012345678",
      unit_price: "50.1234567890",
      net_amount: "6.12345678",
    });
    expect(JSON.parse(String(post?.body))).not.toHaveProperty("is_saveback");

    await button(wrapper, "Edit").trigger("click");
    await wrapper
      .get('dialog[open] input[name="settlement_date"]')
      .setValue("2025-01-04");
    await submitDialog(wrapper);
    const patch = expectMutation("transactions/trade-fund", "PATCH", {
      settlement_date: "2025-01-04",
    });
    expect(JSON.parse(String(patch?.body))).not.toHaveProperty("quantity");

    await button(wrapper, "Delete").trigger("click");
    await submitDialog(wrapper);
    expectMutation("transactions/trade-fund", "DELETE");
  });

  it("gates splits, savebacks, fund transfers and candlesticks on section configuration", async () => {
    const current = section("portfolio", {
      enable_transfers: false,
      enable_savebacks: false,
      enable_splits: false,
      enable_candlesticks: false,
    });
    mockPortfolio(current);
    const wrapper = mountSection(current);
    await flushPromises();
    expect(hasButton(wrapper, "Splits")).toBe(false);
    expect(wrapper.find('[name="ignore-savebacks"]').exists()).toBe(false);
    expect(apiMock).toHaveBeenCalledWith("/sections/portfolio/splits");

    await button(wrapper, "Synthetic etf").trigger("click");
    await flushPromises();
    expect(wrapper.find('[data-chart="line"]').exists()).toBe(true);
    expect(wrapper.find('[name="candle-interval"]').exists()).toBe(false);

    await button(wrapper, "Movements").trigger("click");
    await button(wrapper, "Add movement").trigger("click");
    const editor = wrapper.get("dialog[open]");
    await editor.get('select[name="instrument_id"]').setValue("fund");
    expect(editor.find('[name="settlement_date"]').exists()).toBe(true);
    expect(editor.get('[name="operation_type"]').text()).not.toContain(
      "Transfer in",
    );
    await editor.get('select[name="instrument_id"]').setValue("stock");
    expect(editor.find('[name="is_saveback"]').exists()).toBe(false);
    await button(wrapper, "Cancel").trigger("click");

    await wrapper.setProps({
      section: {
        ...current,
        config: { ...current.config, enable_splits: true },
      },
    });
    await flushPromises();
    expect(apiMock).toHaveBeenCalledWith("/sections/portfolio/splits");
    await button(wrapper, "Splits").trigger("click");
    expect(button(wrapper, "Splits").get(".inv-tab-count").text()).toBe("1");
    expect(
      wrapper
        .findAll(".inv-splits-table thead th")
        .map((th) => th.text().trim()),
    ).toEqual(["Date", "Instrument", "Split ratio", ""]);
    expect(wrapper.text()).toContain("2:1");
    await button(wrapper, "Add split").trigger("click");
    const splitForm = wrapper.get("dialog[open]");
    expect(
      splitForm
        .get('select[name="instrument_id"]')
        .findAll("option")
        .map((item) => item.attributes("value")),
    ).toEqual(["stock", "etf"]);
    await splitForm.get('select[name="instrument_id"]').setValue("etf");
    await splitForm.get('input[name="ratio"]').setValue("1.5");
    await submitDialog(wrapper);
    expectMutation("splits", "POST", { instrument_id: "etf", ratio: "1.5" });
    await button(wrapper, "Delete").trigger("click");
    await submitDialog(wrapper);
    expectMutation("splits/split-etf", "DELETE");
  });

  it("sets and removes a manual price from position detail and reports partial fetch failures", async () => {
    const current = section();
    mockPortfolio(current, {
      prices: [
        {
          id: "price-fund",
          instrument_id: "fund",
          close: 60,
          currency: "EUR",
          base_close: 60,
          base_currency: "EUR",
          fx_rate_to_base: 1,
          fx_rate_date: "2025-02-02",
          fx_source: "synthetic",
          quoted_at: "2025-02-02",
          source: "manual",
        },
      ],
    });
    const wrapper = mountSection(current);
    await flushPromises();
    await button(wrapper, "Synthetic fund").trigger("click");
    await flushPromises();
    await button(wrapper, "Set manual price").trigger("click");
    await wrapper
      .get('dialog[open] input[name="close"]')
      .setValue("12.3456789012");
    await submitDialog(wrapper);
    expectMutation("prices", "POST", {
      instrument_id: "fund",
      close: "12.3456789012",
      currency: "EUR",
    });

    await button(wrapper, "Remove manual price").trigger("click");
    await submitDialog(wrapper);
    expectMutation("prices/fund", "DELETE");

    await button(wrapper, "Fetch prices").trigger("click");
    await flushPromises();
    expectMutation("prices/fetch", "POST");
    expect(wrapper.text()).toContain("1 updated · 1 failed");
    expect(wrapper.text()).toContain("Synthetic etf: Synthetic quote failure");
  });

  it("gates account operations and movements by shared grants", async () => {
    const current = section();
    const viewShare = account("viewer-share", {
      is_shared: true,
      can_edit: false,
      can_delete: false,
      importer_slug: importer.slug,
    });
    const editShare = account("editor-share", {
      is_shared: true,
      can_edit: true,
      can_delete: false,
      importer_slug: importer.slug,
    });
    mockPortfolio(current, {
      accounts: [viewShare, editShare],
      importers: [importer],
      transactions: [
        trade(instrument("fund"), viewShare),
        trade(instrument("stock"), editShare),
      ],
    });
    const wrapper = mountSection(current);
    await flushPromises();
    expect(wrapper.findAll(".inv-workspace-tag").map((n) => n.text())).toEqual([
      "Synthetic owner",
      "Synthetic owner",
    ]);
    await accountPill(wrapper, viewShare.name).trigger("click");
    expect(hasButton(wrapper, "Import statement")).toBe(false);
    expect(hasButton(wrapper, "Edit account")).toBe(false);
    expect(wrapper.get(".inv-account-readonly").text()).toBe(
      "Read-only access",
    );
    expect(
      button(wrapper, "Add movement").attributes("disabled"),
    ).toBeDefined();

    await accountPill(wrapper, editShare.name).trigger("click");
    expect(wrapper.find(".inv-account-readonly").exists()).toBe(false);
    expect(hasButton(wrapper, "Import statement")).toBe(true);
    expect(hasButton(wrapper, "Edit account")).toBe(true);
    await button(wrapper, "Edit account").trigger("click");
    expect(hasButton(wrapper, "Delete account")).toBe(false);
    await button(wrapper, "Cancel").trigger("click");

    await accountPill(wrapper, "All accounts").trigger("click");
    await button(wrapper, "Movements").trigger("click");
    const [viewTrade, editTrade] = wrapper.findAll("tbody tr");
    expect(viewTrade.findAll("button")).toHaveLength(0);
    expect(
      editTrade.findAll("button").map((item) => item.attributes("aria-label")),
    ).toEqual(["Edit", "Delete"]);
  });

  it.each(["prop", "viewer", "archived"] as const)(
    "hides all mutations with %s read-only access",
    async (mode) => {
      const current = section();
      if (mode === "archived") current.archived_at = "2025-01-01";
      if (mode === "viewer") {
        useSessionStore().user = {
          id: "user",
          email: "synthetic@example.test",
          display_name: "Synthetic user",
          role: "user",
          active_workspace_id: "workspace",
          language: "en",
          preferred_language: "en",
          default_language: "es-ES",
          workspaces: [
            {
              id: "workspace",
              name: "Synthetic workspace",
              slug: "workspace",
              base_currency: "EUR",
              role: "viewer",
            },
          ],
        };
      }
      mockPortfolio(current, {
        accounts: [account("primary", { importer_slug: importer.slug })],
        importers: [importer],
      });
      const wrapper = mountSection(current, mode === "prop");
      await flushPromises();
      expect(hasButton(wrapper, "Fetch prices")).toBe(false);
      expect(hasButton(wrapper, "Add instrument")).toBe(false);
      await accountPill(wrapper, "Synthetic primary").trigger("click");
      for (const action of [
        "Add account",
        "Import statement",
        "Edit account",
        "Delete account",
      ])
        expect(hasButton(wrapper, action)).toBe(false);
      await button(wrapper, "Movements").trigger("click");
      for (const action of ["Add movement", "Edit", "Delete"])
        expect(hasButton(wrapper, action)).toBe(false);
      await button(wrapper, "Splits").trigger("click");
      expect(hasButton(wrapper, "Add split")).toBe(false);
      expect(hasButton(wrapper, "Delete")).toBe(false);
    },
  );

  it("preserves settlement_date when moving a fund trade with transfers disabled", async () => {
    const current = section("portfolio", {
      terminology_preset: "funds",
      allowed_instrument_kinds: ["fund"],
      enable_transfers: false,
    });
    const fundAsset = instrument("fund");
    const first = account("first");
    const second = account("second");
    const fundTrade: TradedTransaction = {
      ...trade(fundAsset, first),
      id: "fund-buy-1",
      settlement_date: "2025-01-05",
    };
    mockPortfolio(current, {
      accounts: [first, second],
      instruments: [fundAsset],
      transactions: [fundTrade],
    });
    const wrapper = mountSection(current);
    await flushPromises();

    await button(wrapper, "Movements").trigger("click");
    await button(wrapper, "Edit").trigger("click");
    const editor = wrapper.get("dialog[open]");
    expect(
      editor.get<HTMLInputElement>('input[name="settlement_date"]').element
        .value,
    ).toBe("2025-01-05");
    await editor.get('select[name="account_id"]').setValue("second");
    await submitDialog(wrapper);

    const patch = expectMutation("transactions/fund-buy-1", "PATCH", {
      account_id: "second",
      settlement_date: "2025-01-05",
    });
    expect(JSON.parse(String(patch?.body)).settlement_date).toBe("2025-01-05");
  });

  it("shows open return over priced holdings, partial-coverage notice, and unavailable KPIs when unpriced", async () => {
    const current = section();
    const stockAsset = instrument("stock");
    const cryptoAsset = instrument("crypto");
    const pricedPos = position(stockAsset);
    const unpricedPos: TradedPosition = {
      ...position(cryptoAsset),
      current_price: null,
      current_value: null,
      unrealized_pnl: null,
      return_percent: null,
    };

    mockPortfolio(current, {
      instruments: [stockAsset, cryptoAsset],
      analysis: {
        positions: [pricedPos, unpricedPos],
        realized_pnl: 5,
        realized_pnl_by_kind: { stock: 5 },
        base_currency: "EUR",
        allowed_instrument_kinds: ["fund", "stock", "etf", "crypto"],
      },
    });
    const wrapper = mountSection(current);
    await flushPromises();
    const overviewText = wrapper.get(".inv-hero").text();
    expect(overviewText).toContain("2 open positions");
    expect(overviewText).toContain("20% on open positions");
    expect(overviewText).not.toContain("10%");
    expect(overviewText).toContain(
      "Partial valuation: 1 of 2 open positions have prices",
    );

    applyLocale("es-ES", false);
    await wrapper.vm.$nextTick();
    const esText = wrapper.get(".inv-hero").text().replaceAll("\u00a0", " ");
    expect(esText).toContain("2 posiciones abiertas");
    expect(esText).toContain("20 % sobre posiciones abiertas");
    expect(esText).toContain(
      "Valoración parcial: 1 de 2 posiciones abiertas con cotización",
    );

    applyLocale("en", false);
    mockPortfolio(current, {
      instruments: [cryptoAsset],
      analysis: {
        positions: [unpricedPos],
        realized_pnl: 5,
        realized_pnl_by_kind: { crypto: 5 },
        base_currency: "EUR",
        allowed_instrument_kinds: ["fund", "stock", "etf", "crypto"],
      },
    });
    const unpricedWrapper = mountSection(current);
    await flushPromises();
    const kpiValues = unpricedWrapper
      .findAll(".inv-metric-value")
      .map((item) => item.text());
    expect(unpricedWrapper.get(".inv-total").text()).toBe("—");
    expect(kpiValues[1]).toBe("—");
    expect(kpiValues[3]).toBe("—");
    expect(unpricedWrapper.get(".inv-hero").text()).not.toContain("€0.00");
    expect(unpricedWrapper.get(".inv-hero").text()).toContain(
      "No open positions have quotes yet",
    );
  });

  it("loads read-only splits to adjust chart markers even when split management is disabled", async () => {
    const current = section("portfolio", {
      terminology_preset: "etfs",
      allowed_instrument_kinds: ["etf"],
      enable_splits: false,
      enable_candlesticks: true,
    });
    const etfAsset = instrument("etf");
    mockPortfolio(current, {
      instruments: [etfAsset],
      transactions: [{ ...trade(etfAsset), quantity: "2.000000000000000000" }],
    });
    const wrapper = mountSection(current);
    await flushPromises();
    expect(apiMock).toHaveBeenCalledWith("/sections/portfolio/splits");
    expect(hasButton(wrapper, "Splits")).toBe(false);
    await button(wrapper, "Synthetic etf").trigger("click");
    await flushPromises();
    expect(wrapper.get('[data-chart="candles"]').text()).toBe("4");
  });

  it("renders the rest of the section when splits lookup fails and disables split controls", async () => {
    const current = section();
    mockPortfolio(current, {
      splitsError: new Error("HTTP 400 splits failed"),
    });
    const wrapper = mountSection(current);
    await flushPromises();

    expect(wrapper.get(".investment-account-bar").text()).toContain(
      "Synthetic primary",
    );
    expect(wrapper.get("tbody").text()).toContain("Synthetic etf");
    expect(wrapper.text()).toContain("HTTP 400 splits failed");

    await button(wrapper, "Splits").trigger("click");
    const addSplit = button(wrapper, "Add split");
    expect(addSplit.attributes("disabled")).toBeDefined();
    expect(wrapper.text()).toContain("HTTP 400 splits failed");
    await addSplit.trigger("click");
    expect(wrapper.find("dialog[open]").exists()).toBe(false);
  });

  it("adapts editor choices dynamically to per-account effective capabilities", async () => {
    const current = section();
    const fundImporter: TradedSectionImporter = {
      ...importer,
      slug: "fund_broker",
      display_name: "Fund CSV",
      target: "fund_orders",
    };
    const cryptoImporter: TradedSectionImporter = {
      ...importer,
      slug: "kraken_spot",
      display_name: "Kraken Spot",
      target: "crypto_orders",
    };
    const nativeAcc = account("native", {
      allowed_instrument_kinds: ["fund", "stock", "etf", "crypto"],
      enable_transfers: true,
      enable_savebacks: true,
      allowed_importer_slugs: ["fund_broker", "kraken_spot"],
    });
    const sharedCrypto = account("shared-crypto", {
      is_shared: true,
      can_edit: true,
      can_delete: false,
      importer_slug: "kraken_spot",
      allowed_instrument_kinds: ["crypto"],
      enable_transfers: false,
      enable_savebacks: false,
      allowed_importer_slugs: ["kraken_spot"],
    });
    const sharedNoFlags = account("shared-no-flags", {
      is_shared: true,
      can_edit: true,
      can_delete: false,
      allowed_instrument_kinds: ["fund", "stock"],
      enable_transfers: false,
      enable_savebacks: false,
      allowed_importer_slugs: ["fund_broker"],
    });
    mockPortfolio(current, {
      accounts: [nativeAcc, sharedCrypto, sharedNoFlags],
      importers: [fundImporter, cryptoImporter],
    });
    const wrapper = mountSection(current);
    await flushPromises();

    await accountPill(wrapper, sharedCrypto.name).trigger("click");
    await button(wrapper, "Edit account").trigger("click");
    expect(
      wrapper
        .get('dialog[open] select[name="importer_slug"]')
        .findAll("option")
        .map((item) => item.attributes("value")),
    ).toEqual(["", "kraken_spot"]);
    await button(wrapper, "Cancel").trigger("click");
    await accountPill(wrapper, "All accounts").trigger("click");

    await button(wrapper, "Movements").trigger("click");
    await button(wrapper, "Add movement").trigger("click");
    const editor = wrapper.get("dialog[open]");
    expect(editor.get('select[name="operation_type"]').text()).toContain(
      "Transfer in",
    );
    await editor.get('select[name="account_id"]').setValue("shared-crypto");
    expect(
      editor
        .get('select[name="instrument_id"]')
        .findAll("option")
        .map((item) => item.attributes("value")),
    ).toEqual(["crypto"]);
    expect(editor.find('[name="is_saveback"]').exists()).toBe(false);

    await editor.get('select[name="account_id"]').setValue("shared-no-flags");
    expect(
      editor
        .get('select[name="instrument_id"]')
        .findAll("option")
        .map((item) => item.attributes("value")),
    ).toEqual(["fund", "stock"]);
    expect(editor.get('select[name="operation_type"]').text()).not.toContain(
      "Transfer in",
    );
    await editor.get('select[name="instrument_id"]').setValue("stock");
    expect(editor.find('[name="is_saveback"]').exists()).toBe(false);
  });

  it("blocks open write dialogs when a reload revokes account permissions", async () => {
    const current = section();
    let currentAccounts = [
      account("shared", {
        is_shared: true,
        can_edit: true,
        can_delete: false,
      }),
    ];
    mockPortfolio(current, {
      accounts: currentAccounts,
      transactions: [trade(instrument("fund"), currentAccounts[0])],
    });
    const baseImpl = apiMock.getMockImplementation()!;
    apiMock.mockImplementation((path, init) => {
      if (!init?.method && path === "/sections/portfolio/accounts")
        return Promise.resolve(currentAccounts);
      return baseImpl(path, init);
    });

    const wrapper = mountSection(current);
    await flushPromises();
    await button(wrapper, "Movements").trigger("click");
    await button(wrapper, "Edit").trigger("click");
    expect(wrapper.find("dialog[open]").exists()).toBe(true);

    // Revoke edit permission and trigger a resource reload while dialog stays open.
    currentAccounts = [
      account("shared", {
        is_shared: true,
        can_edit: false,
        can_delete: false,
      }),
    ];
    await wrapper.setProps({
      section: {
        ...current,
        config: { ...current.config, enable_splits: false },
      },
    });
    await flushPromises();

    apiMock.mockClear();
    await submitDialog(wrapper);
    expect(apiMock).not.toHaveBeenCalled();
    expect(wrapper.get('dialog[open] [role="alert"]').text()).toContain(
      "no longer have permission",
    );

    await button(wrapper, "Cancel").trigger("click");
    // Also verify delete dialog blocks if permissions revoke after opening.
    currentAccounts = [
      account("shared", {
        is_shared: true,
        can_edit: true,
        can_delete: false,
      }),
    ];
    await wrapper.setProps({
      section: {
        ...current,
        config: { ...current.config, enable_splits: true },
      },
    });
    await flushPromises();
    await button(wrapper, "Delete").trigger("click");
    currentAccounts = [
      account("shared", {
        is_shared: true,
        can_edit: false,
        can_delete: false,
      }),
    ];
    await wrapper.setProps({
      section: {
        ...current,
        config: { ...current.config, enable_splits: false },
      },
    });
    await flushPromises();
    apiMock.mockClear();
    await submitDialog(wrapper);
    expect(apiMock).not.toHaveBeenCalled();
    expect(wrapper.get('dialog[open] [role="alert"]').text()).toContain(
      "no longer have permission",
    );
  });

  it("renders high-precision crypto tooltips and localized Spanish split tooltips in the real candlestick chart", async () => {
    const cryptoSection = section("portfolio", {
      terminology_preset: "crypto",
      allowed_instrument_kinds: ["crypto"],
      enable_candlesticks: true,
    });
    const cryptoAsset = instrument("crypto");
    const tinyTrade: TradedTransaction = {
      ...trade(cryptoAsset),
      trade_date: "2025-02-02",
      quantity: "0.000000123456789012",
      unit_price: 0.00042,
      base_unit_price: 0.00042,
      net_amount: 10,
      base_net_amount: 10,
    };
    mockPortfolio(cryptoSection, {
      instruments: [cryptoAsset],
      transactions: [tinyTrade],
      chartData: [
        {
          date: "2025-02-01",
          open: 0.0004,
          high: 0.00045,
          low: 0.00039,
          close: 0.00042,
        },
        {
          date: "2025-02-02",
          open: 0.00042,
          high: 0.00048,
          low: 0.00041,
          close: 0.00046,
        },
      ],
    });
    const cryptoWrapper = mount(TradedPortfolioSection, {
      props: { section: cryptoSection },
      global: {
        stubs: {
          Teleport: true,
          FundPerformanceChart: true,
          FundPriceChart: true,
        },
      },
    });
    await flushPromises();
    await button(cryptoWrapper, "Synthetic crypto").trigger("click");
    await flushPromises();
    await cryptoWrapper.get(".operation-marker").trigger("pointerenter");
    const cryptoTip = cryptoWrapper
      .get(".operation-tooltip")
      .text()
      .replaceAll("\u00a0", " ");
    expect(cryptoTip).toContain("0.000000123456789012 SYN");
    expect(cryptoTip).toContain("€0.00042 / unit");
    expect(cryptoTip).not.toContain("€0.00 / unit");

    applyLocale("es-ES", false);
    const etfSection = section("portfolio", {
      terminology_preset: "etfs",
      allowed_instrument_kinds: ["etf"],
      enable_splits: true,
      enable_candlesticks: true,
    });
    const etfAsset = instrument("etf");
    mockPortfolio(etfSection, {
      instruments: [etfAsset],
      transactions: [{ ...trade(etfAsset), trade_date: "2025-01-15" }],
      chartData: [
        { date: "2025-01-10", open: 20, high: 26, low: 19, close: 25 },
        { date: "2025-02-05", open: 25, high: 30, low: 24, close: 28 },
      ],
    });
    const etfWrapper = mount(TradedPortfolioSection, {
      props: { section: etfSection },
      global: {
        stubs: {
          Teleport: true,
          FundPerformanceChart: true,
          FundPriceChart: true,
        },
      },
    });
    await flushPromises();
    await button(etfWrapper, "Synthetic etf").trigger("click");
    await flushPromises();
    await etfWrapper.get(".operation-marker").trigger("pointerenter");
    const etfTip = etfWrapper
      .get(".operation-tooltip")
      .text()
      .replaceAll("\u00a0", " ");
    expect(etfTip).toContain(
      "Ajuste gráfico · Desdoblamientos · 2:1 · 2025-02-01",
    );
    expect(etfTip).not.toContain("Stock splits");
  });

  it("pairs average price in the price column, shows weights for all priced positions, and highlights bidirectionally with the allocation bar", async () => {
    const current = section("funds", {
      terminology_preset: "funds",
      allowed_instrument_kinds: ["fund"],
    });
    const manyFunds = Array.from({ length: 8 }, (_, index) => ({
      ...instrument("fund"),
      id: `fund-${index + 1}`,
      name: `Synthetic Fund ${index + 1}`,
      isin: `SYN00000000${index + 1}`,
      ticker: `SF${index + 1}`,
    }));
    const manyPositions: TradedPosition[] = manyFunds.map((item, index) => ({
      ...position(item),
      quantity: 10,
      average_price: 100 - index * 5,
      current_price: 110 - index * 5,
      cost: (100 - index * 5) * 10,
      current_value: (10 - index) * 100,
      unrealized_pnl: 100,
      return_percent: 0.1,
    }));
    mockPortfolio(current, {
      instruments: manyFunds,
      transactions: manyFunds.map((item) => trade(item)),
      analysis: {
        positions: manyPositions,
        realized_pnl: 0,
        realized_pnl_by_kind: { fund: 0 },
        base_currency: "EUR",
        allowed_instrument_kinds: ["fund"],
      },
    });

    const wrapper = mountSection(current);
    await flushPromises();

    // 6 individual palette segments + 1 "Other positions" segment
    const segments = wrapper
      .getComponent(InvestmentAllocationStrip)
      .findAll(".fund-position-allocation-segment");
    expect(segments).toHaveLength(7);

    const rows = wrapper.findAll("table.inv-ledger tbody tr.fund-position-row");
    expect(rows).toHaveLength(8);

    // Price column pairs current price + average price; Quantity stays clean
    const firstCells = rows[0].findAll("td");
    expect(firstCells[1].text()).toBe("10");
    expect(firstCells[2].text()).toContain("Avg €100.00");

    // 7th and 8th positions (in the "other" bucket) still display weight % and other-bucket dot color
    for (const tailRow of rows.slice(6)) {
      const valueCell = tailRow.findAll("td")[4];
      expect(valueCell.text()).toContain("%");
      expect(tailRow.get(".inv-asset-dot").attributes("style")).toContain(
        "var(--inv-c-other)",
      );
    }

    // Hovering a table row dims non-matching segments in the allocation bar
    await rows[7].trigger("mouseenter");
    expect(segments[0].classes()).toContain("is-dimmed");
    expect(segments[6].classes()).not.toContain("is-dimmed");
    await rows[7].trigger("mouseleave");
    expect(segments[0].classes()).not.toContain("is-dimmed");

    // Hovering the "Other positions" bar segment highlights rows 7 & 8 and dims rows 1..6
    await segments[6].trigger("mouseenter");
    expect(rows[0].classes()).toContain("is-dimmed");
    expect(rows[6].classes()).toContain("is-highlighted");
    expect(rows[7].classes()).toContain("is-highlighted");
    await segments[6].trigger("mouseleave");
    expect(rows[0].classes()).not.toContain("is-dimmed");
  });

  it("renders structured movement editor groups with section header and close button across asset kinds", async () => {
    const current = section("portfolio", {
      terminology_preset: "mixed",
      allowed_instrument_kinds: ["fund", "stock", "crypto"],
      enable_transfers: true,
      enable_savebacks: true,
    });
    mockPortfolio(current);
    const wrapper = mountSection(current);
    await flushPromises();

    await button(wrapper, "Add movement").trigger("click");
    const editor = wrapper.get("dialog[open].traded-dialog--transaction");
    expect(editor.get(".inv-dialog-head-copy p").text()).toBe(
      "Synthetic portfolio",
    );
    expect(editor.get(".inv-dialog-head-copy h2").text()).toBe("Add movement");
    expect(
      editor.findAll(".traded-dialog-group-title").map((node) => node.text()),
    ).toEqual(["Operation", "Amounts"]);
    expect(editor.get(".traded-fields-operation").classes()).toContain(
      "is-fund",
    );
    expect(
      editor.get('select[name="instrument_id"]').element.closest("label")
        ?.className,
    ).toContain("full");

    await editor.get('select[name="instrument_id"]').setValue("stock");
    expect(editor.get(".traded-fields-operation").classes()).not.toContain(
      "is-fund",
    );
    expect(editor.find(".traded-check").exists()).toBe(true);

    await editor.get('select[name="instrument_id"]').setValue("crypto");
    expect(editor.find(".traded-check").exists()).toBe(false);
    expect(editor.get(".traded-dialog-hint").text()).toContain(
      "18 decimal places",
    );

    await editor.get(".inv-dialog-close").trigger("click");
    expect(wrapper.find("dialog[open]").exists()).toBe(false);
  });

  it("folds closed and unused assets into a collapsible panel under positions", async () => {
    const current = section("portfolio", {
      terminology_preset: "stocks",
      allowed_instrument_kinds: ["stock", "etf"],
    });
    const openStock = instrument("stock");
    const closedEtf = instrument("etf");
    const unusedStock: TradedInstrument = {
      ...instrument("stock"),
      id: "unused-stock",
      name: "Synthetic unused",
      isin: "SYN-UNUSED",
      ticker: "UNU",
    };
    mockPortfolio(current, {
      instruments: [openStock, closedEtf, unusedStock],
      transactions: [trade(openStock), trade(closedEtf)],
      analysis: {
        positions: [position(openStock)],
        realized_pnl: 5,
        realized_pnl_by_kind: { stock: 5, etf: 5 },
        base_currency: "EUR",
        allowed_instrument_kinds: ["stock", "etf"],
      },
    });
    const wrapper = mountSection(current);
    await flushPromises();

    // Collapsed by default when open positions exist
    const inactive = wrapper.get("details.inv-inactive");
    expect(inactive.attributes("open")).toBeUndefined();
    expect(inactive.get(".inv-inactive-summary").text()).toContain(
      "No open position",
    );
    expect(inactive.get(".inv-inactive-summary .inv-tab-count").text()).toBe(
      "2",
    );

    const items = inactive.findAll(".inv-inactive-item");
    expect(items).toHaveLength(2);
    expect(items[0].text()).toContain("Closed");
    expect(items[0].text()).not.toContain("Delete");
    expect(items[1].text()).toContain("No movements");
    expect(items[1].text()).toContain("Delete");

    // Expanding an inactive asset opens its inline history drawer
    await items[0].get(".inv-inactive-toggle").trigger("click");
    await flushPromises();
    expect(items[0].find(".inv-inactive-detail").exists()).toBe(true);
    expect(items[0].find('[data-chart="candles"]').exists()).toBe(true);
  });
});
