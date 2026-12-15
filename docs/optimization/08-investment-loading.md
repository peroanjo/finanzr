# 08 · Carga independiente de posiciones e importadores

Fase 4 en `perf/overview-query-scope` · referencia `63c741c` · [Fase 3](07-latest-prices.md) · [Plan](04-roadmap.md)

## Objetivo y criterios de aceptación

En Fondos, Acciones y Cripto, validar la cuenta antes de pedir el análisis. Permitir que las posiciones se muestren mientras se descarga el catálogo de importadores. Si falla el catálogo, limitar el aviso y el reintento a la importación.

- Pasar de cero a tres vistas con posiciones visibles antes de liberar el catálogo lento y de cero a tres con un HTTP 503 en esa ruta.
- Mantener una sola petición de análisis y una de catálogo por apertura. Recuperar el catálogo sin volver a cargar la cartera.
- Conservar importes, selección, filtros y preferencias. Impedir que respuestas tardías cambien de cuenta o repongan datos descartados al salir de la vista.
- Medir por separado la apertura sin retraso añadido. Mantener el tratamiento de los fallos de cuentas y análisis.

## Referencia y protocolo

En la referencia, las tres vistas esperan conjuntamente las cuentas y `/api/importers` antes de iniciar la segunda tanda de solicitudes. En la primera comprobación con 800 ms añadidos al catálogo, la primera posición apareció a los 945 ms en Fondos, 950 ms en Acciones y 910 ms en Cripto. Con un 503 en el catálogo, ninguna vista llegó a solicitar el análisis.

Se usan compilaciones de producción de Vite en Chromium, la misma sesión sintética por pareja de aperturas, PostgreSQL 17 desechable y la [fixture api_context](../../backend/tests/conftest.py) con 30 cierres por instrumento. Se abre cada ruta directamente en español. Se interceptan las solicitudes de rendimiento y gráficos con un fallo local para excluir proveedores externos. La API de posiciones sigue utilizando Django y PostgreSQL.

Se mide desde el inicio de la navegación hasta el primer fotograma en el que una fila de la tabla de posiciones tiene altura positiva y contiene el nombre del instrumento sintético. Se registran las solicitudes, el texto de la fila y el instante de entrega del catálogo a la aplicación. Se comparan el catálogo normal, la respuesta real retenida 800 ms y un 503 simulado. Una fila ausente se contabiliza como fallo de disponibilidad. Los tiempos locales sirven para comparar versiones en estas condiciones y no estiman la latencia en producción.

## Comprobaciones durante la implementación

Las 18 pruebas nuevas se ejecutaron primero con el código de referencia. Fallaron 15, cinco por vista. Además del bloqueo, al resolver el catálogo después de salir de la vista, el lector anterior iniciaba cinco solicitudes adicionales en Fondos y Cripto y seis en Acciones. El rechazo tardío tras salir ya se gestionaba sin solicitudes adicionales.

En la primera integración se comprobó también el reintento en Chromium. Con el catálogo pendiente se eligió una cuenta con importador, se esperó la solicitud de rendimiento de esa cuenta y se devolvió un 503 al catálogo. Tras pulsar «Reintentar» se recuperó «Importar extracto» en las tres vistas. La única solicitud adicional fue `/api/importers`. Se conservaron la cuenta seleccionada, su identificador en la URL y el contenido de la fila. Esperar al rendimiento permite distinguir las solicitudes propias del cambio de cuenta de las del reintento.

También se abrió «Gestionar cuenta» antes de entregar el catálogo. En las tres vistas el selector conservó el importador configurado durante la espera, tras el fallo y después de reintentar desde el diálogo. Al recuperarse había una sola opción para ese identificador. Se probó sin guardar cambios en la cuenta.

## Alcance de la integración

El catálogo pertenece a la vista montada. Cambiar de cuenta usa el mismo catálogo y recalcula el importador compatible. Al salir se descartan respuestas tardías. Las posiciones mantienen la validación previa de cuentas. Se conserva el orden de las solicitudes de rendimiento y detalle de cada vista para aislar el efecto de separar el catálogo. Paralelizar consultas a proveedores requiere medir antes su concurrencia.

## Revisión independiente y casos límite

La revisión no encontró bloqueos para mostrar posiciones. Sí señaló dos interacciones que se reprodujeron por separado.

- En la primera implementación, al editar con el catálogo caído, elegir «Sin importador» eliminaba la opción original de la lista en las tres vistas. Se necesita conservar la opción de la cuenta guardada mientras se edita, aunque cambie la selección provisional.
- En la referencia `63c741c`, al guardar un activo en Acciones o Cripto se podía solicitar su gráfico después de cambiar de cuenta. Para reproducirlo, se retuvo el rendimiento de la recarga posterior al guardado, se seleccionó otra cuenta y se liberó la respuesta anterior. En cada vista apareció una petición de gráfico del activo anterior. La recarga vigente debe tener la última palabra.

Ambos casos se corrigieron en `7b88a21`. El selector conserva la opción del importador guardado mientras se edita, aunque cambie la elección provisional o falle el catálogo. Acciones y Cripto descartan la petición de gráfico si otra recarga ha tomado el relevo. Las cinco pruebas nuevas fallaron antes de las correcciones y pasan después. La lógica común quedó en [useImporterCatalog.ts](../../frontend/src/composables/useImporterCatalog.ts), [ImporterCatalogStatus.vue](../../frontend/src/components/investments/ImporterCatalogStatus.vue) y una [batería de pruebas compartida](../../frontend/src/test/importerCatalogResilience.ts) que ejecutan las tres vistas.

## Resultados en Chromium

Compilación de producción de `7b88a21` frente a `63c741c`. Cada celda muestra la mediana anterior y la nueva desde el inicio de la navegación hasta la primera fila visible. Se descarta la primera apertura de cada serie como calentamiento.

| Vista | Catálogo +800 ms (6 + 6) | Catálogo 503 | Sin retraso (20 + 20) |
|---|---:|---:|---:|
| Fondos | 943,5 → 130,5 ms (−86,2 %) | sin posiciones → 118 ms | 112,0 → 112,0 ms |
| Acciones | 967,0 → 136,5 ms (−85,9 %) | sin posiciones → 129 ms | 126,0 → 128,0 ms |
| Cripto | 936,0 → 126,0 ms (−86,5 %) | sin posiciones → 113 ms | 112,0 → 111,5 ms |

| KPI | Referencia | Fase 4 | Objetivo |
|---|---:|---:|---:|
| Vistas con posiciones antes de recibir el catálogo lento | 0/3 | **3/3** | 3/3 |
| Aperturas con la fila visible antes de entregar el catálogo | 0/21 | **21/21** | — |
| Vistas con posiciones si el catálogo devuelve 503 | 0/3 | **3/3** | 3/3 |
| Solicitudes por apertura (Fondos/Acciones/Cripto) | 8/9/8 | **8/9/8** (mismo conjunto) | Sin duplicados |
| Solicitudes por apertura con catálogo 503 | 3 (sin análisis) | **8/9/8** | Análisis solicitado |
| Solicitudes al salir antes del catálogo | 5–6 | **0** | 0 |
| Solicitudes al reintentar el catálogo | — | **1** (`/api/importers`) | Solo catálogo |

Sin retraso añadido no hay diferencia apreciable. Los tiempos se agrupan en fotogramas de unos 16,7 ms, por lo que los 2 ms de Acciones están por debajo de la resolución de la medida. En la primera serie sin retraso, con otras pruebas en paralelo, Fondos mostró 9,5 ms más. La repetición aislada con 20 parejas alternadas por vista no lo confirmó. El contenido de la fila y el conjunto de solicitudes coincidieron en las 126 aperturas de esa serie y en las 90 de la serie con catálogo lento y fallido.

## Validación

| Comprobación | Resultado |
|---|---:|
| Vitest | 345/345 (322 en la fase 3) |
| `vue-tsc`, ESLint y Prettier | Correctos |
| Compilación de producción | Correcta |
| Chromium: reintento y diálogo de cuenta en las tres vistas | 9/9 |
| Backend y dominio | Sin cambios en esta fase |

Los fragmentos de las vistas pesan 58,6 kB en Fondos, 41,5 kB en Acciones y 43,5 kB en Cripto sin comprimir. No hay migraciones ni cambios de API.

## Revisión final

Una revisión independiente de `7b88a21` concluyó sin hallazgos. Confirmó la conservación del importador guardado durante la edición, el descarte de recargas superadas tras guardar un activo, una sola petición de catálogo por vista montada, la ausencia de escrituras tras desmontar y el reinicio del estado al cambiar de espacio. También comprobó los textos en español e inglés, los roles accesibles del aviso y el reintento, y la devolución del foco al selector.

## Cierre de la fase 4

Se cumplieron los tres criterios de aceptación. Las tres vistas muestran posiciones sin esperar al catálogo y mantienen el análisis si este falla. El reintento afecta solo a la importación. La mejora es perceptible cuando el catálogo es lento o falla. Con un catálogo rápido el tiempo de apertura no cambia, porque el cuello de botella era la dependencia y no el trabajo de las vistas. Además se corrigió un problema previo de gráficos solicitados tras cambiar de cuenta.

Persisten fuera de alcance el fallo previo de la prueba de datos demo y la carga secuencial de rendimiento y detalle en Acciones y Cripto. Paralelizarla requiere medir antes la concurrencia contra proveedores.

## Punto de partida para la fase 5 · peso del arranque

En la compilación de `7b88a21`, `index.html` carga de entrada 160,8 kB de aplicación y 132,3 kB del fragmento `vue-i18n`, 293,1 kB de JavaScript sin comprimir y 93,5 kB con gzip. A esto se suman 53,3 kB de CSS. Los catálogos de español e inglés de todas las vistas viajan en el fragmento de entrada, aunque solo se usa un idioma. El fragmento de gráficos ocupa 190,4 kB y se comparte con varias vistas.

| KPI propuesto | Referencia | Objetivo inicial |
|---|---:|---:|
| JavaScript de entrada (gzip) | 93,5 kB | −20 % o más |
| Catálogos de idioma no usados en la entrada | 1 | 0 |
| Claves sin traducir en ambos idiomas | 0 | 0 |
| Tiempo hasta la primera pantalla útil en Chromium | Por medir | Sin empeorar |

La fase 5 medirá antes qué carga cada ruta en frío y en caliente en ambos idiomas, y después evaluará cargar bajo demanda el idioma inactivo, los mensajes por vista, la versión de `vue-i18n` sin compilador y los gráficos.
