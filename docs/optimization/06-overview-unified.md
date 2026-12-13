# 06 · Una sola lectura de patrimonio

Fase 2 en `perf/overview-query-scope` · referencia `20ea56a` · [Fase 1](05-overview.md) · [Plan](04-roadmap.md)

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
