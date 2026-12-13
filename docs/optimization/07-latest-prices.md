# 07 · Selección del último precio por instrumento

Fase 3 en `perf/overview-query-scope` · referencia `1a7eca7` · [Fase 2](06-overview-unified.md) · [Plan](04-roadmap.md)

## Objetivo y criterios previos

El lector de precios actuales recupera todo el histórico SPOT para elegir en Python el último cierre de cada instrumento. Con 730 cotizaciones de un único instrumento por clase, cada GET de precios crea 730 instancias de proveedor para devolver una sola fila. Se busca limitar esa selección en la base de datos antes de cargar las relaciones.

- Materializar como máximo una instancia de proveedor por instrumento visible con precios SPOT. Con 730 cierres por instrumento, pasar de 730 a 1 supone un 99,86 % menos.
- Conservar el contenido y orden de precios y análisis, la prioridad de las correcciones manuales, el desempate por hora de cotización y creación, las conversiones y la separación de espacios.
- Mantener la compatibilidad con PostgreSQL y SQLite. No aumentar el número de consultas por alargar una serie. Revisar planes antes de plantear índices.
- Medir latencia, tiempo de CPU del proceso de aplicación y pico de memoria asignada en Python por petición. Separar las mediciones de tiempo de la instrumentación de memoria.

## Registro de trabajo

1. Confirmada la referencia y separadas la implementación del lector y la preparación de pruebas de regresión. El cambio se limita al último precio. Las series de Resumen, gráficos e históricos deben seguir leyendo las observaciones que necesitan.
2. La referencia en PostgreSQL 17 confirmó 23 sentencias por GET con una serie de 1, 30 o 730 cierres. En el caso de diez fondos con 730 cierres por fondo se ejecutaron 50 sentencias y se crearon 7.300 objetos de proveedor para devolver diez resultados. El plan de referencia ordenaba y entregaba al proceso Django todas esas filas.

## Protocolo de comparación

- Usar una instancia desechable de PostgreSQL 17 y la fixture [api_context](../../backend/tests/conftest.py). Replicar hacia atrás los cierres en EUR de un fondo, una acción y una criptomoneda a intervalos diarios. Sumar al cierre el número de días de antigüedad para comprobar que se elige el más reciente y no el máximo. Usar series de 1, 30 y 730 días. En el caso ampliado añadir nueve fondos visibles mediante `WorkspaceInstrument` con identificadores sintéticos y 730 cierres por fondo.
- Obtener la implementación inicial mediante `git show 1a7eca7:backend/apps/api/market_queries.py`. En el proceso de prueba alternar esa función y la nueva sustituyendo únicamente `market_queries._selected_market_prices`. Ambas consultan las mismas filas y UUID. Comparar el JSON completo y en orden de cada ruta del escenario.
- Tras `ANALYZE` sobre la tabla de precios, contar sentencias con `connection.execute_wrapper` y objetos de proveedor con la señal `post_init` de `MarketPrice`, conectada solo durante el GET. Ejecutar por separado `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` con el SQL y los parámetros de la consulta de proveedor. Distinguir las filas del resultado de las examinadas por el motor.
- Alternar el orden de las versiones en cada pareja de GET. Descartar dos parejas de calentamiento. Medir con `perf_counter` y `process_time` en la misma petición. Calcular medianas de diez muestras por versión y clase, y cuatro por versión en el escenario de diez fondos. En otras tres peticiones por versión medir la mediana del pico de `tracemalloc` iniciándolo tras `gc.collect()` y deteniéndolo en cada repetición.
- El cliente autenticado de Django incluye en el tiempo de respuesta el acceso a PostgreSQL y la serialización. La CPU corresponde al proceso Python y el pico de memoria a las asignaciones rastreadas por Python. Se excluyen navegador, proxy, CPU del servidor de base de datos y memoria residente total. Estas cifras son referencias locales con datos sintéticos.

## Punto de partida para la fase 4 · carga de inversiones

Se probó en Chromium la compilación de producción con una sesión sintética y PostgreSQL desechable. Se retuvo la respuesta de `/api/importers` al abrir Fondos, Acciones y Cripto. Con las cuentas ya cargadas, ninguna vista inició el análisis de posiciones mientras el catálogo estaba pendiente. Al devolver un HTTP 503 simulado del catálogo, las tres mostraron error y ninguna solicitó las posiciones. Con el catálogo disponible las tres iniciaron el análisis. Las llamadas a proveedores externos se sustituyeron por respuestas locales de prueba.

La siguiente fase debería permitir que las tres vistas carguen sus posiciones si el catálogo tarda o falla y reservar el error para la función de importación. Verificar los tres recorridos sin duplicar solicitudes, conservando el cambio de cuenta, las preferencias y los filtros. El tiempo hasta posiciones visibles se medirá aparte del rendimiento y los gráficos.
