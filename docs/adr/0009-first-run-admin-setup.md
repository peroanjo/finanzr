# ADR 0009: Browser first-run administrator setup for empty installations

## Status

Accepted

## Context

Fresh self-hosted installations previously required running the
`bootstrap_owner` management command from a shell before anyone could sign in
through the browser. When starting Finanzr locally or on a home server without
pre-seeding an owner, users landed on `/app/login` with no account available.

At the same time, demo-only environments created by `seed_demo_data` contain a
single `demo` account and no `admin` account. Exposing an unauthenticated setup
route whenever no `admin` exists would let any visitor escalate privileges on a
demo-only instance and would block access to the demo login screen.

## Decision

Expose `GET /api/auth/setup` and `POST /api/auth/setup` as an unauthenticated
first-run bootstrap workflow that is enabled only when the installation has zero
users (`not User.objects.exists()`).

- `GET /api/auth/setup` returns `{"needs_setup": true | false}` without leaking
  user counts or identities.
- `POST /api/auth/setup` runs inside a transaction guarded by a PostgreSQL
  transaction advisory lock and a row lock on the singleton
  `InstallationSettings` record so concurrent requests cannot create multiple
  administrators.
- The endpoint enforces CSRF protection, sensitive auth rate limiting
  (`/api/auth/*`), email validation, the standard 12-character password policy
  with confirmation, and 3-letter ISO currency validation.
- Completing setup creates the first `admin` user, provisions their personal
  workspace with the selected `base_currency` and `owner` membership, updates
  the installation's `default_language` when selected, records an
  `installation.setup_completed` audit event, and starts an authenticated cookie
  session.
- Once any user exists (created via web setup, `bootstrap_owner`, or
  `seed_demo_data`), `GET /api/auth/setup` reports `false`, `POST /api/auth/setup`
  returns `409 Conflict`, and the Vue router redirects `/setup` away to `/login`
  or `/`.

## Consequences

- Fresh local and LAN installations can be initialized directly in the browser
  at `/app/setup` without shell access.
- Automated and public production deployments can continue using
  `bootstrap_owner` or `deploy/install.sh` before exposing the application, which
  permanently closes the web setup route before the first HTTP request arrives.
- Demo-only installations initialized with `seed_demo_data` never expose the
  first-run administrator creation page.
