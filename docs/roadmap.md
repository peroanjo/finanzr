# Public roadmap

Finanzr is beta software (pre-1.0). The Vue/Django/PostgreSQL application and
its principal user-facing sections are implemented across light and dark modes;
current work focuses on real-world beta validation, contract stability, and
reproducible versioned releases ahead of `1.0.0`.

## Current beta status (`0.2.0-beta.x`)

- PostgreSQL backend, domain, frontend, OpenAPI, type, lint, security and image
  checks are implemented in CI and are required on `main`.
- Public endpoints have explicit OpenAPI coverage. Frontend DTOs use the native
  UUID/English contract and are checked by TypeScript and contract tests.
- Overview, Savings, Investment balances, Portfolio, Crowdfunding, Funds,
  Stocks/ETFs, Crypto, Currencies (FX exposure desk) and Settings share a
  redesigned light/dark UI with unified chart tooltips.
- Shared workspaces support canonical account and asset sharing with `owner`,
  `editor`, and `viewer` permissions without duplicating imports.
- Backend query/projection optimizations (phases 1–10) and backend/frontend
  architecture boundary refactoring (phases A1–A8) are complete.
- Reproducible dependency locks, digest-pinned base images, centralized version
  metadata and release checks are in place.
- Each release candidate still requires the operational validation, independent
  review and green GitHub checks described in
  [`release-process.md`](release-process.md).

## Toward `1.0.0` and later

- Complete beta operational feedback, upgrade/rollback rehearsals, and UX
  refinements before cutting `1.0.0`.
- Publish versioned container images if demand justifies an image registry.
- Expand community importers and translations using
  [`create-importer.md`](create-importer.md) and the i18n catalogs.
- Maintain supported-version and vulnerability-reporting policies.
- Maintain measured complexity, duplication, coverage, and bundle budgets.
- Record material architecture decisions as ADRs.

Functional priorities should be represented by public issues. Private portfolio
details and operational deployment notes must never be copied into this roadmap.
