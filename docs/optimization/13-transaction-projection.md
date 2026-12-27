# 13 · Proyección ligera de movimientos en Resumen y Cartera

Fase 9 en `perf/overview-query-scope` · referencia `5130e10` · [Fase 8](12-fund-history.md) · [Plan](04-roadmap.md)

> Nota histórica. Los endpoints de categoría citados eran los de la rama
> medida. Ahora los contratos financieros usan `/api/sections/<section_id>/...`.
> Véase [ADR 0007](../adr/0007-custom-workspace-sections.md).

## Objetivo y límites

Eliminar la materialización completa de instancias ORM (`Transaction`, `Account` e `Instrument`) y el `prefetch_related` por fila durante los cálculos de Resumen (`_traded_source_history`) y Cartera / análisis (`transaction_calculation_rows`). El perfilado de la fase 8 mostró que, con 2.400 movimientos, la construcción de objetos ORM representa cerca del 80 % de la CPU y prácticamente todo el pico de 24 MB de memoria.

- Sustituir la carga de modelos completos por consultas proyectadas (`values_list`) con solo las columnas necesarias para el cálculo, combinadas con mapas pequeños en memoria de cuentas e instrumentos visibles (cargados una vez por petición).
- Mantener exactamente las mismas respuestas JSON byte a byte en `/api/overview`, `/api/summary`, `/api/history`, `/api/portfolio-analysis`, `/api/fund-analysis`, `/api/stock-analysis`, `/api/crypto-analysis` y `/api/investment-performance/*`.
- Conservar el aislamiento entre espacios compartidos, el orden de filas, la resolución de divisas cuando falta `base_net_amount` (usando el espacio propietario de la cuenta), los `raw_metadata["legacy_name"]` en análisis, los desdoblamientos y las bonificaciones (`is_saveback`).
- No alterar los contratos públicos, ni añadir migraciones, ni incrementar las consultas SQL.

## Perfil inicial (PostgreSQL 17)

Sobre `5130e10` con 2.400 movimientos de fondos en 120 meses (`traded_context`):

| Ruta | SQL | Mediana | p95 | CPU mediana | Pico Python | Peso ORM en `cProfile` |
|---|---:|---:|---:|---:|---:|---:|
| `GET /api/overview` | 33 | 197,93 ms | 208,48 ms | 134,35 ms | 24,03 MB | ~77 % (`_fetch_all`) |
| `GET /api/portfolio-analysis` | 39 | 205,24 ms | 215,36 ms | 132,68 ms | 23,66 MB | ~84 % (`_fetch_all`) |

`tracemalloc` confirma la causa: `select_related("account", "instrument")` instancia un `Account` y un `Instrument` nuevos por cada una de las 2.400 filas (7.200 instancias ORM en total), `prefetch_related("account__provider", "instrument__identifiers")` adjunta descriptores por duplicado a esas 4.800 instancias repetidas, y `json.decoder` deserializa `raw_metadata` en todas ellas.

## Indicadores

| KPI (2.400 movs / 120 meses) | Referencia | Objetivo |
|---|---:|---:|
| Instancias ORM `Transaction` en Resumen y Cartera | 2.400 | **0** |
| Pico de memoria Python (Resumen / Cartera) | 24,03 / 23,66 MB | **−65 % o más** (≤ 8 MB) |
| CPU mediana (Resumen / Cartera) | 134,35 / 132,68 ms | **−50 % o más** (≤ 67 ms) |
| Latencia mediana (Resumen / Cartera) | 197,93 / 205,24 ms | **−40 % o más** |
| Consultas SQL (Resumen / Cartera) | 33 / 39 | ≤ 33 / ≤ 39 |
| Diferencias financieras o de contrato | — | **0** |

## Registro de trabajo

1. Perfilado con `cProfile` y `tracemalloc` sobre PostgreSQL 17 en `5130e10`.
2. Delegación en paralelo a subagentes GPT-6.2 Sol Medium para la proyección ligera (`values_list` + mapas de cuentas/instrumentos) y las pruebas de regresión de instanciación ORM y paridad.
3. La revisión independiente con GPT-6.2 Sol Medium detectó que ordenar solo por `trade_date` dejaba el desempate del mismo día en manos del plan de PostgreSQL, provocando diferencias de coste y plusvalías realizadas según el tamaño de fila. Se fijó el desempate determinista `("trade_date", "created_at", "pk")` en [transaction_queries.py](../../backend/apps/api/transaction_queries.py) y se añadió cobertura directa de paridad de campos, presupuesto de consultas y desempate en [test_transaction_projection_cost.py](../../backend/tests/test_transaction_projection_cost.py).

## Resultados en PostgreSQL 17

### Escenario principal: 2.400 movimientos de fondos / 120 meses (`measure_history.py -k fund`)

| Ruta | Métrica | Referencia (`5130e10`) | Fase 9 (`0b6b6f5`) | Mejora | Objetivo |
|---|---|---:|---:|---:|---:|
| `GET /api/overview` | Instancias `Transaction` | 2.400 | **0** | −100 % | 0 |
| `GET /api/overview` | Mediana | 197,93 ms | **66,28 ms** | **−66,5 %** | −40 % o más |
| `GET /api/overview` | p95 | 208,48 ms | **80,43 ms** | **−61,4 %** | — |
| `GET /api/overview` | CPU mediana | 134,35 ms | **31,23 ms** | **−76,8 %** | −50 % o más |
| `GET /api/overview` | Pico Python | 24,03 MB | **4,42 MB** | **−81,6 %** | −65 % o más |
| `GET /api/overview` | Consultas SQL | 33 | **32** | −1 | ≤ 33 |
| `GET /api/portfolio-analysis` | Instancias `Transaction` | 2.400 | **0** | −100 % | 0 |
| `GET /api/portfolio-analysis` | Mediana | 205,24 ms | **85,92 ms** | **−58,1 %** | −40 % o más |
| `GET /api/portfolio-analysis` | p95 | 215,36 ms | **102,93 ms** | **−52,2 %** | — |
| `GET /api/portfolio-analysis` | CPU mediana | 132,68 ms | **41,27 ms** | **−68,9 %** | −50 % o más |
| `GET /api/portfolio-analysis` | Pico Python | 23,66 MB | **8,30 MB** | **−64,9 %** | −65 % o más |
| `GET /api/portfolio-analysis` | Consultas SQL | 39 | **39** | 0 | ≤ 39 |

En el control de **240 movimientos de fondos / 120 meses**, Resumen bajó de 69,84 a 50,71 ms (CPU 30,77 → 22,86 ms, pico 2,51 → 0,58 MB, SQL 33 → 32) y Cartera de 84,85 a 69,74 ms (CPU 37,77 → 27,55 ms, pico 2,43 → 0,90 MB, SQL 39 → 39).

### Impacto transversal en acciones (`measure_history.py`, 600 movimientos / 120 meses, sin desdoblamientos)

| Ruta | Mediana | CPU mediana | Pico Python | SQL |
|---|---:|---:|---:|---:|
| `GET /api/overview` | 86,17 → **48,06 ms** (−44,2 %) | 44,13 → **18,06 ms** (−59,1 %) | 5,56 → **1,16 MB** (−79,2 %) | 40 → **39** |
| `GET /api/portfolio-analysis` | **88,81 ms** | **43,96 ms** | **1,86 MB** | **42** |

Todas las huellas SHA-256 de `/api/overview` coincidieron byte a byte con la referencia (`829ac8fd6f2a` en 2.400 fondos, `6b1aa640074f` en 600 acciones).

## Revisión independiente y validación

- **Revisión independiente (GPT-6.2 Sol Medium):** veredicto final **NON-BLOCKING** tras corregir el desempate del mismo día (`trade_date`, `created_at`, `pk`) y añadir la prueba directa de paridad de campos y presupuesto de consultas; el único comentario menor restante (reforzar la inserción fuera de orden y el empate de `created_at` en el test de desempate) quedó incorporado antes del commit `0b6b6f5`.
- **Pruebas:** 10/10 pruebas de proyección en PostgreSQL 17 y SQLite, 28 pruebas de dominio, 353 pruebas de backend en PostgreSQL 17 (persiste solo el fallo previo de [test_demo_seed.py](../../backend/tests/test_demo_seed.py#L49)), Ruff, formato y mypy en verde.
- Sin migraciones ni cambios en contratos públicos.

## Siguiente paso propuesto · cierre de deuda previa y verificación integral

Con las fases 1 a 9 completadas, las grandes ganancias de rendimiento medidas en backend y frontend están integradas (Resumen, último precio SQL, carga independiente de inversiones, peso de arranque, consultas multicuenta, reconstrucción mensual incremental de acciones/cripto/fondos y proyección ligera de movimientos).

Antes de fusionar `perf/overview-query-scope` hacia `dev`, la fase 10 natural es **estabilización y cierre de calidad** (la entrega 0 pendiente del plan):
1. Aclarar y resolver el contrato de [test_demo_seed.py](../../backend/tests/test_demo_seed.py#L49) (campos de procedencia de cuentas demo) y los tres errores preexistentes de `mypy` en [test_i18n.py](../../backend/tests/test_i18n.py) para dejar la suite y el tipado al **100 % en verde**.
2. Ejecutar una pasada completa de verificación integral (PostgreSQL 17 + dominio + Vitest + build de producción + comprobación de bundle) y resumir el acumulado de KPI de la rama para preparar la fusión.
