# 13 · Proyección ligera de movimientos en Resumen y Cartera

Fase 9 en `perf/overview-query-scope` · referencia `5130e10` · [Fase 8](12-fund-history.md) · [Plan](04-roadmap.md)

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
