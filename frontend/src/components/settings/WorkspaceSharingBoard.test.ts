import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import type { WorkspaceSection } from "../../types/api";
import WorkspaceSharingBoard from "./WorkspaceSharingBoard.vue";
import type { WorkspaceShares } from "./workspaceSharing";

const targetSections: WorkspaceSection[] = [
  {
    id: "sec-bal-1",
    workspace_id: "common",
    name: "Ahorro común",
    slug: "ahorro-comun",
    engine: "balance_accounts",
    template_key: "savings",
    patrimony_bucket: "liquid",
    icon: "wallet",
    color: "#148a62",
    sort_order: 0,
    include_in_net_worth: true,
    include_in_portfolio: false,
    archived_at: null,
    owned_resource_count: 0,
    incoming_share_count: 0,
    config: { terminology_preset: "savings", allow_contributions: true },
  },
  {
    id: "sec-bal-2",
    workspace_id: "common",
    name: "Liquidez común",
    slug: "liquidez-comun",
    engine: "balance_accounts",
    template_key: "checking_liquidity",
    patrimony_bucket: "liquid",
    icon: "landmark",
    color: "#3b679e",
    sort_order: 1,
    include_in_net_worth: true,
    include_in_portfolio: false,
    archived_at: null,
    owned_resource_count: 0,
    incoming_share_count: 0,
    config: { terminology_preset: "liquidity", allow_contributions: true },
  },
  {
    id: "sec-traded-1",
    workspace_id: "common",
    name: "Bolsa común",
    slug: "bolsa-comun",
    engine: "traded_portfolio",
    template_key: "stocks_etfs",
    patrimony_bucket: "invested",
    icon: "stocks",
    color: "#c6822c",
    sort_order: 2,
    include_in_net_worth: false,
    include_in_portfolio: true,
    archived_at: null,
    owned_resource_count: 0,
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
];

const data: WorkspaceShares = {
  resources: [
    {
      id: "available",
      kind: "account",
      name: "Synthetic savings",
      workspace_id: "private",
      tracking_mode: "balance",
    },
    {
      id: "already",
      kind: "manual_asset",
      name: "Synthetic shared asset",
      workspace_id: "private",
    },
    {
      id: "native",
      kind: "account",
      name: "Synthetic common account",
      workspace_id: "common",
      tracking_mode: "balance",
    },
  ],
  native: [
    {
      id: "native",
      kind: "account",
      name: "Synthetic common account",
      workspace_id: "common",
    },
  ],
  targets: [{ id: "common", name: "Synthetic common" }],
  incoming: [
    {
      id: "mine",
      kind: "manual_asset",
      resource_id: "already",
      name: "Synthetic shared asset",
      target_id: "common",
      target_name: "Synthetic common",
      target_section_id: null,
      target_section_name: null,
      access: "read",
    },
    {
      id: "other",
      kind: "real_estate",
      resource_id: "other-asset",
      name: "Synthetic other member property",
      target_id: "common",
      target_name: "Synthetic common",
      target_section_id: "sec-re",
      target_section_name: "Proyectos comunes",
      access: "edit",
    },
  ],
  outgoing: [
    {
      id: "mine",
      kind: "manual_asset",
      resource_id: "already",
      name: "Synthetic shared asset",
      target_id: "common",
      target_name: "Synthetic common",
      target_section_id: null,
      target_section_name: null,
      access: "read",
    },
  ],
};

function render(overrides = {}) {
  return mount(WorkspaceSharingBoard, {
    props: {
      data,
      workspaceId: "common",
      workspaceName: "Synthetic common",
      busy: false,
      error: "",
      status: "",
      ...overrides,
    },
  });
}

describe("WorkspaceSharingBoard", () => {
  it("separates available resources from original and incoming workspace resources and shows target section names", () => {
    const wrapper = render();
    expect(wrapper.findAll(".sharing-add")).toHaveLength(1);
    expect(wrapper.get(".sharing-add").text()).toContain("Synthetic savings");
    expect(wrapper.findAll(".sharing-included-row")).toHaveLength(3);
    expect(wrapper.findAll(".sharing-remove")).toHaveLength(1);
    expect(wrapper.text()).toContain("Compartido por otro miembro");
    expect(wrapper.text()).toContain("Sección: Proyectos comunes");
    expect(wrapper.text()).toContain("De este espacio");
  });

  it("shares all unshared resources even when the search hides them", async () => {
    const wrapper = render();
    await wrapper.get('input[type="search"]').setValue("other member");
    expect(wrapper.findAll(".sharing-add")).toHaveLength(0);
    await wrapper.get(".share-all").trigger("click");
    expect(wrapper.emitted("share")?.[0]).toEqual([
      [data.resources[0]],
      "read",
    ]);
  });

  it("filters compatible target sections by engine, disables incompatible resources, and emits targetSection updates", async () => {
    const sectionAwareData: WorkspaceShares = {
      resources: [
        {
          id: "bal-1",
          kind: "account",
          name: "Cuenta ahorro",
          workspace_id: "private",
          tracking_mode: "balance",
        },
        {
          id: "trd-1",
          kind: "account",
          name: "Broker acciones",
          workspace_id: "private",
          tracking_mode: "traded",
        },
        {
          id: "re-1",
          kind: "real_estate",
          name: "Proyecto sin destino",
          workspace_id: "private",
        },
        {
          id: "man-1",
          kind: "manual_asset",
          name: "Activo manual",
          workspace_id: "private",
        },
      ],
      native: [],
      targets: [
        {
          id: "common",
          name: "Synthetic common",
          sections: targetSections,
        },
      ],
      incoming: [
        {
          id: "share-bal",
          kind: "account",
          resource_id: "bal-existing",
          name: "Cuenta ya compartida",
          target_id: "common",
          target_name: "Synthetic common",
          target_section_id: "sec-bal-1",
          target_section_name: "Ahorro común",
          tracking_mode: "balance",
          access: "read",
        },
      ],
      outgoing: [
        {
          id: "share-bal",
          kind: "account",
          resource_id: "bal-existing",
          name: "Cuenta ya compartida",
          target_id: "common",
          target_name: "Synthetic common",
          target_section_id: "sec-bal-1",
          target_section_name: "Ahorro común",
          tracking_mode: "balance",
          access: "read",
        },
      ],
    };

    const wrapper = render({ data: sectionAwareData });

    // Balance account gets only balance_accounts sections
    const balSelect = wrapper.get(
      'select[aria-label="Sección destino para Cuenta ahorro"]',
    );
    expect(balSelect.findAll("option").map((o) => o.text())).toEqual([
      "Ahorro común",
      "Liquidez común",
    ]);
    await balSelect.setValue("sec-bal-2");
    await wrapper
      .get('button[aria-label="Compartir Cuenta ahorro"]')
      .trigger("click");
    expect(wrapper.emitted("share")?.[0]).toEqual([
      [sectionAwareData.resources[0]],
      "read",
      { "account:bal-1": "sec-bal-2" },
    ]);

    // Traded account gets only traded_portfolio sections
    const tradedSelect = wrapper.get(
      'select[aria-label="Sección destino para Broker acciones"]',
    );
    expect(tradedSelect.findAll("option").map((o) => o.text())).toEqual([
      "Bolsa común",
    ]);

    // Real estate has NO cashflow_projects section -> disabled with notice
    expect(
      wrapper
        .get('button[aria-label="Compartir Proyecto sin destino"]')
        .attributes("disabled"),
    ).toBeDefined();
    expect(wrapper.text()).toContain(
      "No hay ninguna sección compatible activa en Synthetic common",
    );

    // Manual asset has NO section selector and IS shareable
    expect(
      wrapper
        .find('select[aria-label="Sección destino para Activo manual"]')
        .exists(),
    ).toBe(false);
    expect(
      wrapper
        .get('button[aria-label="Compartir Activo manual"]')
        .attributes("disabled"),
    ).toBeUndefined();

    // Existing owned share allows changing target_section_id
    const existingSectionSelect = wrapper.get(
      'select[aria-label="Sección destino para Cuenta ya compartida"]',
    );
    await existingSectionSelect.setValue("sec-bal-2");
    expect(wrapper.emitted("targetSection")?.[0]).toEqual([
      sectionAwareData.incoming[0],
      "sec-bal-2",
    ]);
  });

  it("matches traded accounts strictly by required_instrument_kinds and blocks unavailable importers", () => {
    const classicSections: WorkspaceSection[] = [
      {
        id: "sec-funds",
        workspace_id: "common",
        name: "Fondos comunes",
        slug: "fondos-comunes",
        engine: "traded_portfolio",
        template_key: "funds",
        patrimony_bucket: "invested",
        icon: "funds",
        color: "#2e8b8b",
        sort_order: 0,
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
        id: "sec-stocks",
        workspace_id: "common",
        name: "Acciones comunes",
        slug: "acciones-comunes",
        engine: "traded_portfolio",
        template_key: "stocks_etfs",
        patrimony_bucket: "invested",
        icon: "stocks",
        color: "#c6822c",
        sort_order: 1,
        include_in_net_worth: false,
        include_in_portfolio: true,
        archived_at: null,
        owned_resource_count: 0,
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
        id: "sec-crypto",
        workspace_id: "common",
        name: "Cripto común",
        slug: "cripto-comun",
        engine: "traded_portfolio",
        template_key: "crypto",
        patrimony_bucket: "invested",
        icon: "crypto",
        color: "#7a66b8",
        sort_order: 2,
        include_in_net_worth: false,
        include_in_portfolio: true,
        archived_at: null,
        owned_resource_count: 0,
        incoming_share_count: 0,
        config: {
          terminology_preset: "crypto",
          allowed_instrument_kinds: ["crypto"],
          enable_transfers: false,
          enable_splits: false,
          enable_savebacks: false,
          enable_candlesticks: true,
        },
      },
    ];

    const classicData: WorkspaceShares = {
      resources: [
        {
          id: "acc-stocks",
          kind: "account",
          name: "Broker acciones",
          workspace_id: "private",
          tracking_mode: "traded",
          required_instrument_kinds: ["stock", "etf"],
          has_unavailable_importer: false,
        },
        {
          id: "acc-crypto",
          kind: "account",
          name: "Exchange cripto",
          workspace_id: "private",
          tracking_mode: "traded",
          required_instrument_kinds: ["crypto"],
          has_unavailable_importer: false,
        },
        {
          id: "acc-broken",
          kind: "account",
          name: "Broker roto",
          workspace_id: "private",
          tracking_mode: "traded",
          required_instrument_kinds: [],
          has_unavailable_importer: true,
        },
      ],
      native: [],
      targets: [
        {
          id: "common",
          name: "Classic shared",
          sections: classicSections,
        },
      ],
      incoming: [],
      outgoing: [],
    };

    const wrapper = render({
      data: classicData,
      workspaceName: "Classic shared",
    });

    const stocksOptions = wrapper
      .get('select[aria-label="Sección destino para Broker acciones"]')
      .findAll("option")
      .map((o) => o.text());
    expect(stocksOptions).toEqual(["Acciones comunes"]);

    const cryptoOptions = wrapper
      .get('select[aria-label="Sección destino para Exchange cripto"]')
      .findAll("option")
      .map((o) => o.text());
    expect(cryptoOptions).toEqual(["Cripto común"]);

    expect(
      wrapper
        .get('button[aria-label="Compartir Broker roto"]')
        .attributes("disabled"),
    ).toBeDefined();
    wrapper.unmount();

    // Target workspace with only funds marks Crypto account as incompatible
    const fundsOnlyWrapper = render({
      data: {
        ...classicData,
        resources: [classicData.resources[1]],
        targets: [
          {
            id: "common",
            name: "Funds only",
            sections: [classicSections[0]],
          },
        ],
      },
      workspaceName: "Funds only",
    });
    expect(
      fundsOnlyWrapper
        .get('button[aria-label="Compartir Exchange cripto"]')
        .attributes("disabled"),
    ).toBeDefined();
    expect(fundsOnlyWrapper.text()).toContain(
      "No hay ninguna sección compatible activa en Funds only",
    );
    fundsOnlyWrapper.unmount();
  });

  it("renders a disabled placeholder option for unplaced incoming shares so the first compatible section can be selected", async () => {
    const unplacedShare = {
      id: "share-unplaced",
      kind: "account",
      resource_id: "acc-legacy",
      name: "Cuenta sin sección",
      target_id: "common",
      target_name: "Synthetic common",
      target_section_id: null,
      target_section_name: null,
      tracking_mode: "balance" as const,
      access: "read",
    };
    const wrapper = render({
      data: {
        resources: [],
        native: [],
        targets: [
          {
            id: "common",
            name: "Synthetic common",
            sections: targetSections,
          },
        ],
        incoming: [unplacedShare],
        outgoing: [unplacedShare],
      },
    });

    const select = wrapper.get(
      'select[aria-label="Sección destino para Cuenta sin sección"]',
    );
    const options = select.findAll("option");
    expect(options[0].attributes("value")).toBe("");
    expect(options[0].attributes("disabled")).toBeDefined();
    expect(options[0].text()).toBe("Sección destino");
    expect((select.element as HTMLSelectElement).value).toBe("");

    await select.setValue("sec-bal-1");
    expect(wrapper.emitted("targetSection")?.[0]).toEqual([
      unplacedShare,
      "sec-bal-1",
    ]);
    wrapper.unmount();
  });

  it("revokes only your own grant and allows permission updates", async () => {
    const wrapper = render();
    await wrapper.get(".sharing-remove").trigger("click");
    expect(wrapper.emitted("revoke")?.[0]).toEqual([data.incoming[0]]);
    await wrapper.get(".sharing-included-row select").setValue("edit");
    expect(wrapper.emitted("permission")?.[0]).toEqual([
      data.incoming[0],
      "edit",
    ]);
  });

  it("disables sharing in an ineligible space or during a pending operation", () => {
    for (const wrapper of [
      render({ data: { ...data, targets: [] } }),
      render({ busy: true }),
    ]) {
      expect(wrapper.get(".share-all").attributes("disabled")).toBeDefined();
      expect(wrapper.get(".sharing-add").attributes("disabled")).toBeDefined();
      expect(
        wrapper.get(".sharing-controls select").attributes("disabled"),
      ).toBeDefined();
    }
  });

  it("keeps keyboard focus on a transferred resource after it changes columns", async () => {
    const wrapper = mount(WorkspaceSharingBoard, {
      attachTo: document.body,
      props: {
        data,
        workspaceId: "common",
        workspaceName: "Synthetic common",
        busy: false,
        error: "",
        status: "",
      },
    });
    const add = wrapper.get(".sharing-add");
    (add.element as HTMLButtonElement).focus();
    await add.trigger("click");
    await wrapper.setProps({ busy: true });
    const share = {
      id: "added",
      kind: "account",
      resource_id: "available",
      name: "Synthetic savings",
      target_id: "common",
      target_name: "Synthetic common",
      access: "read",
    };
    await wrapper.setProps({
      data: {
        ...data,
        incoming: [...data.incoming, share],
        outgoing: [...data.outgoing, share],
      },
      busy: false,
    });
    await flushPromises();
    expect(document.activeElement).toBe(
      wrapper.get('[aria-label="Dejar de compartir Synthetic savings"]')
        .element,
    );
    wrapper.unmount();
  });
});
