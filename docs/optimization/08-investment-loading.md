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
