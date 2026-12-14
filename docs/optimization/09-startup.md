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
3. En una navegación interna desde Resumen a Fondos, la referencia descarga otros 26.405 bytes de JavaScript. Volver a Resumen y entrar por segunda vez en Fondos reutiliza los módulos descargados. Se comprobará si el trabajo aplazado añade peticiones o espera en ese recorrido.

## Cómo repetir la medición de entrada

Desde la raíz, con las dependencias de frontend instaladas, compilar y ejecutar el [medidor](../../scripts/measure_frontend_entry.py).

```sh
npm --prefix frontend run build
python3 scripts/measure_frontend_entry.py
```

Para comparar otra compilación se puede pasar como argumento el directorio que contiene su `index.html`. Usar las mismas versiones de Node, Python y zlib para comparar tamaños pequeños. El medidor cuenta cada archivo local de entrada una sola vez. La referencia incluye 46.285 bytes comprimidos de la aplicación y 47.222 del fragmento compartido que Vite denomina `vue-i18n`. El nombre del archivo no identifica el peso exclusivo de la biblioteca de traducción. Para medir también las importaciones dinámicas hace falta abrir cada ruta.
