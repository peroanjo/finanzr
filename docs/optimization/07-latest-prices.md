# 07 · Selección del último precio por instrumento

Fase 3 en `perf/overview-query-scope` · referencia `1a7eca7` · [Fase 2](06-overview-unified.md) · [Plan](04-roadmap.md)

## Objetivo y criterios previos

El lector de precios actuales recupera todo el histórico SPOT para elegir en Python el último cierre de cada instrumento. Con 730 cotizaciones de un único instrumento por clase, cada GET de precios crea 730 instancias de proveedor para devolver una sola fila. Se busca limitar esa selección en la base de datos antes de cargar las relaciones.

- Materializar como máximo una instancia de proveedor por instrumento visible con precios SPOT. Con 730 cierres por instrumento, pasar de 730 a 1 supone un 99,86 % menos.
- Conservar el contenido y orden de precios y análisis, la prioridad de las correcciones manuales, el desempate por hora de cotización y creación, las conversiones y la separación de espacios.
- Mantener la compatibilidad con PostgreSQL y SQLite. No aumentar el número de consultas por alargar una serie. Revisar planes antes de plantear índices.
- Medir latencia, tiempo de CPU del proceso de aplicación y pico de memoria asignada en Python por petición. Separar las mediciones de tiempo de la instrumentación de memoria.

## Registro de trabajo

1. Confirmada la referencia y separadas la implementación del lector y la preparación de pruebas de regresión. El cambio se limita al último precio. Las series de Resumen, gráficos e históricos deben seguir leyendo las observaciones que necesitan.
