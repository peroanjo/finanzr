# 03 · Fases A3 y A4 · Coordinación de inversiones y servicio de importación

Rama `refactor/architecture-boundaries` · commits `37146c5` (A3) y `bd65cfd` (A4) · [Auditoría](01-post-optimization-audit.md) · [Fases A1–A2](02-phase-a1-a2.md)

## Fase A3 · Coordinación y diálogo compartido de inversiones (Frontend)

Se eliminó la duplicación entre `FundsView.vue`, `StocksView.vue` y `CryptoView.vue` extrayendo:
- [useRequestGuard.ts](../../frontend/src/composables/useRequestGuard.ts) (29 L) + [useRequestGuard.test.ts](../../frontend/src/composables/useRequestGuard.test.ts) (41 L): mecanismo único de generaciones y descarte de respuestas obsoletas (incluyendo invalidación al desmontar y descarte de gráficos tras guardar activo en Acciones y Cripto).
- [syncAccountUrl.ts](../../frontend/src/composables/syncAccountUrl.ts) (6 L): sincronización compartida de `?account=` en URL.
- [InvestmentAccountDialog.vue](../../frontend/src/components/investments/InvestmentAccountDialog.vue) (409 L): diálogo único de alta, edición y borrado en dos pasos con campo `type` opcional para Fondos, `ImporterCatalogStatus`, recuperación de foco en teclado y conservación del importador guardado ante fallos de catálogo.
- DTO único de cuenta negociada en [api.ts](../../frontend/src/types/api.ts) (manteniendo alias exportados).

### KPI de aceptación · Fase A3

| KPI | Antes | Después | Objetivo |
|---|---:|---:|---:|
| `FundsView.vue` | 1.569 L | **1.280 L** (−289 L) | — |
| `StocksView.vue` | 1.504 L | **1.278 L** (−226 L) | — |
| `CryptoView.vue` | 1.838 L | **1.520 L** (−318 L) | — |
| Total combinado en las 3 vistas | 4.911 L | **4.078 L** (**−833 L**) | ≤ 4.636 L (−275 L) |
| `types/api.ts` | 461 L | **446 L** (−15 L) | DTO unificado |
| Vitest (`frontend/`) | 377/377 | **379/379** (58 archivos) | 0 regresiones |
| `vue-tsc`, ESLint, Prettier, `npm run build` | Correctos | **Correctos** | 0 errores |
| Revisión independiente (GPT-6.2 Sol) | — | **NON-BLOCKING** (ajuste menor aplicado) | Sin bloqueos |

## Fase A4 · Servicio de importación en `apps/imports/services.py` (Backend)

Se separó el transporte HTTP de [uploads.py](../../backend/apps/api/uploads.py) de la ejecución transaccional en [services.py](../../backend/apps/imports/services.py), manteniendo `finanzr/importers/` 100 % independiente de Django, eliminando el helper muerto `parse_source()` y evitando la doble resolución de cuenta en `upload_for_account()`.

### KPI de aceptación · Fase A4

| KPI | Antes | Después | Objetivo |
|---|---:|---:|---:|
| Líneas en `uploads.py` | 374 L | **145 L** (−61,2 %) | — |
| Líneas en `upload()` | 116 L | **44 L** (−62,1 %) | ≤ 45 L |
| Referencias a `parse_source()` | 1 (sin llamadores) | **0** | 0 |
| Pruebas de servicio sin HTTP (`test_import_service.py`) | 0 | **10 pruebas** (duplicados, rollback, catálogo, incidencias) | > 0 |
| Backend SQLite | 354/354 | **367 superadas, 2 omitidas, 0 fallos** | 0 regresiones |
| Backend PostgreSQL 17 | 356/356 | **368/368** (0 fallos, ejecutado antes del test extra +1) | 0 regresiones |
| Pruebas standalone `finanzr/` | 40/40 | **40/40** | 0 regresiones |
| Ruff y `mypy backend finanzr` | 0 errores | **0 errores** | 0 errores |
| Revisión independiente (GPT-6.2 Sol) | — | **APPROVED** (corregida recomprobación de permisos tras `prepare_import`) | Sin bloqueos |

## Siguiente paso propuesto · Fases A5 (Backend) y A6 (Frontend)

- **A5 (Backend · riesgo alto):** extraer las escrituras financieras de `transaction_views.py` (`save_manual_transaction` 171 L), `instrument_views.py` (413 L) y `account_views.py` (476 L, unificando el mapeo de snapshots de ahorro e inversión manual) a servicios de aplicación, con revisión independiente.
- **A6 (Frontend · riesgo medio):** unificar la carcasa/CSS del panel de rendimiento entre `StocksView.vue`, `CryptoView.vue` y `FundPerformancePanel.vue`.
