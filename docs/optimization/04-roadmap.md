# 04 · Plan de optimización

[Mediciones](01-baseline.md) · [Hallazgos](02-current-architecture.md) · [Arquitectura propuesta](03-target-architecture.md)

Auditoría sobre `4c218a9`. [Resultados de la fase 1](05-overview.md), [mediciones de la fase 2](06-overview-unified.md), [selección de precios de la fase 3](07-latest-prices.md), [carga de inversiones de la fase 4](08-investment-loading.md), [arranque de la fase 5](09-startup.md) y [perfil de la fase 6](10-history.md). Véanse también la [reconstrucción mensual de la fase 7](11-monthly-history.md) , el [coste medio incremental de fondos de la fase 8](12-fund-history.md) , la [proyección ligera de movimientos de la fase 9](13-transaction-projection.md) y el [cierre y resumen acumulado de la fase 10](14-summary.md). Las prioridades son una propuesta. Esfuerzo bajo equivale a un cambio local, medio a varios módulos y alto a un cambio transversal. El riesgo refleja el coste de una regresión. El impacto se estima salvo donde hay medición explícita.

| Orden | Entrega | Impacto | Esfuerzo | Riesgo | Depende de |
|---|---|---|---|---|---|
| 0 | Aclarar contrato demo y automatizar la línea base de Resumen | Recuperar una señal fiable en CI | Bajo | Medio | — |
| 1 | A1. Resolver el ámbito una vez por instrumento y lectura | Alto medido en históricos con activos cotizados | Bajo | Alto | 0 |
| 2 | A2. Entregar resumen e histórico juntos | Eliminar una de dos ejecuciones, incluso con fuentes iniciales | Medio | Alto | 1 para comparar aisladamente |
| 3 | A3. Seleccionar el último precio en origen | Menos filas materializadas con históricos largos | Medio | Alto | 0 y planes SQL |
| 4 | A4. Aislar cargas auxiliares y controlar respuestas tardías | Medido: −86 % hasta ver posiciones con catálogo lento y 3/3 vistas operativas con catálogo caído ([fase 4](08-investment-loading.md)) | Medio | Medio | 0 y pruebas de interacción |
| 5 | A5. Medir carga diferida de traducciones y gráficos | −31,6 % de JavaScript inicial con gzip y −16,0 % al abrir Resumen ([fase 5](09-startup.md)) | Medio | Bajo | Trazas de navegación |
| 6 | Reducir lecturas repetidas por cuenta y proveedor | Con doce cuentas, −96,0 % SQL en Cartera y −61,7 % en Resumen ([fase 6](10-history.md)) | Medio | Alto | Casos de referencia y revisión independiente |
| 7 | Reducir recorridos mensuales de Resumen | 36.300 → 600 aplicaciones sin ajustes y 1.080 con un desdoblamiento ([fase 7](11-monthly-history.md)) | Alto | Alto | Paridad de cierres y revisión financiera |
| 8 | Perfilar y reutilizar el coste medio de fondos | Medido: 145.200 → 2.400 aplicaciones (−98,35 %) y −35,4 % de CPU en 2.400 movs ([fase 8](12-fund-history.md)) | Alto | Alto | Paridad de liquidaciones, traspasos y reaperturas |
| 9 | Optimizar proyección y materialización ORM de movimientos | Medido: 0 instancias ORM, −76,8 % CPU y −81,6 % pico en Resumen; −68,9 % CPU y −64,9 % pico en Cartera ([fase 9](13-transaction-projection.md)) | Alto | Medio | Perfilado de `Transaction` y `_transaction_calculation_row` |
| 10 | Cerrar deuda de CI (`test_demo_seed.py` y `mypy` en `test_i18n.py`) y verificación integral | Completado: 356/356 PG17, 28/28 dominio, 377/377 frontend y 0 errores mypy ([fase 10](14-summary.md)) | Bajo | Bajo | — |

## Primera entrega propuesta

- **Contrato.** Contrastar las claves de cuentas con los consumidores y las pruebas de espacios compartidos. Si se confirma el contrato ampliado, comprobar UUID y etiqueta de procedencia en la prueba demo. Mantener una comparación explícita de campos. Ejecutar el caso completo para detectar fallos posteriores a la primera aserción.
- **Prueba de coste.** Usar la [sonda](01-baseline.md#sonda-reproducible) con PostgreSQL. Fijar instrumentos y movimientos, variar solo los precios en EUR. Verificar que pasar de 1 a 30 días no aumenta las consultas de resolución por instrumento. Registrar por separado el coste de conversión para otras divisas. Evitar umbrales de milisegundos en CI compartida.
- **Cambio acotado.** Aplicar la reutilización exclusivamente a la lectura de precios en Resumen. Validar fuentes predeterminadas, todas y ninguna, dos propietarios con ajustes iguales o incompatibles, cesión revocada entre peticiones, corrección manual, divisa incompleta, liquidación y desdoblamiento. Comparar importes, fechas, errores, historial y ausencia de duplicados por UUID. Solicitar revisión independiente.
- **Cierre.** Repetir 730 días, guardar recuentos y mediana en la línea base junto a la revisión probada. Mantener el contrato existente y un commit reversible. Detener la entrega ante cualquier cambio de visibilidad o resultado financiero.

## Criterios para las siguientes entregas

| Entrega | Cómo decidir si se conserva |
|---|---|
| 2 | Contar una invocación del cálculo por carga. Pasar de tres a dos GET de la vista, mantener compatibilidad de rutas antiguas y respuesta parcial si falla inmobiliario. Probar actualización de preferencias, cambio de espacio en vuelo y exportación. Poder volver a los dos lectores existentes. |
| 3 | Comparar filas, memoria y `EXPLAIN (ANALYZE, BUFFERS)` en PostgreSQL sintético con 1, 30 y 730 precios por instrumento. Verificar empates, prioridad manual, instrumentos sin precio y propietarios compartidos. Descartar índices sin beneficio medido. |
| 4 | Simular catálogo lento o fallido y cambios rápidos de cuenta. Ver posiciones sin esperar al catálogo, conservar filtros y errores independientes y evitar peticiones duplicadas. Empezar por Fondos, repetir en Acciones y Cripto antes de extraer una utilidad común. |
| 5 | Comparar bytes de entrada, primera interacción y navegación posterior en ambos idiomas. Revertir si aparecen claves sin traducir o se desplaza la espera a la primera pantalla útil. |
| 6 | Separar los cambios por dominio. Medir por separado meses, movimientos y cuentas. Reescribir un cálculo solo si sigue dominando el perfil y coincide con los resultados de referencia. Dividir serializers e importación al tocar su funcionalidad, con pruebas de contrato y reimportación. |

## Protocolo para cubrir lo que falta

1. Compilar en modo producción y usar una instalación aislada con datos sintéticos. Registrar revisión, hardware, límites de contenedores, versiones, idioma, fuentes activas, volumen y estado de caché. Mantener fijas las respuestas externas mediante dobles de prueba.
2. Recorrer inicio de sesión, Resumen, Fondos, detalle, cambio de cuenta y vuelta al Resumen. Separar primera carga con caché vacía de navegación caliente. Medir clic a posiciones visibles y clic a gráfico listo, solicitudes, bytes transferidos, LCP, tareas largas y memoria del navegador. Repetir 30 veces por condición y publicar mediana y p95 con tamaño de muestra.
3. Medir API, PostgreSQL y proxy en reposo durante cinco minutos y durante la misma secuencia con uno y cuatro clientes. Registrar CPU, memoria residente, conexiones, esperas, errores y latencia. Variar una dimensión cada vez, incluyendo volumen de movimientos y número de instrumentos. Conservar solo agregados sintéticos.
4. Encabezar cada entrega con la hipótesis, el caso reproducible y el criterio de retirada. Actualizar la tabla de resultados sin sobrescribir la referencia. Ejecutar pruebas de dominio, Django sobre PostgreSQL, Vitest, tipos y compilación. Añadir revisión independiente en las áreas de riesgo del proyecto.

La secuencia puede cambiar si las trazas muestran otro coste dominante. Quedan aplazados los cambios de infraestructura, la caché entre usuarios y la sustitución del motor financiero.
