# myl-meta

Analitica del metajuego competitivo de Mitos y Leyendas, a partir de resultados
publicos de torneos ingeridos desde la API GraphQL de Mitos y Leyendas
(`api2.myl.cl`) hacia un DuckDB local (`data/myl_meta.duckdb`).

El proyecto apunta al formato **Primer Bloque · Racial Edición**
(`gameId = 4`, `Format.name = "Racial Edición"` — ver `docs/f0-resultado.md`
para el detalle de cómo se verificó ese mapeo contra la API real).

## Instalación

Requiere Python 3.12+.

```bash
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"
```

## Autenticación: no se requiere token

`MYL_TOKEN` existe como variable de entorno opcional (`os.environ.get("MYL_TOKEN")`
en `myl_meta/cli/main.py`), pero **no hace falta configurarla**. Se verificó
contra la API real (`docs/f0-resultado.md`, §1) que los headers que arma
`build_headers` bastan por sí solos — el cliente trae datos reales sin sesión
de usuario. Si en el futuro la API empezara a exigir un token, bastaría con
exportar `MYL_TOKEN` antes de correr cualquier comando `sync`.

## Buen comportamiento con la API ajena

- **Solo lectura.** Todas las queries GraphQL que emite este proyecto son de
  consulta (`TournamentListV2`, `allTournamentRounds`, etc.). El cliente
  nunca ejecuta mutaciones contra `api2.myl.cl`.
- **Self-throttled.** Todo tráfico pasa por un rate limiter (`--rate`,
  default 1 request/segundo) para no sobrecargar un servidor de terceros.
  La CLI rechaza explícitamente valores que desactivarían el límite
  (`--rate 0`, negativos, `inf`, `nan`) — ver el comentario en
  `myl_meta/cli/main.py::RateOption`.

## Uso

```bash
# Crea data/myl_meta.duckdb y aplica el esquema (idempotente)
myl-meta init

# Trae el listado de torneos (todos los formatos de gameId=4).
# Idempotente, no reanudable: cada corrida vuelve a recorrer el listado
# completo desde la página 1 (no hay columna de estado que recuerde dónde
# quedó una corrida anterior).
myl-meta sync tournaments [--rate 1.0] [--game-id 4] [--limit 50] [--max-pages N]

# Trae rondas + matches de los torneos ya sincronizados, filtrando por formato.
# Reanudable: solo procesa torneos pendientes (no terminales o nunca sincronizados).
myl-meta sync rounds [--rate 1.0] [--format-name "Racial Edición"] [--batch-size 100]

# Trae standings (posiciones finales) por torneo
myl-meta sync standings [--rate 1.0] [--format-name "Racial Edición"]

# Corre las tres ingestas anteriores en orden. Repetirlo es seguro (no
# duplica datos): la fase de tournaments siempre vuelve a recorrer el
# listado completo desde la página 1 (idempotente, no reanudable), mientras
# que rounds y standings sí retoman solo lo pendiente (reanudables).
myl-meta sync all [--rate 1.0] [--format-name "Racial Edición"] [--max-pages N] [--batch-size 100]

# Valida el supuesto de que los matches se juegan al mejor de 3 (bo3) sobre
# los datos ya ingeridos
myl-meta check bo3
```

### Opciones

| Opción | Comandos | Default | Notas |
|---|---|---|---|
| `--db` | todos | `data/myl_meta.duckdb` | Ruta al archivo DuckDB. |
| `--rate` | `sync *` | `1.0` | Requests/segundo contra la API (rango `0.01`–`100`, no acepta `0`/`inf`/`nan`). |
| `--game-id` | `sync tournaments` | `4` | `gameId` de la API (`4` = "Primer Bloque"). |
| `--limit` | `sync tournaments` | `50` | Torneos por página en `TournamentListV2`. |
| `--max-pages` | `sync tournaments`, `sync all` | `None` (todas) | Tope de páginas a recorrer; `None` recorre todo el histórico disponible. |
| `--format-name` | `sync rounds`, `sync standings`, `sync all` | `"Racial Edición"` | Filtro de formato para rondas/standings. |
| `--batch-size` | `sync rounds`, `sync all` | `100` | Torneos por lote en `allTournamentRounds(filter: {tournamentId_in: ...})`. `100` es el punto medido como mejor compromiso: ~4.9s por request a ese tamaño, ~14.7s a `300` (el servidor se pone más pesado con lotes más grandes). |

## Cuánto tarda una corrida

`sync rounds` (y por lo tanto `sync all`) es la parte larga: un request por
lote de torneos, no por ronda individual, gracias al batching de
`allTournamentRounds(filter: { tournamentId_in: [...] })`. Aun así, contra
~3000 torneos del formato objetivo, la corrida real registrada tomó
**~36 minutos** a `--rate 1.0` (1 request/segundo). `sync tournaments` es
mucho más rápida: un request por página de `--limit` torneos (80 páginas
para los 4000 torneos más recientes ingeridos en la corrida real).

`sync rounds` y `sync standings` son **reanudables**: se apoyan en columnas
de estado (`tournaments.rounds_synced`, `tournaments.standings_synced`) para
solo pedir lo que falta, así que interrumpir una corrida y repetir el mismo
comando continúa donde quedó en vez de repetir trabajo. `sync tournaments`
es **idempotente pero no reanudable**: no hay columna de estado que recuerde
en qué página quedó, así que cada corrida vuelve a recorrer el listado
completo desde la página 1 (repetirla es seguro — no duplica filas — pero
no continúa desde donde se interrumpió).

## Resultados de la ingesta

- `docs/f0-resultado.md` — verificación de supuestos contra la API real
  (token, `gameId`, `Format.name`, estados de torneo) antes de construir el
  ingest.
- `docs/f1-resultado.md` — resultado de la corrida real: volumen ingerido,
  distribución de marcadores bo3, estimación derivada de quién gana el
  juego 2, detalle de cuarentena, verificación de idempotencia y las
  limitaciones de los datos para la fase de analítica.

## Tests

```bash
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m ruff check myl_meta/
```
