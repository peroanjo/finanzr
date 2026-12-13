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

3. [El lector](../../backend/apps/api/market_queries.py) ahora parte de los identificadores de instrumentos visibles, elimina duplicados antes de buscar el último precio y selecciona su clave primaria mediante una subconsulta limitada a una fila. La consulta exterior carga únicamente las cotizaciones seleccionadas y conserva el orden por instrumento. Las correcciones de cada espacio siguen pasando por el lector de permisos existente.

## Protocolo de comparación

- Usar una instancia desechable de PostgreSQL 17 y la fixture [api_context](../../backend/tests/conftest.py). Replicar hacia atrás los cierres en EUR de un fondo, una acción y una criptomoneda a intervalos diarios. Sumar al cierre el número de días de antigüedad para comprobar que se elige el más reciente y no el máximo. Usar series de 1, 30 y 730 días. En el caso ampliado añadir nueve fondos visibles mediante `WorkspaceInstrument` con identificadores sintéticos y 730 cierres por fondo.
- Obtener la implementación inicial mediante `git show 1a7eca7:backend/apps/api/market_queries.py`. En el proceso de prueba alternar esa función y la nueva sustituyendo únicamente `market_queries._selected_market_prices`. Ambas consultan las mismas filas y UUID. Comparar el JSON completo y en orden de cada ruta del escenario.
- Tras `ANALYZE` sobre la tabla de precios, contar sentencias con `connection.execute_wrapper` y objetos de proveedor con la señal `post_init` de `MarketPrice`, conectada solo durante el GET. Ejecutar por separado `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` con el SQL y los parámetros de la consulta de proveedor. Distinguir las filas del resultado de las examinadas por el motor.
- Alternar el orden de las versiones en cada pareja de GET. Descartar dos parejas de calentamiento. Medir con `perf_counter` y `process_time` en la misma petición. Calcular medianas de diez muestras por versión y clase, y cuatro por versión en el escenario de diez fondos. En otras tres peticiones por versión medir la mediana del pico de `tracemalloc` iniciándolo tras `gc.collect()` y deteniéndolo en cada repetición.
- El cliente autenticado de Django incluye en el tiempo de respuesta el acceso a PostgreSQL y la serialización. La CPU corresponde al proceso Python y el pico de memoria a las asignaciones rastreadas por Python. Se excluyen navegador, proxy, CPU del servidor de base de datos y memoria residente total. Estas cifras son referencias locales con datos sintéticos.

## Resultados por GET de precios

Cada celda muestra la mediana anterior y la nueva. La columna de objetos cuenta instancias de proveedor creadas por el ORM. La memoria se expresa en KiB.

| Clase | Días | Objetos | Latencia (ms) | CPU Python (ms) | Pico Python (KiB) |
|---|---:|---:|---:|---:|---:|
| Fondo | 1 | 1 → 1 | 22,88 → 24,05 | 9,00 → 8,99 | 160 → 197 |
| Acción | 1 | 1 → 1 | 19,35 → 20,10 | 9,90 → 10,34 | 161 → 196 |
| Cripto | 1 | 1 → 1 | 40,18 → 40,07 | 17,92 → 19,54 | 161 → 196 |
| Fondo | 30 | 30 → 1 | 33,50 → 32,74 | 13,53 → 12,95 | 288 → 196 |
| Acción | 30 | 30 → 1 | 35,13 → 30,93 | 15,79 → 13,95 | 279 → 196 |
| Cripto | 30 | 30 → 1 | 27,11 → 25,20 | 17,61 → 15,79 | 279 → 196 |
| Fondo | 730 | 730 → 1 | 47,85 → 29,40 | 28,16 → 11,06 | 3.394 → 197 |
| Acción | 730 | 730 → 1 | 50,12 → 22,94 | 28,37 → 11,33 | 3.167 → 198 |
| Cripto | 730 | 730 → 1 | 45,88 → 19,66 | 27,14 → 10,29 | 3.170 → 197 |
| Diez fondos | 730 | 7.300 → 10 | 298,85 → 73,15 | 250,08 → 26,90 | 30.577 → 241 |

Los GET mantuvieron las 23 sentencias con un instrumento de la clase solicitada y las 50 con diez fondos. La reducción se concentra en el volumen de filas y su transformación en objetos. Con un solo cierre el pico aumentó entre 35 y 37 KiB y la latencia de fondos y acciones subió aproximadamente un milisegundo. Con 30 cierres ya se redujo la memoria en las tres clases. La variabilidad de la máquina limita la precisión de las diferencias pequeñas.

Se compararon 28 pares de respuestas completas con los mismos registros. Los tres escenarios de una serie por clase cubrieron precios y análisis de las tres clases, análisis de cartera y exportación. El escenario ampliado cubrió precios y análisis de fondos, análisis de cartera y exportación. No hubo diferencias en contenido ni en orden.

### Repetición con diez fondos

Para comprobar la primera serie corta de diez fondos se repitió el escenario con veinte parejas medidas tras dos de calentamiento y tres peticiones independientes por versión para memoria. La mediana de la petición pasó de 301,63 a 53,41 ms (−82,3 %), el tiempo de CPU de Python de 241,40 a 23,91 ms (−90,1 %) y el pico de asignaciones de 30.406 a 242 KiB (−99,2 %). El número de objetos volvió a pasar de 7.300 a 10 (−99,86 %). Son mediciones del GET de precios de fondos. El tiempo total de apertura de la pantalla depende también de las demás rutas.

## Planes SQL y límites

PostgreSQL usó el índice existente de instrumento y fecha descendente y recuperó el precio elegido por clave primaria. En la consulta de proveedor de diez fondos, la raíz del plan pasó de 7.300 a 10 filas y los aciertos de bloques compartidos de 197 a 182 en la primera ejecución instrumentada. La selección por hora de cotización y luego hora de creación mantiene la regla anterior. Un empate exacto en ambas marcas entre dos fuentes continúa sin un tercer criterio. Una corrección manual gana en igualdad de marca temporal, incluso si es el único precio disponible para ese instrumento.

Como control se añadieron cien movimientos de un mismo fondo. La subconsulta de precio se ejecutó dos veces en el plan observado, sin multiplicarse por los movimientos. Al añadir 730 precios diarios más recientes que el último SPOT, cada recorrido del índice descartó 730 filas antes de encontrar el precio válido. El resultado fue correcto y se materializó una única instancia, pero los aciertos de bloques del plan aumentaron de 242 a 259 frente a la referencia en ese escenario mixto. No se añadió un índice parcial sin evidencia de que esa distribución predomine en el uso real. No hay migraciones ni cambios de contrato.

## Revisión independiente

La revisión de `9d533d9` no encontró bloqueos. Confirmó la visibilidad por espacio, el orden, la prioridad de correcciones y la compatibilidad con los dos motores. Identificó como límites el empate exacto y los históricos mixtos descritos arriba. Se amplió [la prueba de cotizaciones compartidas](../../backend/tests/test_shared_workspaces.py) con dos días de precios y tipos de cambio. El cierre antiguo es mayor que el reciente. La comprobación vincula el importe convertido a cada UUID de instrumento para detectar también un cruce de tipos entre propietarios.

## Cierre de la fase 3

Se cumplió el objetivo de cargar como máximo una cotización de proveedor por instrumento visible con SPOT. Los 28 pares de respuestas coincidieron y el número de consultas se mantuvo estable. La mejora medida afecta a precios actuales y a los consumidores de ese lector. El cálculo histórico del Resumen sigue usando su propia serie.

Las [siete pruebas HTTP](../../backend/tests/test_latest_market_prices.py) pasaron con el lector nuevo. Al sustituir únicamente el selector por el de `1a7eca7`, las seis pruebas de precios y análisis detectaron la creación de objetos sobrantes. El caso sin cotizaciones SPOT pasó con ambas versiones. Las pruebas cubren visibilidad, orden, fechas, correcciones manuales y conversión con tipos locales.

En PostgreSQL 17 pasaron 334 pruebas de backend y en SQLite pasaron 332 con dos omitidas. En ambos motores persistió el mismo fallo previo en [la prueba de datos de demostración](../../backend/tests/test_demo_seed.py#L49), que comprueba las claves de las cuentas de inversión. Pasaron también las 24 pruebas de dominio y las 322 de frontend, la compilación de producción, Ruff y la comprobación de tipos de los tres archivos Python modificados.

## Punto de partida para la fase 4 · carga de inversiones

Se probó en Chromium la compilación de producción con una sesión sintética y PostgreSQL desechable. Se retuvo la respuesta de `/api/importers` al abrir Fondos, Acciones y Cripto. Con las cuentas ya cargadas, ninguna vista inició el análisis de posiciones mientras el catálogo estaba pendiente. Al devolver un HTTP 503 simulado del catálogo, las tres mostraron error y ninguna solicitó las posiciones. Con el catálogo disponible las tres iniciaron el análisis. Las llamadas a proveedores externos se sustituyeron por respuestas locales de prueba.

La siguiente fase debería permitir que las tres vistas carguen sus posiciones si el catálogo tarda o falla y reservar el error para la función de importación. Verificar los tres recorridos sin duplicar solicitudes, conservando el cambio de cuenta, las preferencias y los filtros. El tiempo hasta posiciones visibles se medirá aparte del rendimiento y los gráficos.
