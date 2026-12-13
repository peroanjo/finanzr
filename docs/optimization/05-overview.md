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
