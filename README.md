<div align="center">

<img src="docs/assets/finanzr-header.svg" alt="finanzr. over abstract financial charts in green tones" width="100%">

<p>A self-hosted dashboard for tracking savings, investments and net worth.</p>

<p>
  <a href="docs/roadmap.md"><img alt="Status: Stable" src="https://img.shields.io/badge/status-stable-157f58?style=flat-square"></a>
  <a href="https://github.com/peroanjo/finanzr/releases"><img alt="Latest GitHub release" src="https://img.shields.io/github/v/release/peroanjo/finanzr?sort=semver&style=flat-square"></a>
  <a href="LICENSE"><img alt="License: AGPL-3.0" src="https://img.shields.io/badge/license-AGPL--3.0-4bd2a0?style=flat-square"></a>
  <a href="frontend/package.json"><img alt="Vue" src="https://img.shields.io/badge/Vue-42b883?style=flat-square&logo=vuedotjs&logoColor=white"></a>
  <a href="backend/requirements/base.txt"><img alt="Django" src="https://img.shields.io/badge/Django-0c4b33?style=flat-square&logo=django&logoColor=white"></a>
  <a href="compose.yaml"><img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-4169e1?style=flat-square&logo=postgresql&logoColor=white"></a>
  <a href="compose.yaml"><img alt="Docker Compose" src="https://img.shields.io/badge/Docker-Compose-2496ed?style=flat-square&logo=docker&logoColor=white"></a>
  <a href="backend/locale/"><img alt="Languages: Spanish and English" src="https://img.shields.io/badge/i18n-ES%20%C2%B7%20EN-ad95e6?style=flat-square"></a>
</p>

<p>
  <a href="#quick-start">Quick start</a> ·
  <a href="#what-you-can-track">Features</a> ·
  <a href="#supported-languages">Languages</a> ·
  <a href="#supported-importers">Importers</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="SECURITY.md">Security</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

</div>

> [!NOTE]
> Finanzr is self-hosted personal-finance software. Always verify financial,
> tax and investment figures against your original bank and broker statements.

## Overview

Finanzr runs on infrastructure you control and keeps data separated into
workspaces. It supports cookie sessions, CSRF protection and `owner`, `editor`
and `viewer` roles. Accounts, balances, holdings and transactions can be
managed from the interface. Supported broker and exchange statements can also
be imported into compatible traded accounts.

Workspace owners can add, rename and reorder sections from templates or a
starter kit. Each section tracks periodic balances, traded holdings or
cash-flow projects. A traded section can combine funds, stocks, ETFs and
crypto. Overview and Portfolio let each member choose which sections to
include.

## See it in action

Captured from a demo workspace created with `seed_demo_data`. All names,
holdings and values are synthetic.

<img src="docs/assets/screenshots/demo-overview.jpg" alt="Finanzr overview" width="100%">

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/screenshots/demo-portfolio.jpg" alt="Finanzr portfolio"><br>
      <sub><strong>Portfolio</strong> · Consolidated view by asset class, account or platform</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/screenshots/demo-funds.jpg" alt="Finanzr funds"><br>
      <sub><strong>Funds</strong> · Market value, contributed capital and position returns</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/screenshots/demo-stocks.jpg" alt="Finanzr stocks and ETFs"><br>
      <sub><strong>Stocks & ETFs</strong> · Adaptive candles, average price and trade markers</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/screenshots/demo-crypto.jpg" alt="Finanzr crypto"><br>
      <sub><strong>Crypto</strong> · Automatic intervals, price history and spot positions</sub>
    </td>
  </tr>
</table>

## What you can track

The table shows example section templates and workspace-wide features.

| Area        | Highlights                                                                  |
| ----------- | --------------------------------------------------------------------------- |
| Savings     | Account balances, interest tracking, monthly history and ownership badges   |
| Investments | Monthly balances, contributions, value history and P&L                      |
| Funds       | Positions, orders, prices, statement imports and performance charts         |
| Stocks      | Positions, realized and unrealized P&L, adaptive candles and FX conversion  |
| Crypto      | Accounts, trades, positions and supported KrakenPro imports                 |
| Real estate | Capital deployed, cash flows, repayments, withholding and maturity timeline |
| Portfolio   | Holdings grouped by asset, class, subtype, account, platform or source      |
| Currencies  | Historical FX rates, converter and portfolio currency exposure desk         |
| Workspaces  | Personal and shared workspaces with canonical account/asset sharing         |

Synthetic demo records are available through `seed_demo_data`. The example
files in [`examples/imports/`](examples/imports/) are fictional contract
fixtures, not anonymized customer exports.

## Supported languages

| Language | Locale  | Notes                        |
| -------- | ------- | ---------------------------- |
| Spanish  | `es-ES` | Default interface language   |
| English  | `en`    | Source language and fallback |

Contributions for additional languages are welcome. New translations should
cover both the Vue catalogs in [`frontend/src/i18n/`](frontend/src/i18n/) and
the Django translations in [`backend/locale/`](backend/locale/). See the
[i18n contribution guidelines](CONTRIBUTING.md#language-and-i18n).

## Supported importers

| Platform or source          | Data imported                                  | Format and limits                                                                                  |
| --------------------------- | ---------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| MyInvestor through Inversis | Fund subscriptions, redemptions and transfers | 11-column CSV, HTML or Inversis HTML with an `.xls` extension; binary Excel is not supported       |
| Trade Republic              | Stock and ETF transactions                    | UTF-8, comma-separated CSV with the original export header                                         |
| KrakenPro                   | Spot trades                                   | UTF-8 CSV; EUR-quoted pairs only; the importer has not been validated against classic Kraken files |

Manual account management remains available for platforms without an importer.
The importer registry is intended to grow as contributors add support for other
banks, brokers and exchanges. Importers are deterministic parsers with
synthetic fixtures and focused tests; they do not write directly to the
database. See [`docs/create-importer.md`](docs/create-importer.md) for the
contract, registration steps and test requirements.

## Quick start

You need Docker Engine with the Compose plugin (`docker compose`). Prebuilt
multi-architecture images (`linux/amd64` and `linux/arm64`) are published to
GitHub Container Registry on every release, and database migrations run
automatically on startup.

### Option 1: Guided setup

Download and run the setup script. It downloads `compose.release.yaml`,
generates unique cryptographic secrets in `.env` (mode `600`), asks whether you
want local, LAN, or HTTPS reverse-proxy access, and starts the stack:

```bash
curl -fsSLO https://github.com/peroanjo/finanzr/releases/latest/download/setup.sh
sh setup.sh
```

Then open **<http://localhost:8080/app/>** (or your configured address) in your
browser. On a fresh database with no users, Finanzr redirects automatically to
the initial setup page where you create the first administrator account, choose
your workspace base currency, and sign in immediately. Once any user exists, the
web setup page closes permanently.

### Option 2: Manual Docker Compose (also for Portainer, Dockge, and NAS)

No repository clone or local build is required. Download the self-contained
release compose file and environment template:

```bash
mkdir finanzr && cd finanzr
curl -fsSLO https://github.com/peroanjo/finanzr/releases/latest/download/compose.release.yaml
curl -fsSLO https://github.com/peroanjo/finanzr/releases/latest/download/.env.release.example
cp .env.release.example .env
```

Edit `.env` and replace the three placeholder secrets (`POSTGRES_PASSWORD`,
`DJANGO_SECRET_KEY`, and `EXTERNAL_CREDENTIALS_KEY`), then start Finanzr:

```bash
docker compose -f compose.release.yaml up -d
```

Open **<http://localhost:8080/app/>** to complete initial administrator setup.

> [!IMPORTANT]
> Back up `.env` (especially `EXTERNAL_CREDENTIALS_KEY`) outside the host:
> encrypted database backups cannot be restored without that key.

### Updating to a new release

Back up your database first (see [`docs/security.md`](docs/security.md)), then
pull the updated images and restart. The `migrate` service applies pending
migrations automatically before the API starts:

```bash
docker compose -f compose.release.yaml pull
docker compose -f compose.release.yaml up -d
```

To pin a specific version instead of `latest`, set `FINANZR_IMAGE_TAG=v1.0.0` in
`.env` before pulling.

### Optional: load the demo account

```bash
docker compose -f compose.release.yaml exec backend python manage.py seed_demo_data
```

Sign in with:

- Email: `demo@finanzr.local`
- Password: `finanzr-demo-local`

The demo account is read-only. Re-running `seed_demo_data` resets it and
rebuilds the `demo` workspace; do not reuse an existing email with `--email` or
use `demo` as a normal workspace slug. See [`docs/demo.md`](docs/demo.md) for
details.

Shared workspaces can show the same original accounts and assets in personal and
shared views. See [the workspace guide](docs/shared-workspaces.md) for invitations,
permissions, and sharing without duplicate imports.

## Local development

Contributors who want hot-reloading source containers can run the development
stack from a Git checkout:

```bash
cp .env.example .env
docker compose up --build -d
docker compose exec backend python manage.py migrate
```

| Service         | Local URL                           |
| --------------- | ----------------------------------- |
| Web application | <http://localhost:5173/app/>        |
| API             | <http://localhost:8000/api/>        |
| Health check    | <http://localhost:8000/api/health/> |

Open **<http://localhost:5173/app/>** to use the initial setup page, or create
an administrator account from the terminal before exposing the web interface:

```bash
printf 'Owner password: '
FINANZR_TTY_STATE=$(stty -g)
trap 'stty "$FINANZR_TTY_STATE"' EXIT HUP INT TERM
stty -echo
IFS= read -r FINANZR_LOCAL_OWNER_PASSWORD
stty "$FINANZR_TTY_STATE"
trap - EXIT HUP INT TERM
printf '\n'
printf '%s\n' "$FINANZR_LOCAL_OWNER_PASSWORD" | docker compose exec -T backend \
  python manage.py bootstrap_owner \
  --email owner@example.test \
  --password-stdin \
  --workspace home \
  --workspace-name 'My workspace'
unset FINANZR_LOCAL_OWNER_PASSWORD
```

The development stack uses bind mounts and a local PostgreSQL volume. Stop it
with `docker compose down`; add `-v` only when you intentionally want to delete
that local database volume.

## Architecture

```mermaid
flowchart LR
    browser[Browser] --> vue[Vue 3 + TypeScript]
    vue -->|REST / JSON| django[Django REST Framework]
    django --> postgres[(PostgreSQL)]
    django --> yahoo[Yahoo market and exchange-rate data]
    django --> imports[Deterministic importers]

    classDef primary fill:#173b2e,stroke:#4bd2a0,color:#edf3ef;
    classDef surface fill:#19251e,stroke:#68736c,color:#edf3ef;
    class vue,django primary;
    class browser,postgres,yahoo,imports surface;
```

- `frontend/` contains the Vue application, charts, API client and i18n catalogs.
- `backend/` contains the API, authentication, workspaces and persistence.
- `finanzr/domain/` contains framework-independent financial rules.
- `finanzr/importers/` contains deterministic import contracts and parsers.

Section pages use `/s/<slug>` and section APIs use `/api/sections/<section_id>`.
Workspace exports use `finanzr-workspace-v5`.

Read [`docs/architecture.md`](docs/architecture.md) for ownership boundaries and
[`docs/data-model.md`](docs/data-model.md) for the data model.

## Self-hosting

The production configuration builds read-only Gunicorn and Caddy application
containers, stores PostgreSQL data in a named volume and defines container
health checks. Operators remain responsible for the host, firewall, HTTPS,
DNS, secrets and off-host backups.

The deployment scripts use `/opt/finanzr` by default. Place the checkout there
or pass its absolute path through `FINANZR_PROJECT_DIR`.

1. Copy `.env.production.example` to `.env.production` in the checkout.
2. Replace every placeholder with installation-specific values.
3. Keep secrets outside version control and arrange off-host copies of encrypted
   backups.
4. Run the installer with the first owner email and workspace name:

```bash
sudo env FINANZR_PROJECT_DIR='/absolute/path/to/finanzr' \
  FINANZR_OWNER_EMAIL='owner@example.test' \
  FINANZR_WORKSPACE_NAME='My household' \
  ./deploy/install.sh
```

The installer prompts for the owner password interactively. For unattended
installations, pass a mode-`600` file via `FINANZR_OWNER_PASSWORD_FILE` instead
of putting secrets in command lines or shell history.

Without LAN mode, the web container does not publish a host port; connect it to
a separately configured HTTPS ingress or tunnel. The repository includes an
optional Cloudflare Tunnel service, but the installer does not enable or
configure it automatically.

For HTTP access on a trusted network, add `FINANZR_LAN=1` when running the
installer and set `LAN_BIND_ADDRESS` in `.env.production`. Its default is
`127.0.0.1`, so it is not reachable from other machines until explicitly
changed. LAN mode disables HTTPS redirects and secure-cookie flags and must not
be exposed to an untrusted network.

<details>
<summary><strong>Updates, backups and rollback</strong></summary>

After checking out the release tag you intend to run, deploy that checkout with:

```bash
sudo env FINANZR_PROJECT_DIR='/absolute/path/to/finanzr' ./deploy/deploy.sh
```

The script deliberately does not fetch or select a release. It verifies the
version in the checkout, creates an encrypted database
backup, builds the current checkout, applies migrations, runs Django deployment
checks and restarts the application containers. Record the previous source
revision and image digests before updating. If a migration is not reversible,
rollback requires the matching previous source or images and a compatible
pre-upgrade backup.

See [`docs/security.md`](docs/security.md) for backup, restoration and
deployment procedures.

</details>

## Privacy and security

- `.gitignore` covers local environment files, common database files, CSV/XLSX
  statements and the `data/`, `backups/` and `secrets/` directories. Keep other
  exports outside the checkout.
- Workspace boundaries are enforced by the API and covered by isolation tests.
- Login uses cookie sessions and CSRF protection.
- Database backups are encrypted with `EXTERNAL_CREDENTIALS_KEY`; restoration
  requires the same externally supplied key.
- Production defaults expect HTTPS; LAN mode is explicit and opt-in.
- Security reports follow the private process in [`SECURITY.md`](SECURITY.md).

Import only copies of statements you own, review the reported imported and
skipped rows, and keep the originals outside the repository. Market prices can
be unavailable or delayed, and currency or tax results must be checked against
primary records.

## Project status

Finanzr `1.0.x` is stable and actively maintained. Current priorities and future
work are tracked in [`docs/roadmap.md`](docs/roadmap.md). Architecture
decisions live in [`docs/adr/`](docs/adr/).

Contributions are welcome, including new importers and translations. Start with
[`CONTRIBUTING.md`](CONTRIBUTING.md) and review the support boundaries in
[`SUPPORT.md`](SUPPORT.md).

## License and disclaimer

Finanzr is licensed under the
[GNU Affero General Public License v3.0](LICENSE).

Finanzr is not a financial adviser, broker, accountant, tax professional or
source of investment recommendations. No price, return, allocation or tax
output is guaranteed. You are responsible for validating your data and
complying with applicable law.

The AGPL does not grant rights to the project name or visual identity.
Screenshots and videos must use synthetic data. Asset and dependency provenance
is documented in
[`docs/licensing.md`](docs/licensing.md).
