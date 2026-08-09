# Estado del proyecto y trabajo pendiente

Este documento recoge lo que el proyecto **puede** y **no puede** responder hoy, las
trampas que ya encontramos en los datos, y lo que hace falta para la fase de análisis.
Está escrito para que alguien que retome el proyecto en seis meses no repita el trabajo
de descubrimiento.

Fecha de corte: 2026-08-07. Datos ingeridos: 2026-02-10 a 2026-08-28.

---

## 1. Lo que la fuente sí da

| Dato | Dónde | Nota |
|---|---|---|
| Torneos, formato, estado, tienda, fecha | `tournaments` | 4.002 filas |
| Rondas por torneo | `rounds` | 10.141 |
| Partidas con marcador | `matches` | 82.709 |
| Raza de cada lado | `matches.player_race_id`, `opponent_race_id` | resuelta a nombre en `races` |
| Identidad estable del jugador | `matches.player_person_id` → `players.id` | `players.code` es el identificador público |
| Clasificación final | `standings` | 41.479, de la última ronda de cada torneo |

## 2. Lo que la fuente NO da

- **No hay decklists.** La API registra la *raza* de cada jugador, nunca sus cartas.
  «Qué mazos se juegan» solo puede responderse a nivel de raza. Bajar a cartas exige
  otra fuente.
- **No hay registro del dado ni del orden de turno.** Ninguna operación de la API lo
  expone, y el juez solo reporta el marcador agregado del match. Ver §4.
- **No hay registro juego por juego.** Solo el marcador final (2-0, 2-1, 1-1…).
- **La introspección del schema está bloqueada.** El gate rechaza `__schema` y
  operaciones que el SPA no usa. Los campos disponibles se descubren probando.

## 3. Trampas de los datos — leer antes de escribir cualquier consulta

**Los byes son partidas fantasma.** Se registran como un match contra un oponente sin
raza, `reported = true`, `draw = false`, y el jugador gana siempre: 3.851 de 3.851.
Cualquier análisis que despliegue las partidas por lado crea un oponente que pierde el
100% de las veces y aparece como si fuera una raza más. **Usar `WHERE NOT is_bye`.**

**Los empates son el 14,5% de las partidas.** Un winrate calculado como
`victorias / partidas` ignorando empates está sesgado. Contarlos como medio punto.

**El supuesto «al mejor de 3» se cumple en el 83,6%.** El resto son rondas cortadas por
tiempo (1-1, 1-0, 0-0). `myl-meta check bo3` mide esto sobre los datos ingeridos.

**`reported` y `draw` llegan como enteros 0/1**, no booleanos.

**El campo `rounds` del torneo es una intención, no un hecho.** Hay torneos que declaran
rondas y cuya lista de rondas viene vacía.

**Existen `raceId` sin nombre.** El id 0 devuelve `Race: null` desde la propia API
(8 partidas, 2 torneos). No es un fallo de ingesta.

## 4. El dado: qué se puede y qué no

La fuente no registra quién ganó el dado. Pero **el juego 2 lo empieza quien perdió el
juego 1**, así que el marcador permite un estimador derivado:

- un 2-0 ⟹ quien partió el juego 2 lo **perdió**
- un 2-1 ⟹ quien partió el juego 2 lo **ganó** (vale para los dos órdenes posibles)

Medido sobre 69.147 partidas decisivas: **quien parte el juego 2 gana el 49,55%**,
IC 95% [49,18 – 49,92].

**Limitaciones que cualquier reporte debe declarar junto al número:**

1. Mide el juego 2, no el juego 1 — que es el que decide el dado real.
2. Está **confundido**: quien parte el juego 2 es por definición quien acaba de perder
   el juego 1, o sea el jugador más débil en promedio. El estimador mezcla la ventaja
   de partir con una desventaja de habilidad y no las separa.
3. Etiquetarlo siempre como *estimación derivada*, distinta de un dado observado.

## 5. Banlists: el problema de segmentación

Las banlists cambian **aproximadamente cada mes**, y cada una puede alterar el metajuego
por completo. **Cualquier métrica agregada sobre varios periodos es engañosa.**

- Fuente de la serie: un post por banlist en
  `blog.myl.cl/banlist-general-mitos-y-leyendas-DD-MM-YYYY/`, cada uno con una sección
  *Primer Bloque – Racial Edición*. Serie mensual desde **diciembre 2024**.
- El índice completo de posts sale del sitemap: `blog.myl.cl/wp-sitemap-posts-post-1.xml`.
- **`blog.myl.cl/banlists-actualizadas/` es la banlist de Imperio**, otro formato. No usar.
- `blog.myl.cl/banlist-racial-edicion-primer-bloque/` es la foto del estado **actual** de
  este formato, sin histórico y con retraso respecto a los posts generales.

**El problema de diseño:** los posts generales publican **deltas** (qué se prohíbe, qué se
limita, qué se libera), no estados completos. Reconstruir qué era legal en una fecha
pasada exige tomar la lista completa actual y **desandar los deltas hacia atrás**. Es
reconstruible, pero necesita diseño explícito, no improvisación.

**Las cartas ÚNICA topan en 1 copia por regla del juego**, no por banlist. Cuando un
post levanta una prohibición sin decir cuántas copias («X ya no está prohibido»), el
número no se puede deducir de la banlist sola: hay que saber si la carta es ÚNICA. Es
el caso de *Marco Antonio* (Aliado Héroe, ÚNICA) en el periodo 2026-01, que vuelve a 1
y no a 3. Ante una liberación sin número, verificar la carta antes de escribir el dato.

**Antes de diciembre 2024 no hay serie general** — solo posts sueltos por formato,
irregulares. Los torneos anteriores no son asignables a un periodo de banlist.

Volumen por periodo en los datos actuales: entre 12.800 y 15.000 partidas por periodo
(460-570 torneos). Sobra N para calcular winrates dentro de un periodo.

## 6. Deuda técnica declarada

Revisada y triada en el review final de rama; ninguna bloquea el uso actual.

| Tema | Detalle |
|---|---|
| `storage/` no es el único módulo con SQL | Su docstring lo afirma, pero hay `con.execute` en `ingest/` y `cli/`. La máquina de estados de reanudación vive en `ingest/` a propósito; conviene actualizar el docstring o mover la lógica. |
| Raw de `tournament_list` no es historia | Se llavea `{game_id}:{page}` y la composición de páginas cambia al crearse torneos, así que cada corrida sobrescribe. Los raw de rondas y standings sí son estables. |
| `_unwrap` sin guarda de `data` | Un 2xx JSON bien formado sin clave `data` da `KeyError` en vez de `GraphQLError`. |
| `upsert` interpola nombres de tabla y columna | Sin allowlist. Todos los callers son internos y pasan literales. |
| `migrate()` parte `schema.sql` por `;` | Frágil si algún día un statement lleva `;` embebido. |
| `sync tournaments` no es reanudable | Es idempotente, pero siempre reempieza en la página 1. |
| Aislamiento de errores desigual | `sync_rounds` aísla por lote; `sync_tournaments` y `sync_standings` propagan y abortan. |
| `check bo3` con `loser_victories` NULL | Imprimiría `2-None`. Actualmente 0 filas en ese estado. |

## 7. Qué hace falta para la fase de análisis

1. **Tabla de periodos de banlist**, construida desde el sitemap del blog, con el diseño
   de reconstrucción por deltas descrito en §5. Es el prerequisito de todo lo demás.
2. **Métricas segmentadas por periodo**, nunca agregadas entre periodos.
3. **Matchups raza contra raza** — los datos ya lo permiten (`player_race_id` vs
   `opponent_race_id`), con `WHERE NOT is_bye`.
4. **Ranking de jugadores** con un mínimo de partidas explícito. De 5.270 jugadores solo
   337 llegan a 100 partidas; sin mínimo, el ranking lo encabeza quien ganó 3 de 3.
5. **Intervalos de confianza siempre**, y reportar el N junto a cada porcentaje.
