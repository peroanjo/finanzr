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
