import { flushPromises } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import type { WorkspaceSection } from "../../types/api";
import SettingsSummarySourcesPanel from "./SettingsSummarySourcesPanel.vue";
import { mountWithTestI18n } from "./testI18n";

const sourceKeys = [
  "savings",
  "manual_investments",
  "funds",
  "stocks",
  "crypto",
  "crowdfunding",
  "manual_assets",
] as const;

const sampleSections: WorkspaceSection[] = [
  {
    id: "sec-savings",
    workspace_id: "ws-1",
    name: "Ahorro",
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
    id: "sec-funds",
    workspace_id: "ws-1",
    name: "Fondos",
    slug: "funds",
    engine: "traded_portfolio",
    template_key: "funds",
    patrimony_bucket: "invested",
    icon: "funds",
    color: "#2e8b8b",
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
  },
];

describe("SettingsSummarySourcesPanel", () => {
  it("transfers selected sources and emits the explicit save intent in legacy fallback mode", async () => {
    const wrapper = mountWithTestI18n(SettingsSummarySourcesPanel, {
      props: {
        summarySources: ["savings", "crowdfunding"],
        summarySourceKeys: [...sourceKeys],
        scopeLabel: "Installation",
        canManage: true,
        busy: false,
        error: "",
        success: "",
      },
    });

    const available = wrapper.findAll('[role="option"]')[0];
    await available.trigger("click");
    await wrapper
      .find('[aria-label="Incluir fuentes seleccionadas"]')
      .trigger("click");
    expect(wrapper.emitted("update")?.[0]).toEqual([
      ["savings", "manual_investments", "crowdfunding"],
    ]);

    await wrapper.get(".summary-sources-save").trigger("click");
    expect(wrapper.emitted("save")?.[0]).toEqual([["savings", "crowdfunding"]]);
    await flushPromises();
  });

  it("keeps listbox navigation and save controls accessible in legacy fallback mode", async () => {
    const wrapper = mountWithTestI18n(SettingsSummarySourcesPanel, {
      props: {
        summarySources: ["savings"],
        summarySourceKeys: [...sourceKeys],
        scopeLabel: "Installation",
        canManage: true,
        busy: false,
        error: "",
        success: "",
      },
      attachTo: document.body,
    });

    const available = wrapper
      .findAll('[role="listbox"]')[0]
      .findAll('[role="option"]');
    await available[0].trigger("focus");
    await available[0].trigger("keydown", { key: "End" });
    await flushPromises();
    expect(document.activeElement).toBe(available.at(-1)!.element);
    expect(
      wrapper.get(".summary-sources-save").attributes("disabled"),
    ).toBeUndefined();
    wrapper.unmount();
  });

  it("renders dynamic section toggles, manual assets, scope badge, save and reset when workspace has sections", async () => {
    const wrapper = mountWithTestI18n(SettingsSummarySourcesPanel, {
      props: {
        sections: sampleSections,
        includedSectionIds: ["sec-savings"],
        includeManualAssets: false,
        preferenceScope: "personal",
        scopeLabel: "Personal",
        canManage: true,
        busy: false,
        error: "",
        success: "",
      },
    });

    expect(wrapper.find('[role="listbox"]').exists()).toBe(false);
    expect(wrapper.text()).toContain("Preferencia personal");
    expect(wrapper.text()).toContain("Ahorro");
    expect(wrapper.text()).toContain("Fondos");
    expect(wrapper.text()).toContain("Activos manuales");

    const checkboxes = wrapper.findAll('input[type="checkbox"]');
    expect(checkboxes).toHaveLength(3);
    await checkboxes[1].setValue(true);
    await checkboxes[2].setValue(true);

    await wrapper.get(".summary-sources-save").trigger("click");
    expect(wrapper.emitted("saveSections")?.[0]).toEqual([
      ["sec-savings", "sec-funds"],
      true,
    ]);

    await wrapper.get(".summary-sources-reset").trigger("click");
    expect(wrapper.emitted("resetSections")).toHaveLength(1);
  });
});
