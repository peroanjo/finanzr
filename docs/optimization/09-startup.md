# 09 · Peso del arranque y disponibilidad de la primera pantalla

Fase 5 en `perf/overview-query-scope` · referencia `f7531f7` · [Fase 4](08-investment-loading.md) · [Plan](04-roadmap.md)

## Objetivo y criterio de retirada

Reducir el JavaScript que descarga una persona al abrir Finanzr. La entrada de referencia suma 93.507 bytes con gzip entre la aplicación y el módulo de Vue e internacionalización. El objetivo inicial de ahorro del 20 % equivale a un máximo de 74.805 bytes. También se evaluará la separación por idioma y la carga de gráficos. Se descarta cualquier variante que muestre claves sin traducir o traslade una espera apreciable a la apertura de la ruta o al cambio de idioma.

La primera intervención consiste en sacar de la entrada los mensajes exclusivos de otras pantallas. Se mantienen los dos idiomas de cada pantalla mientras se prueba la separación por ruta. La sesión puede seleccionar un idioma distinto al del navegador y el usuario puede cambiarlo con la pantalla abierta. Las pruebas deben detectar dependencias ocultas aunque el entorno habitual de Vitest registre todos los mensajes de antemano.

## Protocolo

- Comparar compilaciones de producción de Vite en Chromium. Sumar los módulos de JavaScript enlazados desde el HTML, incluidas las precargas. Medir aparte todos los módulos solicitados al abrir cada ruta. Comprimir cada recurso por separado con gzip de nivel 9 sin nombre de archivo. Excluir cabeceras, CSS, fuentes y respuestas de API del recuento de JavaScript.
- Reproducir respuestas locales obtenidas de Django sobre PostgreSQL 17 desechable con [api_context](../../backend/tests/conftest.py), todas las fuentes del Resumen y 30 cierres por instrumento. Fijar el idioma de la sesión y del navegador. Simular una sesión anónima para el acceso y mantener fuera de la medición los servicios de cotización externos.
- Abrir una pestaña en un contexto vacío por versión, ruta e idioma. Repetir la navegación completa en el mismo contexto con los recursos estáticos en caché. Usar Resource Timing para distinguir recursos con transferencia de los reutilizados. Comparar el texto visible entre versiones.
- Medir desde el inicio de la navegación hasta el primer fotograma con el campo de contraseña, el patrimonio, la primera fila de posiciones o el panel principal de la ruta visible. La reproducción local aísla el frontend. El indicador no incluye el tiempo real de los proveedores ni garantiza que todos los gráficos hayan terminado de dibujarse.

## Registro de trabajo

1. Confirmadas las nueve llamadas iniciales a `registerMessages` y la carga diferida existente de vistas. La primera apertura de Resumen requiere 169.743 bytes comprimidos de JavaScript frente a 96.181 del acceso. El fragmento de gráficos se descarga en Resumen y queda fuera del acceso.

2. Verificadas las diez entradas directas en los dos idiomas. La recarga con caché válida reutilizó todos los módulos de JavaScript. Desde Configuración se alternó español → inglés → español en cada una de las nueve rutas autenticadas, con la escritura de preferencias simulada. En el acceso se utilizó el selector público.
3. En una navegación interna desde Resumen a Fondos, la referencia descarga otros 26.405 bytes de JavaScript. Volver a Resumen y entrar por segunda vez en Fondos reutiliza los módulos descargados. La serie de navegación interna mide el coste de aplazar esos textos.

## Cómo repetir la medición de entrada

Desde la raíz, con las dependencias de frontend instaladas, compilar y ejecutar el [medidor](../../scripts/measure_frontend_entry.py).

```sh
npm --prefix frontend run build
python3 scripts/measure_frontend_entry.py
```

Para comparar otra compilación se puede pasar como argumento el directorio que contiene su `index.html`. Usar las mismas versiones de Node, Python y zlib para comparar tamaños pequeños. El medidor cuenta cada archivo local de entrada una sola vez. La referencia incluye 46.285 bytes comprimidos de la aplicación y 47.222 del fragmento compartido que Vite denomina `vue-i18n`. El nombre del archivo no identifica el peso exclusivo de la biblioteca de traducción. Para medir también las importaciones dinámicas hace falta abrir cada ruta.

## Alternativas evaluadas

Se hicieron compilaciones exploratorias sobre `f7531f7` con Vite y gzip de nivel 6. Estas cifras orientan la selección de variantes y se comparan solo entre sí. Para los KPI finales se usa el nivel 9 del medidor.

- Separar solo el idioma redujo la entrada de 93,57 a 81,83 kB. Tras dividir los mensajes por ruta en el prototipo, separar además el idioma ahorraba otros 1,32 kB (69,44 a 68,12 kB). Se mantienen ambos idiomas de las secciones visitadas. Así la preferencia devuelta por la sesión y el cambio manual pueden aplicarse sin esperar a otra descarga y se conserva la traducción inglesa de respaldo. El objetivo inicial de cero idiomas inactivos en la entrada queda sin cumplir.
- Usar únicamente el alias de ejecución de `vue-i18n` no redujo el paquete. La precompilación a árboles de sintaxis y la retirada del compilador apenas ahorraron 0,98 kB con todos los mensajes. Se conserva el compilador estándar. Deshabilitar la API heredada y la instalación de componentes globales no usados ahorró unos 2,5 kB en la prueba aislada.
- Aplazar solo la variación mensual ahorró 2,82 kB en el conjunto estático de Resumen. Aplazar también la línea del patrimonio lo redujo de 169,95 a 100,03 kB, pero esa cuenta excluye la descarga dinámica necesaria para pintar la gráfica visible. No se contabiliza como ahorro efectivo. Se conserva la carga actual de gráficos para evitar añadir una dependencia tras recibir el patrimonio.

## Comprobación intermedia por ruta

Con el registro por vista, antes de ajustar las opciones de compilación, la entrada pasó de 93.507 a 66.287 bytes de JavaScript con gzip. En la primera apertura de Resumen, contando también los módulos dinámicos, pasó de 169.743 a 144.904 bytes. El navegador solicitó seis módulos en lugar de cinco en esta ruta, por lo que también hay que medir el tiempo de apertura.

Se compararon los catálogos de `f7531f7` con los nuevos módulos, aplanando los objetos por idioma y clave completa. Las 3.200 cadenas coincidieron sin conflictos. En Chromium se comparó el texto visible de cada ruta mediante una huella SHA-256 en las dos condiciones de caché y los dos idiomas. Las 40 comparaciones coincidieron. Las 18 comprobaciones adicionales tras alternar el idioma en Configuración también coincidieron.

## Resultado de la compilación con la API de composición

Se desactivaron la API heredada y los componentes y directivas globales de `vue-i18n`. Finanzr utiliza `useI18n()` y `legacy: false`. Si una vista pasa a usar componentes como `i18n-t` o la directiva `v-t`, habrá que revisar estas opciones. Los dos ajustes ahorraron otros 2.303 bytes comprimidos. La revisión final eliminó el registro duplicado de las etiquetas de fuentes en Configuración y reutilizó los textos de visibilidad del espacio. Al recompilar, la entrada varió en 9 bytes. Se mantienen los textos dinámicos, la interpolación y los formatos de fechas e importes.

| JavaScript con gzip | Referencia (B) | Fase 5 (B) | Ahorro | Módulos antes → después |
|---|---:|---:|---:|---:|
| Entrada HTML | 93.507 | 63.993 | 31,6 % | 2 → 1 |
| Acceso | 96.181 | 67.761 | 29,5 % | 3 → 2 |
| Resumen | 169.743 | 142.609 | 16,0 % | 5 → 6 |
| Fondos | 184.967 | 161.436 | 12,7 % | 5 → 4 |
| Acciones | 187.133 | 163.838 | 12,4 % | 6 → 5 |
| Cripto | 187.827 | 164.489 | 12,4 % | 6 → 5 |
| Ahorro | 170.766 | 143.756 | 15,8 % | 6 → 6 |
| Inversiones manuales | 170.987 | 144.107 | 15,7 % | 6 → 6 |
| Cartera | 164.322 | 137.482 | 16,3 % | 4 → 4 |
| Inmobiliario | 98.610 | 71.074 | 27,9 % | 3 → 2 |
| Divisas | 164.341 | 136.836 | 16,7 % | 4 → 3 |

Cada ruta incluye la entrada y sus dependencias al abrirla directamente con caché vacía. Las filas no se suman. Los tamaños fueron iguales en español e inglés. Al recargar las diez rutas con caché válida, ambas versiones reutilizaron todo el JavaScript. Esta comparación usa Node 26.5.0, Python 3.12.13 y zlib 1.2.12.

## Tiempo hasta el primer contenido útil

Las series de tiempos y la navegación interna corresponden a la compilación `14d70b0`, anterior a la limpieza de Configuración. La tabla de tamaños recoge la compilación final `fb38d7e`. Se alternó el orden de las dos versiones en 30 parejas por ruta e idioma. Cada apertura en frío se siguió de una recarga con caché. Se registraron 720 navegaciones. Los valores son milisegundos de mediana y percentil 95 por el método del rango más próximo. Los tiempos se toman en el primer fotograma que cumple la condición de visibilidad, con la variación propia del refresco de pantalla.

| Ruta e idioma | Frío, mediana | Frío, p95 | Recarga, mediana | Recarga, p95 |
|---|---:|---:|---:|---:|
| Acceso ES | 32,8 → 31,4 | 35,0 → 32,9 | 26,3 → 27,4 | 27,6 → 30,0 |
| Acceso EN | 33,0 → 31,6 | 34,2 → 32,2 | 26,6 → 26,8 | 28,9 → 28,7 |
| Resumen ES | 65,1 → 67,8 | 77,2 → 70,1 | 60,5 → 26,8 | 62,1 → 27,6 |
| Resumen EN | 65,5 → 68,2 | 71,6 → 71,2 | 61,0 → 26,9 | 63,2 → 29,2 |
| Fondos ES | 74,9 → 73,5 | 78,4 → 89,5 | 31,8 → 29,1 | 43,2 → 34,3 |
| Fondos EN | 77,5 → 74,3 | 96,1 → 88,2 | 35,2 → 29,7 | 44,2 → 31,2 |

En local, Resumen en frío tardó 2,7 ms más en ambos idiomas. Su p95 bajó y la recarga fue más rápida en esta serie. En Fondos el p95 en frío subió 11,1 ms en español y bajó 7,9 ms en inglés. No se puede afirmar que todas las aperturas sean más rápidas. Estas diferencias se volverán a contrastar si cambia el reparto de módulos.

En 15 recorridos internos por versión e idioma, el primer clic desde Resumen a Fondos pasó de 87,6 a 56,1 ms en español y de 87,0 a 45,3 ms en inglés. Esa transición descarga 6.047 bytes más, de 26.405 a 32.452. El total de ambas pantallas baja de 196.148 a 175.057 bytes. Volver a Resumen y repetir la visita a Fondos no descargó más JavaScript. La segunda entrada a Fondos pasó de 15,4 a 15,1 ms en español y de 17,0 a 16,3 ms en inglés.

## Control con red limitada

En Chromium se simularon 5 Mb/s de bajada, 2 Mb/s de subida y 50 ms de latencia. Se ejecutaron seis parejas por ruta e idioma, tanto en frío como con caché. Es una comprobación de sensibilidad a la red local simulada, con una muestra menor que la serie principal.

| Mediana en frío (ms) | Español | Inglés |
|---|---:|---:|
| Acceso | 459,4 → 409,9 | 465,0 → 432,9 |
| Resumen | 657,9 → 614,9 | 675,4 → 617,8 |
| Fondos | 767,6 → 727,3 | 774,7 → 744,4 |

La reducción en frío fue de 30,3 a 57,6 ms en estas seis combinaciones. En caliente la variación de medianas fue de −6,6 a +4,6 ms. En Fondos, 40 ms después de aparecer la fila aún podía cambiar el texto de la página mientras se resolvía la petición posterior de rendimiento. Se repitieron tres parejas por idioma y condición, conservando el instante de medición de la fila y leyendo el texto tras 450 ms. Todas las huellas de texto coincidieron al estabilizarse la vista.

## Dónde registrar nuevos textos

- El [arranque](../../frontend/src/main.ts) registra solo [mensajes comunes y de navegación](../../frontend/src/i18n/shellMessages.ts). El cliente HTTP lee sus mensajes de error directamente. Reservar la entrada para textos necesarios antes de abrir una vista.
- Cada vista importa sus catálogos estáticamente dentro del módulo que el router carga bajo demanda. Llamar a `registerMessages` antes de usar los textos. La [función de registro](../../frontend/src/i18n/index.ts) recuerda cada objeto ya incorporado a la instancia de i18n. Una segunda visita reutiliza las traducciones.
- Si varias rutas utilizan un panel o diálogo, importar el catálogo compartido desde todas las entradas necesarias. Por ejemplo, Configuración puede mostrar las fuentes de patrimonio sin que el usuario haya abierto Resumen. Por eso [esas etiquetas](../../frontend/src/i18n/overviewSourcesMessages.ts) están separadas del resto de la vista.
- Los módulos agregados `coreMessages`, `viewMessagesA` y `sharedMessages` mantienen compatibilidad con las pruebas existentes. Evitar importarlos desde el código de arranque porque volverían a incluir vistas completas. Verificar una entrada directa en frío y alternar ambos idiomas al añadir rutas o mover componentes.

## Punto de partida para la fase 6 · series mensuales y cartera

Empezar por perfilar la [reconstrucción mensual](../../backend/apps/api/overview_queries.py) de Resumen y el [análisis de cartera](../../backend/apps/api/analysis_views.py). La auditoría inicial identificó barridos repetidos por mes y por cuenta. Falta medir cuánto pesan después de las fases 1 a 3. Variar por separado meses de historial, movimientos y número de cuentas, manteniendo fijas las otras dimensiones y las respuestas de mercado.

Registrar mediana, p95, CPU de Python, memoria máxima asignada, sentencias SQL y filas procesadas. Elegir primero el recorrido que más contribuya al tiempo total. Conservar solo cambios con mejora medible y paridad exacta de importes, series, divisas, preferencias y visibilidad por espacio. Introducir cada cambio de cálculo de forma aislada y con revisión independiente.

## Comprobaciones automáticas

Las [pruebas de catálogos](../../frontend/src/i18n/messages.test.ts) descubren los 22 módulos por nombre de archivo. Comprueban las claves de inglés y español y que una clave compartida tenga el mismo texto en todos los módulos de un idioma. Así el orden de apertura de las vistas no determina qué traducción aparece. En una copia temporal se modificó solo la etiqueta inglesa `workspace.private` de un catálogo. Falló la comprobación de solapamiento en inglés e identificó ambos módulos. Las 25 pruebas pasaron con los textos del repositorio.

Las [pruebas de entrada directa](../../frontend/src/i18n/routeCatalogs.test.ts) arrancan cada ruta con una instancia vacía y sin traducciones de respaldo. Comprueban las diez rutas de producción y la vista de diseño de desarrollo, el cambio de idioma, las etiquetas de espacios y la apertura de Configuración. Cada clave que sirve para detectar una precarga también debe existir al visitar su propia ruta. La revisión detectó siete claves de prueba inexistentes y se sustituyeron por claves reales. En una copia sin el registro de Fondos falló únicamente la entrada a Fondos. Se comprobó además que una sesión en inglés prevalece sobre el español guardado en el navegador.

## Cierre de la fase 5

La entrada final pesa 63.993 bytes con gzip, 10.812 por debajo del límite. Las diez pantallas descargan menos JavaScript en frío. La comprobación final repitió las 40 comparaciones de texto y los 18 cambios de idioma sin diferencias. Se mantienen los dos idiomas en cada sección visitada y la carga actual de gráficos. El módulo adicional de Resumen contiene las etiquetas de fuentes compartidas con Configuración.

Pasaron 377 pruebas de frontend en 57 archivos, la comprobación de tipos, el análisis estático, el formato y la compilación. Pasaron también las 24 pruebas unitarias de Python. En PostgreSQL pasaron 334 pruebas de backend y persistió el fallo previo de [datos de demostración](../../backend/tests/test_demo_seed.py#L49) sobre las claves devueltas por la API de cuentas de inversión. Esta fase deja el backend intacto.
