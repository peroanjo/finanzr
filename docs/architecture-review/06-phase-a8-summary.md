# 06 · Fase A8 y resumen acumulado de refactorización arquitectónica (A1–A8)

Rama `refactor/architecture-boundaries` · commit `492a02b` (A8) · [Auditoría inicial](01-post-optimization-audit.md) · [Arquitectura actualizada](../architecture.md)

## Fase A8 · Invitaciones, preferencias y proyección de sesión

- Extraídos [apps/workspaces/services.py](../../backend/apps/workspaces/services.py) (133 L: creación de invitaciones con hash SHA-256, aceptación atómica de un solo uso con `select_for_update()` y retención de rol, y actualización atómica de preferencias) y [session_projection.py](../../backend/apps/api/session_projection.py) (76 L: `user_payload`).
- [auth.py](../../backend/apps/api/auth.py) baja de **421 a 312 líneas**.
- **0 importaciones de `apps.api.auth`** desde `privacy.py` o `workspace_views.py`.
- **11 pruebas de servicio sin HTTP** en [test_workspace_services.py](../../backend/tests/test_workspace_services.py).
- **Revisión independiente (GPT-6.2 Sol Medium):** **NON-BLOCKING**, 0 regresiones de permisos, roles, sesión o exportación v4.
- Actualizada la propiedad de módulos en [docs/architecture.md](../architecture.md).

## Verificación integral final de la rama (`refactor/architecture-boundaries`)

| Comprobación | Resultado |
|---|---:|
| Backend PostgreSQL 17 | **393/393** (0 fallos; +37 pruebas de servicio nuevas respecto a `dev`) |
| Backend SQLite | **391 superadas, 2 omitidas, 0 fallos** |
| Dominio e importadores standalone (`tests/`) | **40/40** (6 subtests) |
| Frontend (`vitest`) | **379/379** (58 archivos) |
| Total pruebas en verde | **812/812** |
| Paridad OpenAPI JSON (`400.881` B) | **`20a2f114c2e8…`** (byte a byte desde el inicio) |
| Ruff, `mypy backend finanzr`, `vue-tsc`, ESLint, Prettier, `vite build` | **0 errores** |
| Migraciones y cambios de contrato público | **0** |

## Resumen acumulado de KPI (fases A1 a A8)

| Fase | Área | Logro estructural medido | Informe |
|---:|---|---|---|
| **A1** | Backend | `schemas.py` (989 L / 94 clases) → 11 módulos por dominio (máximo **200 L**, −79,8 %); 0 imports del agregado | [02-phase-a1-a2.md](02-phase-a1-a2.md) |
| **A2** | Frontend | `CurrenciesView.vue` **2.141 → 1.893 L** (−248 L CSS muerto); `summaryRevision` sin lector eliminado | [02-phase-a1-a2.md](02-phase-a1-a2.md) |
| **A3** | Frontend | `FundsView` + `StocksView` + `CryptoView` **4.911 → 4.078 L (−833 L)**; extraídos `useRequestGuard`, `syncAccountUrl`, `InvestmentAccountDialog` y DTO único | [03-phase-a3-a4.md](03-phase-a3-a4.md) |
| **A4** | Backend | `uploads.py` **374 → 145 L**, `upload()` **116 → 44 L**; servicio `apps/imports/services.py` + 10 tests sin HTTP; `parse_source()` eliminado | [03-phase-a3-a4.md](03-phase-a3-a4.md) |
| **A5** | Backend | Escrituras financieras a `apps/{transactions,market_data,accounts}/services.py`; `save_manual_transaction` **171 → 45 L**, `create_instrument` **138 → 16 L**, `update_instrument` **107 → 29 L**; 1 único upsert de snapshots + 10 tests sin HTTP | [04-phase-a5-a6.md](04-phase-a5-a6.md) |
| **A6** | Frontend | `InvestmentPerformanceShell.vue` compartido; `StocksView` **1.100 L**, `CryptoView` **1.298 L**, `FundsView` **1.270 L**, `FundPerformancePanel` **335 → 42 L**; **−74 L** de CSS combinado | [04-phase-a5-a6.md](04-phase-a5-a6.md) |
| **A7** | Backend | Informes desacoplados de `Request` (`analysis_queries.py`, `performance_queries.py`); `_traded_source_history` **209 → 68 L**, `portfolio_analysis` **118 → 12 L**, `investment_performance` **140 → 28 L**; Saveback unificado en `finanzr/domain/savebacks.py`; bonus SQL: Resumen **32 → 18 SQL** y Cartera **39 → 21 SQL** | [05-phase-a7.md](05-phase-a7.md) |
| **A8** | Backend + Docs | `apps/workspaces/services.py` + `session_projection.py`; `auth.py` **421 → 312 L**; **0 imports** de `auth.py` desde `privacy`/`workspace`; `docs/architecture.md` actualizado | Este documento |
