# 02 · Arquitectura actual y diagnóstico

Auditoría del commit `4c218a9` · [Mediciones](01-baseline.md) · [Objetivo](03-target-architecture.md) · [Plan](04-roadmap.md)

Finanzr ya es un monolito modular. La oportunidad más clara está en cómo se coordinan las lecturas. Una pantalla solicita dos veces la misma proyección y esa proyección vuelve a resolver el acceso a un instrumento por cada precio. El coste crece aunque el usuario vea los mismos totales.

## Recorrido de una lectura

1. [El router](../../frontend/src/router.ts) carga las vistas bajo demanda. Pinia mantiene la sesión. [El cliente](../../frontend/src/api/client.ts) envía cookies, idioma y contexto del espacio, obtiene CSRF para escrituras y descarta solicitudes obsoletas al cambiar de espacio.
2. [Las rutas de Django](../../backend/apps/api/urls.py) apuntan a módulos por dominio. [Contexto](../../backend/apps/api/context.py) valida la pertenencia activa de la sesión. [Recursos compartidos](../../backend/apps/api/sharing.py) resuelve registros propios y cedidos, permisos de escritura y el espacio del que proceden ajustes de mercado.
3. Los lectores utilizan el ORM y las proyecciones adaptan registros a entradas financieras y respuestas públicas. [El dominio](../../finanzr/domain/) calcula posiciones, patrimonio y rendimiento. [La exportación](../../backend/apps/api/privacy.py) reutiliza lectores sin invocar vistas HTTP.
4. En producción [Caddy](../../deploy/Caddyfile) sirve estáticos, comprime y reenvía la API a [Gunicorn](../../backend/Dockerfile) con dos procesos y dos hilos por proceso. PostgreSQL conserva los datos operativos. Las llamadas a proveedores compiten por tiempo de atención durante algunas peticiones.

La [arquitectura documentada](../architecture.md) describe bien estas piezas. El [plan anterior](../refactoring-plan.md) terminó la separación de vistas API y de paneles Vue. Quedan decisiones de coordinación y coste de lectura que esa división dejó deliberadamente en los contenedores.

## Hallazgos por recorrido

### A1 · Una resolución del espacio por cotización

En [overview_queries.py](../../backend/apps/api/overview_queries.py), `_traded_source_history.add_price` invoca `market_scope` antes de convertir cada precio, incluso en EUR. En el caso medido, resolver el espacio activo, obtener cuentas visibles y buscar propietarios añade tres sentencias por precio adicional. La memoria de conversiones por fecha no evita esas lecturas. Con varios propietarios también se comparan desdoblamientos, precios manuales y tipos de cambio. La pendiente medida corresponde a un único propietario.

Esto afecta a fondos, acciones y cripto **cuando están incluidos**. [La configuración inicial](../../backend/apps/common/summary_preferences.py) selecciona ahorro, inversiones manuales e inmobiliario. El coste por cotización no explica por sí solo la experiencia de una instalación con esos valores.

### A2 · El Resumen calcula dos veces la misma información

[OverviewView.load](../../frontend/src/views/OverviewView.vue) pide en paralelo resumen, histórico y proyectos. [Ambas vistas de patrimonio](../../backend/apps/api/overview_views.py) ejecutan `_overview_calculation` y desechan mitades complementarias. Cada ejecución lee también proyectos, activos manuales y saldos antes de filtrar algunas fuentes. La interfaz tolera un fallo independiente de proyectos. Hay que conservar ese comportamiento. La repetición existe también con las preferencias iniciales.

El mismo lector concentra selección, moneda, excepciones por conversión incompleta y reconstrucción mensual. Para M meses y T movimientos, recorre prefijos de precios de hasta M meses por mes y filtra T movimientos M veces, antes de calcular las posiciones. Son recorridos de orden M² y M×T en esa sección. Su peso relativo tras corregir A1 sigue pendiente de perfilado.

### A3 · Último precio y cartera

[El lector de precios](../../backend/apps/api/market_queries.py) ordena todas las cotizaciones SPOT, materializa modelos y conserva la primera por instrumento en Python. Después aplica las correcciones manuales con prioridad en empate. Hay [un índice por instrumento y fecha descendente](../../backend/apps/market_data/models.py). Un número constante de sentencias puede ocultar un aumento de filas y memoria. Comparar planes antes de añadir índices. En [análisis de cartera](../../backend/apps/api/analysis_views.py), cada cuenta vuelve a filtrar todas las operaciones de su clase. Medir muchas cuentas por separado de muchos precios.

### A4 · Secuencia de carga de inversiones

| Vista | Primera tanda | Segunda tanda | Después de mostrar posiciones |
|---|---|---|---|
| [Fondos](../../frontend/src/views/FundsView.vue) | Cuentas e importadores | Análisis, órdenes, instrumentos y precios | Rendimiento y gráfico opcional en paralelo |
| [Acciones](../../frontend/src/views/StocksView.vue) | Igual | Los cuatro y desdoblamientos | Rendimiento y luego gráfico opcional |
| [Cripto](../../frontend/src/views/CryptoView.vue) | Igual | Los cuatro de su clase | Rendimiento y luego gráfico opcional |

Son 7, 8 y 7 llamadas explícitas en una carga correcta sin detalle, excluyendo sesión, shell y solicitudes auxiliares. La cuenta validada sí condiciona el análisis. El catálogo de importadores retrasa la segunda tanda y un error suyo impide llegar a las posiciones. [Rendimiento](../../backend/apps/api/performance_views.py) consulta Yahoo y convierte divisas con hasta seis tareas simultáneas por petición. Medir por separado la espera externa y la disponibilidad de posiciones. Aumentar hilos sin medir concurrencia podría trasladar la espera al proveedor.

### A5 · Límites de mantenimiento y carga inicial

- [main.ts](../../frontend/src/main.ts) registra nueve grupos de traducciones al arrancar. Las rutas ya se dividen. Chart.js aparece entre las dependencias de Resumen, fuera de la entrada mínima. Separar mensajes solo merece la pena si reduce bytes y tiempo hasta la primera interacción.
- Los tres contenedores de inversión repiten contadores de generación, validación de cuenta, estados de carga y descarte de respuestas. Cambian identidad, selección, gráficos y orden de carga. El riesgo es corregir una carrera en una sola vista. Los paneles y los tres composables de cartera ya tienen propietarios claros.
- [schemas.py](../../backend/apps/api/schemas.py) reúne solicitudes de muchos dominios. [uploads.py](../../backend/apps/api/uploads.py) coordina validación, decodificación, lotes, identidad y persistencia atómica. El [registro](../../finanzr/importers/registry.py) y los parsers ya están separados. [La traducción](../../finanzr/importers/i18n.py) admite Django opcionalmente. Mantener el uso autónomo de los importadores.
- [La proyección de cuentas](../../backend/apps/api/account_projection.py) amplía la respuesta de inversiones manuales con dos campos de procedencia. [La prueba demo](../../backend/tests/test_demo_seed.py) exige exactamente las cinco claves previas. Resolver el contrato antes de utilizar la suite como condición de entrega.

## Límites de la auditoría

Se han inspeccionado rutas, dependencias, consultas, pruebas y configuración del repositorio. La medición dinámica cubre lecturas sintéticas y compilación. Quedan fuera una prueba de carga multiusuario, la latencia real de proveedores, una auditoría de seguridad y un ensayo de restauración. Los hallazgos A3–A5 requieren mediciones adicionales para atribuirles un impacto percibido.
