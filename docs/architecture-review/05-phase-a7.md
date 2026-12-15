# 05 · Fase A7 · Informes desacoplados de Request y política Saveback unificada

Rama `refactor/architecture-boundaries` · commit `b52a7a2` · [Auditoría](01-post-optimization-audit.md) · [Fases A5–A6](04-phase-a5-a6.md)

## Cambios realizados

- **Política Saveback unificada:** extraída a [finanzr/domain/savebacks.py](../../finanzr/domain/savebacks.py) (5 L, 0 dependencias de Django), consumida por `analysis_queries.py`, `apps/transactions/services.py` y `finanzr/domain/investment_performance.py`.
- **Descomposición de Resumen:** `_traded_source_history()` en [overview_queries.py](../../backend/apps/api/overview_queries.py) baja de **209 a 68 líneas** delegando la carga de cierres, conversión FX con exclusión de instrumento y construcción de filas/aportaciones en helpers puros; la lectura de Resumen acepta `(workspace, user)` sin requerir `Request`.
- **Informes de análisis y rendimiento desacoplados:** extraídos [analysis_queries.py](../../backend/apps/api/analysis_queries.py) (284 L) y [performance_queries.py](../../backend/apps/api/performance_queries.py) (244 L), dejando `analysis_views.py` (`portfolio_analysis` 12 L) y `performance_views.py` (`investment_performance` 28 L) como adaptadores HTTP finos.
- **Consultas por espacio:** helpers `*_for_workspace(current_workspace)` en `sharing`, `accounts`, `instruments`, `market`, `transactions`, `portfolio` y `real_estate`, resolviendo el espacio una única vez por lectura.

## KPI de aceptación · Fase A7

| KPI | Antes | Después | Objetivo |
|---|---:|---:|---:|
| `_traded_source_history()` | 209 L | **68 L** (−67,5 %) | ≤ 80 L |
| `portfolio_analysis()` (handler HTTP) | 118 L | **12 L** (−89,8 %) | ≤ 60 L |
| `investment_performance()` (handler HTTP) | 140 L | **28 L** (−80,0 %) | ≤ 60 L |
| Política Saveback | 3 implementaciones | **1** (`finanzr/domain/savebacks.py`) | 1 (sin Django) |
| Pruebas directas sin `Request` ([test_reporting_services.py](../../backend/tests/test_reporting_services.py)) | 0 | **3 suites** (FX, Saveback, rango acotado) | > 0 |
| SQL Resumen (PG17, 2.400 fondos) | 32 SQL / 66,28 ms / 31,23 ms CPU | **18 SQL / 53,20 ms / 25,05 ms CPU** | ≤ 32 SQL |
| SQL Cartera (PG17, 2.400 fondos) | 39 SQL / 85,92 ms / 41,27 ms CPU | **21 SQL / 70,89 ms / 33,01 ms CPU** | ≤ 39 SQL |
| Backend PostgreSQL 17 | 377/377 | **382/382** (0 fallos) | 0 regresiones |
| Pruebas standalone `finanzr/` | 40/40 | **40/40** | 0 regresiones |
| Paridad OpenAPI JSON (`400.881` B) | `20a2f114c2e8…` | **`20a2f114c2e8…`** | 100 % |
| Revisión independiente (GPT-6.2 Sol) | — | **NON-BLOCKING** (simplificación `PerformancePeriod` aplicada) | Sin bloqueos |

## Siguiente y última fase · A8

Extraer invitaciones y proyección de sesión fuera de [auth.py](../../backend/apps/api/auth.py) (eliminando las importaciones de `auth.py` desde `privacy.py` y `workspace_views.py`), actualizar [docs/architecture.md](../architecture.md) y cerrar la rama `refactor/architecture-boundaries` con verificación integral.
