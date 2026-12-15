# 04 · Fases A5 y A6 · Servicios de escritura financiera y panel de rendimiento compartido

Rama `refactor/architecture-boundaries` · commits `50bab42` (A5) y `0271a05` (A6) · [Auditoría](01-post-optimization-audit.md) · [Fases A3–A4](03-phase-a3-a4.md)

## Fase A5 · Servicios de escritura financiera (Backend)

Se extrajeron los flujos transaccionales de escritura desde las vistas HTTP a sus aplicaciones Django propietarias:
- [apps/transactions/services.py](../../backend/apps/transactions/services.py) (193 L) + [operations.py](../../backend/apps/transactions/operations.py): guardado manual, colisiones de `external_id`, desvinculación de lote, Saveback e instantáneas FX. Se elimina el import inverso desde `transaction_views` hacia `transaction_projection`.
- [apps/market_data/services.py](../../backend/apps/market_data/services.py) (278 L) + [identifier_validation.py](../../backend/apps/market_data/identifier_validation.py): bloqueos lógicos y de fila, validación de identificadores canónicos, comprobación de activos compartidos y devolución de instantánea coherente con `identifiers` precargados dentro de `@transaction.atomic`.
- [apps/accounts/services.py](../../backend/apps/accounts/services.py) (95 L): borrado atómico de cuentas negociadas y un único `upsert_account_snapshot` compartido para ahorro e inversión manual.

### KPI de aceptación · Fase A5

| Handler HTTP | Antes | Después | Objetivo |
|---|---:|---:|---:|
| `save_manual_transaction` (`transaction_views.py`) | 171 L | **45 L** (−73,7 %) | ≤ 60 L |
| `create_instrument` (`instrument_views.py`) | 138 L | **16 L** (−88,4 %) | ≤ 60 L |
| `update_instrument` (`instrument_views.py`) | 107 L | **29 L** (−72,9 %) | ≤ 60 L |
| `account_detail` (`account_views.py`) | 39 L | **29 L** | ≤ 60 L |
| `savings_history` / `investment_history` | 56 / 79 L | **36 / 37 L** | ≤ 60 L |

- **Pruebas directas sin HTTP ([test_write_services.py](../../backend/tests/test_write_services.py)):** 10 pruebas (movimiento de cuenta, conflictos de catálogo, validación canónica, prefetch atómico, snapshots FX y rollback de borrado).
- **Suites:** 377 superadas / 2 omitidas en SQLite; 377/377 en PostgreSQL 17 (previo a las 2 pruebas adicionales); OpenAPI idéntico byte a byte; Ruff y `mypy` con 0 errores.
- **Revisión independiente (GPT-6.2 Sol):** **APPROVED** tras corregir la precarga atómica de `identifiers` y la validación canónica en llamadas directas a `create_instrument`.

## Fase A6 · Panel de rendimiento unificado (Frontend)

Se creó [InvestmentPerformanceShell.vue](../../frontend/src/components/investments/InvestmentPerformanceShell.vue) (501 L) y [InvestmentPerformanceDateFields.vue](../../frontend/src/components/investments/InvestmentPerformanceDateFields.vue) (24 L), unificando controles de rango/modo, métricas y CSS de rendimiento entre Acciones, Cripto y Fondos.

### KPI de aceptación · Fase A6

| Archivo | Líneas antes → después | CSS antes → después |
|---|---:|---:|
| [StocksView.vue](../../frontend/src/views/StocksView.vue) | 1.278 → **1.100 L** | 225 → **123 L** |
| [CryptoView.vue](../../frontend/src/views/CryptoView.vue) | 1.520 → **1.298 L** | 299 → **163 L** |
| [FundsView.vue](../../frontend/src/views/FundsView.vue) | 1.280 → **1.270 L** | 178 → **180 L** |
| [FundPerformancePanel.vue](../../frontend/src/components/funds/FundPerformancePanel.vue) | 335 → **42 L** | 152 → **0 L** |
| **CSS combinado afectado** | — | **−74 L** (objetivo ≥ 40 L) |

- **Verificación:** 379/379 pruebas Vitest (58 archivos), `vue-tsc`, ESLint, Prettier y `npm run build` en verde.

## Siguiente paso propuesto · Fases finales A7 y A8 (Backend + Documentación)

- **A7 (Backend · riesgo alto):** desacoplar [overview_queries.py](../../backend/apps/api/overview_queries.py) (`_traded_source_history` 209 L → ≤ 80 L como orquestador), [analysis_views.py](../../backend/apps/api/analysis_views.py) y [performance_views.py](../../backend/apps/api/performance_views.py) del objeto `Request` de DRF, y unificar la regla de Saveback repetida en 3 sitios (preservando presupuestos SQL y paridad JSON).
- **A8 (Backend + Docs · riesgo alto):** extraer invitaciones y proyección de sesión fuera de [auth.py](../../backend/apps/api/auth.py) (0 imports de `auth.py` desde `privacy.py` o `workspace_views.py`), actualizar [docs/architecture.md](../architecture.md) y cerrar la rama con pasada completa de PostgreSQL 17 + frontend.
