# 11 · Reconstrucción mensual de Resumen

Fase 7 en `perf/overview-query-scope` · referencia `91ef61d` · [Fase 6](10-history.md) · [Plan](04-roadmap.md)

## Objetivo y límites

Evitar que cada cierre vuelva a procesar todas las compras y ventas anteriores. El indicador principal es el número de movimientos que entran al cálculo de posiciones. Con 600 operaciones sin desdoblamientos, el objetivo es procesar 600, tanto si se reparten en doce meses como si se reparten en 120. Los meses observados, las aportaciones, los importes, el orden de las operaciones y la visibilidad por espacio deben coincidir con la referencia.

- Conservar el último precio válido y agrupar aportaciones por mes efectivo, excluyendo las bonificaciones de las aportaciones como hasta ahora.
- Para acciones y cripto, compartir la regla de coste proporcional entre la valoración puntual y la histórica. El estado se limita a la petición. Una posición negativa intermedia no debe perderse al mostrar un cierre.
- Los desdoblamientos ajustan compras y ventas anteriores a su fecha. Para conservar los redondeos, recalcular el instrumento afectado desde sus operaciones originales cuando haga falta. Un desdoblamiento por sí solo no añade un mes al resultado.
- Los fondos se rigen por la liquidación y su propio coste medio. Conservar su calculadora y el orden de suma original, incluso cuando las fechas de liquidación cambian el orden de las operaciones.

## Medición inicial

Se ejecutó la [sonda de la fase 6](../../backend/tests/measure_history.py) sobre PostgreSQL 17 desechable. Cada caso usa una petición instrumentada, 21 GET consecutivos y otra petición para el pico de memoria de Python. El p95 corresponde a la vigésima observación ordenada. Se comparan CPU, tiempo de respuesta, SQL, filas, tamaño y huella del JSON en las mismas condiciones. Cartera sirve de control porque consume el mismo cálculo de posiciones.

Con 600 compras y una cuenta, Resumen procesó 3.900 filas en doce meses y 36.300 en 120. En la serie larga se midieron 145,99 ms de mediana, 166,59 ms de p95, 98,74 ms de CPU, 5,89 MB de pico y 41 sentencias SQL. La fábrica incluye un desdoblamiento 2:1 el 1 de enero de 2025. Se comprobará también la serie larga sin él.

## Registro de cambios y controles

1. El control de 120 meses sin desdoblamientos también procesó 36.300 filas en Resumen. Registró 147,22 ms de mediana, 166,59 ms de p95, 94,41 ms de CPU, 5,86 MB de pico y 40 sentencias SQL. Se distingue del caso con ajuste porque una consulta de identificadores depende de que existan desdoblamientos.
2. En `1142059` se extrajo [PositionAccumulator](../../finanzr/domain/positions.py). La función de valoración puntual utiliza el mismo acumulador que el recorrido mensual. Los límites a cero se aplican al leer el resultado, sin alterar el estado que recibe la operación siguiente.
3. Para contrastar la paridad se preparó un control temporal con dos instrumentos por clase, 38 operaciones por instrumento y semilla reproducible. Incluye fechas coincidentes, ventas, traspasos de fondos, liquidaciones de hasta 64 días, bonificaciones, correcciones manuales y desdoblamientos sucesivos con ratios fraccionarios. Se comparan tanto los valores sin redondear de cada serie como los bytes del JSON devuelto por la API.
4. El control complementario de CPU aísla una clase cada vez. Utiliza 2.400 movimientos en 120 meses de enero de 2017 a diciembre de 2026. A partir de las compras de `traded_context`, se colocan veinte operaciones por mes en días consecutivos, cada quinta operación es una venta y en fondos se liquida dos días después. Se repiten once lecturas por caso y se comprueba la huella SHA-256 completa de la respuesta.

## Comprobación del contador

La sonda anterior contaba entradas al cálculo de posiciones. La nueva cuenta aplicaciones reales de una operación al estado de la posición. Para comprobar que son comparables, se ejecutó el recorrido anterior con el acumulador ya extraído, antes de optimizar los cierres. En los siete escenarios y ambas rutas coincidieron los recuentos de filas, SQL, bytes y huellas con el método anterior. En PostgreSQL las dos pruebas de coste fallaron en esa versión intermedia. Detectaron 36.300 aplicaciones en lugar de 600 sin ajustes y 15 en lugar de 5 para un segundo instrumento sin desdoblamientos.

La serie adicional para aislar la variabilidad local alterna el orden de las dos versiones en una misma base de pruebas. Tras calentar ambas rutas de cálculo, se toman 21 parejas por escenario. Se compara el cuerpo completo de cada respuesta con el primero. El tiempo de APIClient incluye Django y la conexión local a PostgreSQL, sin navegador ni red exterior.

## Primer recorrido incremental

La API prepara los movimientos y sus aportaciones por mes en una sola pasada. La nueva función de dominio recibe los datos ya filtrados y convertidos a la divisa del espacio. El estado de cada instrumento empieza vacío en cada lectura. Al llegar un nuevo ajuste de acciones se parte de las operaciones originales del instrumento, respetando el orden de los ajustes que emplea la calculadora puntual.

En la primera implementación, 30 historiales sintéticos de seis instrumentos coincidieron con la versión anterior en las tres series internas y en la respuesta HTTP completa. Otro control de dominio con cien semillas, tres clases y ocho cortes por combinación dio 2.400 valoraciones idénticas. La comprobación de PostgreSQL con 2.400 movimientos por clase conservó las tres huellas completas. Se repetirán estos controles tras simplificar el recorrido.

Se eliminó una rama de compatibilidad que repetía la lógica anterior si se sustituía la calculadora en pruebas. La prueba de proyección debe observar la interfaz real del dominio. Así las pruebas y la aplicación ejecutan el mismo recorrido.

## Resultado intermedio y criterio de simplificación

En `f96bbbc`, la mediana de la serie por parejas con 600 movimientos y 120 meses bajó de 155,36 a 89,06 ms con ajuste y de 141,54 a 88,41 ms sin él. Diez de los historiales mixtos también se probaron en PostgreSQL con igualdad exacta frente a la referencia. Para evitar mantener cursores paralelos, se evaluará agrupar directamente por mes. Solo se conservará la simplificación si mantiene los mismos importes y el trabajo lineal en ausencia de ajustes.

## Cómo repetir la sonda

Ejecutar en cada revisión desde la raíz con las dependencias de desarrollo instaladas. Por defecto pytest utiliza SQLite en memoria. Para comparar con este informe, usar la configuración de pruebas con PostgreSQL 17 desechable y mantenerla idéntica en ambas versiones.

```sh
.venv/bin/pytest -q -s backend/tests/measure_history.py
.venv/bin/pytest -q backend/tests/test_monthly_history_cost.py backend/tests/test_monthly_traded_history.py
```

El segundo comando corresponde a la fase 7. Para reproducir el control sin ajustes en la revisión anterior, eliminar los desdoblamientos de la base de pruebas tras sembrar el escenario de 120 meses. La opción `MEASURE_HISTORY_RUNS=1` permite comprobar recuentos sin una serie de tiempos. Las pruebas automáticas aplican límites al número de movimientos procesados y verifican los cierres sin imponer tiempos dependientes de la máquina.

## Resultado de la fase 7

La [valoración mensual](../../finanzr/domain/traded_history.py) agrupa compras, ventas y ajustes por el primer cierre observado al que pertenecen. Aplica las operaciones del mes en orden cronológico estable. Cuando hay un desdoblamiento, recalcula únicamente el activo afectado, con las filas y el orden de ajustes originales. Los fondos conservan la calculadora de coste medio y reutilizan el último resultado cuando no cambian precios ni movimientos.

Se detectó una diferencia de precisión al simplificar la suma de las posiciones. En Python 3.12, sumar mediante `sum()` puede dar un resultado distinto de la suma secuencial original. Por ejemplo, 0,01 + 0,02 + 0,005 puede redondearse a 0,03 o a 0,04 según el método. Se mantuvo la suma secuencial. Las pruebas de dominio fijan el resultado exacto en las tres clases, así como la diferencia entre un precio cero y la ausencia de precio.

### Medición por parejas en PostgreSQL

Una cuenta, 600 compras, 21 parejas por escenario. La referencia es `91ef61d` y la comparación usa el recorrido simplificado de `eb2bd83`. El ajuste de la fábrica es anterior a todas las compras en el caso de doce meses. La columna de ahorro se refiere a la mediana. Todas las respuestas de cada pareja coincidieron byte a byte.

| Meses | Ajuste incluido | Mediana (ms) | p95 (ms) | CPU mediana (ms) | Ahorro |
|---:|---|---:|---:|---:|---:|
| 12 | Sí | 70,02 → 58,71 | 94,65 → 87,09 | 46,54 → 40,67 | 16,2 % |
| 120 | Sí | 134,25 → 69,55 | 169,25 → 94,28 | 105,70 → 41,91 | 48,2 % |
| 120 | No | 142,97 → 93,13 | 173,35 → 105,27 | 97,13 → 41,46 | 34,9 % |

Con 120 meses, la CPU de la versión optimizada se situó alrededor de 42 ms en ambos escenarios. La latencia local varió entre series. No se debe deducir que añadir un desdoblamiento acelere el cálculo. El recuento de operaciones permite distinguir el trabajo adicional de la variabilidad del entorno.

### Comparación por clase de activo

2.400 movimientos en 120 meses, once lecturas por versión y clase. La última columna mide el ahorro de CPU. Los recuentos SQL y las huellas SHA-256 completas se conservaron.

| Clase | SQL | Mediana (ms) | CPU mediana (ms) | Ahorro CPU |
|---|---:|---:|---:|---:|
| Fondos | 33 | 377,07 → 281,15 | 315,03 → 220,83 | 29,9 % |
| Acciones | 41 | 442,21 → 206,37 | 365,01 → 139,66 | 61,7 % |
| Cripto | 33 | 376,56 → 187,05 | 321,88 → 133,59 | 58,5 % |

### Sonda completa de la versión final

Resultados de `beca62f` contra `91ef61d`. En esta serie cada versión se ejecuta por separado. P indica proveedor vinculado y D indica que la fábrica conserva el desdoblamiento. El valor 1 significa sí. La columna SQL es igual en ambas revisiones. La memoria se expresa en MB decimales y los tiempos en ms.

| Cuentas | Meses | Compras | P | D | SQL | Operaciones procesadas | Mediana | p95 | CPU mediana | Pico MB |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 12 | 600 | 0 | 1 | 41 | 3900 → 600 | 100,68 → 90,38 | 119,35 → 113,80 | 49,44 → 43,98 | 5,83 → 5,56 |
| 12 | 12 | 600 | 0 | 1 | 41 | 3900 → 600 | 101,75 → 97,36 | 119,20 → 121,65 | 49,27 → 45,46 | 5,83 → 5,55 |
| 1 | 120 | 600 | 0 | 1 | 41 | 36300 → 1080 | 145,99 → 86,20 | 166,59 → 105,61 | 98,74 → 45,09 | 5,89 → 5,81 |
| 1 | 12 | 120 | 0 | 1 | 41 | 780 → 120 | 48,97 → 49,88 | 65,36 → 68,76 | 24,79 → 25,28 | 1,26 → 1,22 |
| 1 | 12 | 12 | 1 | 1 | 42 | 78 → 12 | 54,33 → 68,30 | 70,81 → 80,20 | 24,42 → 35,92 | 0,26 → 0,26 |
| 1 | 12 | 120 | 1 | 1 | 42 | 780 → 120 | 68,76 → 68,95 | 75,38 → 76,28 | 34,09 → 32,82 | 1,27 → 1,23 |
| 1 | 120 | 600 | 0 | 0 | 40 | 36300 → 600 | 147,22 → 86,17 | 166,59 → 112,78 | 94,41 → 44,13 | 5,86 → 5,56 |

Se cumple el objetivo de una aplicación por compra sin ajustes. De las 36.300 aplicaciones anteriores quedan 600 sin desdoblamiento (−98,3 %) y 1.080 con él (−97,0 %). Las 480 aplicaciones adicionales corresponden a las compras de los 96 meses anteriores al ajuste. Los demás activos no se vuelven a procesar. En las catorce respuestas de Resumen y Cartera se mantuvieron SQL, tamaño y prefijo de doce caracteres hexadecimales de SHA-256. En Cartera se mantuvo el número de operaciones procesadas.

Con doce cuentas, el p95 de la sonda subió 2,45 ms aunque la mediana mejoró. Al alternar versiones, la mediana pasó de 97,63 a 91,45 ms y el p95 de 120,69 a 115,02 ms. El coste fijo del ORM y la variabilidad local pesan más en historiales cortos. La serie separada de doce compras con proveedor aumentó de 54,33 a 68,30 ms.

En las 21 parejas adicionales de doce compras con proveedor, la mediana apenas varió (60,38 → 59,76 ms) y el p95 empeoró (73,70 → 97,73 ms). Con 120 compras, las medianas de las parejas fueron 66,89 → 64,72 ms con proveedor y 65,42 → 61,48 ms sin él. Los resultados justifican el cambio por el ahorro en historiales largos. No acreditan una mejora general de latencia en historiales cortos.

## Validación y siguiente fase

La revisión independiente final no encontró bloqueos. Se repitieron las 2.400 valoraciones mensuales, 500 comparaciones de posiciones puntuales y 30 historiales mixtos sin diferencias. Pasaron 26 pruebas unitarias, Ruff, formato y el análisis de tipos de los módulos afectados. PostgreSQL registró 342 pruebas de backend superadas y el [fallo previo de datos de demostración](../../backend/tests/test_demo_seed.py#L49), reproducido en la referencia. Las pruebas nuevas preparan las preferencias directamente para no consumir la cuota compartida de escrituras de sesión.

**Fase 8 propuesta · coste medio de fondos.** En el control de 2.400 movimientos, los fondos consumen 220,83 ms de CPU frente a 139,66 ms en acciones y 133,59 ms en cripto. Antes de sustituir la reconstrucción de fondos, medir por separado la selección de movimientos y la valoración por ISIN. Explorar la reutilización del coste de los fondos sin movimientos nuevos, con controles de liquidación fuera de orden, traspasos, reaperturas, umbral de participaciones y orden de suma. Mantener la calculadora vigente como referencia hasta demostrar paridad.
