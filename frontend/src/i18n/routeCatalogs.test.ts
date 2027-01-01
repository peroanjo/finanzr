import { flushPromises } from "@vue/test-utils";
import { nextTick } from "vue";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SupportedLocale as Locale } from "./index";

const noop = () => {};

vi.mock("chart.js", () => {
  const names =
    "ArcElement BarController BarElement CategoryScale DoughnutController Filler Legend LineController LineElement LinearScale PointElement ScatterController Tooltip";
  class Chart {
    static register = noop;
    destroy = noop;
    update = noop;
  }
  return { ...Object.fromEntries(names.split(" ").map((n) => [n, {}])), Chart };
});

const LOCALES: readonly Locale[] = ["es-ES", "en"];

function createStorage(initial: Record<string, string> = {}) {
  const store = new Map(Object.entries(initial));
  return {
    clear: () => store.clear(),
    getItem: (k: string) => store.get(k) ?? null,
    removeItem: (k: string) => void store.delete(k),
    setItem: (k: string, v: string) => void store.set(k, v),
  };
}

const SAMPLE_SECTIONS = [
  {
    id: "sec-savings",
    workspace_id: "ws-1",
    name: "Savings",
    slug: "savings",
    engine: "balance_accounts",
    template_key: "savings",
    patrimony_bucket: "liquid",
    icon: "wallet",
    color: "",
    sort_order: 0,
    include_in_net_worth: true,
    include_in_portfolio: false,
    archived_at: null,
    owned_resource_count: 0,
    incoming_share_count: 0,
    config: { terminology_preset: "savings", allow_contributions: true },
  },
  {
    id: "sec-funds",
    workspace_id: "ws-1",
    name: "Funds",
    slug: "funds",
    engine: "traded_portfolio",
    template_key: "funds",
    patrimony_bucket: "invested",
    icon: "funds",
    color: "",
    sort_order: 1,
    include_in_net_worth: false,
    include_in_portfolio: true,
    archived_at: null,
    owned_resource_count: 0,
    incoming_share_count: 0,
    config: {
      terminology_preset: "funds",
      allowed_instrument_kinds: ["fund"],
      enable_transfers: true,
      enable_splits: false,
      enable_savebacks: false,
      enable_candlesticks: false,
    },
  },
  {
    id: "sec-crowdfunding",
    workspace_id: "ws-1",
    name: "Crowdfunding",
    slug: "crowdfunding",
    engine: "cashflow_projects",
    template_key: "real_estate_crowdfunding",
    patrimony_bucket: "invested",
    icon: "building",
    color: "",
    sort_order: 2,
    include_in_net_worth: true,
    include_in_portfolio: true,
    archived_at: null,
    owned_resource_count: 0,
    incoming_share_count: 0,
    config: { terminology_preset: "crowdfunding", default_tax_rate: null },
  },
];

function apiPayload(path: string, multiWs: boolean, language: Locale): unknown {
  if (path === "/auth/me") {
    const ws = (id: string, name: string, is_shared: boolean) => ({
      id,
      name,
      slug: id,
      role: "owner",
      is_personal: !is_shared,
      is_shared,
      base_currency: "EUR",
    });
    return {
      id: "u1",
      role: "admin",
      active_workspace_id: "ws-1",
      language,
      sections: SAMPLE_SECTIONS,
      overview_section_ids: ["sec-savings", "sec-crowdfunding"],
      overview_include_manual_assets: false,
      overview_preference_scope: "workspace_default",
      portfolio_section_ids: ["sec-funds", "sec-crowdfunding"],
      portfolio_include_manual_assets: true,
      portfolio_preference_scope: "workspace_default",
      default_starter_kit: "classic",
      summary_sources: [],
      summary_source_keys: ["savings", "crowdfunding"],
      workspaces: [
        ws("ws-1", "Private", false),
        ...(multiWs ? [ws("ws-2", "Shared", true)] : []),
      ],
    };
  }
  if (path === "/overview") {
    const zeros = Object.fromEntries(
      "total_savings total_investments total_real_estate net_worth total_interest"
        .split(" ")
        .map((k) => [k, 0]),
    );
    return {
      summary: {
        ...zeros,
        has_cashflow_sections: false,
        section_breakdown: [],
        summary_sources: [],
        source_breakdown: [],
      },
      history: [],
    };
  }
  if (path.startsWith("/portfolio-analysis")) return { total: 0, items: [] };
  if (/^\/sections\/[^/]+\/analysis/.test(path))
    return {
      positions: [],
      realized_pnl: 0,
      realized_pnl_by_kind: {},
      base_currency: "EUR",
      allowed_instrument_kinds: ["fund"],
    };
  if (/^\/sections\/[^/]+\/performance/.test(path))
    return { data: [], range: "1y", account_id: "all", base_currency: "EUR" };
  if (path.startsWith("/fx-rates/chart")) return { data: [] };
  if (path.startsWith("/fx-rates/convert"))
    return { rate: 1, converted_amount: 0, original_amount: 0 };
  if (path === "/analytics/catalog")
    return {
      base_currency: "EUR",
      can_publish: true,
      metrics: [],
      series_metrics: [],
      widget_types: ["time_series", "breakdown", "table", "kpi"],
      groupings: ["total", "instrument", "position"],
      ranges: ["1y", "all"],
      granularities: ["auto", "month", "day"],
      presets: [],
      assets: {
        sections: [],
        instruments: [],
        manual_assets: [],
        available_filters: { asset_classes: [], currencies: [], kinds: [] },
      },
      benchmarks: {
        curated: [],
        custom: [],
        instruments: [],
      },
    };
  if (path === "/auth/setup") return { needs_setup: false };
  if (path === "/analytics/boards") return [];
  return [];
}

async function settle(rounds = 3) {
  for (let i = 0; i < rounds; i += 1) {
    await flushPromises();
    await nextTick();
  }
}

async function waitFor<T>(query: () => T | null | undefined): Promise<T> {
  for (let i = 0; i < 20; i += 1) {
    const value = query();
    if (value) return value;
    await new Promise((resolve) => setTimeout(resolve, 10));
    await settle(2);
  }
  throw new Error("Timed out waiting for async UI element");
}

function attachStrictMissing(i18n: typeof import("./index").i18n) {
  const missing: string[] = [];
  (i18n.global.fallbackLocale as { value: unknown }).value = false;
  Object.assign(i18n.global, { missingWarn: true, fallbackWarn: true });
  i18n.global.setMissingHandler((_loc, key) => {
    missing.push(`${i18n.global.locale.value}:${key}`);
    return key;
  });
  return missing;
}

type VueRoot = HTMLElement & { __vue_app__?: { unmount: () => void } };
let activeCleanup: (() => void) | null = null;
let warnSpy: ReturnType<typeof vi.spyOn> | null = null;

async function bootRoute(
  path: string,
  auth = true,
  multiWs = false,
  lang: Locale = "es-ES",
  expectedPath = path,
  needsSetup = false,
) {
  vi.resetModules();
  const res = (body: unknown, status = 200) => ({
    ok: status < 400,
    status,
    json: async () => body,
  });
  const obs = { observe: noop, unobserve: noop, disconnect: noop };
  vi.stubGlobal("localStorage", createStorage({ "finanzr-language": "es-ES" }));
  vi.stubGlobal("sessionStorage", createStorage());
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener: noop,
    removeEventListener: noop,
  }));
  vi.stubGlobal("ResizeObserver", function () {
    return obs;
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const apiPath = String(input).replace(/^\/api/, "");
      if (apiPath === "/auth/me" && !auth)
        return res({ detail: "Unauthenticated" }, 401);
      if (apiPath === "/auth/setup") return res({ needs_setup: needsSetup });
      return res(apiPayload(apiPath, multiWs, lang));
    }),
  );

  document.body.innerHTML = '<div id="app"></div>';
  window.history.replaceState({}, "", `/app${path}`);

  // Import i18n before main.ts to verify setup.ts isolation and disable fallback.
  const { i18n, applyLocale } = await import("./index");
  for (const loc of LOCALES)
    expect(Object.keys(i18n.global.getLocaleMessage(loc))).toEqual([]);

  const missing = attachStrictMissing(i18n);
  const warnings: string[] = [];
  warnSpy = vi
    .spyOn(console, "warn")
    .mockImplementation((...a) => void warnings.push(a.map(String).join(" ")));

  await import("../main");
  const { router } = await import("../router");
  await router.isReady();
  await vi.dynamicImportSettled();
  await settle();
  expect(router.currentRoute.value.path).toBe(expectedPath);

  const root = document.getElementById("app") as VueRoot;
  activeCleanup = () => {
    root.__vue_app__?.unmount();
    router.options.history.destroy();
    document.body.innerHTML = "";
  };
  return {
    root,
    text: (sel: string) => root.querySelector(sel)?.textContent ?? "",
    expectClean: () =>
      expect({ missing, warnings }).toEqual({ missing: [], warnings: [] }),
    expectKeys: (registered: boolean, ...keys: string[]) => {
      for (const key of keys)
        for (const loc of LOCALES)
          expect(i18n.global.te(key, loc), `${loc}:${key}`).toBe(registered);
    },
    switchLocale: async (loc: Locale) => {
      applyLocale(loc, false);
      await settle(2);
      expect(document.documentElement.lang).toBe(loc);
    },
  };
}

const DIALOG_KEYS: Record<string, readonly string[]> = {
  "/s/crowdfunding": [
    "cashflowSection.hero.newMoney",
    "common.type",
    "common.confirmDeletion",
  ],
  "/s/funds": [
    "shared.importDialog.title",
    "shared.importPanel.importStatement",
    "tradedSection.labels.summary",
  ],
};

const DIRECT_ROUTES: readonly [
  string,
  string,
  string,
  string,
  boolean?,
  boolean?,
][] = [
  [
    "/setup",
    "setup.heading",
    "Crear cuenta de administrador",
    "Create administrator account",
    false,
    true,
  ],
  ["/login", "login.netWorth", "Entrar", "Sign in", false],
  ["/design-preview", "shared.designPreview.now", "Resumen", "Overview", false],
  ["/", "overview.netWorth", "Patrimonio neto", "Net worth"],
  [
    "/s/savings",
    "balanceSection.presets.savings.newAccount",
    "Savings",
    "Savings",
  ],
  ["/s/funds", "tradedSection.presets.funds.positions", "Funds", "Funds"],
  [
    "/s/crowdfunding",
    "cashflowSection.liveCapital",
    "Crowdfunding",
    "Crowdfunding",
  ],
  ["/divisas", "currencies.title", "Divisas", "Currencies"],
  ["/analisis", "analytics.title", "Análisis", "Analytics"],
];

describe("route i18n catalogs on direct entry", () => {
  afterEach(() => {
    activeCleanup?.();
    activeCleanup = null;
    warnSpy?.mockRestore();
    warnSpy = null;
    vi.unstubAllGlobals();
    window.history.replaceState({}, "", "/");
    document.title = "";
  });

  it("reports missing keys in every locale without masking via fallback", async () => {
    vi.resetModules();
    const { applyLocale, i18n } = await import("./index");
    const missing = attachStrictMissing(i18n);
    i18n.global.mergeLocaleMessage("en", { probe: { onlyEn: "EN" } });
    i18n.global.mergeLocaleMessage("es-ES", { probe: { onlyEs: "ES" } });

    applyLocale("es-ES", false);
    expect(i18n.global.t("probe.onlyEn")).toBe("probe.onlyEn");
    applyLocale("en", false);
    expect(i18n.global.t("probe.onlyEs")).toBe("probe.onlyEs");
    expect(missing).toEqual(["es-ES:probe.onlyEn", "en:probe.onlyEs"]);
  });

  it("uses the session language over the stored language on direct entry", async () => {
    const app = await bootRoute("/", true, false, "en");
    expect(document.documentElement.lang).toBe("en");
    expect(app.root.textContent).toContain("Net worth");
    app.expectClean();
  });

  it.each(DIRECT_ROUTES)(
    "boots %s directly, isolates catalogs, checks dialog keys, and switches es-ES <-> en",
    async (path, ownKey, es, en, auth = true, needsSetup = false) => {
      const app = await bootRoute(path, auth, false, "es-ES", path, needsSetup);
      app.expectKeys(true, ownKey, ...(DIALOG_KEYS[path] ?? []));
      app.expectKeys(
        false,
        ...DIRECT_ROUTES.filter(([route]) => route !== path).map(([, k]) => k),
        "settings.title",
      );

      expect(app.root.textContent).toContain(es);
      app.expectClean();
      await app.switchLocale("en");
      expect(app.root.textContent).toContain(en);
      app.expectClean();
      await app.switchLocale("es-ES");
      expect(app.root.textContent).toContain(es);
      app.expectClean();
    },
  );

  it("resolves AppShell cross-catalog keys on /divisas with multi-workspace", async () => {
    const app = await bootRoute("/divisas", true, true);
    const checks = [
      ["es-ES", "Divisas", "entorno local", "Privado", "Shared · Compartido"],
      ["en", "Currencies", "local environment", "Private", "Shared · Shared"],
    ] as const;
    for (const [loc, heading, build, visibility, sharedOption] of checks) {
      if (loc !== "es-ES") await app.switchLocale(loc);
      expect(app.text(".app-topbar h1")).toBe(heading);
      expect(document.title).toBe(`${heading} · Finanzr`);
      expect(app.text(".app-build-info")).toContain(build);
      expect(app.text(".workspace-visibility")).toBe(visibility);
      expect(app.text(".workspace-picker select")).toContain(sharedOption);
      app.expectClean();
    }
  });

  it("loads Settings and overview.sources lazily from /divisas without preloading Overview", async () => {
    const app = await bootRoute("/divisas");
    const q = (sel: string) => app.root.querySelector<HTMLElement>(sel);
    app.expectKeys(false, "settings.title", "overview.sources.savings");
    app.expectKeys(false, "overview.netWorth");

    q(".sidebar-settings-button")!.click();
    const dialog = await waitFor(() => q('[role="dialog"]'));

    app.expectKeys(true, "settings.title", "overview.sources.savings");
    app.expectKeys(true, "version.title", "workspace.title");
    app.expectKeys(
      false,
      "overview.netWorth",
      "tradedSection.presets.funds.positions",
    );

    const areas = dialog.querySelectorAll(".settings-primary button");
    expect(areas.length).toBe(7);
    (areas[1] as HTMLElement).click();
    await settle();
    expect(dialog.textContent).toContain("Secciones del espacio");
    const sectionTabs = dialog.querySelectorAll(".settings-secondary button");
    (sectionTabs[1] as HTMLElement).click();
    await settle();
    expect(dialog.textContent).toContain("Activos manuales");
    app.expectClean();

    await app.switchLocale("en");
    expect(dialog.textContent).toContain("Manual assets");
    app.expectClean();
  });

  it("soft-redirects legacy bookmarks to matching dynamic sections or overview cleanly", async () => {
    const app = await bootRoute("/ahorro", true, false, "es-ES", "/s/savings");
    expect(app.text(".app-topbar h1")).toBe("Savings");
    app.expectClean();

    activeCleanup?.();
    activeCleanup = null;

    const fallbackApp = await bootRoute("/crypto", true, false, "es-ES", "/");
    expect(fallbackApp.text(".app-topbar h1")).toBe("Resumen");
    fallbackApp.expectClean();
  });
});
