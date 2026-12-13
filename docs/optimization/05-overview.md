# 05 · Optimización del Resumen

Rama de trabajo `perf/overview-query-scope` · referencia `f96bb4c` · [Auditoría](01-baseline.md) · [Plan](04-roadmap.md)

## Objetivo y límites

Reducir el trabajo de base de datos al abrir Resumen sin modificar el patrimonio calculado, el histórico, las preferencias ni la visibilidad de los recursos. Conservar los dos contratos públicos y el tratamiento independiente de los proyectos inmobiliarios. Esta fase se centra en el coste por cotización. La siguiente abordará el cálculo duplicado entre peticiones.

## Criterios fijados antes de implementar

- Con tres instrumentos en EUR y todas las fuentes activas, pasar de 1 a 30 y 730 cotizaciones por instrumento debe añadir cero consultas de resolución de ámbito. La auditoría midió 104, 365 y 6.665 sentencias por lector. Objetivo de reducción a 730 días superior al 95 %.
- Comparar JSON de ambas rutas antes y después con datos sintéticos idénticos. Comprobar permisos, conflictos entre propietarios, correcciones, divisas y preferencias. No compartir resultados entre peticiones.
- Medir mediana por ruta con PostgreSQL aislado. Interpretar tiempos junto con los recuentos, sin sumarlos como latencia de pantalla. Ejecutar las pruebas de regresión y solicitar revisión independiente.

## Registro

1. Creada la rama desde la auditoría. El fallo conocido del contrato de cuentas de la prueba demo se registra por separado del coste de Resumen.
2. Preparada la comparación con el lector original de `f96bb4c`. En la referencia se reproducen las 104 consultas con un día y las 365 con 30 días por instrumento. La implementación y las pruebas de regresión se desarrollan por separado.

## Cómo repetir la medición

Usar la [sonda de la auditoría](01-baseline.md#sonda-reproducible) con PostgreSQL 17 desechable y la misma fixture `api_context`. Para comparar revisiones, sustituir el ensayo simulado por el lector real de cada versión.

1. Guardar el lector anterior en el directorio temporal con `git show f96bb4c:backend/apps/api/overview_queries.py > "$D/reference.py"`. Importar `reference` y `apps.api.overview_views` en la sonda. Para la ejecución de referencia sustituir con `monkeypatch` el símbolo `_overview_calculation` de `overview_views` por `reference._overview_calculation`. En la ejecución actual usar el código sin sustituciones.
2. En cada ejecución preparar las tres series de 1, 30 y 730 días con el mismo cierre en EUR por instrumento y las siete fuentes activas. Ejecutar por separado los GET de `/api/summary` y `/api/net-worth-history`. Contar SQL con `connection.execute_wrapper` en una primera petición. Guardar temporalmente cada respuesta sintética y comparar el JSON completo entre revisiones.
3. Medir cinco GET adicionales por combinación sin instrumentación SQL con `perf_counter` y calcular la mediana. Verificar que todas las respuestas coinciden con la inicial. Usar bases desechables independientes, la misma máquina y el mismo cliente autenticado. La prueba abarca Django, PostgreSQL y serialización. Excluye navegador, proxy y tráfico de Internet.

El indicador de coste es la diferencia de sentencias entre series con igual número de instrumentos. No se fija un total SQL absoluto en CI porque los cambios de sesión o de visibilidad pueden alterar el coste fijo. Las conversiones en otras divisas y los propietarios adicionales se validan funcionalmente y quedan fuera de la cifra de rendimiento en EUR.

## Implementación

En [el lector de Resumen](../../backend/apps/api/overview_queries.py), cada ejecución de `_traded_source_history` mantiene un diccionario local con el espacio validado por UUID de instrumento. La primera cotización o corrección manual llama al mecanismo de autorización existente. Las siguientes del mismo instrumento reutilizan la decisión hasta que finaliza esa lectura. Cada nueva petición vuelve a evaluar el ámbito y los conflictos de propietarios.

Siguen intactos el orden de precios y correcciones, la conversión por fecha y la reconstrucción mensual. El coste de leer filas y reconstruir posiciones puede crecer con el histórico aunque el número de consultas permanezca fijo. El cambio no requiere migración ni invalidación de cachés persistentes.

## Resultados de la fase 1

Comparación de `f96bb4c` con `93a61a4`. Cada fila representa dos rutas y tres instrumentos. Las columnas de SQL corresponden a **cada ruta**. Las medianas de tiempo están expresadas en milisegundos.

| Precios por instrumento | SQL antes | SQL después | Resumen antes | Resumen después | Histórico antes | Histórico después |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 104 | 104 | 197,7 | 244,5 | 122,5 | 209,0 |
| 30 | 365 | 104 | 782,6 | 118,7 | 770,1 | 235,6 |
| 730 | 6.665 | 104 | 12.043,8 | 206,2 | 12.769,0 | 205,4 |

- **Coste incremental.** Entre 1 y 730 días se pasa de 6.561 sentencias adicionales a cero por ruta. Con 730 días se elimina el 98,44 % de las sentencias y se supera el objetivo del 95 %. Las dos rutas juntas pasan de 13.330 a 208. La petición inmobiliaria queda fuera de esta suma.
- **Equivalencia.** Coincidieron los seis JSON completos de referencia y todas sus repeticiones. La aplicación conserva los contratos públicos.
- **Tiempo.** Con 730 días la mediana cayó un 98,29 % para el resumen y un 98,39 % para el histórico. El entorno local tuvo carga variable, incluida otra actividad de pruebas. Los tiempos sirven como referencia local. La cifra más reproducible es el número de consultas. La configuración inicial excluye los activos cotizados y queda fuera de esta mejora.

### Controles alternando versiones

En la primera serie la mediana empeoró con un precio por instrumento. Para comprobar si el efecto se repetía, se alternó el orden de ambas versiones dentro de la misma base y proceso, con dos rondas de calentamiento y veinte medidas por versión y ruta. Resumen pasó de 140,1 a 155,4 ms e Histórico de 202,3 a 185,4 ms. Las dos rutas ejecutan el mismo cálculo y la variación tuvo signos opuestos. Con una sola cotización no hay trabajo repetido que eliminar. Se mantienen 104 consultas y no se atribuye al cambio una mejora de latencia en este escenario.

Con 30 precios por instrumento se repitió el mismo control alternado de 20 medidas por ruta y versión. Resumen pasó de 758,8 a 219,5 ms (−71,1 %) e Histórico de 787,2 a 218,8 ms (−72,2 %). Los JSON coincidieron en todas las repeticiones.

### Alcance del ahorro

La reutilización está limitada al bucle que valora precios. El lector de filas visibles mantiene sus propias comprobaciones de permisos. El recuento fijo incluye esas comprobaciones y puede variar al aumentar el número de instrumentos. No se ha medido el tiempo de renderizado de la pantalla.

## Revisión independiente y límites pendientes

La revisión de `93a61a4` no encontró bloqueos. Confirmó el alcance local del diccionario, la propagación de conflictos y la prioridad de las correcciones. Quedan dos comportamientos previos para evaluar por separado.

- Cuando faltan tipos de cambio locales, una lectura puede consultar al proveedor y persistir la conversión. Los fallos de conversión se pueden repetir por fecha. Medir llamadas externas antes de cambiar esta política.
- Resumen compara el día de la corrección con el del precio. El lector del último precio compara la marca temporal completa. Antes de optimizar ese lector, caracterizar el caso de una corrección anterior a la hora del cierre en el mismo día.

## Cierre y pruebas de regresión

La fase 1 cumple el criterio de coste y equivalencia. Se añadieron [cinco pruebas de regresión](../../backend/tests/test_overview_query_scope.py) para ambas rutas. Con el lector anterior fallaron las dos pruebas de crecimiento SQL en SQLite, de 104 a 365 sentencias sin correcciones y de 110 a 371 con correcciones. Con el lector integrado pasaron las cinco tanto en SQLite como en PostgreSQL. Cubren también cambios en correcciones manuales, selección de espacio, revocación de acceso y conflictos de precio y divisa entre propietarios.

La primera versión de la prueba en USD solicitaba tipos de cambio externos para fechas sin datos. Se acotó a la fecha con conversión almacenada y se añadió una comprobación que hace fallar cualquier intento de consultar Yahoo desde el conversor en estos casos.

La ejecución completa en PostgreSQL antes de simplificar las pruebas dio 322 aciertos y el fallo preexistente de [la cuenta demo](../../backend/tests/test_demo_seed.py#L49). Se repitieron los cinco casos modificados tras simplificarlos. Pasaron 24 pruebas de dominio, 310 de frontend, compilación web, Ruff, mypy y las comprobaciones de Django sin migraciones pendientes. El contrato de cuentas demo sigue pendiente de revisión independiente de esta mejora.

## Siguiente fase · una sola lectura de patrimonio

La vista conserva tres GET. Con la misma fixture, sin crear una preferencia personal, se confirmaron 15 consultas de resumen, 15 de histórico y 6 de proyectos tanto con 1 como con 730 días, en ambas revisiones. Los seis JSON de control coincidieron. Las fuentes iniciales son ahorro, inversión manual e inmobiliario.

| Perfil | SQL de los tres GET tras la fase 1 | Objetivo para dos GET en fase 2 |
|---|---:|---:|
| Fuentes predeterminadas | 36 | 21 |
| Todas las fuentes, tres instrumentos en EUR | 214 | 110 |

Los objetivos suponen una única ejecución del lector actual más la petición inmobiliaria independiente. Son previsiones pendientes de verificación. La fase 2 debe reducir las ejecuciones del cálculo de dos a una, conservar ambos contratos anteriores, comprobar que el fallo de proyectos no oculta el patrimonio y medir el tiempo hasta que la vista muestra los datos.
