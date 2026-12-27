export interface Workspace {
  id: string;
  name: string;
  slug: string;
  is_personal?: boolean;
  is_shared?: boolean;
  base_currency: string;
  role: "owner" | "editor" | "viewer";
}
export type SectionEngine =
  "balance_accounts" | "traded_portfolio" | "cashflow_projects";

export type PatrimonyBucket = "liquid" | "invested";

export type BalanceTerminologyPreset =
  "savings" | "liquidity" | "investment" | "deposits" | "pension" | "generic";

export interface BalanceSectionConfig {
  terminology_preset?: BalanceTerminologyPreset;
  allow_contributions?: boolean;
  default_subtype?: string;
}

export interface TradedSectionConfig {
  terminology_preset: "mixed" | "funds" | "stocks" | "etfs" | "crypto";
  allowed_instrument_kinds: Array<"fund" | "stock" | "etf" | "crypto">;
  enable_transfers: boolean;
  enable_splits: boolean;
  enable_savebacks: boolean;
  exclude_savebacks?: boolean;
  enable_candlesticks: boolean;
}

export type CashflowTerminologyPreset =
  "projects" | "crowdfunding" | "crowdlending";

export interface CashflowSectionConfig {
  terminology_preset: CashflowTerminologyPreset;
  default_tax_rate: string | null;
}

interface WorkspaceSectionMetadata {
  id: string;
  workspace_id: string;
  name: string;
  slug: string;
  template_key: string;
  patrimony_bucket: PatrimonyBucket;
  icon: string;
  color: string;
  sort_order: number;
  include_in_net_worth: boolean;
  include_in_portfolio: boolean;
  archived_at: string | null;
  owned_resource_count: number;
  incoming_share_count: number;
}

export type WorkspaceSection = WorkspaceSectionMetadata &
  (
    | { engine: "balance_accounts"; config: BalanceSectionConfig }
    | { engine: "traded_portfolio"; config: TradedSectionConfig }
    | { engine: "cashflow_projects"; config: CashflowSectionConfig }
  );

export interface BalanceAccount {
  id: string;
  section_id: string;
  name: string;
  platform: string;
  subtype: string;
  currency: string;
  tracking_mode: "balance";
  workspace_id: string;
  workspace_name: string;
  is_shared: boolean;
  can_edit: boolean;
  can_delete: boolean;
  allow_contributions: boolean;
}

export interface BalanceSnapshot {
  id: string;
  account_id: string;
  date: string;
  value: string;
  contribution: string;
  earnings: string;
  currency: string;
  base_currency: string;
  base_value: number | null;
  base_contribution: number | null;
  base_earnings: number | null;
  fx_rate_to_base: number | null;
  fx_rate_date: string | null;
  fx_source: string;
}

export type SectionPreferenceScope = "personal" | "workspace_default";

export interface SectionTemplateItem {
  key: string;
  name: string;
  description: string;
  engine: SectionEngine;
  patrimony_bucket: PatrimonyBucket;
  include_in_net_worth: boolean;
  include_in_portfolio: boolean;
  config: BalanceSectionConfig | TradedSectionConfig | CashflowSectionConfig;
}

export interface StarterKitItem {
  key: string;
  name: string;
  description: string;
  template_keys: string[];
}

export interface SectionTemplatesResponse {
  templates: SectionTemplateItem[];
  starter_kits: StarterKitItem[];
}

export interface SectionBreakdownItem {
  section_id: string;
  slug: string;
  name: string;
  engine: SectionEngine;
  patrimony_bucket: PatrimonyBucket;
  icon: string;
  color: string;
  value: number;
  included: boolean;
}

export type OverviewSectionBreakdownItem = SectionBreakdownItem;

export interface UserSession {
  id: string;
  email: string;
  display_name: string;
  role: "admin" | "user" | "demo";
  active_workspace_id: string | null;
  workspaces: Workspace[];
  language: "es-ES" | "en";
  preferred_language: "es-ES" | "en" | null;
  default_language: "es-ES" | "en";
  default_crowdfunding_tax_rate?: number;
  sections?: WorkspaceSection[];
  needs_onboarding?: boolean;
  overview_section_ids?: string[];
  overview_include_manual_assets?: boolean;
  overview_preference_scope?: SectionPreferenceScope;
  portfolio_section_ids?: string[];
  portfolio_include_manual_assets?: boolean;
  portfolio_preference_scope?: SectionPreferenceScope;
  default_starter_kit?: string;
  summary_sources?: SummarySourceKey[];
  summary_sources_scope?: "personal" | "installation";
  default_summary_sources?: SummarySourceKey[];
  summary_source_keys?: SummarySourceKey[];
}
export type SummarySourceKey =
  | "savings"
  | "manual_investments"
  | "funds"
  | "stocks"
  | "crypto"
  | "crowdfunding"
  | "manual_assets";
export interface ImporterFormat {
  extension: string;
  label: string;
  description: string;
}
export interface ImporterField {
  name: string;
  label: string;
  description: string;
  example: string;
  required: boolean;
  position: number | null;
}
export interface ImporterCatalogItem {
  slug: string;
  display_name: string;
  target: string;
  target_label: string;
  description: string;
  source_instructions: string;
  input_kind: "text" | "records";
  accepted_extensions: string[];
  required_fields: string[];
  formats: ImporterFormat[];
  fields: ImporterField[];
  rules: string[];
}
export interface AdminUser {
  id: string;
  email: string;
  display_name: string;
  role: "admin" | "user" | "demo";
  is_active: boolean;
  is_self: boolean;
  date_joined: string;
  last_login: string | null;
}
export interface Summary {
  total_savings: number;
  total_investments: number;
  total_real_estate: number;
  net_worth: number;
  net_worth_change: number;
  total_interest: number;
  summary_sources?: SummarySourceKey[];
  summary_sources_scope?: "personal" | "installation";
  source_breakdown?: Array<{
    key: SummarySourceKey;
    value: number;
    included: boolean;
  }>;
  overview_section_ids?: string[];
  overview_include_manual_assets?: boolean;
  overview_preference_scope?: SectionPreferenceScope;
  total_liquid?: number;
  total_invested?: number;
  has_cashflow_sections?: boolean;
  section_breakdown?: OverviewSectionBreakdownItem[];
  manual_assets_value?: number;
}
export interface NetWorthPoint {
  fecha: string;
  ahorro: number;
  ahorro_intereses: number;
  balances: number;
  balance_aportes: number;
  inversiones: number;
  total: number;
  inv_aportes: number;
  source_totals?: Partial<Record<SummarySourceKey, number>>;
  source_contributions?: Partial<Record<SummarySourceKey, number>>;
}
export interface OverviewResponse {
  summary: Summary;
  history: NetWorthPoint[];
}
export interface RealEstateInvestment {
  id: string;
  name: string;
  platform: string;
  status: "active" | "completed" | "defaulted" | "cancelled";
  initial_capital: number;
  new_capital: number;
  returned_capital: number;
  realized_profit: number;
  net_realized_profit: number;
  expected_profit: number | null;
  net_expected_profit: number;
  expected_irr_percent: number;
  expected_term_months: number;
  start_date: string;
  maturity_date: string | null;
  return_date: string | null;
  movements: RealEstateMovement[];
  origin: string;
  tax_rate: number | null;
  currency: string;
}
export interface RealEstateMovement {
  id: string;
  flow_type: "capital_return" | "profit";
  effective_date: string | null;
  amount: number;
  note: string;
  applied_tax_rate: number | null;
}
export interface CashflowProjectFlow {
  id: string;
  flow_type: "capital_return" | "profit";
  effective_date: string | null;
  amount: number;
  note: string;
  applied_tax_rate: number | null;
}
export interface CashflowProject {
  id: string;
  section_id: string;
  name: string;
  platform: string;
  status: "active" | "completed" | "defaulted" | "cancelled";
  initial_capital: number;
  new_capital: number;
  returned_capital: number;
  realized_profit: number;
  net_realized_profit: number;
  expected_profit: number | null;
  net_expected_profit: number;
  expected_irr_percent: number;
  expected_term_months: number;
  start_date: string;
  maturity_date: string | null;
  return_date: string | null;
  movements: CashflowProjectFlow[];
  origin: string;
  tax_rate: number | null;
  effective_default_tax_rate: number;
  currency: string;
  workspace_id: string;
  workspace_name: string;
  is_shared: boolean;
  can_edit: boolean;
  can_delete: boolean;
}
export type PortfolioItemOrigin =
  | "fund"
  | "stock"
  | "etf"
  | "crypto"
  | "real_estate"
  | "balance_account"
  | "manual";

export interface PortfolioAnalysisItem {
  id: string;
  nombre: string;
  identificador: string;
  clase: string;
  subtipo: string;
  cuenta: string;
  cuenta_id: string;
  plataforma: string;
  valor: number;
  peso: number;
  origen: PortfolioItemOrigin;
  section_id?: string;
  section_name?: string;
  currency?: string;
}
export interface PortfolioAnalysisResponse {
  total: number;
  items: PortfolioAnalysisItem[];
  portfolio_section_ids?: string[];
  portfolio_include_manual_assets?: boolean;
  portfolio_preference_scope?: SectionPreferenceScope;
  section_breakdown?: SectionBreakdownItem[];
  manual_assets_value?: number;
}
export interface ManualAsset {
  id: string;
  name: string;
  asset_class: string;
  subtype: string;
  platform: string;
  value: number;
  currency: string;
}
export interface ManualAssetRequest {
  name: string;
  asset_class: string;
  subtype?: string;
  platform?: string;
  value: number;
}
export interface SavingsAccount {
  id: string;
  name: string;
  bank: string;
  type: string;
  currency: string;
  workspace_id: string;
  workspace_name: string;
}
export interface SavingsSnapshot {
  id: string;
  account_id: string;
  date: string;
  balance: number;
  balance_original: number;
  contribution: number;
  contribution_original: number;
  interest: number;
  interest_original: number;
  currency: string;
  base_currency: string;
  exchange_rate: number;
  exchange_rate_date: string;
  exchange_rate_source: string;
}
export interface AccountChartSeries {
  label: string;
  color: string;
  values: number[];
}
export interface InvestmentAccount {
  id: string;
  name: string;
  platform: string;
  type: string;
  currency: string;
  workspace_id: string;
  workspace_name: string;
}
export interface InvestmentSnapshot {
  id: string;
  account_id: string;
  date: string;
  value: number;
  value_original: number;
  contribution: number;
  contribution_original: number;
  interest: number;
  interest_original: number;
  currency: string;
  base_currency: string;
  exchange_rate: number;
  exchange_rate_date: string;
  exchange_rate_source: string;
}
export interface NativePosition {
  instrument_id: string;
  kind: "fund" | "stock" | "crypto";
  name: string;
  quantity: number;
  cost: number;
  current_price: number | null;
  current_value: number | null;
  unrealized_pnl: number | null;
  realized_pnl: number | null;
  currency: string;
  base_currency: string;
}
export interface CryptoPosition extends NativePosition {
  kind: "crypto";
}
export interface TradedInvestmentAccount {
  id: string;
  name: string;
  platform: string;
  type: string;
  currency: string;
  importer_slug: string;
  importer_name: string;
}
export type CryptoAccount = TradedInvestmentAccount;
export type TransactionOperationType =
  "buy" | "sell" | "transfer_in" | "transfer_out";
export type TransactionCashFlowType =
  "contribution" | "withdrawal" | "internal" | "none";
interface TransactionDtoBase {
  id: string;
  account_id: string;
  account_name: string;
  platform: string;
  asset_name: string;
  trade_date: string;
  settlement_date: string | null;
  operation_type: TransactionOperationType;
  cash_flow_type: TransactionCashFlowType;
  quantity: number;
  quantity_exact?: string;
  unit_price: number;
  net_amount: number;
  fee: number;
  currency: string;
  base_currency: string;
  base_unit_price: number | null;
  base_net_amount: number | null;
  base_fee: number | null;
  fx_rate_to_base: number | null;
  fx_rate_date: string | null;
  fx_source: string;
  market: string;
  provider_operation_type: string;
}
export interface CryptoOrder extends TransactionDtoBase {
  symbol: string;
}
export type InstrumentKind = "fund" | "stock" | "etf" | "crypto";
export type InstrumentIdentifierScheme =
  "isin" | "yahoo" | "crypto_symbol" | "kraken" | "other";
export interface InstrumentIdentifier {
  scheme: InstrumentIdentifierScheme;
  value: string;
  venue: string;
  is_primary: boolean;
}
export interface Instrument {
  id: string;
  kind: InstrumentKind;
  name: string;
  quote_currency: string;
  identifiers: InstrumentIdentifier[];
  asset_class: string | null;
  subtype: string | null;
  is_active: boolean;
}
export interface CryptoInstrument extends Instrument {
  kind: "crypto";
}
export interface MarketPrice {
  id: string;
  instrument_id: string;
  quoted_at: string;
  close: number;
  currency: string;
  base_close: number;
  base_currency: string;
  fx_rate_to_base: number;
  fx_rate_date: string;
  fx_source: string;
  source: string;
}
export type CryptoPrice = MarketPrice;
export interface MarketChartCandle {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
}
export interface MarketChartResponse {
  instrument_id: string;
  ticker: string;
  currency: string;
  base_currency: string;
  range: string;
  data: MarketChartCandle[];
}
export type CryptoChartResponse = MarketChartResponse;
export interface InvestmentPerformancePoint {
  date: string;
  value: number;
  invested: number;
  pnl: number;
  pnl_percent: number;
}
export interface InvestmentPerformanceResponse {
  range: string;
  account_id: string;
  base_currency: string;
  data: InvestmentPerformancePoint[];
}
export interface StockPosition extends NativePosition {
  kind: "stock";
}
export type StockAccount = TradedInvestmentAccount;
export interface StockOrder extends TransactionDtoBase {
  isin: string;
  is_saveback: boolean;
}
export interface StockSplit {
  id: string;
  instrument_id: string;
  effective_date: string;
  ratio: number;
  source: string;
}
export interface StockInstrument extends Instrument {
  kind: "stock" | "etf";
}
export type StockPrice = MarketPrice;
export type StockChartResponse = MarketChartResponse;
export type FundAccount = TradedInvestmentAccount;
export interface FundPosition extends NativePosition {
  kind: "fund";
  asset_class: string;
  subtype: string;
  average_price: number;
  return_percent: number | null;
}
export interface FundAnalysisResponse {
  positions: FundPosition[];
  realized_pnl: number;
  base_currency: string;
}
export interface FundOrder extends TransactionDtoBase {
  isin: string;
}
export interface FundInstrument extends Instrument {
  kind: "fund";
}
export type FundPrice = MarketPrice;
export interface PriceFetchResult {
  instrument_id: string;
  base_close: number | null;
  close: number | null;
  currency: string | null;
  ticker: string | null;
  error: string | null;
}
export interface PriceFetchResponse {
  results: PriceFetchResult[];
}
export interface FundChartPoint {
  date: string;
  close: number;
}
export interface FundChartResponse {
  instrument_id: string;
  ticker: string;
  currency: string;
  base_currency: string;
  range: string;
  data: FundChartPoint[];
}
export interface TradedAccount extends Omit<
  BalanceAccount,
  "tracking_mode" | "allow_contributions"
> {
  tracking_mode: "traded";
  importer_slug: string;
  allowed_instrument_kinds?: InstrumentKind[];
  enable_transfers?: boolean;
  enable_savebacks?: boolean;
  allowed_importer_slugs?: string[];
}

export interface TradedInstrument extends Instrument {
  isin: string;
  symbol: string;
  ticker: string;
  provider: string | null;
}

export interface TradedTransaction extends Omit<
  TransactionDtoBase,
  "quantity" | "unit_price"
> {
  instrument_id: string;
  instrument_kind: InstrumentKind;
  quantity: string;
  unit_price: number | null;
  isin?: string;
  symbol?: string;
  is_saveback?: boolean;
}

export type TradedPrice = MarketPrice;

export interface TradedPosition {
  instrument_id: string;
  instrument_kind: InstrumentKind;
  name: string;
  identifier: string;
  ticker: string;
  quantity: number;
  quantity_exact?: string;
  cost: number;
  average_price: number | null;
  current_price: number | null;
  current_value: number | null;
  unrealized_pnl: number | null;
  realized_pnl: number;
  return_percent: number | null;
  currency: string;
  quote_currency: string;
  base_currency: string;
  asset_class: string | null;
  subtype: string | null;
}

export interface TradedAnalysisResponse {
  positions: TradedPosition[];
  realized_pnl: number;
  realized_pnl_by_kind: Partial<Record<InstrumentKind, number>>;
  base_currency: string;
  allowed_instrument_kinds: InstrumentKind[];
}

export type TradedPerformanceResponse = InvestmentPerformanceResponse;
export type TradedSplit = StockSplit;
export type TradedSectionImporter = ImporterCatalogItem;
export interface TradedChartResponse extends Omit<FundChartResponse, "data"> {
  data: Array<
    FundChartPoint & Partial<Omit<MarketChartCandle, "date" | "close">>
  >;
}

export interface FxRateItem {
  id: string;
  quote_currency: string;
  base_currency: string;
  rate_date: string;
  rate: number;
  source: string;
  scope?: "provider" | "workspace";
}
export interface FxRatePayload {
  quote_currency: string;
  base_currency: string;
  rate_date: string;
  rate: number;
  source?: string;
}
export interface FxRateChartPoint {
  fecha: string;
  rate: number;
}
export interface FxRateChartResponse {
  from_currency: string;
  to_currency: string;
  range: "1m" | "6m" | "1y" | "2y" | "custom";
  data: FxRateChartPoint[];
}
export interface FxConvertResult {
  from_currency: string;
  to_currency: string;
  original_amount: number;
  converted_amount: number;
  rate: number;
  rate_date: string;
  source: string;
}
export interface FetchFxRatesResult {
  ok: boolean;
  updated_count: number;
  errors: string[];
}
export interface FxExposureSource {
  source:
    | "savings"
    | "manual_investments"
    | "funds"
    | "stocks"
    | "crypto"
    | "manual_assets"
    | "crowdfunding";
  value: number;
  count: number;
}
export interface FxExposureCurrency {
  currency: string;
  value: number;
  share: number;
  is_base: boolean;
  impact_5pct: number;
  position_count: number;
  sources: FxExposureSource[];
}
export interface FxExposureResponse {
  base_currency: string;
  total_value: number;
  foreign_value: number;
  foreign_share: number;
  currencies: FxExposureCurrency[];
}
export type ApiRow = Record<string, string | number | boolean | null>;
