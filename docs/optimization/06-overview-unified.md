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
2. La [vista de Django](../../backend/apps/api/overview_views.py) ya entrega las dos partes del resultado en una única llamada al lector. Se mantienen los GET de resumen e histórico y la exportación sigue invocando al lector directamente. La comparación de seis escenarios en PostgreSQL confirmó los objetivos SQL y la igualdad de las respuestas.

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

## Punto de partida para la fase 3 · último precio por instrumento

En una medición aparte con las mismas series y un instrumento de cada clase, `fund-prices`, `stock-prices` y `crypto-prices` ejecutaron 23 consultas por petición en los tres tamaños. Cada ruta devolvió un único precio, pero Django instanció 1, 30 y 730 objetos `MarketPrice`, respectivamente. Se contaron las señales `post_init` del modelo únicamente durante cada GET, después de preparar las series. El número de objetos instanciados mide trabajo del ORM, no filas examinadas por PostgreSQL.

La fase 3 debería seleccionar el último precio en origen. El objetivo inicial para 730 cierres es materializar como máximo un precio del proveedor por instrumento con datos, manteniendo el precio elegido, los empates, las correcciones manuales y el aislamiento. Contrastar el plan SQL y la memoria antes de introducir índices. Esta fase sigue pendiente.
