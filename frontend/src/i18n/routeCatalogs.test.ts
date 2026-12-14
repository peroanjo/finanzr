import { flushPromises } from "@vue/test-utils";
import { nextTick } from "vue";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SupportedLocale } from "./index";

vi.mock("chart.js", () => {
  const names =
    "ArcElement BarController BarElement CategoryScale DoughnutController Filler Legend LineController LineElement LinearScale PointElement ScatterController Tooltip";
  class Chart {
    static register() {}
    destroy() {}
    update() {}
  }
  return { ...Object.fromEntries(names.split(" ").map((n) => [n, {}])), Chart };
});

const LOCALES: readonly SupportedLocale[] = ["es-ES", "en"];
const noop = () => {};

function createStorage(initial: Record<string, string> = {}) {
  const store = new Map(Object.entries(initial));
  return {
    clear: () => store.clear(),
    getItem: (k: string) => store.get(k) ?? null,
    removeItem: (k: string) => void store.delete(k),
    setItem: (k: string, v: string) => void store.set(k, v),
  };
}

function minimalApiPayload(
  path: string,
  multiWs: boolean,
  language: SupportedLocale,
): unknown {
  if (path === "/auth/me") {
    const ws = (id: string, name: string, shared: boolean) => ({
      id,
      name,
      is_personal: !shared,
      is_shared: shared,
      base_currency: "EUR",
      role: shared ? "editor" : "owner",
    });
    return {
      id: "u1",
      role: "admin",
      active_workspace_id: "ws-1",
      language,
      summary_sources: [],
      summary_source_keys: ["savings", "crowdfunding"],
      workspaces: [
        ws("ws-1", "Private", false),
        ...(multiWs ? [ws("ws-2", "Shared", true)] : []),
      ],
    };
  }
  if (path === "/overview") {
    const z =
      "total_savings total_investments total_real_estate net_worth total_interest";
    const summary = {
      ...Object.fromEntries(z.split(" ").map((k) => [k, 0])),
      summary_sources: [],
      source_breakdown: [],
    };
    return { summary, history: [] };
  }
  if (path === "/portfolio-analysis") return { total: 0, items: [] };
  if (path.startsWith("/fund-analysis"))
    return { positions: [], realized_pnl: 0 };
  if (/^\/((fund|stock|crypto)-performance|fx-rates\/chart)/.test(path))
    return { data: [] };
  if (path.startsWith("/fx-rates/convert"))
    return { rate: 1, converted_amount: 0, original_amount: 0 };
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

let activeCleanup: (() => void) | null = null;
let warnSpy: ReturnType<typeof vi.spyOn> | null = null;

async function bootRoute(
  path: string,
  auth = true,
  multiWs = false,
  language: SupportedLocale = "es-ES",
) {
  vi.resetModules();
  const json = (body: unknown, status = 200) => ({
    ok: status < 400,
    status,
    json: async () => body,
  });
  vi.stubGlobal("localStorage", createStorage({ "finanzr-language": "es-ES" }));
  vi.stubGlobal("sessionStorage", createStorage());
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener: noop,
    removeEventListener: noop,
  }));
  vi.stubGlobal("ResizeObserver", function () {
    return { observe: noop, unobserve: noop, disconnect: noop };
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      const apiPath = url.startsWith("/api") ? url.slice(4) : url;
      return apiPath === "/auth/me" && !auth
        ? json({ detail: "Unauthenticated" }, 401)
        : json(minimalApiPayload(apiPath, multiWs, language));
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
  warnSpy?.mockRestore();
  warnSpy = vi.spyOn(console, "warn").mockImplementation((...args) => {
    warnings.push(args.map(String).join(" "));
  });

  await import("../main");
  const { router } = await import("../router");
  await router.isReady();
  await settle();
  expect(router.currentRoute.value.path).toBe(path);

  const root = document.getElementById("app")!;
  activeCleanup = () => {
    (
      root as HTMLElement & { __vue_app__?: { unmount: () => void } }
    ).__vue_app__?.unmount();
    router.options.history.destroy();
    document.body.innerHTML = "";
  };
  return {
    root,
    text: (sel: string) => root.querySelector(sel)?.textContent ?? "",
    expectClean: () => {
      expect(missing).toEqual([]);
      expect(warnings).toEqual([]);
    },
    expectKeys: (registered: boolean, ...keys: string[]) => {
      for (const key of keys) {
        for (const loc of LOCALES)
          expect(i18n.global.te(key, loc), `${loc}:${key}`).toBe(registered);
      }
    },
    switchLocale: async (loc: SupportedLocale) => {
      applyLocale(loc, false);
      await settle(2);
      expect(document.documentElement.lang).toBe(loc);
    },
  };
}

const INV_DIALOG_KEYS = [
  "shared.movementEditor.addTitle",
  "shared.movementEditor.buy",
  "shared.movementDelete.title",
  "shared.importDialog.title",
  "shared.importPanel.importStatement",
] as const;

const DIALOG_KEYS: Record<string, readonly string[]> = {
  "/inmobiliario": [
    "realEstate.editor.createTitle",
    "realEstate.editor.editTitle",
    "common.type",
    "common.confirmDeletion",
  ],
  "/fondos": INV_DIALOG_KEYS,
  "/acciones": ["shared.assetEditor.addInvestment", ...INV_DIALOG_KEYS],
  "/crypto": ["shared.assetEditor.addCrypto", ...INV_DIALOG_KEYS],
};

const DIRECT_ROUTES: readonly [string, string, string, string, boolean?][] = [
  ["/login", "login.netWorth", "Entrar", "Sign in", false],
  ["/design-preview", "shared.designPreview.now", "Resumen", "Overview", false],
  ["/", "overview.netWorth", "Patrimonio neto", "Net worth"],
  ["/ahorro", "savings.loading", "Cuentas de ahorro", "Savings accounts"],
  [
    "/inversiones",
    "investmentBalances.pnl",
    "Cuentas de inversión",
    "Investment accounts",
  ],
  ["/portfolio", "portfolio.loading", "Portfolio", "Portfolio"],
  ["/inmobiliario", "realEstate.liveCapital", "Crowdfunding", "Crowdfunding"],
  ["/fondos", "funds.accounts.all", "Fondos", "Funds"],
  ["/acciones", "stocks.loadingAria", "Acciones y ETF", "Stocks & ETFs"],
  ["/crypto", "crypto.ranges.oneYear", "Crypto", "Crypto"],
  ["/divisas", "currencies.title", "Divisas", "Currencies"],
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
    async (path, ownKey, es, en, auth = true) => {
      const app = await bootRoute(path, auth);
      app.expectKeys(true, ownKey, ...(DIALOG_KEYS[path] ?? []));
      app.expectKeys(
        false,
        ...DIRECT_ROUTES.filter(([route]) => route !== path).map(([, k]) => k),
        "settings.title",
        ...(path === "/inmobiliario" ? ["shared.movementEditor.addTitle"] : []),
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
    const settingsKeys = [
      "settings.title",
      "overview.sources.savings",
      "version.title",
      "workspace.title",
    ];
    app.expectKeys(
      false,
      "settings.title",
      "overview.sources.savings",
      "overview.netWorth",
    );

    (app.root.querySelector(".sidebar-settings-button") as HTMLElement).click();
    const dialog = await waitFor(() =>
      app.root.querySelector('[role="dialog"]'),
    );

    app.expectKeys(true, ...settingsKeys);
    app.expectKeys(false, "overview.netWorth", "funds.accounts.all");

    const areas = dialog.querySelectorAll<HTMLElement>(
      ".settings-primary button",
    );
    expect(areas.length).toBe(7);
    areas[1].click();
    await settle();
    expect(dialog.textContent).toContain("Cuentas de ahorro");
    app.expectClean();

    await app.switchLocale("en");
    expect(dialog.textContent).toContain("Savings accounts");
    app.expectClean();
  });
});
