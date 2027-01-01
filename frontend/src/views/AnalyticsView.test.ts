import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AnalyticsView from "./AnalyticsView.vue";
import { applyLocale, i18n, registerMessages } from "../i18n";
import { shellMessages } from "../i18n/shellMessages";
import { useSessionStore } from "../stores/session";
import type {
  AnalyticsBoard,
  AnalyticsBoardExecuteResponse,
  AnalyticsCatalog,
  AnalyticsQueryResult,
} from "../types/api";

registerMessages(shellMessages);

const apiMock = vi.fn();
vi.mock("../api/client", () => ({
  api: (...args: unknown[]) => apiMock(...args),
}));

const routerReplaceMock = vi.fn();
vi.mock("vue-router", () => ({
  useRoute: () => ({ params: {} }),
  useRouter: () => ({ replace: routerReplaceMock }),
}));

vi.mock("chart.js", () => {
  const noop = () => {};
  class Chart {
    static register = noop;
    destroy = noop;
    update = noop;
  }
  return {
    BarController: {},
    BarElement: {},
    CategoryScale: {},
    Chart,
    Filler: {},
    Legend: {},
    LineController: {},
    LineElement: {},
    LinearScale: {},
    PointElement: {},
    Tooltip: {},
  };
});

const SAMPLE_CATALOG: AnalyticsCatalog = {
  base_currency: "EUR",
  can_publish: true,
  metrics: [
    {
      key: "current_value",
      unit: "currency",
      category: "valuation",
      compatible_engines: ["traded_portfolio", "balance_accounts"],
      requires_history: false,
      supports_breakdown: true,
      supports_table: true,
      supports_kpi: true,
    },
    {
      key: "twr",
      unit: "percent",
      category: "performance",
      compatible_engines: ["traded_portfolio", "balance_accounts"],
      requires_history: true,
      supports_breakdown: false,
      supports_table: true,
      supports_kpi: true,
    },
    {
      key: "max_drawdown",
      unit: "percent",
      category: "risk",
      compatible_engines: ["traded_portfolio", "balance_accounts"],
      requires_history: true,
      supports_breakdown: false,
      supports_table: true,
      supports_kpi: true,
    },
  ],
  series_metrics: [
    {
      key: "twr_index",
      unit: "index",
      compatible_engines: ["traded_portfolio", "balance_accounts"],
    },
  ],
  widget_types: ["time_series", "breakdown", "table", "kpi"],
  groupings: ["total", "position", "instrument", "account", "section"],
  ranges: ["1y", "all"],
  granularities: ["auto", "month", "day"],
  presets: [
    {
      key: "performance_risk_table",
      widget_type: "table",
      layout_span: "full",
      definition: {
        widget_type: "table",
        scope: { grouping: "instrument" },
        metrics: ["current_value", "twr", "max_drawdown"],
        timeframe: { range: "1y", granularity: "auto" },
      },
    },
  ],
  assets: {
    sections: [
      {
        id: "sec-1",
        name: "ETFs",
        engine: "traded_portfolio",
        icon: "stocks",
        color: "",
        accounts: [
          {
            id: "acc-1",
            name: "Broker Alpha",
            tracking_mode: "traded",
            currency: "EUR",
            provider: "Alpha",
            current_value: 1800,
            positions: [
              {
                account_id: "acc-1",
                instrument_id: "inst-1",
                name: "Global Equity ETF",
                kind: "etf",
                currency: "EUR",
                current_value: 1800,
                is_open: true,
              },
            ],
          },
        ],
        projects: [],
      },
    ],
    instruments: [
      {
        id: "inst-1",
        name: "Global Equity ETF",
        kind: "etf",
        asset_class: "Equity",
        currency: "EUR",
        current_value: 1800,
        account_count: 1,
        is_open: true,
      },
    ],
    manual_assets: [],
    available_filters: {
      asset_classes: ["Equity"],
      currencies: ["EUR"],
      kinds: ["etf"],
    },
  },
  benchmarks: {
    curated: [
      {
        ref: "preset:iwda",
        key: "iwda",
        name: "MSCI World Acc (IWDA)",
        ticker: "IWDA.AS",
        currency: "EUR",
        return_type: "total_return",
        category: "etf_acc",
      },
    ],
    custom: [],
    instruments: [],
  },
};

const SAMPLE_BOARD: AnalyticsBoard = {
  id: "board-1",
  workspace_id: "ws-1",
  created_by_id: "u-1",
  is_owner: true,
  can_edit: true,
  can_publish: true,
  visibility: "private",
  name: "My Risk View",
  description: "Synthetic private board",
  sort_order: 0,
  created_at: "2025-04-01T10:00:00Z",
  updated_at: "2025-04-01T10:00:00Z",
  widgets: [
    {
      id: "w-1",
      board_id: "board-1",
      workspace_id: "ws-1",
      title: "Return & Risk",
      description: "",
      widget_type: "table",
      layout_span: "full",
      sort_order: 0,
      schema_version: 1,
      definition: {
        widget_type: "table",
        scope: { grouping: "instrument" },
        metrics: ["current_value", "twr", "max_drawdown"],
        timeframe: { range: "1y", granularity: "auto" },
      },
      created_at: "2025-04-01T10:00:00Z",
      updated_at: "2025-04-01T10:00:00Z",
    },
  ],
};

const SAMPLE_EXECUTION: AnalyticsBoardExecuteResponse = {
  board: SAMPLE_BOARD,
  base_currency: "EUR",
  results: {
    "w-1": {
      widget_type: "table",
      base_currency: "EUR",
      effective_granularity: "day",
      start_date: "2025-01-15",
      end_date: "2025-04-15",
      matched_assets: 1,
      ignored_references: 0,
      notices: [],
      data: {
        columns: [
          { key: "current_value", unit: "currency" },
          { key: "twr", unit: "percent" },
          { key: "max_drawdown", unit: "percent" },
        ],
        rows: [
          {
            key: "instrument:inst-1",
            label: "Global Equity ETF",
            asset_count: 1,
            currency: "EUR",
            metrics: {
              current_value: 1800,
              twr: 0.2,
              max_drawdown: -0.2,
            },
          },
        ],
        totals: {
          current_value: 1800,
          twr: 0.2,
          max_drawdown: -0.2,
        },
        primary_benchmark: {
          ref: "preset:iwda",
          name: "MSCI World Acc (IWDA)",
          ticker: "IWDA.AS",
        },
        benchmark_rows: [
          {
            key: "benchmark:preset:iwda",
            label: "MSCI World Acc (IWDA)",
            ticker: "IWDA.AS",
            return_type: "total_return",
            is_benchmark: true,
            asset_count: 0,
            currency: "EUR",
            metrics: {
              current_value: null,
              twr: 0.12,
              max_drawdown: -0.1,
            },
          },
        ],
      },
    },
  },
};

const SAMPLE_PREVIEW: AnalyticsQueryResult = SAMPLE_EXECUTION.results["w-1"];

describe("AnalyticsView", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    applyLocale("en", false);
    apiMock.mockReset();
    routerReplaceMock.mockReset();
    const session = useSessionStore();
    session.user = {
      id: "u-1",
      email: "owner@example.com",
      display_name: "Owner",
      role: "user",
      active_workspace_id: "ws-1",
      workspaces: [
        {
          id: "ws-1",
          name: "Shared",
          slug: "shared",
          base_currency: "EUR",
          role: "owner",
          is_shared: true,
        },
      ],
      language: "en",
      preferred_language: "en",
      default_language: "en",
      sections: [],
    };
  });

  it("loads boards, renders quantitative table widgets, and toggles private -> workspace visibility", async () => {
    apiMock.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === "/analytics/catalog") return SAMPLE_CATALOG;
      if (path === "/analytics/boards") return [SAMPLE_BOARD];
      if (path === "/analytics/boards/board-1/execute") return SAMPLE_EXECUTION;
      if (path === "/analytics/boards/board-1" && init?.method === "PATCH") {
        return { ...SAMPLE_BOARD, visibility: "workspace" };
      }
      return {};
    });

    const wrapper = mount(AnalyticsView, {
      global: { plugins: [i18n] },
    });
    await flushPromises();

    expect(wrapper.text()).toContain("My Risk View");
    expect(wrapper.text()).toContain("Private view");
    expect(wrapper.text()).toContain("Global Equity ETF");
    expect(wrapper.text()).toContain("MSCI World Acc (IWDA)");
    expect(wrapper.text()).toContain("Reference benchmarks");
    expect(wrapper.text()).not.toContain("Publish to workspace");

    await wrapper.get(".analytics-menu-trigger").trigger("click");
    const publishBtn = wrapper
      .findAll('[role="menuitem"]')
      .find((btn) => btn.text().includes("Publish to workspace"));
    expect(publishBtn).toBeDefined();
    await publishBtn!.trigger("click");
    await flushPromises();

    expect(apiMock).toHaveBeenCalledWith(
      "/analytics/boards/board-1",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ visibility: "workspace" }),
      }),
    );
    expect(wrapper.text()).toContain("Published in workspace");
  });

  it("hides workspace visibility controls in personal workspaces and recalculates from the board menu", async () => {
    const session = useSessionStore();
    session.user!.workspaces = [
      {
        id: "ws-1",
        name: "Personal",
        slug: "personal",
        base_currency: "EUR",
        role: "owner",
        is_personal: true,
        is_shared: false,
      },
    ];
    let executeCalls = 0;
    apiMock.mockImplementation(async (path: string) => {
      if (path === "/analytics/catalog") return SAMPLE_CATALOG;
      if (path === "/analytics/boards") return [structuredClone(SAMPLE_BOARD)];
      if (path === "/analytics/boards/board-1/execute") {
        executeCalls += 1;
        return structuredClone(SAMPLE_EXECUTION);
      }
      return {};
    });

    const wrapper = mount(AnalyticsView, {
      global: { plugins: [i18n] },
    });
    await flushPromises();

    expect(wrapper.find(".analytics-board-tag").exists()).toBe(false);
    expect(wrapper.findAll(".analytics-board-actions > button")).toHaveLength(
      1,
    );

    await wrapper.get(".analytics-menu-trigger").trigger("click");
    const menuText = wrapper.get(".analytics-board-menu").text();
    expect(menuText).not.toContain("Publish to workspace");
    expect(menuText).toContain("Edit board");
    expect(menuText).toContain("Recalculate");
    expect(menuText).toContain("Delete board");

    const recalcBtn = wrapper
      .findAll('[role="menuitem"]')
      .find((btn) => btn.text().includes("Recalculate"));
    await recalcBtn!.trigger("click");
    await flushPromises();
    expect(executeCalls).toBe(2);
  });

  it("opens the quick explorer and runs live ad-hoc previews", async () => {
    vi.useFakeTimers();
    apiMock.mockImplementation(async (path: string) => {
      if (path === "/analytics/catalog") return SAMPLE_CATALOG;
      if (path === "/analytics/boards") return [];
      if (path === "/analytics/query") return SAMPLE_PREVIEW;
      return {};
    });

    const wrapper = mount(AnalyticsView, {
      global: { plugins: [i18n] },
    });
    await flushPromises();

    const exploreBtn = wrapper
      .findAll("button")
      .find((btn) => btn.text().includes("Quick explorer"));
    expect(exploreBtn).toBeDefined();
    await exploreBtn!.trigger("click");
    vi.advanceTimersByTime(300);
    await flushPromises();

    expect(apiMock).toHaveBeenCalledWith(
      "/analytics/query",
      expect.objectContaining({ method: "POST" }),
    );
    expect(wrapper.text()).toContain("Global Equity ETF");
    vi.useRealTimers();
  });

  it("opens the widget builder when editing an existing reactive widget", async () => {
    vi.useFakeTimers();
    apiMock.mockImplementation(async (path: string) => {
      if (path === "/analytics/catalog") return SAMPLE_CATALOG;
      if (path === "/analytics/boards") return [SAMPLE_BOARD];
      if (path === "/analytics/boards/board-1/execute") return SAMPLE_EXECUTION;
      if (path === "/analytics/query") return SAMPLE_PREVIEW;
      return {};
    });

    const wrapper = mount(AnalyticsView, {
      global: { plugins: [i18n] },
    });
    await flushPromises();

    const editBtn = wrapper
      .findAll("button")
      .find((btn) => btn.attributes("title") === "Edit widget");
    expect(editBtn).toBeDefined();
    await editBtn!.trigger("click");
    vi.advanceTimersByTime(300);
    await flushPromises();

    expect(wrapper.text()).toContain("Edit custom widget");
    const titleInput = wrapper.find<HTMLInputElement>(
      '.analytics-builder-dialog input[type="text"]',
    );
    expect(titleInput.element.value).toBe("Return & Risk");
    vi.useRealTimers();
  });

  it("toggles widget width between full and half immediately without re-executing the board", async () => {
    let executeCalls = 0;
    apiMock.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === "/analytics/catalog") return SAMPLE_CATALOG;
      if (path === "/analytics/boards") return [structuredClone(SAMPLE_BOARD)];
      if (path === "/analytics/boards/board-1/execute") {
        executeCalls += 1;
        return structuredClone(SAMPLE_EXECUTION);
      }
      if (
        path === "/analytics/boards/board-1/widgets/w-1" &&
        init?.method === "PATCH"
      ) {
        return { ...SAMPLE_BOARD.widgets[0], layout_span: "half" };
      }
      return {};
    });

    const wrapper = mount(AnalyticsView, {
      global: { plugins: [i18n] },
    });
    await flushPromises();

    const card = wrapper.find(".analytics-widget-card");
    expect(card.classes()).toContain("span-full");
    expect(executeCalls).toBe(1);

    const spanBtn = wrapper
      .findAll("button")
      .find((btn) => btn.attributes("title") === "Half width");
    expect(spanBtn).toBeDefined();
    await spanBtn!.trigger("click");
    await flushPromises();

    expect(card.classes()).toContain("span-half");
    expect(executeCalls).toBe(1);
    expect(apiMock).toHaveBeenCalledWith(
      "/analytics/boards/board-1/widgets/w-1",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ layout_span: "half" }),
      }),
    );
  });

  it("uses an in-app confirmation dialog instead of window.confirm when deleting a board or widget", async () => {
    const confirmSpy = vi.spyOn(window, "confirm");
    apiMock.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === "/analytics/catalog") return SAMPLE_CATALOG;
      if (path === "/analytics/boards") return [structuredClone(SAMPLE_BOARD)];
      if (path === "/analytics/boards/board-1/execute")
        return structuredClone(SAMPLE_EXECUTION);
      if (path === "/analytics/boards/board-1" && init?.method === "DELETE") {
        return {};
      }
      return {};
    });

    const wrapper = mount(AnalyticsView, {
      global: { plugins: [i18n] },
    });
    await flushPromises();

    await wrapper.get(".analytics-menu-trigger").trigger("click");
    const deleteBoardBtn = wrapper
      .findAll('[role="menuitem"]')
      .find((btn) => btn.text().trim() === "Delete board");
    expect(deleteBoardBtn).toBeDefined();
    await deleteBoardBtn!.trigger("click");

    expect(confirmSpy).not.toHaveBeenCalled();
    expect(wrapper.find(".analytics-confirm-dialog").exists()).toBe(true);
    expect(wrapper.find(".analytics-confirm-dialog h2").text()).toContain(
      "My Risk View",
    );

    const confirmBtn = wrapper.find(
      ".analytics-confirm-dialog .analytics-dialog-btn.is-danger",
    );
    expect(confirmBtn.text()).toBe("Confirm deletion");
    await confirmBtn.trigger("click");
    await flushPromises();

    expect(apiMock).toHaveBeenCalledWith(
      "/analytics/boards/board-1",
      expect.objectContaining({ method: "DELETE" }),
    );
    expect(wrapper.find(".analytics-confirm-dialog").exists()).toBe(false);
    confirmSpy.mockRestore();
  });

  it("lets the user customize table metrics directly from the table card popover", async () => {
    const updatedWidget = {
      ...structuredClone(SAMPLE_BOARD.widgets[0]),
      definition: {
        ...structuredClone(SAMPLE_BOARD.widgets[0].definition),
        metrics: ["current_value", "twr"],
      },
    };
    const updatedQueryResult = {
      ...structuredClone(SAMPLE_EXECUTION.results["w-1"]),
      data: {
        columns: [
          { key: "current_value", unit: "currency" },
          { key: "twr", unit: "percent" },
        ],
        rows: [
          {
            key: "inst:i-1",
            label: "Synthetic World Index",
            asset_count: 1,
            currency: "EUR",
            metrics: { current_value: 25000, twr: 0.145 },
          },
        ],
        totals: { current_value: 25000, twr: 0.145 },
      },
    };

    apiMock.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === "/analytics/catalog") return SAMPLE_CATALOG;
      if (path === "/analytics/boards") return [structuredClone(SAMPLE_BOARD)];
      if (path === "/analytics/boards/board-1/execute")
        return structuredClone(SAMPLE_EXECUTION);
      if (
        path === "/analytics/boards/board-1/widgets/w-1" &&
        init?.method === "PATCH"
      ) {
        return updatedWidget;
      }
      if (path === "/analytics/query" && init?.method === "POST") {
        return updatedQueryResult;
      }
      return {};
    });

    const wrapper = mount(AnalyticsView, {
      global: { plugins: [i18n] },
    });
    await flushPromises();

    const columnsBtn = wrapper.find(".analytics-columns-wrap button");
    expect(columnsBtn.exists()).toBe(true);
    expect(columnsBtn.text()).toContain("Columns (3)");
    await columnsBtn.trigger("click");

    const popover = wrapper.find(".analytics-columns-popover");
    expect(popover.exists()).toBe(true);

    const checkboxes = popover.findAll('input[type="checkbox"]');
    expect(checkboxes).toHaveLength(3);
    // Uncheck max_drawdown (3rd metric)
    await checkboxes[2].trigger("change");

    const applyBtn = popover.find(".analytics-dialog-btn.is-primary");
    await applyBtn.trigger("click");
    await flushPromises();

    expect(apiMock).toHaveBeenCalledWith(
      "/analytics/boards/board-1/widgets/w-1",
      expect.objectContaining({
        method: "PATCH",
        body: expect.stringContaining('"metrics":["current_value","twr"]'),
      }),
    );
    expect(apiMock).toHaveBeenCalledWith(
      "/analytics/query",
      expect.objectContaining({ method: "POST" }),
    );
    expect(wrapper.find(".analytics-columns-popover").exists()).toBe(false);
    expect(wrapper.find(".analytics-columns-wrap button").text()).toContain(
      "Columns (2)",
    );
  });
});
