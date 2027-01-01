# 14 · Cierre de deuda de CI y resumen acumulado de la rama

Fase 10 en `perf/overview-query-scope` · [Fase 9](13-transaction-projection.md) · [Plan](04-roadmap.md)

> Nota histórica. Los endpoints de categoría citados eran los de la rama
> medida. Ahora los contratos financieros usan `/api/sections/<section_id>/...`.
> Véase [ADR 0007](../adr/0007-custom-workspace-sections.md).

## Cierre de deuda preexistente

1. **[test_demo_seed.py](../../backend/tests/test_demo_seed.py#L47):** contrastado el contrato de `GET /api/investments/accounts` con su proyección, el serializer de respuesta, `test_shared_workspaces.py` y el tipo `InvestmentAccount` del frontend. Todos coinciden en incluir `workspace_id` y `workspace_name`. La prueba conserva la comparación exacta de claves (7 campos) y valida además el UUID de cuenta y la procedencia del espacio `demo`.
2. **[test_i18n.py](../../backend/tests/test_i18n.py#L386):** sustituido `response.json()` por `response.data` en la prueba de importación HTML de Inversis, eliminando los tres errores preexistentes de `mypy` sin alterar las aserciones.

## Verificación integral de la rama (`perf/overview-query-scope`)

| Comprobación | Resultado |
|---|---:|
| Backend PostgreSQL 17 | **356/356** (0 fallos) |
| Backend SQLite | **354 superadas, 2 omitidas, 0 fallos** |
| Dominio financiero (`tests/test_domain.py`) | **28/28** (3 subtests) |
| Frontend (`vitest`) | **377/377** (57 archivos) |
| Tipado Python (`mypy backend finanzr`) | **0 errores** (192 archivos) |
| Ruff lint y formato | **0 avisos** (195 archivos) |
| Tipado, lint, formato y build frontend | **Correctos** (`vite build` en 365 ms) |
| Migraciones y cambios de contrato público | **0** |

## Resumen acumulado de KPI (fases 1 a 10)

| Fase | Foco | Resultado principal medido | Informe |
|---:|---|---|---|
| 1 | Ámbito de mercado en Resumen | 6.665 → **104 SQL** (−98,44 % con 730 cierres/activo) | [05-overview.md](05-overview.md) |
| 2 | Lectura unificada de Resumen | 2 → **1 cálculo**; 36 → **21 SQL** (predet.) y 214 → **110 SQL** (todas) | [06-overview-unified.md](06-overview-unified.md) |
| 3 | Último precio en SQL | 7.300 → **10 objetos** (−99,86 %); latencia −82,3 %; pico −99,2 % | [07-latest-prices.md](07-latest-prices.md) |
| 4 | Carga independiente de inversiones | Posiciones con catálogo lento −86 % (936–967 → **126–137 ms**); **3/3** vistas operativas ante 503 | [08-investment-loading.md](08-investment-loading.md) |
| 5 | Peso inicial del frontend | JS de entrada gzip 93,5 → **64,0 kB** (−31,6 %); 3.200 cadenas verificadas | [09-startup.md](09-startup.md) |
| 6 | Consultas multicuenta (Resumen y Cartera) | Cartera 1.088 → **43 SQL**, latencia −95,6 %; Resumen −57,4 % | [10-history.md](10-history.md) |
| 7 | Reconstrucción mensual incremental (acciones y cripto) | 36.300 → **600 aplicaciones** (−98,3 %); CPU −53,3 % | [11-monthly-history.md](11-monthly-history.md) |
| 8 | Coste medio incremental de fondos | 145.200 → **2.400 aplicaciones** (−98,35 %); CPU −35,4 % | [12-fund-history.md](12-fund-history.md) |
| 9 | Proyección ligera sin instancias ORM `Transaction` | 2.400 → **0 instancias**; Resumen **−76,8 % CPU / −81,6 % pico** (24,0 → 4,4 MB); Cartera **−68,9 % CPU / −64,9 % pico** (23,7 → 8,3 MB) | [13-transaction-projection.md](13-transaction-projection.md) |
| 10 | Cierre de deuda de CI y verificación integral | **100 % suites y tipado en verde** (356 PG17, 28 dominio, 377 frontend, 0 mypy) | Este documento |
