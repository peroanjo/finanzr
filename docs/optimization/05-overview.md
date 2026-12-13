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
