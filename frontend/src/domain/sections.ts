import type {
  PatrimonyBucket,
  SectionEngine,
  WorkspaceSection,
} from "../types/api";

export const LEGACY_PATH_TO_TEMPLATE_KEY: Record<string, string> = {
  "/ahorro": "savings",
  "/inversiones": "investment_accounts",
  "/fondos": "funds",
  "/acciones": "stocks_etfs",
  "/crypto": "crypto",
  "/inmobiliario": "real_estate_crowdfunding",
};

const TEMPLATE_ICON_MAP: Record<string, string> = {
  savings: "wallet",
  checking_liquidity: "landmark",
  investment_accounts: "trend",
  deposits: "piggy-bank",
  pension_plans_balance: "shield",
  funds: "funds",
  stocks_etfs: "stocks",
  stocks_only: "stocks",
  etfs_only: "layers",
  crypto: "crypto",
  mixed_portfolio: "layers",
  real_estate_crowdfunding: "building",
  crowdlending_p2p: "handshake",
  fixed_maturity_projects: "calendar",
};

const ENGINE_ICON_MAP: Record<SectionEngine, string> = {
  balance_accounts: "wallet",
  traded_portfolio: "trend",
  cashflow_projects: "building",
};

const TEMPLATE_COLOR_MAP: Record<string, string> = {
  savings: "var(--ov-src-savings, #148a62)",
  checking_liquidity: "var(--ov-src-savings, #148a62)",
  investment_accounts: "var(--ov-src-manual-investments, #3b679e)",
  deposits: "var(--ov-src-savings, #148a62)",
  pension_plans_balance: "var(--ov-src-manual-investments, #3b679e)",
  funds: "var(--ov-src-funds, #2e8b8b)",
  stocks_etfs: "var(--ov-src-stocks, #c6822c)",
  stocks_only: "var(--ov-src-stocks, #c6822c)",
  etfs_only: "var(--ov-src-funds, #2e8b8b)",
  crypto: "var(--ov-src-crypto, #7a66b8)",
  mixed_portfolio: "var(--ov-src-funds, #2e8b8b)",
  real_estate_crowdfunding: "var(--ov-src-crowdfunding, #b96b54)",
  crowdlending_p2p: "var(--ov-src-crowdfunding, #b96b54)",
  fixed_maturity_projects: "var(--ov-src-crowdfunding, #b96b54)",
};

const SECTION_FALLBACK_PALETTE = [
  "var(--ov-src-savings, #148a62)",
  "var(--ov-src-manual-investments, #3b679e)",
  "var(--ov-src-funds, #2e8b8b)",
  "var(--ov-src-stocks, #c6822c)",
  "var(--ov-src-crypto, #7a66b8)",
  "var(--ov-src-crowdfunding, #b96b54)",
  "var(--ov-src-manual-assets, #687882)",
];

export function templateIcon(
  templateKey: string,
  engine?: SectionEngine,
): string {
  if (templateKey && TEMPLATE_ICON_MAP[templateKey]) {
    return TEMPLATE_ICON_MAP[templateKey];
  }
  if (engine && ENGINE_ICON_MAP[engine]) {
    return ENGINE_ICON_MAP[engine];
  }
  return "wallet";
}

export function sectionIcon(
  section: Pick<WorkspaceSection, "icon" | "engine"> & {
    template_key?: string;
  },
): string {
  const explicit = section.icon?.trim();
  if (explicit) return explicit;
  return templateIcon(section.template_key ?? "", section.engine);
}

export function sectionAccentColor(
  section: {
    color?: string;
    template_key?: string;
    engine?: SectionEngine;
    patrimony_bucket?: PatrimonyBucket;
  },
  index = 0,
): string {
  const explicit = section.color?.trim();
  if (explicit) return explicit;
  if (section.template_key && TEMPLATE_COLOR_MAP[section.template_key]) {
    return TEMPLATE_COLOR_MAP[section.template_key];
  }
  if (section.patrimony_bucket === "liquid") {
    return "var(--ov-src-savings, #148a62)";
  }
  if (section.engine === "cashflow_projects") {
    return "var(--ov-src-crowdfunding, #b96b54)";
  }
  return SECTION_FALLBACK_PALETTE[index % SECTION_FALLBACK_PALETTE.length];
}

export function resolveLegacyRedirectTarget(
  legacyPath: string,
  sections: ReadonlyArray<WorkspaceSection>,
): string {
  const normalizedPath = legacyPath.replace(/\/+$/, "") || "/";
  const templateKey = LEGACY_PATH_TO_TEMPLATE_KEY[normalizedPath];
  if (!templateKey) return "/";
  const match = sections.find(
    (section) => !section.archived_at && section.template_key === templateKey,
  );
  return match ? `/s/${match.slug}` : "/";
}
