import { describe, expect, it } from "vitest";
import type { WorkspaceSection } from "../../types/api";
import SettingsPortfolioSourcesPanel from "./SettingsPortfolioSourcesPanel.vue";
import { mountWithTestI18n } from "./testI18n";

const sampleSections: WorkspaceSection[] = [
  {
    id: "sec-balance",
    workspace_id: "ws-1",
    name: "Ahorro líquido",
    slug: "savings",
    engine: "balance_accounts",
    template_key: "savings",
    patrimony_bucket: "liquid",
    icon: "wallet",
    color: "#148a62",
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
    name: "Acciones y ETF",
    slug: "stocks",
    engine: "traded_portfolio",
    template_key: "stocks_etfs",
    patrimony_bucket: "invested",
    icon: "stocks",
    color: "#c6822c",
    sort_order: 1,
    include_in_net_worth: false,
    include_in_portfolio: true,
    archived_at: null,
    owned_resource_count: 2,
    incoming_share_count: 0,
    config: {
      terminology_preset: "stocks",
      allowed_instrument_kinds: ["stock", "etf"],
      enable_transfers: false,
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
    color: "#b96b54",
    sort_order: 2,
    include_in_net_worth: true,
    include_in_portfolio: true,
    archived_at: null,
    owned_resource_count: 1,
    incoming_share_count: 0,
    config: { terminology_preset: "crowdfunding", default_tax_rate: null },
  },
];

describe("SettingsPortfolioSourcesPanel", () => {
  it("allows selecting balance_accounts + traded_portfolio + manual assets and emits save/reset", async () => {
    const wrapper = mountWithTestI18n(SettingsPortfolioSourcesPanel, {
      props: {
        sections: sampleSections,
        includedSectionIds: ["sec-traded"],
        includeManualAssets: true,
        scope: "workspace_default",
        canManage: true,
        busy: false,
        error: "",
        success: "",
      },
    });

    expect(wrapper.text()).toContain("Ahorro líquido");
    expect(wrapper.text()).toContain("Acciones y ETF");
    expect(wrapper.text()).toContain("Crowdfunding");
    expect(wrapper.text()).toContain("Activos manuales");
    expect(wrapper.text()).toContain(
      "Siguiendo los predeterminados del espacio",
    );

    const checkboxes = wrapper.findAll('input[type="checkbox"]');
    expect(checkboxes).toHaveLength(4);
    // Include balance_accounts alongside traded_portfolio + manual assets
    await checkboxes[0].setValue(true);

    await wrapper.get(".section-prefs-save").trigger("click");
    expect(wrapper.emitted("save")?.[0]).toEqual([
      ["sec-balance", "sec-traded"],
      true,
    ]);

    await wrapper.get(".section-prefs-reset").trigger("click");
    expect(wrapper.emitted("reset")).toHaveLength(1);
  });

  it("shows personal scope and allows viewers (canManage=true) while disabling demo (canManage=false)", async () => {
    const wrapper = mountWithTestI18n(SettingsPortfolioSourcesPanel, {
      props: {
        sections: sampleSections,
        includedSectionIds: ["sec-balance", "sec-traded"],
        includeManualAssets: false,
        scope: "personal",
        canManage: true,
        busy: false,
        error: "",
        success: "",
      },
    });

    expect(wrapper.text()).toContain("Preferencia personal");
    expect(
      wrapper.get(".section-prefs-save").attributes("disabled"),
    ).toBeUndefined();

    await wrapper.setProps({ canManage: false });
    expect(
      wrapper.get(".section-prefs-save").attributes("disabled"),
    ).toBeDefined();
    expect(
      wrapper.get(".section-prefs-reset").attributes("disabled"),
    ).toBeDefined();
  });
});
