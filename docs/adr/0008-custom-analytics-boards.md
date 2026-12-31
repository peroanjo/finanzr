# ADR 0008: Custom analytics boards, mixed-granularity asset scopes, and visibility

## Status

Accepted.

## Context

Finanzr organizes financial data into workspace-owned sections across three
engines (`balance_accounts`, `traded_portfolio`, `cashflow_projects`) plus
workspace-scoped manual assets (`ManualAsset`). Users want to build custom
charts, breakdowns, KPI summaries, and metric tables over arbitrary subsets of
their assets — including comparing individual positions across brokers,
aggregating an instrument across accounts, or combining sections — and compute
both portfolio totals and quantitative return/risk metrics (TWR, MWR/XIRR,
CAGR, max drawdown, volatility, Sharpe ratio, and monthly consistency).

Allowing arbitrary user-authored SQL or free-form formulas would threaten
workspace isolation, `Decimal` precision, historical FX consistency, split and
transfer handling, and demo read-only guarantees. At the same time, custom
analytics views read across multiple sections rather than owning financial
records, so modeling them as a fourth `WorkspaceSection` engine would complicate
canonical patrimony counting and resource sharing.

## Decision

1. **Dedicated analytics domain and app**:
   Custom boards and widgets live in `backend/apps/analytics/` (`AnalyticsBoard`
   and `AnalyticsWidget`) outside `WorkspaceSection`. Financial calculations
   remain pure and framework-independent in `finanzr/domain/analytics/`.

2. **Declarative widget specification with closed metric catalog**:
   Each widget stores a schema-versioned JSON `definition` validated strictly by
   DRF serializers against a backend-owned catalog of metric keys,
   visualizations (`time_series`, `breakdown`, `table`, `kpi`), groupings, and
   time ranges. The backend exposes `/api/analytics/catalog` and executes both
   ad-hoc previews (`POST /api/analytics/query`) and persisted boards
   (`GET /api/analytics/boards/<board_id>/execute`).

3. **Mixed-granularity scope with canonical leaf deduplication**:
   A widget `scope` may reference sections, accounts, instruments (aggregated
   across visible accounts), specific `(account_id, instrument_id)` positions,
   cashflow projects, manual assets, and optional attribute filters. Before
   computing any metric, the resolver expands all references through the active
   workspace's visibility queries (`visible_accounts_for_workspace`,
   `visible_resources_for_workspace`) and deduplicates them at the canonical
   leaf level (`balance_account`, `project`, `manual_asset`, or traded
   `(account_id, instrument_id)` position), preventing double counting when
   overlapping containers and children are selected. Missing or revoked shared
   resources degrade gracefully rather than failing the widget.

4. **Workspace-published vs private user visibility**:
   Every `AnalyticsBoard` has a `visibility` of either `private` or `workspace`:
   - `workspace` boards are visible to all members of the workspace and may be
     created, edited, published, or deleted by `owner` and `editor` roles.
   - `private` boards are visible only to their `created_by` user within that
     workspace, even when querying items from a shared workspace. Any workspace
     member — including `viewer` — may create, edit, and delete their own
     `private` boards without modifying shared workspace state.
   - `viewer` members cannot publish a board to `workspace` visibility.
   - Removing a user's `WorkspaceMembership` removes their `private` boards in
     that workspace while keeping published `workspace` boards intact.
   - `POST /api/analytics/query` is read-only and allowlisted for the `demo`
     account so visitors can explore custom analytics without mutating data.

5. **Quantitative return/risk conventions and reference benchmarks**:
   - Time-weighted return (TWR), Base-100 wealth curves, drawdowns, annualized
     volatility, and monthly return consistency are computed on TWR curves so
     contributions and withdrawals do not distort market risk or drawdowns.
   - Money-weighted return (MWR/XIRR) uses dated external cash flows with
     initial/ending valuations in the workspace reporting currency.
   - Reference benchmarks (curated Yahoo indexes/ETFs, workspace-saved custom
     Yahoo tickers in `AnalyticsBenchmark`, or existing workspace catalog
     instruments with Yahoo tickers) are kept separate from `scope` so they
     never inflate holdings, weights, or portfolio totals. Daily benchmark
     closes are cached globally in `BenchmarkPrice` and converted into the
     workspace reporting currency by default (with an optional native-currency
     mode). Benchmarks support Base-100 and drawdown overlays, cash-flow-matched
     mirror portfolio simulation (PME) on value/P&L charts, dedicated reference
     rows in metric tables, and relative metrics (excess return, beta,
     correlation, tracking error, and information ratio).
   - Mixing daily traded assets with monthly balance/cashflow assets falls back
     to a common monthly granularity and reports the effective granularity in
     the response; assets without historical series (such as `ManualAsset`)
     return `null` for history-dependent metrics instead of fabricated values.

## Consequences

- Custom charts and tables preserve workspace isolation, `AssetShare`
  boundaries, and canonical counting rules (ADR 0001, ADR 0005, ADR 0006).
- Board execution shares a single per-request `AnalyticsExecutionContext`
  (visible resources, `ReportFx`, spot prices, and splits) without requiring
  Redis or Celery.
- Frontend rendering stays thin, reusing Chart.js, unified tooltips, and
  ES/EN i18n catalogs keyed by English metric identifiers.
