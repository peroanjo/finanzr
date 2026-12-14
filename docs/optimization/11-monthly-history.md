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
