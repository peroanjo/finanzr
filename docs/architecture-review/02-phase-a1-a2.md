# 02 · Fases A1 y A2 · Serializers por dominio y limpieza de código muerto

Rama `refactor/architecture-boundaries` · commits `17a934b` (A1) y `b1404ca` (A2) · [Auditoría](01-post-optimization-audit.md)

## Fase A1 · División de `schemas.py` por dominio (Backend)

Se reemplazó el archivo monolítico `backend/apps/api/schemas.py` (989 líneas, 94 clases de serializer, 8 archivos importadores) por el paquete [backend/apps/api/schemas/](../../backend/apps/api/schemas/) con 11 módulos por dominio (`__init__.py` vacío de 1 línea, sin reexportaciones agregadas):

| Módulo | Líneas | Módulo | Líneas |
|---|---:|---|---:|
| `instruments.py` | 200 | `real_estate.py` | 87 |
| `accounts.py` | 152 | `common.py` | 80 |
| `auth.py` | 129 | `overview.py` | 41 |
| `market.py` | 122 | `imports.py` | 18 |
| `portfolio.py` | 113 | `budget.py` | 15 |
| `transactions.py` | 97 | `__init__.py` | 1 |

### KPI de aceptación · Fase A1

| KPI | Antes | Después | Objetivo |
|---|---:|---:|---:|
| Módulo de serializer más grande | 989 L | **200 L** (−79,8 %) | ≤ 250 L |
| Importaciones del módulo agregado | 8 | **0** | 0 |
| Paridad OpenAPI JSON (`400.881` B) | `20a2f114c2e8…` | **`20a2f114c2e8…`** (byte a byte) | 100 % idéntico |
| Backend SQLite | 354/354 | **354 superadas, 2 omitidas, 0 fallos** | 0 regresiones |
| `mypy backend finanzr` | 0 errores | **0 errores** (203 archivos) | 0 errores |
| Ruff lint y formato | 0 avisos | **0 avisos** (183 archivos backend) | 0 avisos |

## Fase A2 · CSS muerto en `CurrenciesView.vue` y `summaryRevision` (Frontend)

Se retiraron 49 selectores muertos de movimientos en [CurrenciesView.vue](../../frontend/src/views/CurrenciesView.vue) (incluyendo reglas móviles y entradas muertas en selectores compuestos) y el contador sin lector `summaryRevision` en [session.ts](../../frontend/src/stores/session.ts).

### KPI de aceptación · Fase A2

| KPI | Antes | Después | Objetivo |
|---|---:|---:|---:|
| Líneas en `CurrenciesView.vue` | 2.141 L | **1.893 L** (−248 L) | ≤ 1.897 L |
| Líneas en `session.ts` | 119 L | **117 L** (0 refs a `summaryRevision`) | Limpio |
| Vitest (`frontend/`) | 377/377 | **377/377** (57 archivos) | 0 regresiones |
| `vue-tsc`, ESLint, Prettier, `npm run build` | Correctos | **Correctos** | 0 errores |

## Siguiente paso propuesto · Fases A3 (Frontend) y A4 (Backend)

Al igual que A1 y A2, **A3** (Frontend: composable de generaciones/descarte, diálogo de cuenta compartido, `syncAccountUrl` y DTO único en Fondos, Acciones y Cripto) y **A4** (Backend: extraer ejecución de importaciones de `uploads.py` a `apps/imports/services.py` con pruebas de servicio sin HTTP y revisión independiente) tocan árboles disjuntos y pueden ejecutarse en paralelo o secuencialmente.
