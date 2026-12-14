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

Se comprobarán dos causas. La ordenación implícita de las cuentas puede incluir su nombre en el `DISTINCT` de identificadores de instrumento. Además, Cartera vuelve a buscar precios y desdoblamientos al valorar cada cuenta. Se propone resolver estos datos dentro de la petición una vez por clase con operaciones, sin compartir posiciones calculadas entre cuentas.

## Protocolo de contraste en PostgreSQL

Para contrastar el resultado con la referencia se amplía la serie a 21 GET consecutivos por ruta y escenario después de la petición de recuento SQL. El p95 es la vigésima observación ordenada. Se mide el tiempo transcurrido con `perf_counter` y la CPU del proceso de Python con `process_time`. La CPU del servidor PostgreSQL queda fuera. Después de recoger la basura se ejecuta otra petición con `tracemalloc` para medir el pico de asignaciones, sin penalizar los tiempos. Se comprueba la igualdad de bytes en cada repetición y se compara la huella SHA-256 de las respuestas entre versiones.

Para reconstruir el control con [las fábricas de pruebas](../../backend/tests/conftest.py), conservar la cuenta de origen vacía y copiarla con UUID enteros desde 100 y nombres sintéticos únicos. Copiar la compra de acciones con UUID desde 1.000 y referencias externas consecutivas. Para la operación de índice `i` empezando en cero, asignar cuenta `i % cuentas` y mes `floor(i × meses / movimientos)`, contando desde el inicio de la ventana que termina en diciembre de 2026. Usar el primer día de cada mes para operación y liquidación. Conservar precio, desdoblamiento y cantidades de la fábrica. Comparar además 120 y 600 compras con una cuenta y doce meses. La versión de referencia se obtiene de `d93f045` y cada serie parte de una base de pruebas desechable.

## Resultado intermedio por cuenta

La inspección de SQL confirmó que Django añadía el nombre de la cuenta al `SELECT DISTINCT` para poder ordenar por él. Se eliminó esa ordenación únicamente al proyectar identificadores de instrumentos en [visibilidad de mercado](../../backend/apps/api/sharing.py). Las reglas de autorización y resolución de propietarios se mantienen. [Cartera](../../backend/apps/api/analysis_views.py) agrupa los movimientos una vez, prepara precios, desdoblamientos y datos de fondos por clase con operaciones y valora cada cuenta por separado.

Con `ec872b9` y doce cuentas, Cartera bajó de 1.088 a 43 sentencias y Resumen de 107 a 41. Las ocho respuestas coincidieron con la referencia en los cuatro escenarios. El caso con 120 meses mantuvo el coste de reconstruir prefijos históricos. El perfil aislado del cálculo con 15.000 operaciones sintéticas en 120 meses atribuyó aproximadamente el 98 % del tiempo de Resumen a la reconstrucción de posiciones cotizadas. Es una simulación sin ORM ni red. Su utilidad es localizar el siguiente trabajo, no predecir la latencia de una instalación.

## Segundo hallazgo al vincular proveedores

Las cuentas del control anterior tienen una etiqueta de plataforma. Al vincular un registro de proveedor, la proyección de cada transacción accede a `account.provider.name`. Con una sola cuenta y doce meses, pasar de 12 a 120 compras elevó el SQL de Resumen de 53 a 161 y el de Cartera de 55 a 163. Las pruebas con tres clases y doce cuentas por clase también reprodujeron una consulta adicional por movimiento. Se medirá la precarga del proveedor en ambas lecturas, conservando el nombre canónico cuando existe y la etiqueta de la cuenta en los demás casos.
