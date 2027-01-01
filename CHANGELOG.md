# Changelog

All notable changes to the public tree will be recorded here. Entries describe
user-visible behavior and release notes rather than private operational history.

## [Unreleased]

- No changes yet.

## [1.0.0] - 2027-01-01

First official stable release of Finanzr. Introduces customizable workspace
sections, custom analytics boards with quantitative portfolio metrics, unified
Overview and Portfolio tabs, first-run web administrator setup, and prebuilt
multi-architecture Docker images on GitHub Container Registry (GHCR).

### Added

- Added customizable workspace sections (`/s/<slug>`) powered by three unified
  section engines (`balance_accounts`, `traded_portfolio`, `cashflow_projects`),
  starter kits, custom icons/accents, resource moves, archiving, and per-member
  net-worth inclusion preferences (ADR 0007).
- Added custom analytics boards with drag-and-configure widgets (KPIs, time
  series, breakdowns, tables), quantitative portfolio metrics (TWR, XIRR,
  drawdown, Sharpe, Sortino, volatility, CAGR), and benchmark comparisons
  (ADR 0008).
- Added first-run administrator setup (`/setup`) for empty installations with
  base currency selection, automatic sign-in, and permanent lock once the first
  user is created (ADR 0009).
- Added multi-architecture (`linux/amd64`, `linux/arm64`) GHCR container image
  publishing (`ghcr.io/peroanjo/finanzr-backend` and
  `ghcr.io/peroanjo/finanzr-web`), a self-contained `compose.release.yaml` with
  automatic startup migrations, `.env.release.example`, and an optional guided
  installer (`scripts/setup.sh`).

### Changed

- Unified Overview and Portfolio into a single tabbed Overview view.
- Redesigned Login and Setup views with a clean fintech layout and an
  interactive canvas backdrop.
- Simplified the Analytics board toolbar into a primary widget action and a
  contextual overflow menu.
- Streamlined section creation and management with pill-based instrument
  selection, automatic terminology inference, progressive disclosure for
  advanced options, and contextual row menus.
- Unified typography scale, weights, spacing, and form control geometry across
  all Settings tabs.
- Upgraded developer and CI toolchains (`mypy` 2.x, Django/DRF stubs, Vitest 5,
  Node 26 LTS) and refined CI/Security checks.

### Known limitations

- Operators remain responsible for host hardening, firewalling, HTTPS/ingress,
  secrets management, and off-host storage of encrypted backups. LAN mode
  deliberately relaxes secure-cookie and redirect settings and must not be
  exposed to untrusted networks.
- Market and FX data are optional external inputs and may be delayed or
  unavailable.
- Supported statement importers cover only the formats documented in the
  README. Always verify financial, tax, and investment figures against primary
  records.
- Schema migrations are forward-oriented; rollback across irreversible
  migrations requires the previous image version and a compatible pre-upgrade
  backup.

## [0.2.0-beta.1] - 2026-12-25

First public beta of Finanzr, introducing shared workspaces, a full dashboard
redesign across light and dark modes, an FX exposure desk, and major backend
and frontend performance improvements.

### Added

- Added shared workspaces with canonical account and asset sharing, workspace
  visibility badges, creation/join dialogs, and two-column sharing controls
  with a share-all action.
- Added an FX exposure desk and historical currency converter in the Currencies
  section.
- Added an interactive maturity timeline for crowdfunding/real-estate projects.
- Added an in-app importer contribution guide in Settings and administrator Git
  release/changelog status checks.
- Added unified interactive chart tooltips and adaptive monthly/candlestick
  chart controls across investment views.
- Updated README documentation and synthetic demo screenshots.

### Changed

- Redesigned the Overview, Savings, Investment balances, Portfolio,
  Crowdfunding, Funds, Stocks/ETFs, Crypto, Currencies, and Settings views with
  consistent light and dark palettes, cohesive navigation, and responsive card
  layouts.
- Refactored backend and frontend architecture boundaries and optimized
  overview queries, historical projections, investment chart caching, and
  frontend startup bundles.
- Updated Python runtime/dev lockfiles (Django 6.1.4, DRF 3.18.3, Gunicorn
  26.2.0, psycopg 3.3.11, cryptography 50.0.2, sqlparse 0.6.1), frontend
  packages (Vue 3.5.48, vue-i18n 11.6.0, Vite 8.4.6, ESLint 10.17.0,
  typescript-eslint 8.77.0, jsdom 27.4.0), and Caddy (`2.11.9-alpine`) to clear
  all reported `pip-audit` and `npm audit` advisories.

### Fixed

- Fixed account-bound statement uploads across investment accounts.
- Skipped custody fee rows when importing Inversis fund statements.
- Resolved personal workspace owner display labels for savings accounts.

### Known limitations

- This beta release distributes source code built with Docker Compose;
  versioned container images are not published yet.
- Operators must supply HTTPS/ingress, secrets, monitoring and off-host backup
  storage. LAN mode deliberately relaxes secure-cookie and redirect settings.
- Market data is optional external input and may be delayed or unavailable.
- Importers support only the formats and limits listed in the README. Financial,
  tax and investment output must be checked against primary records.
- Schema migrations are forward-oriented. If a migration cannot be reversed,
  recovery requires the previous source revision and a compatible pre-upgrade
  backup.

## [0.1.0-alpha.1] - 2026-09-08

First public alpha of the self-hosted Finanzr application.

### Added

- Added workspace, role and session-based application foundations.
- Added savings, investment balances, funds, stocks/ETFs, crypto, real-estate
  and portfolio views backed by Django models and APIs.
- Added deterministic domain calculations and importer contracts for fund,
  Trade Republic and KrakenPro statement formats.
- Added synthetic demo generation and public importer fixtures.
- Added public community, security and licensing guidance.
- Added encrypted logical backup and empty-database restoration commands.
- Added reproducible Python dependency locks, pinned container bases and
  release metadata checks.

### Changed

- Established native UUID/English API contracts and aligned the handwritten
  frontend types with the validated OpenAPI schema.
- Centralized currency snapshots, stock-split projections and realized-profit
  calculations in backend/domain code.

### Removed

- Removed the duplicate `/api/crypto-orders/upload-kraken` route. Use
  `/api/crypto-orders/upload-kraken-pro`; the `kraken_spot` importer contract
  and existing import batches remain supported.

### Known limitations

- This release distributes source code built with Docker Compose; versioned
  container images are not published yet.
- Operators must supply HTTPS/ingress, secrets, monitoring and off-host backup
  storage. LAN mode deliberately relaxes secure-cookie and redirect settings.
- Market data is optional external input and may be delayed or unavailable.
- Importers support only the formats and limits listed in the README. Financial,
  tax and investment output must be checked against primary records.
- Schema migrations are forward-oriented. If a migration cannot be reversed,
  recovery requires the previous source revision and a compatible pre-upgrade
  backup.

[Unreleased]: https://github.com/peroanjo/finanzr/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/peroanjo/finanzr/releases/tag/v1.0.0
[0.2.0-beta.1]: https://github.com/peroanjo/finanzr/releases/tag/v0.2.0-beta.1
[0.1.0-alpha.1]: https://github.com/peroanjo/finanzr/releases/tag/v0.1.0-alpha.1
