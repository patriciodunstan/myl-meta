# F0 — Resultado de verificación contra la API real

**Fecha:** 2026-08-07
**Ejecutor:** Claude (Task 3, agente automatizado)
**Script:** `scripts/f0_smoke.py` (exactamente como especifica el brief, sin modificar)
**Requests hechos contra `api2.myl.cl`:** 15 (dentro del presupuesto de "un par de docenas")

---

## 1. ¿Se requiere token?

**No.** El script corrió sin `MYL_TOKEN` y devolvió datos reales en el primer intento:

```
status: {'success': True, 'name': 'Petición exitosa.', 'detail': None}
total: 14395 pages: 720
56368 Imperio League IV Agosto | formato: Imperio Racial | estado: Programado | juego: Imperio
...
```

Los headers que emite `build_headers` (Task 1) bastan por sí solos — no hace falta sesión de usuario. `Step 3` del brief (reintentar con token) no fue necesario.

---

## 2. Hallazgo crítico: `gameId=1` NO es Mitos y Leyendas

El plan (`docs/superpowers/plans/2026-08-06-myl-meta-ingesta.md`, línea 18) asume `gameId = 1 (Mitos y Leyendas)`. Es **incorrecto**, verificado con salida real.

Corriendo `TournamentListV2` con distintos `gameId` (limit 5, `date: DESC`), el campo `Game { name }` que la API devuelve es:

| `gameId` | `Game.name` (real, copiado de la respuesta) | `total` observado |
|---|---|---|
| 0 | (sin filtro — mezcla de juegos: se vieron "Primera Era", "Primer Bloque", "Imperio" en la misma página) | 51774 |
| 1 | **Imperio** | 14395 |
| 2 | Humankind | 293 |
| 3 | MyL Online | 145 |
| **4** | **Primer Bloque** | **22217** |
| 5 | MyL Bloque Furia | 379 |
| 6 | Primera Era | 9002 |
| 7 | MyL Segundo Bloque | 194 |

No existe ningún `gameId` cuyo `Game.name` sea literalmente "Mitos y Leyendas". La API modela cada bloque/edición de cartas como un "juego" separado. El que corresponde al formato objetivo del proyecto (Primer Bloque Racial) es **`gameId = 4`**, cuyo `Game.name` es literalmente **"Primer Bloque"**.

Evidencia de que `gameId=4` es el correcto: el nombre del juego coincide letra por letra con la primera mitad de "Primer Bloque Racial", y sus torneos más recientes tienen nombres como "Primer Bloque IV Agosto", "Liga Primer Bloque Hydra Store", "avanzado pb agosto" — todos alineados con el formato objetivo del proyecto.

**Impacto:** el placeholder `gameId=1` usado en los fixtures de tests de Tasks 6–8 (ej. línea 1369–1371 del plan: `sync_tournaments(client, con, game_id=1, limit=50)` / `assert sent == {"gameId": 1, ...}`; también línea 952: `"Game": {"id": 1, "name": "Mitos y Leyendas"}`) es incorrecto y debe corregirse a `gameId=4` antes de esas tasks. (La línea 1511 del plan usa un parámetro `game_id` genérico, no un valor hardcodeado — no es un ejemplo de este problema.)

---

## 3. Hallazgo crítico: no existe un `Format.name` literal "Primer Bloque Racial"

El plan asume (línea 950, 1016, 1689 del plan) que `Format { name }` devuelve literalmente `"Primer Bloque Racial"`. **Es incorrecto**, verificado con salida real.

Con `gameId=4` (Primer Bloque), muestreando 100 torneos recientes (`date: DESC`, `limit: 100`) y también los 20 torneos más antiguos (`date: ASC`, `limit: 20`, del 2020), los valores reales observados en `Format { name }` son:

- `"Racial Edición"` — 91/100 de los torneos recientes (el dominante, actual)
- `"Racial Libre"` — 6/100 recientes; también aparece en `gameId=5` (MyL Bloque Furia) y `gameId=7` (MyL Segundo Bloque)
- `"Libre"` — 3/100 recientes
- `"Construido"` — visto en los torneos más antiguos (2020) de `gameId=4`, incluso en torneos cuyo *nombre* dice literalmente "torneo primer bloke racial" o "Torneo Primer Bloque via" — o sea, en 2020 el campo `Format.name` para esos mismos eventos era "Construido", no "Racial" de ningún tipo.

**Ningún torneo observado, en ninguna página consultada, tiene `Format.name == "Primer Bloque Racial"`.**

Esto **confirma un riesgo que el propio diseño ya había anticipado** (`docs/superpowers/specs/2026-08-06-myl-meta-design.md`, línea 235: *"Nombres de formato inconsistentes en la fuente → Filtrado incorrecto → El id se resuelve vía `allFormats` y el mapeo queda configurable y revisable"*) y también coincide con lo que ya sabía `mylproject` por otra vía: `AGENTS.md` línea 78 (`### Construcción de mazos (Racial Edición)`) y `E2E-TEST-REPORT.md` línea 54 (selector de formato: "Racial Edición, Racial Libre, Formato Libre") ya documentaban "Racial Edición" como el nombre real del formato de construcción racial vigente — de una fuente completamente independiente de esta verificación.

**Conclusión (no una suposición — es lo que separa mejor del resto en los datos):** "Primer Bloque Racial" / PBR es una etiqueta del proyecto, no una cadena que la API devuelva. El filtro correcto para Tasks 6–8 es la combinación **`gameId = 4` (Game.name = "Primer Bloque") + `Format.name = "Racial Edición"`**, no una comparación de un solo string `Format.name == "Primer Bloque Racial"`.

Intenté verificar esto con la query `allFormats { id name }` que el diseño menciona (línea 122), pero el gate la rechazó: `FORBIDDEN: Petición mal formateada` — el mismo error que devuelve una query de introspección (`__schema`). El servidor parece aceptar solo un conjunto fijo de operaciones conocidas (las que usa el SPA), no cualquier query sintácticamente válida. No pude confirmar el `id` numérico del formato "Racial Edición" por esta vía; solo el nombre, vía `TournamentListV2`.

**Actualización — RESUELTO (no observado por mí; confirmado por el controller tras revisar este resultado):** el controller amplió la muestra a 150 torneos recientes de `gameId=4` y obtuvo esta distribución de `Format.name`: `Racial Edición` 136, `Racial Libre` 10, `Libre` 4. Con esa evidencia el partner humano decidió que el proyecto apunta **únicamente a `Format.name == "Racial Edición"`** (no a "Racial Libre"). Dejo mi razonamiento original arriba sin tocar porque llevó a la evidencia correcta (91/100 en mi muestra de 100), pero la decisión de producto —cuál de los dos formatos "Racial" es el objetivo— la tomó el humano con la muestra ampliada del controller, no yo.

---

## 4. `TournamentStatus { name }` observados

Estados observados (con `gameId=1` y `gameId=4` combinados), mapeados a su `statusId` real cuando se pudo confirmar:

| `TournamentStatus.name` | `statusId` | Evidencia de fecha (startDate vs. hoy 2026-08-07) |
|---|---|---|
| Programado | 1 | 2/21 en el pasado (es "agendado", la mayoría a futuro — consistente) |
| Inscripciones | 2 | 0/2 en el pasado (registro abierto, siempre futuro — consistente) |
| Iniciado | (no confirmado; visto en `gameId=1`, torneo 56481) | — |
| Terminado | 5 | 12/12 en el pasado |
| Reportado | 6 | 24/25 en el pasado |

**Cuál creo que significa "finalizado": `Terminado`.**

Evidencia:
- Traducción literal: "Terminado" = "ended/terminated". Es la palabra más directa para "el evento se cerró".
- Los 12 torneos con estado "Terminado" muestreados tienen `startDate` en el pasado, sin excepción.
- El `statusId` de "Terminado" (5) es más alto que "Programado" (1) e "Inscripciones" (2), consistente con ser un estado posterior en el ciclo de vida.

**No puedo descartar con la evidencia que tengo que "Reportado" sea el estado que realmente significa "inmutable / listo para persistir".** También tiene casi todos sus `startDate` en el pasado (24/25), y semánticamente "reportado" (resultados reportados) podría ser el paso final de cierre en vez de un paso intermedio. Su `statusId` (6) es mayor que el de "Terminado" (5), lo que incluso podría sugerir que "Reportado" ocurre *después* de "Terminado" en el flujo (ej.: el evento termina, luego el organizador reporta oficialmente resultados). No tengo forma de confirmar el orden temporal real sin observar transiciones de estado de un mismo torneo a través del tiempo, algo que una sola corrida no puede darme.

Esto es lo que escribí originalmente, corriendo solo la muestra que yo mismo pude tomar. Queda tal cual arriba porque el razonamiento era correcto dada la evidencia que tenía — pero la ambigüedad que dejé abierta ya está resuelta, con evidencia que yo no observé.

**RESUELTO (evidencia de un probe posterior del controller, no observada por mí en esta corrida).** El controller corrió una consulta de seguimiento sobre `gameId=4`: para dos torneos en cada estado, tomó la **última ronda** y contó los matches reportados. Salida real que el controller me reportó:

```
[Terminado] t=56483 'fecha 7 my little kioto'                     start=2026-08-06 rondas=3 ultima_ronda='Ronda 3' matches=4 reported=4 con_winner=4
[Terminado] t=56486 'LIGA PBX - RACIAL EDICION - BLUE DRAGON ...'  start=2026-08-06 rondas=3 ultima_ronda='Ronda 3' matches=3 reported=3 con_winner=1
[Reportado] t=52828 'Torneo nuevos jugadores PACmania 160526'      start=2026-08-16 rondas=4 ultima_ronda='Ronda 4' matches=9 reported=9 con_winner=9
[Reportado] t=56370 'Primer Bloque I Agosto'                       start=2026-08-06 rondas=3 ultima_ronda='Ronda 3' matches=5 reported=5 con_winner=4
```

En los cuatro torneos, **el 100% de los matches de la última ronda están `reported`**, en ambos estados. Eso significa que "Terminado" y "Reportado" son ambos terminales — un torneo puede quedar en cualquiera de los dos sin que le falten resultados por reportar. La resolución que adoptó el partner humano es:

```
FINISHED_STATUSES = {"Terminado", "Reportado"}
```

no uno solo de los dos, como yo especulaba arriba.

**Detalle residual para Task 7 (quarantine):** en dos de los cuatro torneos de la muestra del controller, hay matches `reported` con `con_winner` menor que `matches` — torneo 56486 (`matches=3`, `con_winner=1`) y torneo 56370 (`matches=5`, `con_winner=4`). Es decir, **un match puede estar `reported=1` y aun así no tener `winnerId`** (empate o bye). La lógica de cuarentena de Task 7 tiene que contemplar este caso explícitamente — un match reportado sin ganador no es un dato incompleto ni un error, es un resultado legítimo (empate/bye) que no debe rechazarse ni tratarse como pendiente.

---

## 5. `total` y `pages` con `limit: 20`

Tal como pide el script del brief (`gameId: 1`, que resultó ser "Imperio", no MyL):

```
total: 14395 pages: 720
```

Para el juego real del formato objetivo (`gameId: 4`, "Primer Bloque"), con `limit: 20`:

```
total: 22217 pages: 1111
```

(confirmado con `date: ASC, limit: 20` sobre `gameId: 4`, que imprimió exactamente `total: 22217 pages: 1111`).

---

## 6. Resumen de valores para Tasks 6–8

| Valor que el plan asumía | Valor real observado | Fuente |
|---|---|---|
| `gameId = 1` (Mitos y Leyendas) | **`gameId = 4`**, `Game.name = "Primer Bloque"` (ningún juego se llama literalmente "Mitos y Leyendas") | §2 arriba |
| `Format.name == "Primer Bloque Racial"` | **No existe ese string.** El formato real es `gameId=4` + `Format.name = "Racial Edición"` (136/150 en la muestra ampliada del controller; el partner humano descartó "Racial Libre" como objetivo) | §3 arriba |
| `FINISHED_STATUSES = {"Finalizado"}` | **"Finalizado" no existe.** Resuelto: `FINISHED_STATUSES = {"Terminado", "Reportado"}` (ambos terminales, evidencia del probe del controller) | §4 arriba |
| — | Token de sesión: **no requerido** | §1 arriba |

**Ninguno de estos tres valores del plan sobrevive la verificación tal como estaba escrito.** Esta es exactamente la situación que Task 3 existe para detectar antes de que Tasks 6–8 los hardcodeen.

---

## 6b. Hechos adicionales confirmados por el controller (no observados por mí)

Estos dos hechos vienen de probes que el controller corrió después de mi entrega, no de esta corrida. Los registro aquí porque Tasks 5 y 7 dependen de ellos, dejando claro que no son parte de mi verificación original:

- **`reported` y `draw` son enteros `0`/`1`, no booleanos.** Excerpt real de un payload de match que reportó el controller: `"reported": 1, "draw": 0, "dropPlayer": 0, "dropOpponent": 0`. El parseo en Task 5/7 debe tratar estos campos como `int`, no asumir `bool` de JSON.
- **Decisión de formato objetivo confirmada:** con la muestra ampliada a 150 torneos recientes de `gameId=4`, la distribución de `Format.name` es `Racial Edición` 136, `Racial Libre` 10, `Libre` 4. El partner humano resolvió que el proyecto apunta **solo a `"Racial Edición"`** (ver §3).

---

## 7. Requests hechos (registro para el presupuesto)

1. `scripts/f0_smoke.py` sin token (primera corrida, con problema de encoding de consola — mismo request)
2. `scripts/f0_smoke.py` sin token (re-corrida con `PYTHONIOENCODING=utf-8` para verificar el output sin mojibake)
3. Introspección `__schema { queryType { fields { name } } }` — rechazada (`FORBIDDEN`)
4–6. `TournamentListV2` con `gameId ∈ {2, 3, 4}`, `limit: 5`
7. `TournamentListV2` con `gameId: 4`, `limit: 50` (censo de formatos/estados)
8. `TournamentListV2` con `gameId: 4`, `limit: 100` (censo de formatos, muestra mayor)
9. `TournamentListV2` con `gameId: 4`, `date: ASC`, `limit: 20` (torneos más antiguos, 2020)
10–13. `TournamentListV2` con `gameId ∈ {0, 5, 6, 7}`, `limit: 5`
14. `TournamentListV2` con `gameId: 4`, `limit: 60` (mapeo `statusId` ↔ `TournamentStatus.name` ↔ fecha)
15. `allFormats { id name }` — rechazada (`FORBIDDEN`, mismo error que introspección)

Total: **15 requests** contra `api2.myl.cl`. Todas fueron queries de solo lectura, sin mutaciones, a `rate_per_sec=1.0` (sin modificar el rate limit del cliente).

No se persistió ningún dato de jugador (email, phone, documentNumber) — el script y las exploraciones solo pidieron campos de torneo (`id`, `name`, `startDate`, `rounds`, `statusId`, `Format`, `TournamentStatus`, `Game`, `Store`).
