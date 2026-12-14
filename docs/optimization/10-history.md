# 10 · Coste de las series mensuales y de Cartera

Fase 6 en `perf/overview-query-scope` · referencia `d93f045` · [Fase 5](09-startup.md) · [Plan](04-roadmap.md)

## Objetivo

Identificar qué limita primero la apertura de Resumen y Cartera al crecer el historial. Elegir la primera intervención por su coste observado y conservar el JSON financiero, los errores y la visibilidad por espacio. Mantener el cambio acotado para que se pueda revisar y revertir por separado.

## Hipótesis y protocolo

- [Resumen](../../backend/apps/api/overview_queries.py) vuelve a recorrer precios y movimientos anteriores para calcular cada cierre mensual. Medir el tiempo de proceso al aumentar meses con el mismo número de operaciones.
- [Cartera](../../backend/apps/api/analysis_views.py) filtra movimientos y obtiene datos de mercado por cuenta. Medir cuánto crecen las sentencias SQL con más cuentas que comparten un instrumento.
- Variar también los movimientos con meses y cuentas fijos. Comparar por separado mediana, p95, CPU, memoria máxima de Python, SQL y filas. Separar las muestras instrumentadas de los tiempos de respuesta.
- Usar únicamente datos sintéticos, sin proveedores externos. Comparar las respuestas completas antes y después, introducir pruebas específicas de los casos de riesgo y solicitar revisión independiente. El tiempo de Django con APIClient excluye la red del usuario y el renderizado de Vue.

## Primera medición y decisión

Control en PostgreSQL 17 desechable con la sesión de pruebas de Django. Se conservaron los instrumentos de `traded_context`, se sustituyeron las transacciones por 600 compras en EUR de la misma acción y se activó solo Acciones en Resumen. Se distribuyeron las compras entre cuentas de nombres y UUID distintos del mismo espacio, con la misma cotización y sin proveedores externos. La primera petición contó SQL y se verificó la misma respuesta en las 11 repeticiones siguientes.

| Cuentas | Meses con compras | SQL Resumen | SQL Cartera | Mediana Resumen (ms) | Mediana Cartera (ms) |
|---:|---:|---:|---:|---:|---:|
| 1 | 12 | 41 | 43 | 63,4 | 61,8 |
| 12 | 12 | 107 | 1.088 | 126,0 | 2.067,5 |
| 1 | 120 | 41 | 43 | 143,3 | 98,5 |

En otra ejecución la mediana de Cartera con doce cuentas fue de 1.003,4 ms. La carga local varía, por lo que el criterio principal será eliminar las 1.045 sentencias adicionales en Cartera y las 66 de Resumen con los instrumentos fijos. El aumento de meses también encarece Resumen, pero la primera intervención se centra en el crecimiento por cuenta.

La primera medición apuntó a dos causas. La ordenación implícita de las cuentas puede incluir su nombre en el `DISTINCT` de identificadores de instrumento. Además, Cartera vuelve a buscar precios y desdoblamientos al valorar cada cuenta. Se decidió resolver estos datos dentro de la petición una vez por clase con operaciones, sin compartir posiciones calculadas entre cuentas.

## Protocolo de contraste en PostgreSQL

Para contrastar el resultado con la referencia se amplía la serie a 21 GET consecutivos por ruta y escenario después de la petición de recuento SQL. El p95 es la vigésima observación ordenada. Se mide el tiempo transcurrido con `perf_counter` y la CPU del proceso de Python con `process_time`. La CPU del servidor PostgreSQL queda fuera. Después de recoger la basura se ejecuta otra petición con `tracemalloc` para medir el pico de asignaciones, sin penalizar los tiempos. Se comprueba la igualdad de bytes en cada repetición y se compara la huella SHA-256 de las respuestas entre versiones.

Para reconstruir el control con [las fábricas de pruebas](../../backend/tests/conftest.py), conservar la cuenta de origen vacía y copiarla con UUID enteros desde 100 y nombres sintéticos únicos. Copiar la compra de acciones con UUID desde 1.000 y referencias externas consecutivas. Para la operación de índice `i` empezando en cero, asignar cuenta `i % cuentas` y mes `floor(i × meses / movimientos)`, contando desde el inicio de la ventana que termina en diciembre de 2026. Usar el primer día de cada mes para operación y liquidación. Conservar precio, desdoblamiento y cantidades de la fábrica. Comparar además 120 y 600 compras con una cuenta y doce meses. La versión de referencia se obtiene de `d93f045` y cada serie parte de una base de pruebas desechable.

## Resultado intermedio por cuenta

La inspección de SQL confirmó que Django añadía el nombre de la cuenta al `SELECT DISTINCT` para poder ordenar por él. Se eliminó esa ordenación únicamente al proyectar identificadores de instrumentos en [visibilidad de mercado](../../backend/apps/api/sharing.py). Las reglas de autorización y resolución de propietarios se mantienen. [Cartera](../../backend/apps/api/analysis_views.py) agrupa los movimientos una vez, prepara precios, desdoblamientos y datos de fondos por clase con operaciones y valora cada cuenta por separado.

Con `ec872b9` y doce cuentas, Cartera bajó de 1.088 a 43 sentencias y Resumen de 107 a 41. Las ocho respuestas coincidieron con la referencia en los cuatro escenarios. El caso con 120 meses mantuvo el coste de reconstruir prefijos históricos. El perfil aislado del cálculo con 15.000 operaciones sintéticas en 120 meses atribuyó aproximadamente el 98 % del tiempo de Resumen a la reconstrucción de posiciones cotizadas. Es una simulación sin ORM ni red. Su utilidad es localizar el siguiente trabajo, no predecir la latencia de una instalación.

## Segundo hallazgo al vincular proveedores

Las cuentas del control anterior tienen una etiqueta de plataforma. Al vincular un registro de proveedor, la proyección de cada transacción accede a `account.provider.name`. Con una sola cuenta y doce meses, pasar de 12 a 120 compras elevó el SQL de Resumen de 53 a 161 y el de Cartera de 55 a 163. Las pruebas con tres clases y doce cuentas por clase también reprodujeron una consulta adicional por movimiento. Se probó la precarga del proveedor en ambas lecturas, conservando el nombre canónico cuando existe y la etiqueta de la cuenta en los demás casos.

## Resultado de la fase 6

Comparación de `d93f045` con `676c697` en PostgreSQL 17. Cada celda muestra referencia → resultado. Los tiempos se expresan en milisegundos y el pico de memoria en MB decimales. Estas cuatro configuraciones usan la etiqueta de la cuenta sin proveedor vinculado.

| Ruta | Cuentas | Meses | Compras | SQL | Mediana | p95 | CPU mediana | Pico MB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Resumen | 1 | 12 | 600 | 41 → 41 | 92,62 → 85,07 | 118,54 → 121,45 | 46,75 → 47,36 | 5,72 → 5,82 |
| Cartera | 1 | 12 | 600 | 43 → 43 | 90,89 → 94,97 | 119,07 → 117,35 | 43,87 → 41,45 | 5,36 → 5,47 |
| Resumen | 12 | 12 | 600 | 107 → 41 | 226,20 → 96,43 | 272,93 → 118,65 | 89,39 → 47,82 | 5,80 → 5,83 |
| Cartera | 12 | 12 | 600 | 1088 → 43 | 2047,90 → 89,69 | 2568,45 → 115,59 | 875,21 → 41,00 | 5,35 → 5,49 |
| Resumen | 1 | 120 | 600 | 41 → 41 | 154,34 → 151,03 | 181,93 → 171,70 | 102,34 → 104,88 | 5,78 → 5,89 |
| Cartera | 1 | 120 | 600 | 43 → 43 | 109,03 → 67,33 | 131,75 → 89,53 | 44,43 → 42,93 | 5,35 → 5,46 |
| Resumen | 1 | 12 | 120 | 41 → 41 | 54,49 → 40,71 | 60,93 → 54,44 | 23,14 → 22,25 | 1,25 → 1,27 |
| Cartera | 1 | 12 | 120 | 43 → 43 | 56,70 → 46,54 | 71,79 → 61,69 | 23,66 → 24,56 | 1,13 → 1,16 |

Con doce cuentas, el ahorro de sentencias fue del 96,0 % en Cartera y del 61,7 % en Resumen. La mediana cayó un 95,6 % y un 57,4 % respectivamente. La mejora se concentra en el escenario multicuenta. Con una cuenta y doce meses, la mediana de Cartera aumentó 4,08 ms y el p95 de Resumen aumentó 2,91 ms. El pico de Python subió hasta 0,14 MB en estos controles. Los tiempos son locales, con carga variable y sin alternar versiones. Los recuentos SQL son el indicador principal de regresión.

Con un proveedor vinculado se precargan los proveedores de las cuentas visibles en una consulta por clase que los necesite. El nombre canónico conserva prioridad sobre la etiqueta. Se repitió la medición contra la referencia original, que también leía el proveedor al mostrar la cuenta en Cartera. Por eso hay una sentencia más que en el control intermedio de Cartera.

| Ruta | Compras | SQL | Mediana (ms) | p95 (ms) | CPU mediana (ms) | Pico MB |
|---|---:|---:|---:|---:|---:|---:|
| Resumen | 12 | 53 → 42 | 44,11 → 33,59 | 53,09 → 35,91 | 17,00 → 17,95 | 0,26 → 0,26 |
| Resumen | 120 | 161 → 42 | 63,33 → 51,47 | 68,25 → 60,21 | 39,57 → 22,21 | 1,34 → 1,27 |
| Cartera | 12 | 56 → 44 | 52,72 → 36,32 | 57,98 → 40,89 | 17,99 → 19,29 | 0,26 → 0,26 |
| Cartera | 120 | 164 → 44 | 68,25 → 56,78 | 72,18 → 79,70 | 41,79 → 23,78 | 1,25 → 1,17 |

El p95 de Cartera con 120 compras y proveedor aumentó 7,52 ms mientras bajaron su mediana y CPU. Las doce combinaciones de ruta y escenario conservaron el tamaño y los primeros doce dígitos hexadecimales de SHA-256. Dentro de cada serie se verificó igualdad byte a byte.

## Reproducción y pruebas

La [sonda de historial](../../backend/tests/measure_history.py) reutiliza las fábricas del proyecto y se ejecuta explícitamente. Por defecto usa la configuración de pruebas SQLite en memoria. Para comparar con estas cifras, usar la configuración de pruebas de PostgreSQL con una base desechable y el mismo motor en ambas revisiones. Para medir la referencia, copiar únicamente la sonda al código de `d93f045`. Los dos escenarios con proveedor usan 12 y 120 compras. El nombre del proveedor sintético afecta a la huella de Cartera y debe mantenerse igual en ambos lados.

```sh
.venv/bin/pytest -q -s backend/tests/measure_history.py
.venv/bin/pytest -q backend/tests/test_portfolio_query_cost.py backend/tests/test_provider_query_cost.py
```

La sonda permite acortar la ejecución con `MEASURE_HISTORY_RUNS=2` para comprobar respuestas y recuentos. Reservar las 21 repeticiones para comparar tiempos. Los tests automáticos comprueban crecimiento SQL, valoración individual de 36 cuentas en tres clases, ajustes manuales, desdoblamientos, divisas y precedencia del proveedor. Las revisiones independientes confirmaron el aislamiento de espacios y detectaron la lectura repetida del proveedor, corregida en la segunda intervención. Se mantienen los filtros de visibilidad y las posiciones se calculan por cuenta.

Las 84 pruebas focalizadas y las 24 unitarias de Python pasaron. En PostgreSQL pasaron 337 pruebas de backend y falló la [comprobación de las claves de cuentas de demostración](../../backend/tests/test_demo_seed.py#L49). El mismo fallo se reprodujo al ejecutar la versión de referencia. Se verificaron también los seis escenarios de la sonda en ambas revisiones, el formato, Ruff y los tipos de los siete archivos Python afectados.

## Fase 7 propuesta · reconstrucción mensual de Resumen

Con las mismas 600 compras, el cálculo de posiciones de Resumen recibe 3.900 filas acumuladas en 12 meses y 36.300 en 120. Cartera recibe 600 en ambos casos. Estas cifras cuentan las entradas repetidas al cálculo, no filas SQL. La fase 6 mantiene intactas esas operaciones. La siguiente intervención debe reducir el trabajo por mes y medir CPU y filas procesadas con esa misma sonda.

Empezar por arrastrar el último precio válido y agrupar aportaciones por mes. Antes de cambiar la acumulación de posiciones, comparar contra el cálculo vigente en liquidaciones de fondos, ventas y reaperturas, operaciones del mismo día, desdoblamientos sucesivos, redondeo, divisas incompletas y meses sin cotización. Las cuentas archivadas que se proyectan y luego se descartan en Cartera quedan como oportunidad separada.
