# 03 · Arquitectura objetivo propuesta

[Diagnóstico](02-current-architecture.md) · [Plan de ejecución](04-roadmap.md)

Propuesta para una instalación doméstica o un equipo pequeño. Mantener Vue, Django REST Framework y PostgreSQL en un único producto desplegable con Compose. Aprovechar los módulos existentes. Aplicar los siguientes límites al modificar cada recorrido, sin mover todo el árbol de archivos por adelantado.

## Dónde vive cada decisión

| Responsabilidad | Propietario | Regla comprobable |
|---|---|---|
| Sesión, idioma, espacio activo y transporte | Pinia y cliente API | Un cambio de espacio invalida resultados pendientes. Las escrituras conservan CSRF y cookies. |
| Selección, URL, diálogo y estados de pantalla | Vista Vue por dominio | Una respuesta anterior no sustituye la selección actual. Un error auxiliar queda localizado. |
| Recarga y presentación | Composable de cada cartera y paneles | Extraer una utilidad de control de peticiones solo tras caracterizar los tres flujos. Cada panel conserva filtros, foco y paginación. |
| Contrato HTTP | Vistas DRF, serializers y proyecciones públicas | Validar entrada y rol, delegar la operación y traducir errores. Mantener formas de respuesta y catálogos ES/EN. |
| Lecturas | Módulos de consultas por dominio | Seleccionar filas visibles en origen, cargar relaciones por lotes y entregar datos explícitos al cálculo. Sin llamadas a endpoints desde lectores o exportación. |
| Escrituras | Operación de aplicación del dominio afectado | Una única frontera transaccional para las mutaciones relacionadas. Mantener auditoría, claves de idempotencia y límites de permisos. |
| Reglas financieras | `finanzr/domain` | Funciones deterministas sin HTTP, ORM ni red. Conservar precisión, orden, fechas y tratamiento de datos incompletos. |
| Proveedores e importación | `apps/market_data`, `finanzr/importers` y coordinación Django | Proveedores sustituibles en pruebas. El parser normaliza y la aplicación decide qué puede persistir. |

Las dependencias van de la interfaz al contrato HTTP, de la vista Django a lectores u operaciones y de estos al dominio. Un lector puede apoyarse en el ORM y en adaptadores de mercado. El dominio recibe valores. Un serializer puede seguir junto a otros hasta que un cambio funcional justifique separarlo. Evitar una segunda implementación de los cálculos en Vue.

## Primer recorrido de referencia · Resumen

1. **Contexto de lectura.** Resolver el espacio de la sesión y la preferencia efectiva. Obtener recursos visibles con los lectores existentes. Conservar la identidad canónica por UUID, incluidos los recursos cedidos.
2. **Datos de mercado.** Dentro de una ejecución de `_traded_source_history`, resolver el ámbito de lectura de cada instrumento una vez, al encontrar su primer precio. Usar la misma resolución para sus correcciones. Mantener las comprobaciones de conflictos entre propietarios y la conversión por fecha. Descartar el diccionario al finalizar. No reutilizarlo para escrituras, otras peticiones ni exportaciones posteriores.
3. **Proyección.** Separar progresivamente la consulta ORM de la construcción de series mensuales. Hacer explícitas las entradas de precios, movimientos, divisas y desdoblamientos. Mantener la liquidación en fondos, el arrastre del último cierre válido, el coste en ausencia de precio y la exclusión de instrumentos con movimientos sin conversión resoluble.
4. **Entrega.** Probar un GET agregado, provisionalmente `/api/overview`, que devuelva `{summary, history}` a partir de una sola llamada al lector existente. Mantener `/api/summary` y `/api/net-worth-history` para consumidores actuales. Mantener proyectos independientes durante esta etapa para conservar la degradación parcial. Verificar JSON y errores antes de cambiar Vue.
5. **Interacción.** Invalidar al cambiar de espacio, sesión o preferencias. Si hay dos recargas en curso, solo la vigente puede modificar los datos o finalizar el indicador de carga.

La primera mejora se puede entregar sin cambiar el contrato HTTP. La segunda elimina trabajo duplicado también para las instalaciones que usan fuentes predeterminadas. Una caché compartida introduciría invalidaciones por permisos, correcciones, movimientos y preferencias. Reconsiderarla solo con mediciones posteriores.

## Evolución del resto del producto

- **Inversiones.** Mantener tres adaptadores de cartera. Compartir el mecanismo de descarte de respuestas si las pruebas demuestran la misma semántica. Cargar el catálogo fuera de la ruta crítica si el panel de importación puede gestionar su propio error. Validar la independencia entre rendimiento y gráfico antes de paralelizarlos.
- **Mercado.** Contrastar una subconsulta ordenada por instrumento y una selección específica de PostgreSQL con el lector actual. Conservar el desempate por fecha de creación y la prioridad manual. Incluir SQLite en las pruebas que deban seguir siendo portables.
- **Importación.** En el siguiente cambio de proveedor, separar persistencia de la adaptación HTTP si permite probar el lote sin una petición. Conservar el registro, la detección de duplicados y la semántica transaccional de errores. Mantener la exportación v4 independiente del transporte.
- **Entrega web.** Conservar la división por rutas. Experimentar con mensajes de dominio bajo demanda, manteniendo disponibles el idioma alternativo, navegación y errores del cliente antes del primer renderizado.
- **Operación.** Mantener la topología y los procesos actuales mientras se mide el trabajo por petición. Evaluar saturación de conexiones, CPU y memoria con concurrencia controlada antes de cambiar procesos o añadir infraestructura.

## Garantías que condicionan cada cambio

Rigen las [decisiones de arquitectura](../adr/), en particular [cesiones](../adr/0005-shared-workspaces-and-resource-grants.md) e [identidad canónica](../adr/0006-canonical-resource-counting.md). Un recurso compartido conserva su propietario. El acceso a una cuenta no concede control sobre ajustes del espacio de origen. Dos recursos distintos con igual nombre e importe deben seguir contándose por separado.

Exigir pruebas específicas y revisión independiente para cálculos, divisas, importadores, autenticación, permisos, copias, restauración y despliegue. Registrar en un ADR cualquier cambio de reglas o fronteras persistentes. Esta propuesta queda pendiente de adopción por etapas y conserva los ADR vigentes.
