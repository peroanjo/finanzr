# 01 · Línea base técnica de Finanzr

13 de diciembre de 2026 · revisión `4c218a9` · [Diagnóstico](02-current-architecture.md) · [Objetivo](03-target-architecture.md) · [Plan](04-roadmap.md)

**Primera prioridad de rendimiento.** Al activar todas las fuentes, cada precio histórico adicional provoca tres sentencias SQL en cada uno de los dos lectores de patrimonio del caso probado. Con tres instrumentos y 730 precios por instrumento se ejecutaron 6.665 sentencias por lector. Un ensayo temporal que reutilizó el ámbito del instrumento dentro de cada petición ejecutó 104 y devolvió el mismo JSON. El ensayo no está integrado en la aplicación.

## PostgreSQL y API

Python 3.12.13, Django 5.2.17 y PostgreSQL 17 en un contenedor local desechable. Se usó [api_context](../../backend/tests/conftest.py), un propietario autenticado mediante APIClient, las siete fuentes activas y tres instrumentos en EUR, uno por clase. Se replicó cada precio original hacia atrás a intervalos diarios, con cierre constante. Las preferencias iniciales excluyen los tres tipos cotizados. Este escenario sirve para aislar el coste del histórico.

| Precios por instrumento | SQL por lector | Mediana de summary | Mediana de net-worth-history | SQL por lector en el ensayo | Medianas en el ensayo, mismo orden |
|---:|---:|---:|---:|---:|---:|
| 1 | 104 | 73,1 ms | 79,3 ms | 104 | 72,1 / 71,2 ms |
| 30 | 365 | 280,7 ms | 286,3 ms | 104 | 75,2 / 75,0 ms |
| 730 | 6.665 | 4.952,1 ms | 7.751,9 ms | 104 | 210,4 / 211,6 ms |

Una petición instrumentada por caso contó sentencias mediante `execute_wrapper`. Después se midieron 11 GET secuenciales sin instrumentación por ruta. Los tiempos incluyen Django, la conexión local a PostgreSQL y la serialización. Excluyen acceso HTTP externo, autenticación real, proxy y navegador. Las series 1→30 y 1→730 partieron de bases independientes. La fila de un día procede de la primera serie. En la segunda, el control de un día dio 65,6 / 63,2 ms y el ensayo 217,4 / 229,0 ms. Hubo carga concurrente de otras pruebas. **Comparar primero recuentos**, sin interpretar el cociente de tiempos como aceleración garantizada.

Al repetir la sonda publicada para 1 y 30 días se confirmaron los mismos recuentos y la igualdad del JSON. Con 30 días las medianas de referencia de esa repetición fueron 709,3 y 779,0 ms, frente a 201,2 y 220,8 ms en el ensayo. La variabilidad refuerza la elección del recuento SQL como criterio de regresión.

Con 730 días, las dos solicitudes suman 13.330 sentencias y la lectura inmobiliaria añade 6. Las peticiones se lanzan en paralelo, por lo que sumar sus medianas no estima la espera del usuario. A igualdad de instrumentos, el recuento observado sigue 104 + 9 × (días − 1). Faltan casos con múltiples propietarios, cambios de divisa y más movimientos.

| GET bajo /api/ | SQL con 1 / 730 días | Bytes JSON con 1 / 730 días | Mediana con 1 / 730 días, ms |
|---|---:|---:|---:|
| summary | 104 / 6.665 | 658 / 663 | 65,6 / 4.952,1 |
| net-worth-history | 104 / 6.665 | 463 / 10.031 | 63,2 / 7.751,9 |
| real-estate | 6 / 6 | 479 / 479 | 3,3 / 8,7 |
| fund-analysis | 35 / 35 | 396 / 396 | 22,1 / 48,9 |
| fund-prices | 23 / 23 | 314 / 314 | 15,0 / 36,4 |
| orders | 5 / 5 | 615 / 615 | 3,2 / 3,4 |

### Sonda reproducible

Desde la raíz, preparar un directorio temporal con `cp backend/tests/conftest.py "$D/"` tras ejecutar `D=$(mktemp -d)`. Guardar el bloque en `$D/test_probe.py`. Usar las variables de una instancia PostgreSQL desechable como en [CI](../../.github/workflows/ci.yml), con permiso para crear la base de pruebas. Ejecutar `DJANGO_SETTINGS_MODULE=config.settings.development PYTHONPATH=backend:. python -m pytest -c pyproject.toml -q -s "$D/test_probe.py"`. La variante siguiente reúne referencia y ensayo en una ejecución y verifica igualdad de resultados. La medición original los ejecutó por separado. Para medir solo la referencia de otras rutas, ampliar la lista y omitir la variante experimental.

```python
from datetime import timedelta
from statistics import median
from time import perf_counter

import pytest
from django.db import connection
from apps.api import overview_queries as overview
from apps.common.models import SummaryPreference
from apps.common.summary_preferences import SUMMARY_SOURCE_KEYS
from apps.market_data.models import MarketPrice


@pytest.mark.django_db
@pytest.mark.parametrize("days", [1, 30, 730])
def test_probe(api_context, monkeypatch, days):
    assert connection.vendor == "postgresql"
    client, user = api_context
    SummaryPreference.objects.create(
        user=user,
        workspace=user.memberships.get().workspace,
        included_sources=list(SUMMARY_SOURCE_KEYS),
    )
    seeds = list(MarketPrice.objects.all())
    assert len(seeds) == 3
    MarketPrice.objects.bulk_create(
        [
            MarketPrice(
                instrument_id=p.instrument_id,
                quoted_at=p.quoted_at - timedelta(days=i),
                granularity=p.granularity,
                close=p.close,
                currency=p.currency,
                source=p.source,
            )
            for p in seeds
            for i in range(1, days)
        ]
    )
    original = overview.market_scope

    def scoped(request, instrument_id):
        memo = request.__dict__.setdefault("_probe", {})
        if instrument_id not in memo:
            memo[instrument_id] = original(request, instrument_id)
        return memo[instrument_id]

    def record(execute, sql, params, many, context):
        queries.append(sql)
        return execute(sql, params, many, context)

    for url in ("/api/summary", "/api/net-worth-history"):
        for resolver in (original, scoped):
            monkeypatch.setattr(overview, "market_scope", resolver)
            queries = []
            with connection.execute_wrapper(record):
                response = client.get(url)
            assert response.status_code == 200
            if resolver is original:
                reference = response.json()
            else:
                assert response.json() == reference
            elapsed = []
            for _ in range(11):
                start = perf_counter()
                assert client.get(url).status_code == 200
                elapsed.append((perf_counter() - start) * 1000)
            print(
                days, url, resolver.__name__, len(queries), len(response.content), median(elapsed)
            )
```

## Frontend de producción

Node 26.5.0. Ejecutar `cd frontend && npm run build -- --manifest`. Para cada ruta se toma la unión de `index.html` y la entrada de la vista en `dist/.vite/manifest.json`, siguiendo recursivamente `imports` y agregando `file` y `css` una vez por archivo. Se excluyen `dynamicImports`, fuentes, HTML, imágenes y respuestas API. Suma de bytes con gzip nivel 6 por archivo, en kB decimales. Son dependencias estáticas estimadas para entrada directa con caché vacía.

| Entrada | JS sin comprimir | JS gzip | CSS gzip |
|---|---:|---:|---:|
| Base común | 292,6 | 93,4 | 13,8 |
| Inicio de sesión | 300,2 | 96,1 | 17,3 |
| Resumen | 513,8 | 169,7 | 15,5 |
| Fondos | 571,3 | 184,2 | 22,9 |
| Acciones | 575,7 | 186,4 | 23,1 |
| Cripto | 577,6 | 187,1 | 23,8 |
| Ajustes | 354,6 | 109,7 | 21,2 |

El fragmento compartido de gráficos pesa 190,4 kB JS sin comprimir y unos 65 kB comprimido. Está incluido en el cálculo de Resumen. Las cifras de las rutas no son acumulables al navegar.

## Estructura y pruebas

Archivos seguidos por Git, líneas físicas con `splitlines()`, sin migraciones, `*.test.*` ni directorios `test/`. Se incluyen comentarios, estilos, traducciones y líneas vacías.

| Alcance | Archivos | Líneas |
|---|---:|---:|
| frontend/src, Vue, TS y CSS | 95 | 43.436 |
| backend/apps, Python | 112 | 10.903 |
| finanzr, Python | 19 | 2.076 |

Divisas tiene 2.137 líneas, de las cuales 378 preceden al cierre de script. Cripto tiene 1.797 y 970 respectivamente, Fondos 1.528 y 898, Acciones 1.465 y 808. La longitud total mezcla lógica y presentación. Como indicador de ramificación, contar nodos Python `If`, `For`, `While`, `IfExp` y `ExceptHandler` con `ast.walk` por función da 37 en `_traded_source_history`, 27 en `save_manual_transaction` y 23 en `create_instrument`. Este recuento orienta la revisión y no equivale a complejidad ciclomática.

| Comprobación | Resultado |
|---|---|
| `python -m unittest discover -s tests` | 24 correctas |
| `PYTHONPATH=backend:. DJANGO_SETTINGS_MODULE=config.settings.test python -m pytest -q backend/tests` | SQLite, 315 correctas, 2 omitidas y 1 fallo |
| Misma orden con `config.settings.development` y PostgreSQL desechable | 317 correctas y 1 fallo |
| `npm test` desde frontend | 310 correctas en 56 archivos |
| `npm run build` | Tipos y compilación correctos |
| `vue-tsc --noEmit --noUnusedLocals --noUnusedParameters` adicional | Dos parámetros resolve sin uso en FundsView.test.ts, líneas 1126 y 1130 |

El fallo compartido es [test_demo_seed.py, línea 49](../../backend/tests/test_demo_seed.py#L49). El test espera cinco claves y la respuesta incluye también `workspace_id` y `workspace_name`. Las aserciones posteriores quedan sin ejecutar. No se modificó la prueba.

Cobertura de sentencias con coverage.py 7.18.0, `coverage run --source=backend/apps,finanzr -m pytest -q backend/tests` sobre SQLite, seguido de `coverage run --append --source=backend/apps,finanzr -m unittest discover -s tests` y `coverage report --omit='*/migrations/*'`. Se ejecutaron 5.751 de 6.360 sentencias (90 % redondeado), con 92 % en overview_queries, 96 % en sharing y 87 % en uploads. La ejecución incluye el fallo demo. Quedan pendientes cobertura de ramas y frontend, cuantificación global de duplicados y dependencias sin uso, memoria, CPU y navegación real según el [protocolo](04-roadmap.md).
