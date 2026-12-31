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

## Workspace sections

Every workspace owns an ordered list of `WorkspaceSection` records. Owners
choose names, templates, ordering and defaults for Overview and Portfolio.
Workspace members share the same structure and keep their usual financial
permissions. Empty workspaces can start from a starter kit.

| Engine | Financial records | Section API |
| --- | --- | --- |
| `balance_accounts` | Accounts and monthly balance snapshots | `/accounts`, `/history` |
| `traded_portfolio` | Accounts, transactions and holdings in funds, stocks, ETFs and crypto | `/accounts`, `/transactions`, `/instruments`, `/analysis`, `/performance`, `/prices`, `/splits`, `/chart/<instrument_id>`, `/importers`, `/imports/<account_id>` |
| `cashflow_projects` | Projects and dated cash flows | `/projects` |

Vue opens sections at `/s/<slug>`. The REST API addresses sections by UUID at
`/api/sections/<section_id>` and uses the suffixes in the table. Bookmarks to
former browser paths resolve to their matching sections when available.
Overview, Portfolio, Budget and FX are workspace-wide. Manual assets are
managed in Portfolio. Overview and Portfolio each support per-user
section and manual-asset inclusion preferences with workspace defaults.

## API module ownership

`backend/apps/api/urls.py` imports endpoint functions from their owning modules.

- `context.py` resolves the session workspace. `permissions.py` handles write
  roles and the demo-account restriction. `session_projection.py` builds the
  shared session payload.
- `backend/apps/api/schemas/` holds domain-owned DRF request and response
  serializers, including the contracts for the three section engines.
- `section_views.py` owns the section lifecycle and starter kits.
  `section_balance_views.py`, `section_traded_views.py`,
  `section_traded_market_views.py` and `section_cashflow_views.py` authorize
  section-scoped operations and delegate financial workflows to the owning
  Django apps.
- `overview_views.py` serves summary and history together at `/api/overview`.
  Clients can also use `/api/summary` and `/api/net-worth-history` independently.
  Portfolio CRUD, Portfolio analysis, Budget and FX have their own view modules.
- Query and projection modules share financial readers between the API and
  exports. Projections translate stored records into private calculation inputs
  and public response fields. `privacy.py` assembles the workspace export from
  those readers and projections.

Backend API tests follow these domains. Shared fixtures provide a session and
only the financial records needed by each domain; the full seed remains for
cross-domain integration and export cases. Pure financial rules remain in
`finanzr/domain/` and do not depend on HTTP or Django.

## Ownership and boundaries

Every financial row is owned by one canonical workspace. Explicit `AssetShare`
grants can expose an individual account or asset to another shared workspace
without copying its rows. Account and project grants specify a compatible
target section in the receiving workspace. Django resolves the active workspace from the authenticated session and applies role checks at the API
boundary; clients must not select another user's workspace by posting an ID.
The roles are `owner`, `editor` and `viewer`. Market metadata may be shared,
but transactions, balances, imports, audit events and settings remain scoped to
the owning workspace, with financial reads/writes also honoring explicit resource
grants. Credentials and workspace settings are never included in those grants.

Administrative user creation provisions a new, empty personal workspace and an
`owner` membership for that user. It must not grant access to the administrator's
active workspace. Invitations and resource grants are explicit operations.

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

Workspace exports use `finanzr-workspace-v5`. The export includes the workspace
section definitions, including archived sections, `section_id` links on
section-scoped resources, and effective Overview and Portfolio preferences.
For shared resources, the exported section ID identifies their placement in the
exported workspace. The export retains archived financial history and uses
native UUIDs and English field names. Instruments expose typed identifiers.
Provider external IDs, raw import metadata and import batch links stay private.

The traded section's analysis returns positions with instrument UUIDs and
realized P&L totals by instrument kind. Its performance endpoint combines
cash flows and valuations across the section's instrument kinds in the
workspace reporting currency. Each data point includes `date`, `value`,
`invested`, `pnl` and `pnl_percent`.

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
- [`adr/0007-custom-workspace-sections.md`](adr/0007-custom-workspace-sections.md)
- [`adr/0008-custom-analytics-boards.md`](adr/0008-custom-analytics-boards.md)
- [`adr/0009-first-run-admin-setup.md`](adr/0009-first-run-admin-setup.md)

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
