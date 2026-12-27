import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { applyLocale } from "../i18n";
import { useSessionStore } from "../stores/session";
import type {
  BalanceAccount,
  BalanceSectionConfig,
  BalanceSnapshot,
  BalanceTerminologyPreset,
  WorkspaceSection,
} from "../types/api";
import BalanceAccountsSection from "./BalanceAccountsSection.vue";

vi.mock("../api/client", () => ({
  api: vi.fn(),
  json: (method: string, body: unknown) => ({
    method,
    body: JSON.stringify(body),
  }),
}));

const apiMock = vi.mocked(api);

function makeSection(
  id = "section-one",
  preset: BalanceTerminologyPreset = "savings",
  config: Partial<BalanceSectionConfig> = {},
): WorkspaceSection {
  return {
    id,
    workspace_id: "workspace",
    name: `Synthetic ${id}`,
    slug: id,
    engine: "balance_accounts",
    template_key: "",
    patrimony_bucket: preset === "savings" ? "liquid" : "invested",
    icon: "",
    color: "",
    sort_order: 0,
    include_in_net_worth: true,
    include_in_portfolio: false,
    archived_at: null,
    owned_resource_count: 0,
    incoming_share_count: 0,
    config: { terminology_preset: preset, ...config },
  };
}

function makeAccount(
  id = "account-one",
  overrides: Partial<BalanceAccount> = {},
): BalanceAccount {
  return {
    id,
    section_id: "section-one",
    name: `Synthetic ${id}`,
    platform: "Synthetic custodian",
    subtype: "Synthetic subtype",
    currency: "USD",
    tracking_mode: "balance",
    workspace_id: "workspace",
    workspace_name: "Synthetic workspace",
    is_shared: false,
    can_edit: true,
    can_delete: true,
    allow_contributions: true,
    ...overrides,
  };
}

function makeSnapshot(
  account: BalanceAccount,
  overrides: Partial<BalanceSnapshot> = {},
): BalanceSnapshot {
  return {
    id: `snapshot-${account.id}`,
    account_id: account.id,
    date: "2026-02-28",
    value: "250",
    contribution: "50",
    earnings: "10",
    currency: "USD",
    base_currency: "EUR",
    base_value: 200,
    base_contribution: 40,
    base_earnings: 8,
    fx_rate_to_base: 0.8,
    fx_rate_date: "2026-02-27",
    fx_source: "manual",
    ...overrides,
  };
}

function mountSection(section: WorkspaceSection, readOnly?: boolean) {
  return mount(BalanceAccountsSection, {
    props: { section, readOnly },
    global: {
      stubs: {
        Teleport: true,
        AccountTrajectoryChart: {
          props: ["mode", "values"],
          template: `<div data-chart="trajectory" :data-mode="mode">{{ values.join(",") }}</div>`,
        },
        AccountMonthlyBars: {
          props: ["values"],
          template: `<div data-chart="earnings">{{ values.join(",") }}</div>`,
        },
      },
    },
  });
}

function mockCollections(
  accounts: BalanceAccount[],
  history: BalanceSnapshot[] = [],
) {
  apiMock.mockImplementation(async (path, options) => {
    if (options?.method) return {};
    return path.endsWith("/accounts") ? accounts : history;
  });
}

function expectMutation(path: string, method: string, body?: unknown) {
  expect(apiMock).toHaveBeenCalledWith(
    path,
    body === undefined ? { method } : { method, body: JSON.stringify(body) },
  );
}

describe("BalanceAccountsSection", () => {
  beforeEach(() => {
    apiMock.mockReset();
    setActivePinia(createPinia());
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
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it.each([
    [
      "savings",
      "Banco / Entidad",
      "Cuenta corriente",
      "Intereses mensuales",
      "Nueva cuenta de ahorro",
    ],
    [
      "investment",
      "Plataforma",
      "Cartera gestionada",
      "Rendimiento mensual",
      "Nueva cuenta de inversión",
    ],
    [
      "deposits",
      "Banco / Entidad",
      "Depósito a plazo",
      "Intereses de depósitos por mes",
      "Nuevo depósito",
    ],
  ] as const)(
    "uses the %s terminology and default subtype",
    async (preset, platform, subtype, earnings, title) => {
      mockCollections([]);
      const wrapper = mountSection(makeSection("section-one", preset));
      await flushPromises();

      expect(wrapper.get(".ba-hero h2").text()).toBe("Synthetic section-one");
      expect(wrapper.get(".ba-bars-card h2").text()).toBe(earnings);
      expect(wrapper.get(".ba-empty-accounts h3").text()).toBeTruthy();
      await wrapper.get(".ba-topbar-actions button").trigger("click");
      const dialog = wrapper.get("dialog[open]");
      expect(dialog.get("h2").text()).toBe(title);
      expect(dialog.text()).toContain(platform);
      expect(
        dialog.get<HTMLInputElement>("label.wide input").element.value,
      ).toBe(subtype);
      wrapper.unmount();
    },
  );

  it("uses base currency in charts and raw amounts in snapshot editing", async () => {
    const account = makeAccount();
    mockCollections([account], [makeSnapshot(account)]);
    applyLocale("en");
    const wrapper = mountSection(makeSection());
    await flushPromises();

    expect(wrapper.get('[data-chart="trajectory"]').text()).toBe("200");
    expect(wrapper.get('[data-chart="earnings"]').text()).toBe("8");
    expect(wrapper.get(".ba-bars-card h2").text()).toBe("Monthly interest");
    await wrapper.get(".ba-mode-toggle button:last-child").trigger("click");
    expect(
      wrapper.get('[data-chart="trajectory"]').attributes("data-mode"),
    ).toBe("breakdown");
    expect(wrapper.get(".ba-chart-legend").text()).toContain(
      "Accumulated interest",
    );
    await wrapper.get(".ba-account-trigger").trigger("click");
    expect(wrapper.find(".ba-detail-history").exists()).toBe(true);
    await wrapper.get(".ba-history-row").trigger("click");
    const inputs = wrapper.get("dialog[open]").findAll("input[type=number]");
    expect(
      inputs.map((input) => (input.element as HTMLInputElement).value),
    ).toEqual(["250", "50", "10"]);
    wrapper.unmount();
  });

  it("keeps an existing close intact and displays the server's duplicate-month instructions", async () => {
    const account = makeAccount();
    const existing = makeSnapshot(account);
    mockCollections([account], [existing]);
    const message =
      "A balance is already recorded for that month. Edit the existing close.";
    const fetchMock = vi.fn(async (path: string) =>
      path === "/api/auth/csrf"
        ? Response.json({ csrfToken: "synthetic-token" })
        : Response.json({ detail: message }, { status: 409 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const { api: actualApi } =
      await vi.importActual<typeof import("../api/client")>("../api/client");
    const collections = apiMock.getMockImplementation()!;
    apiMock.mockImplementation((path, options) =>
      options?.method === "POST"
        ? actualApi(path, options)
        : collections(path, options),
    );

    const wrapper = mountSection(makeSection());
    await flushPromises();
    await wrapper.get(".ba-topbar-actions .primary").trigger("click");
    let dialog = wrapper.get("dialog[open]");
    await dialog.get('input[type="month"]').setValue("2026-02");
    await dialog.get('input[type="number"]').setValue("999");
    await dialog.get("form").trigger("submit");
    await flushPromises();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/sections/section-one/history",
      expect.objectContaining({ method: "POST" }),
    );
    expect(dialog.get('[role="alert"]').text()).toBe(message);
    expect(wrapper.findAll(".ba-history-row")).toHaveLength(1);
    await dialog.get("footer button[type=button]").trigger("click");
    await wrapper.get(".ba-history-row").trigger("click");
    dialog = wrapper.get("dialog[open]");
    expect(
      dialog.get<HTMLInputElement>('input[type="number"]').element.value,
    ).toBe(existing.value);
    wrapper.unmount();
  });

  it("excludes unconvertible foreign amounts and marks them unavailable", async () => {
    applyLocale("en");
    const foreign = makeAccount("foreign");
    const native = makeAccount("native", { currency: "EUR" });
    const missing = {
      base_value: null,
      base_earnings: null,
      base_contribution: null,
    };
    mockCollections(
      [foreign, native],
      [
        makeSnapshot(foreign, { ...missing, value: "500", earnings: "15" }),
        makeSnapshot(native, {
          ...missing,
          currency: "EUR",
          value: "120",
          earnings: "4",
        }),
      ],
    );
    const wrapper = mountSection(makeSection());
    await flushPromises();
    expect(wrapper.get('[data-chart="trajectory"]').text()).toBe("120");
    expect(wrapper.get('[data-chart="earnings"]').text()).toBe("4");
    const history = wrapper.findAll(".ba-history-row");
    expect(history[0].text().match(/Unavailable/g)).toHaveLength(3);
    expect(history[1].text()).not.toContain("Unavailable");
    expect(wrapper.findAll(".ba-col-balance strong")[0].text()).toBe(
      "Unavailable",
    );
    const contributions = wrapper
      .findAll(".ba-metric-cell")
      .find((element) => element.get("dt").text() === "Period contributions");
    expect(contributions?.get(".ba-metric-value").text()).toBe("+€50.00");
    wrapper.unmount();
  });

  it("anchors sparse chart ranges to the latest recorded month", async () => {
    const account = makeAccount();
    mockCollections(
      [account],
      [
        "2023-09-30",
        "2024-04-30",
        "2025-03-31",
        "2025-10-31",
        "2026-02-28",
      ].map((date, index) =>
        makeSnapshot(account, { date, base_value: index + 1 }),
      ),
    );
    const wrapper = mountSection(makeSection());
    await flushPromises();
    const buttons = wrapper.findAll(".ba-period-group button");
    const trajectory = wrapper.get('[data-chart="trajectory"]');
    expect(trajectory.text()).toBe("3,4,5");
    await buttons[0].trigger("click");
    expect(trajectory.text()).toBe("4,5");
    await buttons[2].trigger("click");
    expect(trajectory.text()).toBe("2,3,4,5");
    await buttons[3].trigger("click");
    expect(trajectory.text()).toBe("1,2,3,4,5");
    wrapper.unmount();
  });

  it("uses the same latest-close cohort for earnings and opening capital", async () => {
    applyLocale("en");
    const timely = makeAccount("timely");
    const stale = makeAccount("stale");
    const newAccount = makeAccount("new");
    mockCollections(
      [timely, stale, newAccount],
      [
        makeSnapshot(stale, { date: "2025-12-31", base_value: 1000 }),
        makeSnapshot(stale, {
          date: "2026-01-31",
          base_value: 1100,
          base_earnings: 100,
        }),
        makeSnapshot(timely, { date: "2026-01-31", base_value: 100 }),
        makeSnapshot(timely, {
          base_value: 130,
          base_contribution: 20,
          base_earnings: 12,
        }),
        makeSnapshot(newAccount, { base_contribution: 0, base_earnings: 30 }),
      ],
    );
    const wrapper = mountSection(makeSection("section-one", "investment"));
    await flushPromises();
    const metric = wrapper
      .findAll(".ba-metric-cell")
      .find((element) => element.get("dt").text() === "Latest close return");
    expect(metric?.get(".ba-metric-value").text()).toMatch(/^\+10(?:\.0+)?%$/);
    wrapper.unmount();
  });

  it("edits all three exact decimal amounts without a step mismatch", async () => {
    const account = makeAccount("precise", { currency: "EUR" });
    const snapshot = makeSnapshot(account, {
      value: "123.45678912",
      contribution: "1234567890123456.12345678",
      earnings: "0.87654321",
    });
    mockCollections([account], [snapshot]);
    const wrapper = mountSection(makeSection());
    await flushPromises();
    await wrapper.get(".ba-history-row").trigger("click");
    const dialog = wrapper.get("dialog[open]");
    const inputs = dialog.findAll<HTMLInputElement>("input[type=number]");
    expect(inputs.map((input) => input.element.value)).toEqual([
      "123.45678912",
      "1234567890123456.12345678",
      "0.87654321",
    ]);
    expect(
      inputs.every(
        ({ element }) => element.step === "any" && element.checkValidity(),
      ),
    ).toBe(true);
    expect(dialog.text()).toContain("(USD)");
    await inputs[0].setValue("123.45678913");
    await dialog.get("form").trigger("submit");
    await flushPromises();
    expectMutation(
      `/sections/section-one/history/${account.id}/${snapshot.date}`,
      "PATCH",
      {
        value: "123.45678913",
        contribution: "1234567890123456.12345678",
        earnings: "0.87654321",
      },
    );
    wrapper.unmount();
  });

  it("reloads when the section ID changes and ignores a late response from the former section", async () => {
    let finishAccounts: (accounts: BalanceAccount[]) => void = () => {};
    let finishHistory: (history: BalanceSnapshot[]) => void = () => {};
    const oldAccount = makeAccount("stale");
    const newAccount = makeAccount("current", { section_id: "section-two" });
    apiMock.mockImplementation(async (path) => {
      if (path === "/sections/section-one/accounts") {
        return new Promise<BalanceAccount[]>((resolve) => {
          finishAccounts = resolve;
        });
      }
      if (path === "/sections/section-one/history") {
        return new Promise<BalanceSnapshot[]>((resolve) => {
          finishHistory = resolve;
        });
      }
      return path.endsWith("/accounts")
        ? [newAccount]
        : [makeSnapshot(newAccount)];
    });
    const wrapper = mountSection(makeSection());
    await wrapper.setProps({
      section: makeSection("section-two", "investment"),
    });
    await flushPromises();

    for (const id of ["section-one", "section-two"]) {
      expect(apiMock).toHaveBeenCalledWith(`/sections/${id}/accounts`);
      expect(apiMock).toHaveBeenCalledWith(`/sections/${id}/history`);
    }
    expect(wrapper.get(".ba-account-trigger").text()).toContain(
      "Synthetic current",
    );
    finishAccounts([oldAccount]);
    finishHistory([makeSnapshot(oldAccount)]);
    await flushPromises();
    expect(wrapper.get(".ba-account-trigger").text()).toContain(
      "Synthetic current",
    );
    expect(wrapper.text()).not.toContain("Synthetic stale");
    wrapper.unmount();
  });

  it("creates, patches and deletes accounts in the section", async () => {
    const account = makeAccount();
    mockCollections([account]);
    const wrapper = mountSection(
      makeSection("section-one", "investment", {
        default_subtype: "Synthetic custom",
      }),
    );
    await flushPromises();

    await wrapper.get(".ba-topbar-actions button").trigger("click");
    let dialog = wrapper.get("dialog[open]");
    expect(dialog.get<HTMLInputElement>("label.wide input").element.value).toBe(
      "Synthetic custom",
    );
    await dialog.get("input").setValue("Synthetic new");
    await dialog.get("form").trigger("submit");
    await flushPromises();
    const path = "/sections/section-one/accounts";
    expectMutation(path, "POST", {
      name: "Synthetic new",
      platform: "",
      subtype: "Synthetic custom",
      currency: "EUR",
    });

    await wrapper.get(".ba-row-action-icon").trigger("click");
    dialog = wrapper.get("dialog[open]");
    await dialog.get("input").setValue("Synthetic edited");
    await dialog.get("form").trigger("submit");
    await flushPromises();
    expectMutation(`${path}/${account.id}`, "PATCH", {
      name: "Synthetic edited",
      platform: account.platform,
      subtype: account.subtype,
      currency: account.currency,
    });

    await wrapper.get(".ba-row-action-icon").trigger("click");
    dialog = wrapper.get("dialog[open]");
    await dialog.get(".danger").trigger("click");
    expect(
      apiMock.mock.calls.some(([, options]) => options?.method === "DELETE"),
    ).toBe(false);
    await dialog.get(".danger").trigger("click");
    await flushPromises();
    expectMutation(`${path}/${account.id}`, "DELETE");
    expect(wrapper.find("dialog[open]").exists()).toBe(false);
    wrapper.unmount();
  });

  it("creates, patches and deletes monthly snapshots with contributions disabled", async () => {
    const account = makeAccount();
    const snapshot = makeSnapshot(account);
    mockCollections([account], [snapshot]);
    const wrapper = mountSection(
      makeSection("section-one", "deposits", { allow_contributions: false }),
    );
    await flushPromises();

    expect(wrapper.text()).not.toContain("Aportación");
    await wrapper
      .get(".ba-row-action:not(.ba-row-action-icon)")
      .trigger("click");
    let dialog = wrapper.get("dialog[open]");
    expect(dialog.text()).not.toContain("Aportación");
    await dialog.get('input[type="month"]').setValue("2026-03");
    await dialog.get('input[type="number"]').setValue("260");
    await dialog.get("form").trigger("submit");
    await flushPromises();
    const path = "/sections/section-one/history";
    expectMutation(path, "POST", {
      account_id: account.id,
      date: "2026-03-31",
      value: "260",
      earnings: "0",
    });

    await wrapper.get(".ba-history-row").trigger("click");
    dialog = wrapper.get("dialog[open]");
    await dialog.get('input[type="month"]').setValue("2026-04");
    await dialog.get('input[type="number"]').setValue("270");
    await dialog.get("form").trigger("submit");
    await flushPromises();
    const detail = `${path}/${account.id}/${snapshot.date}`;
    expectMutation(detail, "PATCH", {
      date: "2026-04-30",
      value: "270",
      earnings: "10",
    });

    await wrapper.get(".ba-history-row").trigger("click");
    dialog = wrapper.get("dialog[open]");
    await dialog.get(".danger").trigger("click");
    await dialog.get(".danger").trigger("click");
    await flushPromises();
    expectMutation(detail, "DELETE");
    wrapper.unmount();
  });

  it("only offers actions permitted by the share grant", async () => {
    const editable = makeAccount("editable", {
      is_shared: true,
      can_delete: false,
      allow_contributions: false,
    });
    const viewable = makeAccount("viewable", {
      is_shared: true,
      can_edit: false,
      can_delete: false,
    });
    mockCollections(
      [viewable, editable],
      [makeSnapshot(viewable), makeSnapshot(editable)],
    );
    const wrapper = mountSection(makeSection());
    await flushPromises();

    const [editableRow, readOnlyRow] = wrapper.findAll(".ba-account-group");
    expect(editableRow.get(".ba-account-trigger").text()).toContain("editable");
    expect(readOnlyRow.find(".ba-row-action").exists()).toBe(false);
    expect(wrapper.findAll(".ba-history-row:disabled")).toHaveLength(1);
    await editableRow.get(".ba-row-action-icon").trigger("click");
    expect(wrapper.get("dialog[open]").find(".danger").exists()).toBe(false);
    await wrapper
      .get("dialog[open] footer button[type=button]")
      .trigger("click");
    await wrapper.get(".ba-topbar-actions .primary").trigger("click");
    expect(
      wrapper
        .get("dialog[open] select")
        .findAll("option")
        .map((option) => option.element.value),
    ).toEqual([editable.id]);
    expect(
      wrapper.get("dialog[open]").findAll("input[type=number]"),
    ).toHaveLength(2);

    await wrapper.setProps({ readOnly: true });
    expect(wrapper.find(".ba-topbar-actions").exists()).toBe(false);
    expect(wrapper.findAll(".ba-row-action")).toHaveLength(0);
    expect(wrapper.findAll(".ba-history-row:disabled")).toHaveLength(2);
    wrapper.unmount();
  });

  it("defaults to read-only for a viewer in the active workspace", async () => {
    const account = makeAccount();
    mockCollections([account], [makeSnapshot(account)]);
    useSessionStore().user = {
      id: "synthetic-user",
      email: "viewer@example.test",
      display_name: "Synthetic Viewer",
      role: "user",
      active_workspace_id: "workspace",
      workspaces: [
        {
          id: "workspace",
          name: "Synthetic workspace",
          slug: "workspace",
          base_currency: "EUR",
          role: "viewer",
        },
      ],
      language: "es-ES",
      preferred_language: null,
      default_language: "es-ES",
    };
    const wrapper = mountSection(makeSection());
    await flushPromises();
    expect(wrapper.find(".ba-topbar-actions").exists()).toBe(false);
    expect(wrapper.find(".ba-row-action").exists()).toBe(false);
    expect(wrapper.findAll(".ba-history-row:disabled")).toHaveLength(1);
    wrapper.unmount();
  });
});
