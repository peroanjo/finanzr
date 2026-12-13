# 06 · Una sola lectura de patrimonio

Fase 2 en `perf/overview-query-scope` · referencia `20ea56a` · [Fase 1](05-overview.md) · [Plan](04-roadmap.md)

**Estado · completada.** La vista pasó de tres GET a dos y de dos cálculos a uno. Se alcanzaron los dos objetivos SQL y se mantuvo el contenido financiero de los seis escenarios. El p95 con todas las fuentes queda como indicador de seguimiento.

## Objetivo y criterios previos

Entregar el resumen y el histórico de una misma ejecución del cálculo. La pantalla consumirá `GET /api/overview` con dos campos, `summary` e `history`. Conservar los dos GET anteriores y la exportación para mantener compatibilidad. La lectura de proyectos seguirá en paralelo para que un fallo inmobiliario no oculte el patrimonio. Cada nueva carga debe invalidar los resultados tardíos de la anterior, incluidos errores y estados de carga.

| Indicador por carga de la vista | Referencia | Objetivo |
|---|---:|---:|
| GET de datos de la vista | 3 | 2 |
| Ejecuciones de la proyección patrimonial | 2 | 1 |
| Consultas SQL con fuentes iniciales, incluidos proyectos | 36 | 21 |
| Consultas SQL con todas las fuentes y tres instrumentos en EUR, incluidos proyectos | 214 | 110 |
| Diferencias de contenido respecto a los dos contratos anteriores | 0 | 0 |

El tiempo hasta mostrar el patrimonio se medirá por separado. Las peticiones anteriores se solapaban y una reducción del coste SQL no implica una reducción proporcional del tiempo de espera.

## Registro de trabajo

1. Confirmadas la rama y la referencia. Se separó la implementación del contrato Django de la adaptación de la vista Vue y se preparó la compilación anterior para comparar ambas versiones con los mismos datos sintéticos.
2. La [vista de Django](../../backend/apps/api/overview_views.py) ya entrega las dos partes del resultado en una única llamada al lector. Se mantienen los GET de resumen e histórico y la exportación sigue invocando al lector directamente. La comparación de seis escenarios en PostgreSQL confirmó los objetivos SQL y la igualdad de las respuestas.

3. La [vista Vue](../../frontend/src/views/OverviewView.vue) solicita el agregado y los proyectos en paralelo. Se añadió control de las recargas para que una petición antigua no sustituya la selección actual. La primera serie de navegación repetida alcanzó el límite de solicitudes de autenticación y se descartó. Para aislar la pantalla se reutilizó la respuesta de sesión sintética en el navegador de pruebas. Los GET de la vista siguen llegando a Django y PostgreSQL. Se mantuvo la configuración de la aplicación.

## Resultados de la API

| Fuentes | Precios por instrumento | SQL antes | SQL ahora | Reducción | Bytes JSON antes y ahora |
|---|---|---:|---:|---:|---:|
| Predeterminadas | 1, 30 o 730 | 36 | 21 | 41,67 % | 1.428 → 1.451 |
| Todas | 1 o 30 | 214 | 110 | 48,60 % | 1.600 → 1.623 |
| Todas | 730 | 214 | 110 | 48,60 % | 11.173 → 11.196 |

En los seis casos la proyección pasó de dos ejecuciones a una. Se compararon el resumen completo, la serie histórica y los proyectos con sus equivalentes en las rutas anteriores. Coincidieron todos. El objeto que agrupa los dos resultados añade 23 bytes al cuerpo JSON sin comprimir. Estas cifras excluyen cabeceras, compresión y la restauración de sesión.

### Reproducción

- Usar PostgreSQL 17 desechable y la fixture [api_context](../../backend/tests/conftest.py). Ejecutar cada combinación en una base de pruebas limpia, primero sin preferencia personal y luego con las siete fuentes. Replicar los tres cierres en EUR hacia atrás a intervalos diarios según la [sonda inicial](01-baseline.md#sonda-reproducible), con 1, 30 y 730 precios por instrumento.
- En la misma combinación comparar dos grupos de GET mediante el cliente autenticado. El primero solicita `summary`, `net-worth-history` y `real-estate` bajo `/api/`. El segundo solicita `overview` y `real-estate`. Las rutas antiguas conservan el código de la fase 1.
- Contar sentencias con `connection.execute_wrapper` y llamadas con `patch.object(overview_views, "_overview_calculation", wraps=overview_views._overview_calculation)`. Comprobar HTTP 200 y comparar el JSON de cada parte, incluidas las listas en orden. Sumar los tamaños de `response.content` en cada grupo.

## Tiempo hasta mostrar el patrimonio

| Perfil | Mediana anterior | Mediana nueva | Cambio | p95 anterior | p95 nuevo |
|---|---:|---:|---:|---:|---:|
| Fuentes predeterminadas | 66,6 ms | 62,3 ms | −6,5 % | 91,1 ms | 83,6 ms |
| Todas las fuentes | 219,9 ms | 202,85 ms | −7,8 % | 246,1 ms | 250,7 ms |

Se realizaron tres tandas con 30 cargas medidas por versión y perfil, tras dos de calentamiento en cada tanda. Se alternó el orden de las versiones en cada pareja de cargas. Los resultados agrupan 90 muestras por celda, con 730 cierres por instrumento y 360 navegaciones medidas en total. El percentil 95 corresponde a la posición 86 en orden creciente. La tabla recoge la compilación final de `f221704`. Con todas las fuentes el p95 empeoró 4,6 ms (+1,9 %). El ahorro de trabajo en servidor es consistente, pero no se ha demostrado una mejora en los tiempos más lentos de ese perfil.

Antes de la corrección de cancelaciones se había ejecutado otra serie de 360 navegaciones con medianas de 67,2 a 61,1 ms y de 212,25 a 185,1 ms, respectivamente. Se repitió el protocolo completo con la interfaz corregida para evitar mezclar versiones. La variación entre series aconseja no extrapolar el porcentaje de mejora a producción.

Se usó Chromium sin interfaz con Playwright, compilaciones de producción de Vite servidas desde archivos locales mediante interceptación de peticiones y Django en el servidor de pruebas con PostgreSQL 17. El navegador abrió `/app/` con una sesión sintética y la respuesta de `auth/me` previamente obtenida para ese usuario. En cada carga se verificaron las rutas solicitadas y el mismo importe visible por perfil. Un `MutationObserver` registró `performance.now()` desde la navegación hasta que `.overview-hero .net-worth` apareció con ancho positivo. Esta medida aproxima la disponibilidad del dato en el DOM. No mide la pintura final de los gráficos ni incluye un inicio de sesión o el proxy de producción.

## Revisión y comprobaciones de interacción

La revisión independiente confirmó la compatibilidad de las lecturas e identificó un fallo en la primera implementación. Cancelar cualquiera de las dos solicitudes sin cambiar de espacio dejaba la vista en estado de carga. Se reprodujo en Chromium inyectando una señal ya cancelada una vez en cada ruta. En un ensayo aparte se retuvo una de las dos peticiones y se seleccionó otro espacio sin activos. En ambos casos se anuló la solicitud antigua y solo apareció el total del espacio nuevo.

La corrección en [el cliente API](../../frontend/src/api/client.ts) mantiene el control de la petición hasta terminar de procesar el cuerpo y distingue las cancelaciones ordinarias de los cambios efectivos de espacio. En Chromium se repitieron los cuatro escenarios con la compilación corregida. Si se cancela el agregado, aparece la opción de reintento y el segundo intento muestra el importe. Si se cancelan los proyectos, el patrimonio continúa visible. Ambos cambios de espacio en vuelo mostraron únicamente el total del espacio nuevo.

## Validación

- Las nueve pruebas de Resumen y las dos de contrato OpenAPI pasaron. Las respuestas reales de las tres rutas con ambas configuraciones de fuentes se validaron contra el esquema generado. Los seis escenarios SQL se repitieron con el resultado esperado.
- Pasaron 322 pruebas de frontend en 56 archivos, la compilación de producción, ESLint, Prettier, 24 pruebas de dominio, Ruff y mypy sobre los siete archivos Python afectados. Django no detectó migraciones pendientes.
- La ejecución final en PostgreSQL, incluida la comprobación OpenAPI, dio 327 aciertos y el fallo demo ya registrado.

## Compatibilidad y reversión

La API antigua sigue disponible para clientes anteriores. Si se publican las dos partes por separado, actualizar primero el backend y después la interfaz. La interfaz nueva requiere la ruta agregada. Para revertir, restaurar primero la interfaz anterior. La base de datos no cambia y la exportación conserva su formato.

En la referencia `20ea56a` se reprodujeron por separado dos problemas ajenos a la fase. [La prueba demo](../../backend/tests/test_demo_seed.py#L49) espera el contrato antiguo de cuentas y [la prueba de traducción](../../backend/tests/test_i18n.py#L394) genera tres diagnósticos de mypy por el tipo declarado de una respuesta. Se conservan estas comprobaciones sin suavizar sus criterios.

## Punto de partida para la fase 3 · último precio por instrumento

En una medición aparte con las mismas series y un instrumento de cada clase, `fund-prices`, `stock-prices` y `crypto-prices` ejecutaron 23 consultas por petición en los tres tamaños. Cada ruta devolvió un único precio, pero Django instanció 1, 30 y 730 objetos `MarketPrice`, respectivamente. Se contaron las señales `post_init` del modelo únicamente durante cada GET, después de preparar las series. El número de objetos instanciados mide trabajo del ORM, no filas examinadas por PostgreSQL.

La fase 3 debería seleccionar el último precio en origen. El objetivo inicial para 730 cierres es materializar como máximo un precio del proveedor por instrumento con datos, manteniendo el precio elegido, los empates, las correcciones manuales y el aislamiento. Contrastar el plan SQL y la memoria antes de introducir índices. Esta fase sigue pendiente.
