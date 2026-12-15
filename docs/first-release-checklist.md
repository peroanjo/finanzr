# Checklist de la primera release

Estado revisado el 7 de septiembre de 2026. Versión propuesta:
`v0.1.0-alpha.1`, publicada como **pre-release** en GitHub. El nombre sigue
pendiente de confirmación durante la preparación de la release.

Este documento recoge el trabajo pendiente de preparación, no certifica una
auditoría completa del producto. Las comprobaciones deben quedar asociadas al
commit candidato y utilizar exclusivamente datos sintéticos.

## Base ya disponible

- [x] CI con tests de backend sobre PostgreSQL, dominio y frontend, validación
      OpenAPI, lint, tipos y construcción de imágenes de producción.
- [x] Auditorías de dependencias, Gitleaks y CodeQL configurados.
- [x] CI y Security completados correctamente para el commit `e9dfdea`.
- [x] Checks obligatorios para mergear a `main`: `Frontend` y `Backend tests`,
      con la rama actualizada antes del merge; verificado en GitHub.
- [x] Documentación de instalación, despliegue, backups, contribución,
      seguridad y licencia disponible.

## Antes de publicar

### Protección y validación del candidato

- [ ] Alinear la configuración real de checks obligatorios con
      [BRANCH_PROTECTION.md](../.github/BRANCH_PROTECTION.md): actualmente solo
      son obligatorios `Frontend` y `Backend tests`; revisar la incorporación
      de los restantes checks de calidad, dominio, imágenes y seguridad.
- [ ] Seleccionar el commit definitivo y comprobar que todas sus ejecuciones
      de CI y Security terminan correctamente. El resultado actual no sustituye
      la validación del candidato si se introducen cambios posteriores.
- [ ] Realizar una instalación limpia del candidato siguiendo únicamente la
      documentación publicada, incluida la creación del propietario y workspace.
- [ ] Comprobar inicio y cierre de sesión, roles y aislamiento de workspaces,
      operaciones principales e importaciones con fixtures sintéticos.
- [ ] Crear un backup cifrado y restaurarlo en una instalación aislada;
      verificar los datos recuperados y documentar el resultado.
- [ ] Ensayar la actualización desde una revisión anterior compatible y
      documentar la recuperación con código y backup compatibles, incluidas
      las limitaciones de reversión de migraciones.
- [ ] Registrar commit, entorno, comandos, resultados y limitaciones de estas
      pruebas sin incluir secretos, datos reales ni detalles de infraestructura.
- [ ] Obtener revisión independiente de los cambios que afecten a cálculos,
      conversión, importadores, autenticación, permisos, backups, restauración
      o despliegue, conforme a las políticas del proyecto.

### Versionado y notas

- [ ] Establecer una fuente central para la versión de Finanzr y utilizarla
      donde la aplicación exponga su versión, incluida OpenAPI; definir cómo
      se mantiene coherente con los manifiestos y el tag.
- [ ] Añadir una comprobación de coherencia de versión al proceso de release.
- [ ] Convertir el hito preparatorio del [changelog](../CHANGELOG.md) en notas
      reales de la versión, con fecha, funcionalidades, cambios incompatibles
      y limitaciones conocidas; conservar una sección `Unreleased`.
- [ ] Actualizar [SECURITY.md](../SECURITY.md) para describir la línea soportada
      una vez publicada la primera versión.
- [ ] Documentar cómo seleccionar un tag antes de instalar o actualizar.
      El script de despliegue usa el checkout actual y no selecciona releases.

### Documentación que no se desactualice

- [ ] Quitar números de versión redundantes de badges y descripciones de
      tecnologías en README y documentación general. Por ejemplo, el badge
      actual de Django indica 5.2 y el manifiesto declara 6.1.
- [ ] Enlazar manifiestos, lockfiles y Dockerfiles como fuentes de versiones de
      dependencias, en lugar de repetirlas en párrafos.
- [ ] Mantener versiones explícitas cuando sean requisitos de instalación,
      límites de compatibilidad, instrucciones de migración o datos históricos.
- [ ] Añadir un badge dinámico de GitHub Releases cuando exista la primera
      publicación y comprobar que muestra la pre-release si ese es el objetivo.
- [ ] Corregir [licensing.md](licensing.md): las referencias al HTML con CDNs
      y al uso de la captura como cabecera no reflejan los archivos actuales.
- [ ] Resolver con evidencia las casillas pendientes de
      [publication-provenance.md](publication-provenance.md). El repositorio
      ya es público; distinguir comprobaciones históricas de trabajo pendiente,
      sin dar por realizadas auditorías ni aprobaciones no documentadas.
- [ ] Revisar el [roadmap](roadmap.md) y contrastar sus pendientes de OpenAPI,
      tipos de frontend, DTOs, IDs y refactorización con el código actual.
      Marcar lo terminado y separar defectos bloqueantes de mejoras posteriores.

### Reproducibilidad y distribución

- [ ] Fijar las dependencias resueltas del backend mediante un mecanismo
      reproducible. Actualmente se utilizan rangos y no hay un lockfile de Python.
- [ ] Registrar las versiones o digests de imágenes base y las dependencias
      utilizadas para construir el candidato.
- [ ] Completar el inventario de licencias y avisos de dependencias resueltas,
      incluidas las transitivas y fuentes; conservar los avisos necesarios en
      los artefactos distribuidos.
- [ ] Revisar las actualizaciones de dependencias abiertas y decidir cuáles
      entran en el candidato; no es necesario incorporar todas para publicar.
- [ ] Confirmar el alcance inicial de distribución: código versionado que se
      construye con Compose es suficiente para la primera alpha.

## Publicación

- [ ] Integrar la preparación mediante PR y esperar los checks del commit final.
- [ ] Crear el tag de versión sobre ese commit validado.
- [ ] Preparar una GitHub Release con funcionalidades, limitaciones,
      instalación, actualización y recuperación, enlazando la documentación.
- [ ] Revisar el borrador y publicarlo como **pre-release**.
- [ ] Verificar que el tag, los archivos descargables, las notas y los enlaces
      de instalación corresponden a la misma versión.

## Mejoras posteriores que no bloquean la primera alpha

- Publicar imágenes versionadas en GHCR para simplificar instalaciones.
- Automatizar la preparación de borradores y artefactos cuando el procedimiento
  manual esté validado.
- Ampliar pruebas de navegador de los flujos principales.
- Continuar refactorizaciones y presupuestos de complejidad, duplicación,
  cobertura y bundle según necesidades medidas.

## Evidencia del candidato

Completar durante la ejecución del checklist:

| Dato | Resultado |
| --- | --- |
| Versión y commit | Pendiente |
| CI y Security | Pendiente para el candidato definitivo |
| Instalación limpia | Pendiente |
| Flujos principales e importaciones sintéticas | Pendiente |
| Backup y restauración aislada | Pendiente |
| Actualización y recuperación | Pendiente |
| Inventario de dependencias y licencias | Pendiente |
| Revisión de cambios de riesgo | Pendiente según alcance |
| Limitaciones conocidas | Pendiente |
