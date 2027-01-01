# ADR 0007: User-defined workspace sections built on financial engines and templates

## Status

Accepted and implemented. Extends ADR 0002, ADR 0003, ADR 0005, and ADR 0006.

## Context

Before this decision, Finanzr hardcoded seven financial sections across models, API routes,
navigation, and views: savings accounts, manual investment accounts, mutual
funds, stocks and ETFs, cryptocurrencies, real-estate crowdfunding, and manual
portfolio assets. Users could not omit sections they did not use, rename them, or
split or combine asset groupings (for example, separating dividend stocks from
index ETFs, or combining funds, ETFs, and stocks inside one portfolio section).

Underneath those seven screens, however, Finanzr already relied on three
distinct financial engines plus cross-cutting analytical views:

1. Periodic balance accounts (`Account` + `AccountSnapshot`).
2. Traded holdings (`Account` + `Transaction` + `Instrument` + `MarketPrice` +
   `StockSplit`).
3. Cash-flow projects (`RealEstateInvestment` + `RealEstateCashFlow`).

Manual assets (`ManualAsset`) live inside the cross-section `/portfolio` view,
while `/`, `/portfolio`, and `/divisas` act as workspace-wide analytical and
tooling views.

## Decision

### 1. Workspace-owned sections (`WorkspaceSection`)

Every workspace owns an ordered, flat list of `WorkspaceSection` records.
Sections belong to the `Workspace`, never to an individual `User`, so all
members of a shared workspace view a single coherent structure.

Only a workspace `owner` may create, edit, reorder, archive, or delete sections,
or move owned resources between compatible sections. `editor` and `viewer` roles
keep their existing permissions over financial records.

Each `WorkspaceSection` defines:

- Identity and navigation: `id` (UUID), `workspace`, `name`, `slug` (unique per
  workspace, routed at `/s/<slug>`), `icon`, `color`, `sort_order`, and
  `archived_at`.
- Engine and template provenance: `engine` (`balance_accounts`,
  `traded_portfolio`, or `cashflow_projects`) and optional `template_key`.
- Patrimonial role: `patrimony_bucket` (`liquid` or `invested`) used by the
  consolidated overview to distinguish liquid balances from invested capital
  without hardcoded section names.
- Workspace defaults for cross-cutting views: `include_in_net_worth` and
  `include_in_portfolio`.
- Strictly validated per-engine `config` JSON (terminology presets, allowed
  instrument kinds, feature toggles such as splits/savebacks/candlesticks, and
  optional withholding tax overrides).

Built-in templates and starter kits live in code with full Spanish and English
i18n catalogs. Templates pre-populate sensible defaults when creating a section,
while user-chosen section names are stored as workspace data.

### 2. Mixed asset support in `traded_portfolio`

A `traded_portfolio` section may allow any non-empty subset of
`Instrument.Kind` values (`fund`, `stock`, `etf`, `crypto`), including mixed
sections combining multiple kinds.

- `Account` separates its structural `tracking_mode` (`balance` vs `traded`)
  from its `section` assignment. Accounts may only belong to a section in the
  same workspace with a compatible engine.
- `Instrument.Kind.ETF` is handled alongside `stock` as a first-class traded
  kind (ISIN/Yahoo quotes, splits, savebacks, OHLC charts).
- Position analysis partitions transactions internally by `instrument.kind` to
  preserve the proven pure financial calculators in `finanzr/domain/` (`funds`,
  `stocks`, `crypto`) and merges results into the unified native position DTO.
- Performance and net-worth historical series aggregate daily/monthly valuations
  across all instrument kinds present in a section in the workspace reporting
  currency. Performance counts cash flows once the instrument has usable price
  coverage in that period.
- Importers remain bound to their canonical target/instrument kind; an account
  in a `traded_portfolio` section may only select an importer compatible with
  the section's allowed instrument kinds. Manual accounts in mixed sections
  adapt movement form fields to the selected instrument kind.

### 3. Shared workspaces and `AssetShare` placement

Personal and shared workspaces maintain independent section structures. When an
`Account` or `RealEstateInvestment` is shared into a target workspace via
`AssetShare`, the grant stores `target_section`, referencing a compatible
`WorkspaceSection` owned by the target workspace. (`ManualAsset` grants keep
`target_section=NULL` because manual assets live in `/portfolio`.)

Section queries in a workspace return the union of owned resources assigned to
that section and granted resources whose `AssetShare.target_section` targets
that section, preserving all currency, archival, and market-scope invariants
from ADR 0005 and canonical single-counting from ADR 0006.

### 4. Per-user Overview and Portfolio composition preferences

Both Overview (`/`) and Portfolio (`/portfolio`) allow per-`(user, workspace)`
inclusion preferences, inheriting from workspace section defaults when the user
has not customized them:

- Overview preferences select which active `WorkspaceSection` IDs (plus
  `manual_assets`) compose net worth and monthly history.
- Portfolio preferences select which active `WorkspaceSection` IDs (plus
  `manual_assets`) compose the `/portfolio` exposure breakdown. When a
  `balance_accounts` section is included in `/portfolio`, each active account
  contributes its latest base-currency snapshot balance.
- `ManualAsset` CRUD remains in `/portfolio`.

`InstallationSettings.default_summary_sources` is superseded by per-section
defaults and a configurable default starter kit for empty workspaces.

### 5. Lifecycle, migration, APIs, and workspace export

- Moving an owned account or project to another section in the same workspace is
  allowed when both sections share the same `engine` (and compatible instrument
  constraints) without altering transaction history, import provenance, or
  `AssetShare` grants.
- Deleting a section requires zero owned resources and zero incoming
  `AssetShare.target_section` references. Sections with historical records may
  be archived instead.
- Data migration for existing workspaces creates only the classic sections that
  actually have data in that workspace (counting both owned rows and incoming
  `AssetShare` grants), binds existing records and grants to those sections, and
  migrates existing `SummaryPreference` rows to the corresponding section UUIDs.
  Empty workspaces start with zero sections and display starter-kit onboarding.
- Section-scoped REST endpoints under `/api/sections/<section_id>/...` replace
  the fixed-category API. The retired endpoints return HTTP 404. The frontend
  retains redirects from former browser paths such as `/ahorro` and `/fondos`
  to matching sections.
- Workspace exports use `finanzr-workspace-v5` and include workspace sections,
  resource `section_id` links and section-scoped preferences.

## Consequences

- Users can tailor Finanzr to their real financial setup without being forced
  into unused sections or fixed asset groupings.
- Consolidating `SavingsView` + `InvestmentBalancesView` and `FundsView` +
  `StocksView` + `CryptoView` into parameterized engine views eliminates major
  frontend and API duplication.
- Mixed `traded_portfolio` sections require combined multi-kind aggregation in
  `performance_queries.py` and `overview_queries.py`, backed by focused
  regression tests verifying penny-exact parity for single-kind holdings with
  price coverage and aligned cash flows.
- Removing legacy fixed-category API routes simplifies long-term maintenance and
  OpenAPI contracts, at the cost of a coordinated single-release cutover for the
  frontend and export format (`v5`).
