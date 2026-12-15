# Architecture overview

Finanzr is a self-hosted application intended for one household or a small
team. The public application uses Vue for the frontend, Django REST Framework
for the API and PostgreSQL for operational data.

The [technical audit](optimization/01-baseline.md) records the performance baseline,
current bottlenecks, proposed architecture and staged optimization plan.

## Runtime components

```text
Browser
  │ sessions + CSRF
  ▼
Vue 3 / TypeScript ── REST/JSON ── Django + DRF
                                      │
                         ┌────────────┴────────────┐
                         ▼                         ▼
                    PostgreSQL              market-data providers

Python domain and importer packages provide framework-independent financial
rules and import contracts. Docker Compose supplies the local and
production-oriented process boundaries.
```

- `frontend/` contains the Vue shell, views, components, API client, charts and
  i18n catalogs.
- `backend/` contains Django settings, models, migrations, API views,
  authentication, workspace permissions and management commands.
- `finanzr/domain/` contains framework-independent money and portfolio rules.
- `finanzr/importers/` contains deterministic parsers and their public metadata
  contracts.

## API module ownership

`backend/apps/api/urls.py` imports endpoint functions directly from their owning
modules. There is no aggregate `views.py` or compatibility export facade.

- `context.py` resolves the session workspace; `permissions.py` owns write-role
  checks and the separate demo-account restriction. `request_data.py` contains
  shared request parsing, and `session_projection.py` owns the shared session
  payload (`user_payload`) consumed by `auth.py`, `workspace_views.py` and
  `privacy.py`.
- `backend/apps/api/schemas/` holds domain-owned DRF request/response serializers
  (`accounts`, `auth`, `budget`, `common`, `imports`, `instruments`, `market`,
  `overview`, `portfolio`, `real_estate`, `transactions`) with direct imports and
  no aggregate re-export barrel.
- `account_views.py`, `transaction_views.py`, `instrument_views.py`, `uploads.py`
  and `auth.py` act as HTTP adapters that validate inputs and permissions and
  delegate transactional workflows to owning Django app services:
  `apps/accounts/services.py`, `apps/transactions/services.py`,
  `apps/market_data/services.py`, `apps/imports/services.py` and
  `apps/workspaces/services.py`.
- `analysis_views.py`, `performance_views.py` and `overview_views.py` delegate
  workspace-scoped reporting to `analysis_queries.py`, `performance_queries.py`
  and `overview_queries.py` (which run without requiring a DRF `Request`).
  The overview screen reads `GET /api/overview` for `summary` and `history`
  from one calculation. The separate `/api/summary` and `/api/net-worth-history`
  contracts remain available. Projects load independently through `/api/real-estate`.
  Manual portfolio, real estate and budget routes have their own view modules.
- Domain query modules provide data shared by endpoints and exports. They do not
  import view modules. Projection modules translate between stored records,
  private calculation inputs and public response fields.
- `privacy.py` builds the v4 export from those readers and projections rather
  than invoking decorated HTTP endpoints or `auth.py`. Its archival rules and
  per-section errors remain part of the existing export contract.

Backend API tests follow these domains. Shared fixtures provide a session and
only the financial records needed by each domain; the full seed remains for
cross-domain integration and export cases. Pure financial rules remain in
`finanzr/domain/` and do not depend on HTTP or Django.

## Ownership and boundaries

Every financial row is owned by one canonical workspace. Explicit `AssetShare`
grants can expose an individual account or asset to another shared workspace
without copying its rows. Django resolves the active
workspace from the authenticated session and applies role checks at the API
boundary; clients must not select another user's workspace by posting an ID.
The roles are `owner`, `editor` and `viewer`. Market metadata may be shared,
but transactions, balances, imports, audit events and settings remain scoped to
the owning workspace, with financial reads/writes also honoring explicit resource
grants. Credentials and workspace settings are never included in those grants.

Administrative user creation provisions a new, empty personal workspace and an
`owner` membership for that user. It must not grant access to the administrator's
active workspace. The membership model remains the extension point for future
shared workspaces; sharing must be an explicit operation rather than a side
effect of creating an account.

PostgreSQL is the operational store for the Django path. Migrations are the
schema contract. Backups are encrypted by management commands and must be
stored outside the source checkout. Secrets are supplied through environment
or a deployment secret store, never through fixtures or source control.

## Data flow

1. A user authenticates through Django sessions; browser mutations include the
   CSRF token.
2. Vue requests workspace-scoped resources from the REST API.
3. API views authorize the action and delegate financial calculations to domain
   services or model/application services.
4. Imports parse a broker statement into a normalized result, report unsupported
   rows, and persist idempotently using provider operation identifiers.
5. Market data is optional external input. The application stores currency and
   conversion snapshots so historical reporting is reproducible.
6. Vue renders the result and localizes user-facing messages using the selected
   language, with English as the technical fallback.

The workspace export is currently `finanzr-workspace-v4`. This document-level
version records native UUID/English account, instrument, and market-price projections for
savings, manual investments, funds, stocks, and crypto, including
legacy-origin rows and archived history for complete exports. Instrument
identities are represented by their typed `identifiers` list; legacy IDs and
raw metadata are not exported. Traded orders use the same strict
English transaction DTO as the HTTP API; provider `external_id`, import batch
links, and raw metadata remain private import storage. Pure position and
performance calculations consume separate private Spanish-shaped projections
so importer records and financial formulas remain unchanged. The three analysis
routes convert the private position result at the HTTP boundary to a native
DTO keyed by the workspace-visible instrument UUID. The investment-performance
route likewise converts the private calculation rows once at the HTTP boundary
to the shared native envelope `range`, `account_id`, `base_currency`, and
`data` points with `date`, `value`, `invested`, `pnl`, and `pnl_percent`. Its
`kind` is supplied by the route and is not duplicated in the response. The
common fields are
`instrument_id`, `kind`, `name`, `quantity`, `cost`, `current_price`,
`current_value`, `unrealized_pnl`, `realized_pnl`, `currency`, and
`base_currency`; funds additionally expose `asset_class`, `subtype`,
`average_price`, and `return_percent`. Canonical ISIN/symbol values remain
private identity inputs and are not public position aliases. There is no
parallel HTTP compatibility route.

## Deployment shape

Development uses `compose.yaml` with PostgreSQL, Django's development server
and Vite. The production-oriented compose file builds a Gunicorn backend and a
static frontend behind the configured ingress. Operators must provide their own
HTTPS, DNS, firewall, secret and backup policy; no public host or operator
identity is encoded in this repository.

## Design records

The workspace boundary, unified account/transaction model and portfolio
projection are recorded in:

- [`adr/0001-workspace-data-boundary.md`](adr/0001-workspace-data-boundary.md)
- [`adr/0002-unified-accounts-and-transactions.md`](adr/0002-unified-accounts-and-transactions.md)
- [`adr/0003-portfolio-as-calculated-projection.md`](adr/0003-portfolio-as-calculated-projection.md)
- [`adr/0004-personal-workspace-provisioning.md`](adr/0004-personal-workspace-provisioning.md)
- [`adr/0005-shared-workspaces-and-resource-grants.md`](adr/0005-shared-workspaces-and-resource-grants.md)
- [`adr/0006-canonical-resource-counting.md`](adr/0006-canonical-resource-counting.md)

Changes that alter data ownership, authentication, import semantics, currency
conversion or backup/restore should add or update an ADR and focused tests.

## Installation release information

Administrators can open **Settings → Version → Git** to inspect the installed
`VERSION`, published GitHub release notes, and commits available on the installed
branch. `GET /api/installation/version` checks the application administrator role
before making any external requests. It reads only the canonical public
`peroanjo/finanzr` repository; no credentials or financial data are sent.

The service checks up to ten recent releases, including prereleases, and verifies
that each release tag is an ancestor of the installed branch. GitHub release
bodies provide the changelog and are rendered as plain text. Release availability
and development commits are reported separately using GitHub commit ancestry.
The latest release is selected by its distance from the installed branch,
independently of publication date. Results are cached for one hour per installed
revision and branch. Missing refs or network failures produce an unknown status.
The configured cache backend determines whether results are shared across workers.

Source checkouts detect their branch and commit through Git. Detached/tagged or
packaged builds must provide `FINANZR_GIT_BRANCH` to identify their update branch;
otherwise update checks stay unavailable rather than assuming `main`.
`FINANZR_GIT_COMMIT` optionally supplies the full 40-character build commit.
Without a commit, comparisons fall back to `v<VERSION>` with a visible warning.
The install and deployment scripts automatically capture the checkout metadata
and preserve explicit environment overrides for detached builds. Both Compose
configurations forward these variables. For local Docker
development, capture the source metadata when starting or recreating the backend:

```bash
FINANZR_GIT_BRANCH="$(git symbolic-ref --quiet --short HEAD)" \
FINANZR_GIT_COMMIT="$(git rev-parse HEAD)" docker compose up -d
```

Recreate the backend with updated metadata after switching branches or updating
the checkout. Packaged deployments should provide metadata matching the installed
build. This panel is informational and does not install updates.
