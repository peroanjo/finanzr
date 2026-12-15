# 12 · Coste medio incremental de fondos

Fase 8 en `perf/overview-query-scope` · referencia `616b8da` · [Fase 7](11-monthly-history.md) · [Plan](04-roadmap.md)

## Objetivo y límites

Evitar que cada cierre mensual de fondos vuelva a construir la lista de movimientos liquidados y a recalcular todas las posiciones desde el principio. El indicador principal es el número de movimientos que entran al cálculo de coste medio. Con 2.400 movimientos ordenados, el objetivo es procesar 2.400. Los importes, los meses, las aportaciones, el JSON y la visibilidad por espacio deben coincidir byte a byte con la referencia.

- Conservar la política agregada de fondos: compras y suscripciones por traspaso forman un coste medio único por ISIN y los reembolsos restan participaciones a ese coste medio, sin lotes cronológicos.
- La inclusión depende del mes de liquidación, con la fecha de operación como respaldo, pero el orden de suma es el orden original de los movimientos. Si una liquidación tardía introduce un movimiento anterior en ese orden, recalcular solo ese ISIN desde sus movimientos originales.
- Mantener el umbral de 0,0001 participaciones para cerrar una posición, las reaperturas, el valor a coste cuando falta precio, la diferencia entre precio cero y precio ausente, y la suma secuencial de las posiciones redondeadas en el orden de aparición de cada ISIN.
- Compartir la fórmula entre la valoración puntual de fondos y la histórica. No cambiar contratos, migraciones ni consultas.

## Medición inicial

Control aislado de fondos en PostgreSQL 17 desechable a partir de `traded_context`: 2.400 movimientos de enero de 2017 a diciembre de 2026, veinte por mes en días consecutivos, cada quinto un reembolso y liquidación dos días después. Una petición instrumentada cuenta SQL y filas que entran al cálculo. Después se miden 21 GET con la misma respuesta y una petición adicional para el pico de memoria de Python.

| Movimientos | SQL | Filas al cálculo | Llamadas | CPU del cálculo | Mediana | p95 | CPU mediana | Pico Python |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 240 | 33 | 1.800 | 13 | 1,21 ms | 54,40 ms | 70,16 ms | 26,97 ms | 2,43 MB |
| 2.400 | 33 | 145.200 | 120 | 74,24 ms | 268,56 ms | 281,13 ms | 206,92 ms | 24,10 MB |

La huella SHA-256 del caso de 2.400 coincide con la de la fase 7 (`d5a6f415…`). El cálculo de posiciones consume algo más de un tercio de la CPU de la petición. El resto corresponde sobre todo a la carga de movimientos, que comparte coste con acciones y cripto. En la fase 7 el mismo control consumió 139,66 ms de CPU en acciones y 133,59 ms en cripto.

## Indicadores

| KPI | Referencia | Objetivo |
|---|---:|---:|
| Movimientos aplicados con 2.400 movimientos ordenados | 145.200 | 2.400 |
| CPU mediana de Resumen con 2.400 movimientos | 206,92 ms | ≤ 150 ms |
| Pico de memoria Python | 24,10 MB | −50 % o más |
| Sentencias SQL | 33 | 33 |
| Diferencias en JSON y valores sin redondear | — | 0 |

## Registro de trabajo

1. Medición inicial con la sonda temporal de fondos sobre `616b8da`.
2. Se delegaron en paralelo la implementación del acumulador por ISIN con recálculo selectivo y las pruebas HTTP de coste junto con la ampliación de la [sonda](../../backend/tests/measure_history.py). Ambas se integran tras una revisión independiente.
3. Se preparó un control de paridad temporal que compara el recorrido de `616b8da` con la versión nueva en miles de historiales aleatorios con semilla fija. Incluye liquidaciones adelantadas y tardías, fechas vacías, traspasos, tipos desconocidos, cantidades en el umbral de cierre, importes base ausentes, precios cero y ausentes, y meses sin cierre. Compara la representación exacta de cada total mensual y la salida de la valoración puntual, con y sin filtro de cuenta.
4. Al ejecutar las [pruebas HTTP de coste](../../backend/tests/test_monthly_fund_history.py) se detectó que `Transaction.Meta.ordering` entrega los movimientos en orden descendente de fecha, lo que hacía que una regla basada en índices crecientes repitiese el recálculo en todos los meses. Se sustituyó por una cota de exactitud `Decimal` (`_ExactSumBound` / `_FundExactnessBound`) que demuestra cuándo la suma es independiente del orden en el contexto activo y reserva el recálculo en orden original para magnitudes extremas o excepciones.

## Resultado de la fase 8

La [acumulación de fondos](../../finanzr/domain/funds.py) introduce `FundPositionAccumulator` y `legacy_fund_position`, compartidos entre la valoración puntual y la [valoración mensual](../../finanzr/domain/traded_history.py). Cada movimiento se aplica una sola vez por ISIN mientras la cota de exactitud garantiza que todas las sumas parciales caben sin redondeo en la precisión del contexto `Decimal`. Si la cota falla o aparece una excepción o cambio de indicador en una posición cerrada, se restaura el estado de indicadores y se evalúa el ISIN mediante el recorrido clásico (compras, ventas, umbral de 0,0001 participaciones y coste).

### Medición pareada en PostgreSQL 17

21 parejas alternadas tras calentamiento sobre la misma sesión sintética (`616b8da` frente a `2069df1`). Todas las respuestas coincidieron byte a byte.

| Movimientos (120 meses) | Mediana (ms) | p95 (ms) | CPU mediana (ms) | Ahorro mediana | Ahorro CPU |
|---:|---:|---:|---:|---:|---:|
| 240 | 64,76 → 64,18 | 88,48 → 80,34 | 28,94 → 28,04 | −0,9 % | −3,1 % |
| 2.400 | 269,50 → 197,51 | 291,41 → 223,16 | 209,47 → 135,33 | **−26,7 %** | **−35,4 %** |

### Sonda oficial (`measure_history.py -k fund`) en PostgreSQL 17

| Escenario | Ruta | SQL | Filas aplicadas | Mediana | p95 | CPU mediana | Pico Python |
|---|---|---:|---:|---:|---:|---:|---:|
| 240 movs / 120 m | `/api/overview` | 33 | 240 | 69,84 ms | 92,65 ms | 30,77 ms | 2,51 MB |
| 240 movs / 120 m | `/api/portfolio-analysis` | 39 | 240 | 84,85 ms | 95,24 ms | 37,77 ms | 2,43 MB |
| 2.400 movs / 120 m | `/api/overview` | 33 | **2.400** (antes 145.200) | 197,93 ms | 208,48 ms | 134,35 ms | 24,03 MB |
| 2.400 movs / 120 m | `/api/portfolio-analysis` | 39 | 2.400 | 205,24 ms | 215,36 ms | 132,68 ms | 23,66 MB |

### Cumplimiento de los KPI

| KPI | Referencia | Resultado | Objetivo |
|---|---:|---:|---:|
| Movimientos aplicados (2.400 movs) | 145.200 | **2.400** (−98,35 %) | 2.400 |
| CPU mediana de Resumen (2.400 movs) | 206,92 ms | **135,33 ms** (−35,4 % pareada) | ≤ 150 ms |
| Pico de memoria Python | 24,10 MB | **24,03 MB** (−0,3 %) | −50 % |
| Sentencias SQL | 33 | **33** | 33 |
| Diferencias en JSON y valores | — | **0** (3.000 escenarios / 49.227 meses) | 0 |

El objetivo de pico de memoria no se cumplió porque la causa dominante no era el cálculo mensual de fondos, sino la materialización de los 2.400 objetos `Transaction` y sus diccionarios intermedios en Django (Cartera registra 23,66 MB en el mismo escenario con una sola pasada). La CPU de fondos (134–135 ms) queda ya al nivel de acciones (139,66 ms) y cripto (133,59 ms).

## Revisión independiente y validación

La revisión independiente con GPT-6.2 Sol Medium identificó tres casos límite iniciales (coste malformado en posición cerrada, atajo de precio marcado ante trampas `Decimal` y meses repetidos) y dos matices posteriores (precedencia de excepciones `Decimal` compras → ventas → orden de ISIN, y preservación del indicador `InvalidOperation` en posiciones cerradas con la trampa desactivada). Todos se corrigieron y cubrieron con pruebas de regresión en [tests/test_domain.py](../../tests/test_domain.py). La verificación final concluyó **APPROVED** sin hallazgos pendientes.

- **Dominio:** 28 pruebas superadas (3 subtests).
- **Paridad aleatoria:** 3.000 escenarios / 49.227 totales mensuales idénticos frente a `616b8da` (incluye orden descendente y magnitudes extremas).
- **Backend PostgreSQL 17:** 345 pruebas superadas y el único fallo preexistente en [test_demo_seed.py](../../backend/tests/test_demo_seed.py#L49).
- **Calidad:** Ruff, formato y mypy correctos en todos los archivos tocados. Sin migraciones ni cambios de contrato.

## Punto de partida para la fase 9 · proyección y materialización de movimientos

Al igualar la CPU de fondos, acciones y cripto (~133–139 ms para 2.400 movimientos) y comprobar que el pico de memoria (~24 MB) es prácticamente idéntico en Resumen y Cartera, el nuevo cuello de botella común es la carga ORM de `Transaction` y la construcción de diccionarios `_transaction_calculation_row` en [overview_queries.py](../../backend/apps/api/overview_queries.py) y [transaction_projection.py](../../backend/apps/api/transaction_projection.py).

La fase 9 puede perfilar esa lectura (proyección con `values_list` / `only` frente a instancias completas de `Transaction`, conversión FX y reutilización en Resumen y Cartera) para reducir tanto la CPU fija (~130 ms) como el pico de memoria de 24 MB en las tres clases de activos a la vez.
