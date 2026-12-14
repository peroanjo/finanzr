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
