import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { resolveLegacyRedirectTarget } from "./domain/sections";
import { useSessionStore } from "./stores/session";
import type { UserSession, WorkspaceSection } from "./types/api";

const savingsSection: WorkspaceSection = {
  id: "sec-savings",
  workspace_id: "ws-1",
  name: "Ahorro",
  slug: "mi-ahorro",
  engine: "balance_accounts",
  template_key: "savings",
  patrimony_bucket: "liquid",
  icon: "wallet",
  color: "",
  sort_order: 0,
  include_in_net_worth: true,
  include_in_portfolio: false,
  archived_at: null,
  owned_resource_count: 1,
  incoming_share_count: 0,
  config: { terminology_preset: "savings", allow_contributions: true },
};

const fundsSection: WorkspaceSection = {
  id: "sec-funds",
  workspace_id: "ws-1",
  name: "Fondos",
  slug: "fondos-indexados",
  engine: "traded_portfolio",
  template_key: "funds",
  patrimony_bucket: "invested",
  icon: "funds",
  color: "",
  sort_order: 1,
  include_in_net_worth: false,
  include_in_portfolio: true,
  archived_at: null,
  owned_resource_count: 1,
  incoming_share_count: 0,
  config: {
    terminology_preset: "funds",
    allowed_instrument_kinds: ["fund"],
    enable_transfers: true,
    enable_splits: false,
    enable_savebacks: false,
    enable_candlesticks: false,
  },
};

describe("legacy bookmark redirects", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("maps legacy paths to matching active sections and falls back to overview", () => {
    expect(
      resolveLegacyRedirectTarget("/ahorro", [savingsSection, fundsSection]),
    ).toBe("/s/mi-ahorro");
    expect(
      resolveLegacyRedirectTarget("/fondos", [savingsSection, fundsSection]),
    ).toBe("/s/fondos-indexados");
    expect(
      resolveLegacyRedirectTarget("/crypto", [savingsSection, fundsSection]),
    ).toBe("/");
    expect(
      resolveLegacyRedirectTarget("/ahorro", [
        { ...savingsSection, archived_at: "2026-01-01T00:00:00Z" },
      ]),
    ).toBe("/");
  });

  it("redirects legacy routes through the router guard using restored workspace sections", async () => {
    vi.resetModules();
    setActivePinia(createPinia());
    const user: UserSession = {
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
      sections: [savingsSection, fundsSection],
    };
    const { useSessionStore: freshSessionStore } =
      await import("./stores/session");
    const session = freshSessionStore();
    session.user = user;
    session.loading = false;

    const { router } = await import("./router");
    await router.push("/ahorro");
    expect(router.currentRoute.value.fullPath).toBe("/s/mi-ahorro");

    await router.push("/ahorro/");
    expect(router.currentRoute.value.fullPath).toBe("/s/mi-ahorro");

    await router.push("/fondos");
    expect(router.currentRoute.value.fullPath).toBe("/s/fondos-indexados");

    await router.push("/inmobiliario");
    expect(router.currentRoute.value.fullPath).toBe("/");

    await router.push("/inmobiliario/");
    expect(router.currentRoute.value.fullPath).toBe("/");

    await router.push("/portfolio");
    expect(router.currentRoute.value.fullPath).toBe("/?tab=positions");

    router.options.history.destroy();
  });

  it("redirects unauthenticated legacy bookmarks to /login", async () => {
    vi.resetModules();
    setActivePinia(createPinia());
    const { useSessionStore: freshSessionStore } =
      await import("./stores/session");
    const session = freshSessionStore();
    session.user = null;
    session.loading = false;

    const { router } = await import("./router");
    await router.push("/ahorro");
    expect(router.currentRoute.value.fullPath).toBe("/login");

    await router.push("/setup");
    expect(router.currentRoute.value.fullPath).toBe("/login");
    router.options.history.destroy();
  });

  it("redirects every route to /setup on a fresh installation with no users", async () => {
    vi.resetModules();
    setActivePinia(createPinia());
    const { useSessionStore: freshSessionStore } =
      await import("./stores/session");
    const session = freshSessionStore();
    session.user = null;
    session.needsSetup = true;
    session.loading = false;

    const { router } = await import("./router");
    await router.push("/");
    expect(router.currentRoute.value.fullPath).toBe("/setup");

    await router.push("/login");
    expect(router.currentRoute.value.fullPath).toBe("/setup");

    await router.push("/ahorro");
    expect(router.currentRoute.value.fullPath).toBe("/setup");
    router.options.history.destroy();
  });
});

// Keep static import referenced for typecheck clarity
void useSessionStore;
