import { flushPromises } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { expect, it, vi } from "vitest";
import type { UserSession } from "../types/api";

it("keeps the displayed workspace and request context aligned after a late preferences response", async () => {
  vi.resetModules();
  const storage = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => storage.get(key) ?? null,
    setItem: (key: string, value: string) => storage.set(key, value),
  });
  setActivePinia(createPinia());
  const user = (active: string): UserSession => ({
    id: "synthetic-user",
    email: "synthetic@example.com",
    display_name: "Synthetic",
    role: "user",
    active_workspace_id: active,
    workspaces: ["private", "shared"].map((id) => ({
      id,
      name: id,
      slug: id,
      base_currency: "EUR",
      role: "owner",
    })),
    language: "en",
    preferred_language: "en",
    default_language: "en",
  });
  let finishPreferences!: (value: Response) => void;
  const fetchMock = vi.fn((url: string) => {
    if (url === "/api/auth/csrf")
      return Promise.resolve(
        new Response(JSON.stringify({ csrfToken: "synthetic-csrf" }), {
          status: 200,
        }),
      );
    if (url === "/api/auth/preferences")
      return new Promise<Response>((resolve) => {
        finishPreferences = resolve;
      });
    return Promise.resolve(
      new Response(
        JSON.stringify(url === "/api/workspaces/current" ? user("shared") : []),
        { status: 200 },
      ),
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  const { useSessionStore } = await import("./session");
  const { api } = await import("../api/client");
  const session = useSessionStore();
  session.applySession(user("private"));
  const pending = session.updateSummarySources(["savings"]);
  const assertion = expect(pending).rejects.toMatchObject({
    name: "WorkspaceContextChangedError",
  });
  await flushPromises();
  await session.selectWorkspace("shared");
  finishPreferences(
    new Response(JSON.stringify(user("private")), { status: 200 }),
  );
  await assertion;
  expect(session.user?.active_workspace_id).toBe("shared");
  await api("/savings/accounts");
  const [, request] = vi.mocked(fetch).mock.calls.at(-1)!;
  expect(new Headers(request?.headers).get("X-Workspace-ID")).toBe("shared");
});

it("exposes section getters and updates overview/portfolio preferences and starter kits", async () => {
  vi.resetModules();
  setActivePinia(createPinia());
  const events: string[] = [];
  const listeners = [
    "finanzr:summary-sources-updated",
    "finanzr:overview-preferences-updated",
    "finanzr:portfolio-preferences-updated",
    "finanzr:sections-updated",
  ];
  const handlers = listeners.map((name) => {
    const fn = () => events.push(name);
    window.addEventListener(name, fn);
    return [name, fn] as const;
  });

  const sections = [
    {
      id: "sec-2",
      workspace_id: "ws-1",
      name: "Funds",
      slug: "funds",
      engine: "traded_portfolio" as const,
      template_key: "funds",
      patrimony_bucket: "invested" as const,
      icon: "funds",
      color: "",
      sort_order: 2,
      include_in_net_worth: false,
      include_in_portfolio: true,
      archived_at: null,
      owned_resource_count: 0,
      incoming_share_count: 0,
      config: {
        terminology_preset: "funds" as const,
        allowed_instrument_kinds: ["fund" as const],
        enable_transfers: true,
        enable_splits: false,
        enable_savebacks: false,
        enable_candlesticks: false,
      },
    },
    {
      id: "sec-1",
      workspace_id: "ws-1",
      name: "Savings",
      slug: "savings",
      engine: "balance_accounts" as const,
      template_key: "savings",
      patrimony_bucket: "liquid" as const,
      icon: "wallet",
      color: "",
      sort_order: 0,
      include_in_net_worth: true,
      include_in_portfolio: false,
      archived_at: null,
      owned_resource_count: 1,
      incoming_share_count: 0,
      config: { terminology_preset: "savings" as const },
    },
    {
      id: "sec-archived",
      workspace_id: "ws-1",
      name: "Old",
      slug: "old",
      engine: "balance_accounts" as const,
      template_key: "savings",
      patrimony_bucket: "liquid" as const,
      icon: "",
      color: "",
      sort_order: 1,
      include_in_net_worth: false,
      include_in_portfolio: false,
      archived_at: "2026-01-01T00:00:00Z",
      owned_resource_count: 0,
      incoming_share_count: 0,
      config: { terminology_preset: "savings" as const },
    },
  ];

  const baseUser: UserSession = {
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
    language: "en",
    preferred_language: "en",
    default_language: "en",
    sections,
    overview_section_ids: ["sec-1"],
    overview_include_manual_assets: false,
    overview_preference_scope: "workspace_default",
    portfolio_section_ids: ["sec-2"],
    portfolio_include_manual_assets: true,
    portfolio_preference_scope: "workspace_default",
    default_starter_kit: "classic",
  };

  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    if (url === "/api/auth/csrf")
      return Promise.resolve(
        new Response(JSON.stringify({ csrfToken: "synthetic-csrf" }), {
          status: 200,
        }),
      );
    if (url === "/api/auth/preferences") {
      const body = JSON.parse(String(init?.body ?? "{}"));
      return Promise.resolve(
        new Response(JSON.stringify({ ...baseUser, ...body }), { status: 200 }),
      );
    }
    if (url === "/api/sections/apply-starter-kit") {
      return Promise.resolve(
        new Response(JSON.stringify([sections[1]]), { status: 201 }),
      );
    }
    if (url === "/api/auth/me") {
      return Promise.resolve(
        new Response(JSON.stringify(baseUser), { status: 200 }),
      );
    }
    return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
  });
  vi.stubGlobal("fetch", fetchMock);

  try {
    const { useSessionStore } = await import("./session");
    const session = useSessionStore();
    session.applySession(baseUser);

    expect(session.activeWorkspace?.id).toBe("ws-1");
    expect(session.activeRole).toBe("owner");
    expect(session.isActiveOwner).toBe(true);
    expect(session.activeSections.map((s) => s.id)).toEqual(["sec-1", "sec-2"]);

    await session.updateOverviewPreferences(["sec-1", "sec-2"], true);
    expect(session.user?.overview_section_ids).toEqual(["sec-1", "sec-2"]);
    expect(session.user?.overview_include_manual_assets).toBe(true);

    await session.updatePortfolioPreferences(["sec-2"], false);
    expect(session.user?.portfolio_section_ids).toEqual(["sec-2"]);
    expect(session.user?.portfolio_include_manual_assets).toBe(false);

    const created = await session.applyStarterKit("simple_saver");
    expect(created).toHaveLength(1);
    const reloaded = await session.reloadSections();
    expect(reloaded.map((s) => s.id)).toEqual(["sec-1", "sec-2"]);

    expect(events).toEqual([
      "finanzr:overview-preferences-updated",
      "finanzr:portfolio-preferences-updated",
      "finanzr:sections-updated",
    ]);
  } finally {
    for (const [name, fn] of handlers) {
      window.removeEventListener(name, fn);
    }
  }
});

it("detects first-run setup on restore and signs in after completeSetup", async () => {
  vi.resetModules();
  setActivePinia(createPinia());
  const createdSession: UserSession = {
    id: "admin-1",
    email: "admin@example.test",
    display_name: "Ada Lovelace",
    role: "admin",
    active_workspace_id: "ws-personal",
    workspaces: [
      {
        id: "ws-personal",
        name: "Ada Lovelace",
        slug: "personal-admin",
        base_currency: "USD",
        role: "owner",
      },
    ],
    language: "en",
    preferred_language: null,
    default_language: "en",
  };
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    if (url === "/api/auth/me")
      return Promise.resolve(
        new Response(JSON.stringify({ detail: "Unauthenticated" }), {
          status: 401,
        }),
      );
    if (url === "/api/auth/csrf")
      return Promise.resolve(
        new Response(JSON.stringify({ csrfToken: "synthetic-csrf" }), {
          status: 200,
        }),
      );
    if (url === "/api/auth/setup" && (init?.method ?? "GET") === "GET")
      return Promise.resolve(
        new Response(JSON.stringify({ needs_setup: true }), { status: 200 }),
      );
    if (url === "/api/auth/setup" && init?.method === "POST")
      return Promise.resolve(
        new Response(
          JSON.stringify({ ...createdSession, csrfToken: "fresh-csrf" }),
          { status: 201 },
        ),
      );
    return Promise.resolve(new Response(JSON.stringify({}), { status: 200 }));
  });
  vi.stubGlobal("fetch", fetchMock);

  const { useSessionStore } = await import("./session");
  const { reportingCurrency } = await import("../i18n");
  const session = useSessionStore();

  await session.restore();
  expect(session.user).toBeNull();
  expect(session.needsSetup).toBe(true);

  await session.completeSetup({
    display_name: "Ada Lovelace",
    email: "admin@example.test",
    base_currency: "USD",
    password: "a-very-safe-admin-password-2026",
    password_confirmation: "a-very-safe-admin-password-2026",
    language: "en",
  });

  expect(session.needsSetup).toBe(false);
  expect(session.user?.email).toBe("admin@example.test");
  expect(reportingCurrency.value).toBe("USD");
});
