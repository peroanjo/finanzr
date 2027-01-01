# Public roadmap

Finanzr `1.0.0` is the first official stable release. The Vue/Django/PostgreSQL
application, customizable section engines, custom analytics boards, shared
workspaces, first-run administrator setup, and multi-architecture GHCR container
releases are in place.

## Current stable baseline (`1.0.x`)

- PostgreSQL backend, domain, frontend, OpenAPI, type, lint, security, and
  production container checks are enforced in CI on `main`.
- Prebuilt multi-architecture (`linux/amd64`, `linux/arm64`) Docker images are
  published to GHCR on tagged releases alongside `compose.release.yaml` and
  `scripts/setup.sh`.
- Customizable workspace sections (`/s/<slug>`) support `balance_accounts`,
  `traded_portfolio`, and `cashflow_projects` engines with starter kits and
  per-member net-worth preferences.
- Custom analytics boards provide KPI, time-series, breakdown, and table
  widgets with quantitative metrics and benchmark comparisons.
- Shared workspaces support canonical account and asset sharing with `owner`,
  `editor`, and `viewer` permissions without duplicating imports.
- Encrypted logical backup/restore commands, reproducible dependency locks,
  digest-pinned third-party base images, and release metadata checks are
  maintained for every release.

## Next priorities (`1.x`)

- Expand community bank, broker, and exchange importers using
  [`create-importer.md`](create-importer.md).
- Add community translations covering both Vue (`frontend/src/i18n/`) and
  Django (`backend/locale/`) catalogs.
- Continue refining analytics widgets, reporting workflows, and mobile UX based
  on self-hosted community feedback.
- Maintain supported-version, vulnerability-reporting, and complexity/bundle
  budgets.
- Record material architecture decisions as ADRs.

Functional priorities should be represented by public issues. Private portfolio
details and operational deployment notes must never be copied into this roadmap.
