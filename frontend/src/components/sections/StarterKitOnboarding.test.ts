import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../../api/client";
import { applyLocale } from "../../i18n";
import { useSessionStore } from "../../stores/session";
import type { SectionTemplatesResponse, UserSession } from "../../types/api";
import StarterKitOnboarding from "./StarterKitOnboarding.vue";

vi.mock("../../api/client", () => ({
  api: vi.fn(),
  isWorkspaceContextChangedError: () => false,
  json: (method: string, body: unknown) => ({
    method,
    body: JSON.stringify(body),
  }),
  setWorkspaceContext: vi.fn(),
}));

const apiMock = vi.mocked(api);

const catalogResponse: SectionTemplatesResponse = {
  templates: [
    {
      key: "savings",
      name: "Ahorro",
      description: "Registra saldos de ahorro.",
      engine: "balance_accounts",
      patrimony_bucket: "liquid",
      include_in_net_worth: true,
      include_in_portfolio: false,
      config: { terminology_preset: "savings", allow_contributions: true },
    },
    {
      key: "checking_liquidity",
      name: "Cuentas corrientes y efectivo",
      description: "Registra el dinero disponible.",
      engine: "balance_accounts",
      patrimony_bucket: "liquid",
      include_in_net_worth: true,
      include_in_portfolio: false,
      config: { terminology_preset: "liquidity", allow_contributions: true },
    },
    {
      key: "mixed_portfolio",
      name: "Cartera mixta",
      description: "Registra fondos, acciones, ETF y criptomonedas juntos.",
      engine: "traded_portfolio",
      patrimony_bucket: "invested",
      include_in_net_worth: false,
      include_in_portfolio: true,
      config: {
        terminology_preset: "mixed",
        allowed_instrument_kinds: ["fund", "stock", "etf", "crypto"],
        enable_transfers: true,
        enable_splits: true,
        enable_savebacks: true,
        enable_candlesticks: true,
      },
    },
  ],
  starter_kits: [
    {
      key: "simple_saver",
      name: "Ahorro sencillo",
      description: "Saldos de ahorro y efectivo.",
      template_keys: ["savings", "checking_liquidity"],
    },
    {
      key: "mixed_investor",
      name: "Inversión mixta",
      description: "Saldos y cartera mixta.",
      template_keys: ["savings", "mixed_portfolio"],
    },
    {
      key: "empty",
      name: "Vacío",
      description: "Empieza con un espacio vacío.",
      template_keys: [],
    },
  ],
};

function makeSession(role: "owner" | "editor" | "viewer"): UserSession {
  return {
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
        role,
      },
    ],
    language: "es-ES",
    preferred_language: "es-ES",
    default_language: "es-ES",
    sections: [],
  };
}

describe("StarterKitOnboarding", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    applyLocale("es-ES");
    apiMock.mockReset();
    apiMock.mockResolvedValue(catalogResponse);
  });

  it("lets a workspace owner browse starter kits with preview pills and apply one", async () => {
    const session = useSessionStore();
    session.user = makeSession("owner");
    const applySpy = vi.spyOn(session, "applyStarterKit").mockResolvedValue([]);

    const wrapper = mount(StarterKitOnboarding);
    await flushPromises();

    expect(apiMock).toHaveBeenCalledWith("/section-templates");
    const kits = wrapper.findAll(".sk-kit");
    expect(kits).toHaveLength(2);
    expect(kits[0].text()).toContain("Ahorro sencillo");
    expect(kits[0].findAll(".sk-pill").map((p) => p.text())).toEqual([
      "Ahorro",
      "Cuentas corrientes y efectivo",
    ]);

    await kits[1].get(".sk-apply-btn").trigger("click");
    await flushPromises();

    expect(applySpy).toHaveBeenCalledWith("mixed_investor");
    expect(wrapper.emitted("applied")).toEqual([["mixed_investor"]]);

    const openSettingsSpy = vi.fn();
    window.addEventListener("finanzr:open-settings", openSettingsSpy);
    await wrapper.get(".sk-custom-btn").trigger("click");
    expect(openSettingsSpy).toHaveBeenCalledTimes(1);
    expect((openSettingsSpy.mock.calls[0][0] as CustomEvent).detail).toEqual({
      area: "sections",
    });
    window.removeEventListener("finanzr:open-settings", openSettingsSpy);
    wrapper.unmount();
  });

  it("shows a waiting message for viewer and editor roles without fetching templates", async () => {
    const session = useSessionStore();
    session.user = makeSession("viewer");

    const wrapper = mount(StarterKitOnboarding);
    await flushPromises();

    expect(apiMock).not.toHaveBeenCalled();
    expect(wrapper.find(".sk-waiting").exists()).toBe(true);
    expect(wrapper.text()).toContain("Este workspace aún no tiene secciones");

    applyLocale("en");
    await flushPromises();
    expect(wrapper.text()).toContain("This workspace has no sections yet");
    wrapper.unmount();
  });
});
