# 01 · Auditoría de arquitectura post-optimización y hoja de ruta de refactorización

Rama `refactor/architecture-boundaries` · referencia `bf66689` (`dev`) · [Arquitectura documentada](../architecture.md) · [Arquitectura objetivo](../optimization/03-target-architecture.md)

## 1. Foto estructural del repositorio

Medición directa sobre `bf66689` (excluyendo migraciones, `dist/`, `node_modules/` y cachés):

| Área | Líneas (producción) | Archivos | Tests |
|---|---:|---:|---:|
| Backend (`backend/apps/`) | 11.151 | 112 | 14.476 L / 49 archivos |
| Dominio e importadores (`finanzr/`) | 2.498 | 20 | — |
| Frontend (`frontend/src/`) | 44.403 | 110 | 15.128 L / 57 archivos |

**Fortalezas confirmadas:**
- El grafo estático de importaciones de `backend/apps/api/` tiene **0 ciclos**.
- `finanzr/domain/` está **100 % libre de Django** (solo dos importaciones opcionales con respaldo en `finanzr/importers/i18n.py`).
- Toda la batería de pruebas, tipado y lint arranca al **100 % en verde** (356 pruebas PostgreSQL 17, 28 de dominio, 377 de frontend, 0 errores en `mypy`, Ruff, `vue-tsc` y ESLint).

## 2. Hallazgos en Backend y Dominio

### Fronteras de responsabilidad cruzadas

| Módulo | Tamaño | Problema verificado |
|---|---:|---|
| [schemas.py](../../backend/apps/api/schemas.py) | 989 L (94 clases) | Concentra contratos HTTP de 9 dominios distintos (importado por 8 archivos). Mezcla validación de entrada con política de identificadores. |
| [uploads.py](../../backend/apps/api/uploads.py) | 374 L (`upload` 116 L) | Mezcla validación multipart/HTTP, autorización (resuelta dos veces en `upload_for_account`), detección SHA-256, despacho de parser, persistencia atómica y formato de respuesta. `parse_source()` no tiene ningún llamador en el repositorio. |
| [transaction_views.py](../../backend/apps/api/transaction_views.py) | 334 L (`save_manual_transaction` 171 L) | Reglas de escritura (espacio propietario, colisiones de `external_id`, desvinculación de lote, clasificación Saveback, instantánea FX y guardado atómico) incrustadas en la vista HTTP. |
| [instrument_views.py](../../backend/apps/api/instrument_views.py) | 413 L (`create` 138 L, `update` 107 L) | Flujos transaccionales de catálogo (bloqueos, uso entre espacios, conflictos de identificadores) dentro de las vistas HTTP. |
| [account_views.py](../../backend/apps/api/account_views.py) | 476 L | Borrado en cascada dentro de la vista; duplicación de selección, normalización de fin de mes, FX y mapeo upsert entre saldos de ahorro e inversión manual. `find_traded_account` decide permisos mirando `request.method`. |
| [auth.py](../../backend/apps/api/auth.py) | 421 L | Lógica de invitaciones (roles, hash de token, expiración, aceptación atómica) y preferencias en la capa HTTP; `privacy.py` y `workspace_views.py` importan `user_payload()` desde `auth.py`. |
| Informes (`overview_queries.py`, `analysis_views.py`, `performance_views.py`) | 403 / 280 / 243 L | `_traded_source_history` (209 L), `portfolio_analysis` (118 L) e `investment_performance` (140 L) dependen de `Request` de DRF y mezclan lectura, reglas de negocio (Saveback repetido en 3 sitios) y proyección. |

### Otros detalles de limpieza en backend
- `transaction_row()` en [transaction_projection.py](../../backend/apps/api/transaction_projection.py) vuelve a leer campos desde la proyección privada en español.
- `uploads.py` devuelve la clave en español `pares_ignorados` en la respuesta pública de Kraken (no tocar sin decisión de contrato).

## 3. Hallazgos en Frontend

### Desglose de los archivos Vue más grandes

| Archivo | Total | `<script>` | `<template>` | `<style>` | Principal causa de tamaño |
|---|---:|---:|---:|---:|---|
| [CurrenciesView.vue](../../frontend/src/views/CurrenciesView.vue) | 2.141 | 381 | 493 | 1.259 | CSS (incluye **244 líneas de CSS muerto** de movimientos) |
| [CryptoView.vue](../../frontend/src/views/CryptoView.vue) | 1.838 | 993 | 476 | 361 | Estado, carreras de peticiones y diálogo de cuenta |
| [RealEstateView.vue](../../frontend/src/views/RealEstateView.vue) | 1.737 | 526 | 408 | 795 | CSS inline |
| [FundsView.vue](../../frontend/src/views/FundsView.vue) | 1.569 | 921 | 440 | 200 | Estado, carreras de peticiones y diálogo de cuenta |
| [StocksView.vue](../../frontend/src/views/StocksView.vue) | 1.504 | 829 | 432 | 235 | Estado, carreras de peticiones y diálogo de cuenta |
| [PortfolioView.vue](../../frontend/src/views/PortfolioView.vue) | 1.501 | 409 | 417 | 667 | CSS inline |
| [CryptoCandlestickChart.vue](../../frontend/src/components/CryptoCandlestickChart.vue) | 1.300 | 585 | 387 | 320 | Geometría del gráfico e interacción |
| [InvestmentBalancesView.vue](../../frontend/src/views/InvestmentBalancesView.vue) | 1.221 | 540 | 674 | 0 | Plantilla (dos diálogos inline de 158 L) |
| [SavingsView.vue](../../frontend/src/views/SavingsView.vue) | 1.167 | 537 | 623 | 0 | Plantilla (dos diálogos inline de 153 L) |

### Duplicación y código muerto verificado en Frontend
- **244 líneas de CSS muerto** en [CurrenciesView.vue](../../frontend/src/views/CurrenciesView.vue#L1276) (líneas 1276–1479 y 2073–2112): reglas de movimientos cuyas clases ya no existen en el marcado.
- **Coordinación repetida en Fondos, Acciones y Cripto:** `syncAccountUrl` es idéntico en las 3 vistas; el ciclo de generaciones y descarte de respuestas obsoletas de rendimiento/gráfico se repite 6 veces; la apertura, cierre, guardado y borrado del diálogo de cuenta ocupa 87 / 76 / 88 líneas en cada vista; el refresco de precios y delegados de movimientos se repiten en las 3.
- **CSS de tarjetas de rendimiento:** 74 líneas en `StocksView.vue` y 83 líneas equivalentes en `CryptoView.vue`, además de CSS de diálogos y tablas repetido.
- **Tipos y estado:** [types/api.ts](../../frontend/src/types/api.ts) (461 L) define tres interfaces de cuenta idénticas de 9 líneas cada una; `summaryRevision` en [session.ts](../../frontend/src/stores/session.ts#L91) no tiene ningún lector en `frontend/src/`.

## 4. Hoja de ruta de refactorización priorizada

Cada fase es independiente, reversible y exige mantener **0 regresiones** en las 761 pruebas actuales (356 PG17 + 28 dominio + 377 frontend), sin cambios de contrato público ni migraciones.

| Fase | Área | Alcance | Riesgo | KPI de aceptación |
|---:|---|---|---|---|
| **A1** | Backend | Dividir `schemas.py` por dominio manteniendo nombres OpenAPI | Bajo | Módulo de serializer máximo ≤ 250 L; 0 imports del agregado; esquema OpenAPI idéntico |
| **A2** | Frontend | Eliminar CSS muerto de `CurrenciesView.vue` y limpiar `summaryRevision` sin lector | Bajo | −244 L de CSS muerto; `CurrenciesView.vue` ≤ 1.897 L; tests de divisas intactos |
| **A3** | Frontend | Extraer composable de generaciones/descarte y diálogo de cuenta + `syncAccountUrl` + DTO único de cuenta en Fondos/Acciones/Cripto | Medio | −275 L o más combinadas en las 3 vistas; 1 mecanismo de generaciones y 1 componente de diálogo; 100 % tests de carreras e importadores en verde |
| **A4** | Backend | Extraer ejecución de importaciones de `uploads.py` a `apps/imports/services.py` (y retirar `parse_source()` sin uso) | Alto | `upload()` ≤ 45 L; pruebas de servicio sin HTTP cubriendo duplicados, rollback, catálogo e incidencias; revisión independiente |
| **A5** | Backend | Extraer escrituras financieras (`transaction_views.py`, `instrument_views.py`, `account_views.py`) a servicios de aplicación y unificar mapeo de snapshots | Alto | Handlers objetivo ≤ 60 L; 1 mapeo compartido de snapshots; revisión independiente |
| **A6** | Frontend | Unificar carcasa/CSS de panel de rendimiento entre Acciones, Cripto y Fondos | Medio | Cada vista de inversión < 1.600 L; −40 L o más de CSS combinado |
| **A7** | Backend | Desacoplar `overview_queries.py`, `analysis_views.py` y `performance_views.py` de `Request` y unificar política Saveback | Alto | `_traded_source_history()` ≤ 80 L; cálculos ejecutables sin `Request`; preservar presupuestos SQL y paridad JSON |
| **A8** | Backend | Extraer invitaciones y proyección de sesión fuera de `auth.py` + actualizar [docs/architecture.md](../architecture.md) | Alto | 0 imports de `auth.py` desde `privacy.py` o `workspace_views.py`; documentación alineada |
