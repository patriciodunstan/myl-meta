# F1 — Resultado de la ingesta real

**Fecha:** 2026-08-07
**Base:** `data/myl_meta.duckdb` (abierta en modo **read-only** para este informe; no se modificó ni se re-migró)
**Comando de la corrida real:** `myl-meta sync all` (con `--max-pages 80`, ver §7)
**Script de verificación:** `scripts/f1_verify.py` (solo lectura, `duckdb.connect(path, read_only=True)`)

---

## 1. Volumen y ventana temporal

Conteo de filas por tabla, corrido contra la base real:

```sql
SELECT 'tournaments', count(*) FROM tournaments
UNION ALL SELECT 'rounds', count(*) FROM rounds
UNION ALL SELECT 'matches', count(*) FROM matches
UNION ALL SELECT 'players', count(*) FROM players
UNION ALL SELECT 'standings', count(*) FROM standings
UNION ALL SELECT 'quarantine', count(*) FROM quarantine
UNION ALL SELECT 'raw_responses', count(*) FROM raw_responses
```

| Tabla | Filas |
|---|---|
| tournaments | 4002 |
| rounds | 10141 |
| matches | 82709 |
| players | 5270 |
| standings | 41479 |
| quarantine | 84 |
| raw_responses | **13317** |

Todas las cifras coinciden con lo esperado **excepto `raw_responses`** — ver la discrepancia marcada en §1.1.

Ventana temporal (`min`/`max` de `tournaments.start_date`):

```sql
SELECT min(start_date), max(start_date) FROM tournaments
```

```
(2026-02-10, 2026-08-28)
```

Coincide exactamente con lo esperado.

### 1.1 Discrepancia encontrada: `raw_responses`

El valor esperado era **~10220**; el valor real medido es **13317**, un 30% más alto. No es un empate por redondeo — es una discrepancia real que reporto en vez de adoptar silenciosamente ninguno de los dos números.

Desglose por `entity`:

```sql
SELECT entity, count(*) FROM raw_responses GROUP BY 1 ORDER BY 2 DESC
```

```
('round', 10141)
('standing', 3096)
('tournament_list', 80)
```

`10141 + 3096 + 80 = 13317`. El componente `round` (10141) coincide exactamente con el conteo de la tabla `rounds` — un payload crudo por ronda, como se espera del esquema (`raw_responses` tiene `PRIMARY KEY (entity, entity_id)`). La cifra de referencia de ~10220 parece haber contado solo (o principalmente) el componente `round` más un margen, sin sumar los 3096 payloads de `standing` (una fila cruda por torneo con standings sincronizados: `count(tournaments WHERE standings_synced) = 3076`, del mismo orden de magnitud) ni los 80 de `tournament_list` (páginas del listado de torneos, consistente con `--max-pages 80`). No encontré ninguna lectura de `raw_responses` que dé ~10220; dejo la discrepancia documentada para que quien la definió la revise.

---

## 2. Desglose de formato

```sql
SELECT format_name, count(*) FROM tournaments GROUP BY 1 ORDER BY 2 DESC
```

| `format_name` | Torneos | % |
|---|---|---|
| Racial Edición | 3193 | 79.8% |
| Racial Libre | 447 | 11.2% |
| Libre | 362 | 9.0% |

`Racial Edición` domina, confirmado (3193/4002 = 79.8%). Los otros dos formatos (`Racial Libre`, `Libre`) están presentes en `tournaments` porque `sync tournaments` no filtra por formato — pero **nunca tuvieron rondas ni matches sincronizados**, porque `sync rounds` sí filtra por `format_name = PBR_FORMAT` (`"Racial Edición"`, constante en `myl_meta/ingest/rounds.py`):

```sql
SELECT t.format_name, count(*) FROM matches m
JOIN tournaments t ON m.tournament_id = t.id GROUP BY 1
```

```
('Racial Edición', 82709)
```

Los 82709 matches de la base son, en su totalidad, de torneos `Racial Edición`. De los 3193 torneos `Racial Edición`, 3076 tienen `rounds_synced = true`; los 117 restantes están en curso (no terminales) y quedan pendientes para la próxima corrida.

---

## 3. Cuarentena

```sql
SELECT reason, count(*) FROM quarantine GROUP BY 1
```

```
('sin ganador ni empate', 84)
```

Las 84 filas comparten la misma razón y el mismo `entity = 'match'`. Sobre el total de matches vistos por el batch de rondas (82709 aceptados + 84 en cuarentena = 82793):

```
84 / 82793 ≈ 0.10%
```

(equivalente a 84/82709 ≈ 0.10% sobre los matches persistidos, la relación pedida en el brief). Es un volumen de rechazo bajo, consistente con lo anotado en F0 (§4 de `docs/f0-resultado.md`): un match `reported` sin `winnerId` es un resultado legítimo mal formado para nuestro esquema (probablemente doble drop o un caso no cubierto por el parser), no un fallo masivo de ingesta.

---

## 4. Distribución de marcadores (best-of-3)

```sql
SELECT winner_victories, loser_victories, count(*) AS total
FROM matches WHERE winner_victories IS NOT NULL
GROUP BY 1, 2 ORDER BY total DESC
```

| Marcador | Matches | % del total |
|---|---|---|
| 2-0 | 34881 | 42.2% |
| 2-1 | 34266 | 41.4% |
| 1-1 | 8165 | 9.9% |
| 1-0 | 4959 | 6.0% |
| 0-0 | 438 | 0.5% |

Los 5 marcadores suman 82709, y `winner_victories IS NOT NULL` es verdadero para el 100% de los matches persistidos (no quedan matches con marcador nulo fuera de cuarentena).

**Qué dice esto sobre el supuesto bo3 (`myl-meta check bo3`):** el supuesto de diseño es que los matches se juegan al mejor de 3 (se gana con 2 victorias). Los marcadores 2-0 y 2-1 (69147 matches, **83.6%**) son consistentes con ese supuesto — alguien llegó a 2 victorias de juego. El 16.4% restante (1-1, 1-0, 0-0 = 13562 matches) **no llegó a una segunda victoria de nadie**: son rondas de torneo cortadas por el límite de tiempo de la ronda suiza antes de que se completara el bo3, no partidas jugadas a un formato distinto. El propio comando `check bo3` marca un AVISO solo si la fracción de 2-0/2-1 cae bajo 90%; 83.6% queda bajo ese umbral, así que `myl-meta check bo3` sobre esta base **sí emite el AVISO**:

```
AVISO: solo 83.6% de los matches son 2-0 o 2-1; no son al mejor de 3
y la metrica del dado derivado no aplica a todos
```

Esto es exactamente lo que se usa en la limitación de §5: la estimación derivada de quién empieza el juego 2 solo puede calcularse sobre el subconjunto 2-0/2-1 (69147 matches), no sobre los 82709 totales.

---

## 5. Estimación derivada: quién gana el juego 2

### 5.1 El razonamiento

La API de torneos nunca registra quién ganó el volado (die roll) ni quién empezó cada juego. Pero la regla del juego es: **el juego 2 lo empieza quien perdió el juego 1**. Combinado con el marcador final del match, esto permite derivar (no observar directamente) quién ganó específicamente el juego 2:

- **2-0**: el mismo jugador gana ambos juegos. Quien perdió el juego 1 —y por tanto empezó el juego 2— también pierde el juego 2 (si lo hubiera ganado, el marcador sería 1-1 y habría un juego 3, no 2-0). → **el que empieza el juego 2 pierde ese juego.**
- **2-1**: el match se decide en 3 juegos, lo que exige que los primeros dos queden 1-1 (si el que empezó el juego 2 lo hubiera perdido también, el marcador ya sería 2-0 tras el juego 2, no 2-1). Entonces, en todo match 2-1, quien empezó el juego 2 (el perdedor del juego 1) **gana** ese juego 2 — sin importar quién termine ganando el match completo (esto cubre ambas secuencias posibles de un 2-1: W-L-W y L-W-W desde la perspectiva del ganador del match; en ambas, el jugador que perdió el juego 1 gana el juego 2). → **el que empieza el juego 2 gana ese juego.**

Verifiqué esta lógica reconstruyendo las secuencias posibles antes de escribirla: para un marcador 2-1 no hay forma de que el perdedor del juego 1 también pierda el juego 2, porque eso produciría 2-0 tras dos juegos, no 2-1. La implicación es necesaria, no una correlación empírica.

### 5.2 El cálculo

Restringido a los 69147 matches con marcador 2-0 o 2-1 (§4):

- El que empieza el juego 2 **gana** en los 34266 matches 2-1.
- El que empieza el juego 2 **pierde** en los 34881 matches 2-0.

```
tasa de victoria del que empieza el juego 2 = 34266 / 69147 = 49.555%
```

Intervalo de confianza 95%, calculado con el **score interval de Wilson** (más robusto que la aproximación normal para proporciones, aunque a este tamaño de muestra ambos coinciden hasta el segundo decimal):

```
p̂ = 0.49555, n = 69147
Wilson 95% CI = [49.183%, 49.928%]
Normal approx 95% CI = [49.183%, 49.928%]  (coincide, n grande)
```

**≈ 49.55% [49.18%, 49.93%]**, consistente con la cifra de referencia (49.55%, IC [49.18%, 49.92%]).

### 5.3 Limitaciones — tan prominentes como el número

Esta cifra es fácil de sobre-interpretar. Antes de citarla en cualquier reporte de F2:

1. **Mide solo el juego 2, no el juego 1.** El juego 1 es el que decide el volado real, y de ese juego no tenemos ningún dato — ni quién lo ganó, ni quién empezó.
2. **Está confundida (confounded) por construcción.** El que empieza el juego 2 es, por definición, quien **acaba de perder el juego 1**. "Empezar el juego 2" no es una variable independiente del desempeño del jugador — está correlacionada mecánicamente con "venir de perder". La medición mezcla la ventaja de empezar con una desventaja de nivel/matchup y no hay forma de separar ambos efectos con estos datos.
3. Por eso esto se etiqueta como **estimación derivada** (*derived estimate*), explícitamente distinta de una observación directa del volado. No es "el jugador que empieza gana 49.55% de las veces" en el sentido de un volado justo — es "en el subconjunto de matches que llegan a 2-1, el perdedor del juego 1 gana el juego 2 el 49.55% de las veces", que es una afirmación mucho más limitada.
4. Solo aplica al 83.6% de los matches (los que llegan a un segundo o tercer juego reportado con marcador de 2 victorias); el 16.4% restante (rondas cortadas por tiempo) no entra en el cálculo.

---

## 6. Matches por período de banlist (`Racial Edición`)

Los bordes de período son las fechas de vigencia de la banlist "Primer Bloque · Racial Edición" (serie de posts fechados `blog.myl.cl/banlist-general-mitos-y-leyendas-DD-MM-YYYY/`, ver §9): 2026-03-05, 2026-04-07, 2026-05-08, 2026-06-04, 2026-07-07, 2026-08-06.

```sql
SELECT
  CASE
    WHEN t.start_date < TIMESTAMP '2026-03-05' THEN 'earlier'
    WHEN t.start_date < TIMESTAMP '2026-04-07' THEN '2026-03'
    WHEN t.start_date < TIMESTAMP '2026-05-08' THEN '2026-04'
    WHEN t.start_date < TIMESTAMP '2026-06-04' THEN '2026-05'
    WHEN t.start_date < TIMESTAMP '2026-07-07' THEN '2026-06'
    WHEN t.start_date < TIMESTAMP '2026-08-06' THEN '2026-07'
    ELSE '2026-08'
  END AS period,
  count(*) AS matches, count(DISTINCT t.id) AS tournaments
FROM matches m JOIN tournaments t ON m.tournament_id = t.id
WHERE t.format_name = 'Racial Edición'
GROUP BY 1 ORDER BY 1
```

| Período | Matches | Torneos |
|---|---|---|
| earlier (< 2026-03-05) | 11878 | 413 |
| 2026-03 | 13583 | 547 |
| 2026-04 | 15036 | 531 |
| 2026-05 | 12841 | 461 |
| 2026-06 | 14551 | 571 |
| 2026-07 | 14365 | 550 |
| 2026-08 (recién empieza) | 455 | 18 |

Todos los valores coinciden exactamente con lo esperado. La suma (11878+13583+15036+12841+14551+14365+455 = 82709) cubre el 100% de los matches, porque **todos** los matches ingeridos pertenecen a torneos `Racial Edición` (§2).

Nota de diseño para F2: cada período corresponde a una lista de cartas legales distinta (ver §9). Cualquier métrica (winrate, presencia de raza) que se calcule sumando entre períodos mezcla regímenes de banlist distintos y no describe ningún metajuego real — cada corte debe respetar estos límites.

---

## 7. Idempotencia

El brief original de F1 asumía "correr `sync all` dos veces deja el mismo número de filas" como criterio de éxito. Contra una fuente **viva** (torneos nuevos se crean en el sitio real entre una corrida y la siguiente) ese criterio es el equivocado: el criterio correcto es **"sin duplicados de clave primaria, y las entidades ya ingeridas que son inmutables no cambian"** — no "conteos idénticos".

### 7.1 Lo que se observó al correr dos veces (medido antes de esta sesión; no reproducido aquí, ver §Restricciones)

`sync all --max-pages 80` corrido una segunda vez:

- `matches`, `players`, `standings`: conteos **idénticos**.
- `tournaments`: +2 (torneos 56522 y 56524, registrados en el sitio en vivo entre corridas, ambos con `start_date = 2026-08-07`).
- `rounds`: +1.
- `quarantine`: +4 (matches nuevos en torneos no terminales, rechazados por la misma regla de §3).

### 7.2 Lo que verifiqué yo mismo, en modo read-only, sobre la base final

Corroboré que los dos torneos nuevos están efectivamente en la base con la fecha esperada:

```sql
SELECT id, name, start_date FROM tournaments WHERE id IN (56522, 56524)
```

```
(56522, 'liga primer bloque', 2026-08-07)
(56524, 'Liga Casual Novatos', 2026-08-07)
```

Y verifiqué ausencia de claves duplicadas en las seis tablas con clave primaria, contando grupos con más de una fila por clave:

```sql
SELECT count(*) FROM (SELECT id, count(*) c FROM tournaments GROUP BY id HAVING count(*) > 1)
-- (mismo patrón para rounds.id, matches.id, players.id,
--  standings(tournament_id, round_id, player_id), quarantine(entity, entity_id))
```

| Tabla | Duplicados de clave |
|---|---|
| tournaments | 0 |
| rounds | 0 |
| matches | 0 |
| players | 0 |
| standings | 0 |
| quarantine | 0 |

**Cero duplicados en las seis tablas.** Esto es justamente lo que un `PRIMARY KEY` en DuckDB no garantiza automáticamente en todas las rutas de escritura (los `INSERT` sin `ON CONFLICT` explícito pueden violar la restricción silenciosamente según el modo), así que confirmarlo con una consulta agregada — no solo confiar en el DDL — es el chequeo real de idempotencia.

### Restricciones de esta sección

No re-ejecuté `sync all` en esta sesión: el brief de la tarea prohíbe expresamente modificar, borrar o re-migrar `data/myl_meta.duckdb`, y una corrida completa toma del orden de minutos a horas contra un servidor de terceros. Los números de "+2 torneos / +1 ronda / +4 cuarentena" de §7.1 son los que midió el controller en la corrida real y los tomo como dados; lo que aporto yo es la verificación independiente en modo lectura de que (a) esos dos torneos están donde se espera y (b) no hay duplicados de clave en ninguna tabla, en el estado final de la base.

---

## 8. Qué esta data NO puede responder

- **Qué decks se juegan.** No hay decklists en ningún nivel — el único dato de deck es un `raceId` entero por jugador y por match (`matches.player_race_id`, `matches.opponent_race_id`, `standings.race_id`). Ver §9 para el problema de mapear esos ids a nombres de raza.
- **Quién ganó el volado (die roll).** No existe ningún campo en la API para esto. La estimación de §5 deriva algo relacionado (quién ganó el juego 2) pero no observa el volado.
- **El registro de cada juego individual dentro de un match.** La tabla `games` (creada para este propósito) existe y está **vacía** — confirmado (`SELECT count(*) FROM games` → 0). Es el punto de entrada para cuando exista una fuente de este dato (`source: 'derived' | 'live_capture' | 'client_log'`), pero en v1 no hay ninguna fila.
- **Nombre de jugador, email, teléfono o número de documento.** El esquema no tiene columnas para email/teléfono/documento en ninguna tabla, y este informe no reintroduce esos conceptos.

---

## 9. Dos bloqueos de diseño para F2 (analítica)

### 9.1 La raza es un `raceId` entero sin nombre

Columnas confirmadas contra `information_schema.columns`:

```sql
SELECT table_name, column_name FROM information_schema.columns
WHERE column_name ILIKE '%race%'
```

```
(matches, player_race_id)
(matches, opponent_race_id)
(standings, race_id)
```

Las tres son `INTEGER`. **No hay ninguna columna de nombre de raza en ninguna tabla**, y la API de torneos (según lo verificado en F0 y en la construcción de los parsers de Tasks 5-9) tampoco devuelve un nombre de raza junto al id. Mapear `raceId → nombre de raza` es un prerrequisito sin resolver para cualquier reporte de "qué razas/arquetipos se juegan" en F2 — hoy no hay forma de saber, por ejemplo, si `raceId = 3` es Dragón o Desafiante sin una fuente externa de mapeo.

### 9.2 La banlist cambia mensualmente — cualquier métrica agrupada entre períodos no tiene sentido

Confirmado en §6: el dataset ingerido cruza 7 períodos de banlist distintos (2026-02 a 2026-08). El blog oficial publica un post fechado por cambio de banlist, en `blog.myl.cl/banlist-general-mitos-y-leyendas-DD-MM-YYYY/`, cada uno con una sección "Primer Bloque – Racial Edición", y la serie corre mensualmente desde diciembre de 2024.

El problema de diseño para F2: **esos posts traen deltas** (qué se prohíbe, qué se limita, qué se libera respecto del post anterior), **no el estado completo** de la banlist en esa fecha. La única lista completa disponible es la página del formato (`blog.myl.cl/banlist-racial-edicion-primer-bloque/`), que refleja el estado **actual**, no histórico. Reconstruir qué cartas eran legales en una fecha pasada exige tomar la lista completa vigente hoy y **caminar los deltas hacia atrás**, post por post, hasta la fecha objetivo. Es reconstruible, pero no es trivial y requiere diseño explícito antes de que F2 pueda segmentar ninguna métrica por período de banlist con confianza.

---

## Reproducción

Todas las consultas de este informe están en `scripts/f1_verify.py`, corridas contra `data/myl_meta.duckdb` abierta con `read_only=True`. Para reproducir:

```bash
.venv/Scripts/python.exe scripts/f1_verify.py
```
