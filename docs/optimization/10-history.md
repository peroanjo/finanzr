# 10 · Coste de las series mensuales y de Cartera

Fase 6 en `perf/overview-query-scope` · referencia `d93f045` · [Fase 5](09-startup.md) · [Plan](04-roadmap.md)

## Objetivo

Identificar qué limita primero la apertura de Resumen y Cartera al crecer el historial. Elegir la primera intervención por su coste observado y conservar el JSON financiero, los errores y la visibilidad por espacio. Mantener el cambio acotado para que se pueda revisar y revertir por separado.

## Hipótesis y protocolo

- [Resumen](../../backend/apps/api/overview_queries.py) vuelve a recorrer precios y movimientos anteriores para calcular cada cierre mensual. Medir el tiempo de proceso al aumentar meses con el mismo número de operaciones.
- [Cartera](../../backend/apps/api/analysis_views.py) filtra movimientos y obtiene datos de mercado por cuenta. Medir cuánto crecen las sentencias SQL con más cuentas que comparten un instrumento.
- Variar también los movimientos con meses y cuentas fijos. Comparar por separado mediana, p95, CPU, memoria máxima de Python, SQL y filas. Separar las muestras instrumentadas de los tiempos de respuesta.
- Usar únicamente datos sintéticos, sin proveedores externos. Comparar las respuestas completas antes y después, introducir pruebas específicas de los casos de riesgo y solicitar revisión independiente. El tiempo de Django con APIClient excluye la red del usuario y el renderizado de Vue.
