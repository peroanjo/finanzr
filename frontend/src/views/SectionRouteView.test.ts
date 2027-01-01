import { flushPromises, mount, RouterLinkStub } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { reactive } from "vue";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { applyLocale } from "../i18n";
import { useSessionStore } from "../stores/session";
import type { UserSession, WorkspaceSection } from "../types/api";

const routeState = reactive({
  params: { slug: "ahorro" } as Record<string, string>,
});

vi.mock("vue-router", () => ({
  RouterLink: RouterLinkStub,
  useRoute: () => routeState,
}));

vi.mock("./BalanceAccountsSection.vue", () => ({
  default: {
    name: "BalanceAccountsSection",
    props: ["section"],
    template:
      '<div data-testid="balance-engine">{{ section.id }}:{{ section.name }}</div>',
  },
}));

vi.mock("./TradedPortfolioSection.vue", () => ({
  default: {
    name: "TradedPortfolioSection",
    props: ["section"],
    template:
      '<div data-testid="traded-engine">{{ section.id }}:{{ section.name }}</div>',
  },
}));

vi.mock("./CashflowProjectsSection.vue", () => ({
  default: {
    name: "CashflowProjectsSection",
    props: ["section"],
    template:
      '<div data-testid="cashflow-engine">{{ section.id }}:{{ section.name }}</div>',
  },
}));

const sections: WorkspaceSection[] = [
  {
    id: "sec-balance",
    workspace_id: "ws-1",
    name: "Ahorro",
    slug: "ahorro",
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
  },
  {
    id: "sec-traded",
    workspace_id: "ws-1",
    name: "Cartera mixta",
    slug: "cartera-mixta",
    engine: "traded_portfolio",
    template_key: "mixed_portfolio",
    patrimony_bucket: "invested",
    icon: "layers",
    color: "",
    sort_order: 1,
    include_in_net_worth: true,
    include_in_portfolio: true,
    archived_at: null,
    owned_resource_count: 2,
    incoming_share_count: 0,
    config: {
      terminology_preset: "mixed",
      allowed_instrument_kinds: ["fund", "stock", "etf", "crypto"],
      enable_transfers: true,
      enable_splits: true,
      enable_savebacks: true,
      enable_candlesticks: true,
    },
  },
  {
    id: "sec-cashflow",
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
    owned_resource_count: 1,
    incoming_share_count: 0,
    config: { terminology_preset: "crowdfunding", default_tax_rate: null },
  },
];

function seedSession() {
  const session = useSessionStore();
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
    sections,
  };
  session.user = user;
  session.loading = false;
}

describe("SectionRouteView", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    applyLocale("es-ES");
    routeState.params.slug = "ahorro";
    seedSession();
  });

  it("dispatches all three financial engines reactively based on route slug", async () => {
    const { default: SectionRouteView } =
      await import("./SectionRouteView.vue");
    const wrapper = mount(SectionRouteView);
    await flushPromises();

    expect(wrapper.get('[data-testid="balance-engine"]').text()).toBe(
      "sec-balance:Ahorro",
    );

    routeState.params.slug = "cartera-mixta";
    await flushPromises();
    expect(wrapper.get('[data-testid="traded-engine"]').text()).toBe(
      "sec-traded:Cartera mixta",
    );

    routeState.params.slug = "crowdfunding";
    await flushPromises();
    expect(wrapper.get('[data-testid="cashflow-engine"]').text()).toBe(
      "sec-cashflow:Crowdfunding",
    );
    wrapper.unmount();
  });

  it("renders a localized not-found card with a link back to overview for unknown slugs", async () => {
    routeState.params.slug = "missing-section";
    const { default: SectionRouteView } =
      await import("./SectionRouteView.vue");
    const wrapper = mount(SectionRouteView);
    await flushPromises();

    expect(wrapper.get(".sr-not-found h2").text()).toBe(
      "Sección no encontrada",
    );
    expect(wrapper.getComponent(RouterLinkStub).props("to")).toBe("/");

    applyLocale("en");
    await flushPromises();
    expect(wrapper.get(".sr-not-found h2").text()).toBe("Section not found");
    expect(wrapper.get(".sr-back-link").text()).toBe("Back to overview");
    wrapper.unmount();
  });
});
