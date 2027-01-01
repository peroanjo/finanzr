import type {
  InstrumentKind,
  SectionEngine,
  WorkspaceSection,
} from "../../types/api";

export type AccountTrackingMode = "balance" | "traded";

export interface ShareResource {
  kind: string;
  id: string;
  name: string;
  workspace_id: string;
  workspace_name?: string;
  tracking_mode?: AccountTrackingMode | null;
  required_instrument_kinds?: InstrumentKind[];
  has_unavailable_importer?: boolean;
}

export interface ResourceShare {
  id: string;
  kind: string;
  resource_id: string;
  name: string;
  target_id: string;
  target_name: string;
  target_section_id?: string | null;
  target_section_name?: string | null;
  tracking_mode?: AccountTrackingMode | null;
  required_instrument_kinds?: InstrumentKind[];
  has_unavailable_importer?: boolean;
  access: string;
}

export interface ShareTarget {
  id: string;
  name: string;
  sections?: WorkspaceSection[];
}

export interface WorkspaceShares {
  resources: ShareResource[];
  native?: ShareResource[];
  targets: ShareTarget[];
  outgoing: ResourceShare[];
  incoming: ResourceShare[];
}

export const resourceKey = (item: { kind: string; id: string }) =>
  `${item.kind}:${item.id}`;

export function requiredSectionEngineForResource(item: {
  kind: string;
  tracking_mode?: AccountTrackingMode | null;
}): SectionEngine | null {
  if (item.kind === "manual_asset") return null;
  if (item.kind === "real_estate") return "cashflow_projects";
  if (item.kind === "account") {
    if (item.tracking_mode === "traded") return "traded_portfolio";
    if (item.tracking_mode === "balance") return "balance_accounts";
    return null;
  }
  return null;
}

export function compatibleSectionsForResource(
  item: {
    kind: string;
    tracking_mode?: AccountTrackingMode | null;
    required_instrument_kinds?: ReadonlyArray<InstrumentKind>;
    has_unavailable_importer?: boolean;
  },
  sections: ReadonlyArray<WorkspaceSection> | undefined,
): WorkspaceSection[] {
  if (item.kind === "manual_asset") return [];
  const active = (sections ?? []).filter((section) => !section.archived_at);
  const engine = requiredSectionEngineForResource(item);
  if (engine === "traded_portfolio") {
    if (item.has_unavailable_importer) return [];
    const requiredKinds = item.required_instrument_kinds ?? [];
    return active.filter((section) => {
      if (section.engine !== "traded_portfolio") return false;
      const allowed = section.config.allowed_instrument_kinds ?? [];
      return requiredKinds.every((kind) => allowed.includes(kind));
    });
  }
  if (engine) {
    return active.filter((section) => section.engine === engine);
  }
  if (item.kind === "account") {
    return active.filter(
      (section) =>
        section.engine === "balance_accounts" ||
        section.engine === "traded_portfolio",
    );
  }
  return [];
}
