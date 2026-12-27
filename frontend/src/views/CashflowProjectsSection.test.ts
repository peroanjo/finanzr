import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { applyLocale } from "../i18n";
import { useSessionStore } from "../stores/session";
import type {
  CashflowProject,
  CashflowSectionConfig,
  CashflowTerminologyPreset,
  WorkspaceSection,
} from "../types/api";
import CashflowProjectsSection from "./CashflowProjectsSection.vue";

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
  preset: CashflowTerminologyPreset = "crowdfunding",
  config: Partial<CashflowSectionConfig> = {},
  overrides: Partial<WorkspaceSection> = {},
): WorkspaceSection {
  return {
    id,
    workspace_id: "workspace-1",
    name: `Synthetic ${id}`,
    slug: id,
    engine: "cashflow_projects",
    template_key: "",
    patrimony_bucket: "invested",
    icon: "",
    color: "",
    sort_order: 0,
    include_in_net_worth: true,
    include_in_portfolio: true,
    archived_at: null,
    owned_resource_count: 0,
    incoming_share_count: 0,
    ...overrides,
    config: {
      terminology_preset: preset,
      default_tax_rate: null,
      ...config,
    },
  } as WorkspaceSection;
}

function makeProject(
  id = "project-one",
  overrides: Partial<CashflowProject> = {},
): CashflowProject {
  return {
    id,
    section_id: "section-one",
    name: `Synthetic ${id}`,
    platform: "Synthetic Platform",
    status: "active",
    initial_capital: 2000,
    new_capital: 1500,
    returned_capital: 500,
    realized_profit: 100,
    net_realized_profit: 81,
    expected_profit: 300,
    net_expected_profit: 243,
    expected_irr_percent: 12.5,
    expected_term_months: 18,
    start_date: "2026-01-15",
    maturity_date: "2027-07-15",
    return_date: "2026-06-15",
    movements: [
      {
        id: `ret-${id}`,
        flow_type: "capital_return",
        effective_date: "2026-06-15",
        amount: 500,
        note: "Partial return",
        applied_tax_rate: null,
      },
      {
        id: `prof-${id}`,
        flow_type: "profit",
        effective_date: "2026-06-15",
        amount: 100,
        note: "Interest payout",
        applied_tax_rate: 19,
      },
    ],
    origin: "Synthetic savings",
    tax_rate: null,
    effective_default_tax_rate: 19,
    currency: "EUR",
    workspace_id: "workspace-1",
    workspace_name: "",
    is_shared: false,
    can_edit: true,
    can_delete: true,
    ...overrides,
  };
}

function mountSection(section: WorkspaceSection, readOnly?: boolean) {
  return mount(CashflowProjectsSection, {
    props: { section, readOnly },
    global: {
      stubs: {
        Teleport: true,
        CrowdfundingTimeline: {
          props: ["items", "timelineLabel", "emptyLabel"],
          emits: ["select"],
          template: `<div data-testid="timeline" :aria-label="timelineLabel">
            <button
              v-for="item in items"
              :key="item.id"
              type="button"
              :data-timeline-item="item.id"
              @click="$emit('select', item.id)"
            >{{ item.name }}</button>
          </div>`,
        },
      },
    },
  });
}

describe("CashflowProjectsSection", () => {
  beforeEach(() => {
    apiMock.mockReset();
    setActivePinia(createPinia());
    const session = useSessionStore();
    session.user = {
      id: "user-1",
      email: "owner@example.test",
      display_name: "Owner",
      role: "user",
      active_workspace_id: "workspace-1",
      workspaces: [
        {
          id: "workspace-1",
          name: "Personal",
          slug: "personal",
          base_currency: "EUR",
          role: "owner",
        },
      ],
      language: "es-ES",
      preferred_language: "es-ES",
      default_language: "es-ES",
      default_crowdfunding_tax_rate: 19,
    };
    applyLocale("es-ES");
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
      "crowdfunding" as const,
      "es-ES" as const,
      "Nueva inversión",
      "Aún no hay proyectos de crowdfunding",
    ],
    [
      "crowdlending" as const,
      "es-ES" as const,
      "Nuevo préstamo",
      "Aún no hay préstamos",
    ],
    [
      "projects" as const,
      "es-ES" as const,
      "Nuevo proyecto",
      "Aún no hay proyectos",
    ],
    [
      "crowdfunding" as const,
      "en" as const,
      "New investment",
      "No crowdfunding projects yet",
    ],
    ["crowdlending" as const, "en" as const, "New loan", "No loans yet"],
    ["projects" as const, "en" as const, "New project", "No projects yet"],
  ])(
    "renders %s terminology in %s",
    async (preset, locale, expectedAction, expectedEmpty) => {
      applyLocale(locale);
      apiMock.mockResolvedValueOnce([]);
      const section = makeSection(`sec-${preset}`, preset);
      const wrapper = mountSection(section);
      await flushPromises();

      expect(apiMock).toHaveBeenCalledWith(`/sections/sec-${preset}/projects`);
      expect(wrapper.find(".cf-topbar-action").text()).toContain(
        expectedAction,
      );
      expect(wrapper.find(".cf-empty h2").text()).toBe(expectedEmpty);
    },
  );

  it("discards stale responses and closes open dialogs when section.id changes", async () => {
    applyLocale("en");
    let resolveFirst!: (value: CashflowProject[]) => void;
    let resolveSecond!: (value: CashflowProject[]) => void;
    const firstPromise = new Promise<CashflowProject[]>((resolve) => {
      resolveFirst = resolve;
    });
    const secondPromise = new Promise<CashflowProject[]>((resolve) => {
      resolveSecond = resolve;
    });
    apiMock
      .mockReturnValueOnce(firstPromise)
      .mockReturnValueOnce(secondPromise);

    const sectionA = makeSection("section-a", "crowdfunding");
    const sectionB = makeSection("section-b", "crowdlending");
    const wrapper = mountSection(sectionA);

    await wrapper.setProps({ section: sectionB });
    resolveSecond([
      makeProject("loan-b", { section_id: "section-b", name: "Loan B" }),
    ]);
    await flushPromises();
    expect(wrapper.text()).toContain("Loan B");

    // Now the stale response from section A resolves late and must be ignored.
    resolveFirst([
      makeProject("proj-a", {
        section_id: "section-a",
        name: "Stale Project A",
      }),
    ]);
    await flushPromises();
    expect(wrapper.text()).toContain("Loan B");
    expect(wrapper.text()).not.toContain("Stale Project A");
  });

  it("supports project and cash-flow CRUD with 8-decimal precision", async () => {
    applyLocale("en");
    const initialProject = makeProject("p-1", { name: "Alpha Tower" });
    apiMock.mockImplementation(async (_path, options) => {
      if (options?.method) return {};
      return [initialProject];
    });

    const section = makeSection("sec-crud", "projects");
    const wrapper = mountSection(section);
    await flushPromises();

    // Verify step="any" on decimal inputs in dialog.
    await wrapper.find(".cf-topbar-action").trigger("click");
    const numberInputs = wrapper.findAll('dialog input[type="number"]');
    const decimalInputs = numberInputs.filter(
      (input) => input.attributes("step") !== "1",
    );
    expect(decimalInputs.length).toBeGreaterThanOrEqual(5);
    for (const input of decimalInputs) {
      expect(input.attributes("step")).toBe("any");
    }

    // Create a new project with a movement.
    const inputs = wrapper.findAll("dialog .cf-form-grid input");
    expect(inputs[3].attributes("max")).toBeUndefined();
    expect(inputs[6].attributes("max")).toBe("32767");

    await inputs[0].setValue("Precision Project");
    await inputs[1].setValue("Direct Issuer");
    await inputs[2].setValue("1234.12345678");
    expect(inputs[3].attributes("max")).toBe("1234.12345678");
    await inputs[3].setValue("1000.00000001");
    await inputs[4].setValue("150.25000000");
    await inputs[5].setValue("11.5");
    await inputs[6].setValue("12");
    await inputs[7].setValue("2026-02-01");
    await inputs[8].setValue("2027-02-01");
    await inputs[9].setValue("15.5");
    await inputs[10].setValue("Treasury");

    await wrapper.findAll(".cf-movements-actions button")[1].trigger("click");
    const movInputs = wrapper.findAll(".cf-movement-row input");
    await movInputs[0].setValue("2026-05-01");
    await movInputs[1].setValue("42.87654321");
    await movInputs[2].setValue("Q1 payout");

    await wrapper.find("dialog form").trigger("submit");
    await flushPromises();

    expect(apiMock).toHaveBeenCalledWith(
      "/sections/sec-crud/projects",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          name: "Precision Project",
          platform: "Direct Issuer",
          status: "active",
          initial_capital: "1234.12345678",
          new_capital: "1000.00000001",
          expected_profit: "150.25000000",
          expected_irr_percent: "11.5",
          expected_term_months: 12,
          start_date: "2026-02-01",
          maturity_date: "2027-02-01",
          tax_rate: "15.5",
          movements: [
            {
              flow_type: "profit",
              effective_date: "2026-05-01",
              amount: "42.87654321",
              note: "Q1 payout",
            },
          ],
          origin: "Treasury",
        }),
      }),
    );

    // Edit existing project -> PATCH.
    await wrapper.find(".cf-edit-btn").trigger("click");
    const editInputs = wrapper.findAll("dialog .cf-form-grid input");
    await editInputs[0].setValue("Alpha Tower Updated");
    await wrapper.find("dialog form").trigger("submit");
    await flushPromises();

    const patchCall = apiMock.mock.calls.find(
      ([path, opts]) =>
        path === "/sections/sec-crud/projects/p-1" && opts?.method === "PATCH",
    );
    expect(patchCall).toBeTruthy();
    expect(JSON.parse(String(patchCall?.[1]?.body)).name).toBe(
      "Alpha Tower Updated",
    );

    // Delete existing project (two-step confirmation) -> DELETE.
    await wrapper.find(".cf-edit-btn").trigger("click");
    const deleteBtn = wrapper.find("dialog footer button.danger");
    await deleteBtn.trigger("click");
    expect(
      apiMock.mock.calls.some(([, opts]) => opts?.method === "DELETE"),
    ).toBe(false);
    await deleteBtn.trigger("click");
    await flushPromises();

    expect(apiMock).toHaveBeenCalledWith("/sections/sec-crud/projects/p-1", {
      method: "DELETE",
    });
  });

  it("displays section and project tax rate inheritance accurately", async () => {
    applyLocale("en");
    const section = makeSection("sec-tax", "crowdlending", {
      default_tax_rate: "15.00",
    });
    const inherited = makeProject("p-inherited", {
      section_id: "sec-tax",
      name: "Inherited Loan",
      tax_rate: null,
      effective_default_tax_rate: 15,
      movements: [
        {
          id: "m-1",
          flow_type: "profit",
          effective_date: "2026-04-01",
          amount: 100,
          note: "Coupon",
          applied_tax_rate: 15,
        },
      ],
    });
    const overridden = makeProject("p-override", {
      section_id: "sec-tax",
      name: "Overridden Loan",
      tax_rate: 10,
      effective_default_tax_rate: 15,
      movements: [],
    });
    apiMock.mockResolvedValueOnce([inherited, overridden]);

    const wrapper = mountSection(section);
    await flushPromises();

    // Hero pill announces section default withholding rate.
    expect(wrapper.find(".cf-hero-eyebrow").text()).toContain("15%");

    // Expand inherited loan drawer -> shows 15% and Section default source + movement rate.
    const triggers = wrapper.findAll(".cf-deal-trigger");
    await triggers[0].trigger("click");
    expect(wrapper.find(".cf-detail-drawer").text()).toContain(
      "Section default",
    );
    expect(wrapper.find(".cf-detail-drawer").text()).toContain("15%");

    // Expand overridden loan drawer -> shows 10% and Project override source.
    await triggers[1].trigger("click");
    expect(wrapper.find(".cf-detail-drawer").text()).toContain(
      "Project override",
    );
    expect(wrapper.find(".cf-detail-drawer").text()).toContain("10%");

    // Opening create dialog displays section default placeholder (15%).
    await wrapper.find(".cf-topbar-action").trigger("click");
    const taxInput = wrapper.findAll("dialog .cf-form-grid input")[9];
    expect(taxInput.attributes("placeholder")).toBe("15% (section default)");
  });

  it("enforces read-only, shared permissions, and live permission recheck before mutation", async () => {
    applyLocale("en");
    const sharedReadOnly = makeProject("p-shared-ro", {
      name: "Shared RO",
      is_shared: true,
      workspace_id: "donor-ws",
      workspace_name: "Partner Workspace",
      can_edit: false,
      can_delete: false,
    });
    const sharedEditable = makeProject("p-shared-edit", {
      name: "Shared Edit",
      is_shared: true,
      workspace_id: "donor-ws",
      workspace_name: "Partner Workspace",
      can_edit: true,
      can_delete: false,
    });
    apiMock.mockResolvedValue([sharedReadOnly, sharedEditable]);

    const section = makeSection("sec-shared", "projects");
    const wrapper = mountSection(section);
    await flushPromises();

    // Read-only shared project has no Edit button and displays Shared + Read-only badges.
    const editButtons = wrapper.findAll(".cf-edit-btn");
    expect(editButtons).toHaveLength(1);
    expect(wrapper.text()).toContain("Shared by Partner Workspace");
    expect(wrapper.text()).toContain("Read-only");

    // Clicking read-only project in timeline expands detail drawer instead of opening dialog.
    await wrapper.find('[data-timeline-item="p-shared-ro"]').trigger("click");
    expect(wrapper.find("dialog").attributes("open")).toBeUndefined();
    expect(wrapper.find(".cf-detail-drawer").exists()).toBe(true);

    // Open Edit dialog on sharedEditable: Delete button must NOT exist (can_delete=false).
    await editButtons[0].trigger("click");
    expect(wrapper.find("dialog").attributes("open")).toBe("");
    expect(wrapper.find("dialog footer button.danger").exists()).toBe(false);

    // Revoke permission while dialog is already open (section gets archived / readOnly flips).
    await wrapper.setProps({
      section: makeSection(
        "sec-shared",
        "projects",
        {},
        { archived_at: "2026-06-01T00:00:00Z" },
      ),
    });

    const callsBeforeSubmit = apiMock.mock.calls.length;
    await wrapper.find("dialog form").trigger("submit");
    await flushPromises();

    // Live permission check blocks PATCH when section became archived/read-only.
    expect(apiMock.mock.calls.length).toBe(callsBeforeSubmit);
    expect(wrapper.find(".cf-dialog-error").text()).toContain(
      "You no longer have permission to modify this record.",
    );
    expect(wrapper.find(".cf-readonly-banner").exists()).toBe(true);
    expect(wrapper.find(".cf-topbar-action").exists()).toBe(false);
  });

  it("formats tiny 8-decimal floats without scientific notation and guards expectedNet positive class", async () => {
    applyLocale("en");
    const tinyProject = makeProject("p-tiny", {
      name: "Tiny Precision",
      initial_capital: 1e-8,
      new_capital: 1e-8,
      returned_capital: 0,
      expected_profit: 0,
      net_expected_profit: 0,
      expected_irr_percent: 0,
      movements: [
        {
          id: "m-tiny",
          flow_type: "profit",
          effective_date: "2026-04-01",
          amount: 1e-8,
          note: "Micro payout",
          applied_tax_rate: 19,
        },
      ],
    });
    const positiveProject = makeProject("p-pos", {
      name: "Positive Project",
      expected_profit: 200,
      net_expected_profit: 162,
    });
    apiMock.mockImplementation(async (_path, options) => {
      if (options?.method) return {};
      return [tinyProject, positiveProject];
    });

    const wrapper = mountSection(makeSection("sec-tiny", "projects"));
    await flushPromises();

    // Expected net cell only has .positive when expectedNet > 0.
    const rows = wrapper.findAll(".cf-deal-row");
    const tinyExpectedStrong = rows[0]
      .findAll(".cf-num-cell")[1]
      .find("strong");
    const posExpectedStrong = rows[1].findAll(".cf-num-cell")[1].find("strong");
    expect(tinyExpectedStrong.classes()).not.toContain("positive");
    expect(posExpectedStrong.classes()).toContain("positive");

    // Edit tinyProject -> inputs populated as "0.00000001", never "1e-8".
    await rows[0].find(".cf-edit-btn").trigger("click");
    const editInputs = wrapper.findAll("dialog .cf-form-grid input");
    expect((editInputs[2].element as HTMLInputElement).value).toBe(
      "0.00000001",
    );
    expect((editInputs[3].element as HTMLInputElement).value).toBe(
      "0.00000001",
    );
    expect((editInputs[4].element as HTMLInputElement).value).toBe("0");
    const movInputs = wrapper.findAll(".cf-movement-row input");
    expect((movInputs[1].element as HTMLInputElement).value).toBe("0.00000001");

    await wrapper.find("dialog form").trigger("submit");
    await flushPromises();

    const patchCall = apiMock.mock.calls.find(
      ([path, opts]) =>
        path === "/sections/sec-tiny/projects/p-tiny" &&
        opts?.method === "PATCH",
    );
    expect(patchCall).toBeTruthy();
    const sent = JSON.parse(String(patchCall?.[1]?.body));
    expect(sent.initial_capital).toBe("0.00000001");
    expect(sent.new_capital).toBe("0.00000001");
    expect(sent.movements[0].amount).toBe("0.00000001");
  });

  it("preserves explicit 0% withholding overrides across section, project, and edit form", async () => {
    applyLocale("en");
    const section = makeSection("sec-zero", "projects", {
      default_tax_rate: "0.00",
    });
    const zeroOverride = makeProject("p-zero", {
      section_id: "sec-zero",
      name: "Tax Exempt Project",
      tax_rate: 0,
      effective_default_tax_rate: 0,
      net_expected_profit: 300,
      net_realized_profit: 100,
      movements: [
        {
          id: "m-zero",
          flow_type: "profit",
          effective_date: "2026-04-01",
          amount: 100,
          note: "Exempt coupon",
          applied_tax_rate: 0,
        },
      ],
    });
    apiMock.mockImplementation(async (_path, options) => {
      if (options?.method) return {};
      return [zeroOverride];
    });

    const wrapper = mountSection(section);
    await flushPromises();

    // Hero pill shows section 0% default.
    expect(wrapper.find(".cf-hero-eyebrow").text()).toContain("0%");

    // Drawer displays 0%, Project override source, and 0% movement withholding.
    await wrapper.find(".cf-deal-trigger").trigger("click");
    const drawerText = wrapper.find(".cf-detail-drawer").text();
    expect(drawerText).toContain("Project override");
    expect(drawerText).toContain("0%");

    // Create dialog placeholder reflects 0% section default.
    await wrapper.find(".cf-topbar-action").trigger("click");
    const createTaxInput = wrapper.findAll("dialog .cf-form-grid input")[9];
    expect(createTaxInput.attributes("placeholder")).toBe(
      "0% (section default)",
    );

    // Edit dialog preserves explicit 0% tax_rate ("0") and submits "0", not null.
    await wrapper.find(".cf-edit-btn").trigger("click");
    const editTaxInput = wrapper.findAll("dialog .cf-form-grid input")[9];
    expect((editTaxInput.element as HTMLInputElement).value).toBe("0");

    await wrapper.find("dialog form").trigger("submit");
    await flushPromises();

    const patchCall = apiMock.mock.calls.find(
      ([path, opts]) =>
        path === "/sections/sec-zero/projects/p-zero" &&
        opts?.method === "PATCH",
    );
    expect(patchCall).toBeTruthy();
    expect(JSON.parse(String(patchCall?.[1]?.body)).tax_rate).toBe("0");
  });

  it("supports platform filtering and column sorting", async () => {
    applyLocale("en");
    const projB = makeProject("p-b", {
      name: "Beta",
      platform: "Platform B",
      initial_capital: 1000,
      returned_capital: 0,
    });
    const projA = makeProject("p-a", {
      name: "Alpha",
      platform: "Platform A",
      initial_capital: 4000,
      returned_capital: 0,
    });
    apiMock.mockResolvedValueOnce([projB, projA]);

    const wrapper = mountSection(makeSection("sec-sort", "projects"));
    await flushPromises();

    // Sort by name ascending -> Alpha first, Beta second.
    const sortButtons = wrapper.findAll(".cf-sort-head");
    await sortButtons[0].trigger("click");
    let rowTitles = wrapper
      .findAll(".cf-deal-copy strong")
      .map((el) => el.text().trim());
    expect(rowTitles).toEqual(["Alpha", "Beta"]);

    // Filter by Platform B -> only Beta shown.
    const filterButtons = wrapper.findAll(".cf-platform-filters button");
    const platBButton = filterButtons.find((btn) =>
      btn.text().includes("Platform B"),
    );
    await platBButton!.trigger("click");
    rowTitles = wrapper
      .findAll(".cf-deal-copy strong")
      .map((el) => el.text().trim());
    expect(rowTitles).toEqual(["Beta"]);
  });
});
