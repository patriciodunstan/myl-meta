"""Recalcula final.json (ventana de 4 periodos) desde la base actual.

Reemplaza el encadenado de heredocs que se usó la primera vez, para que el
informe general se pueda regenerar con un solo comando cuando lleguen datos
nuevos.
"""
import argparse
import json
import math
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parent.parent

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--db", type=Path, default=RAIZ / "data" / "myl_meta.duckdb",
                help="Base DuckDB (por defecto data/myl_meta.duckdb del repo).")
ap.add_argument("--out", type=Path, default=RAIZ / "reportes" / "final.json",
                help="Donde escribir el JSON del panorama.")
ap.add_argument("--ventana", default="2026-05",
                help="Primer periodo de banlist de la ventana.")
args = ap.parse_args()
if not args.db.exists():
    ap.error(f"no existe la base {args.db}")
args.out.parent.mkdir(parents=True, exist_ok=True)

# La ventana entra como parametro ligado en cada consulta, nunca concatenada.
V = "tp.period_label >= ?"
PV = [args.ventana]


def wil(w, n):
    if n == 0:
        return 0.0, 0.0
    z = 1.96
    p = w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return 100 * (c - m), 100 * (c + m)


con = duckdb.connect(str(args.db), read_only=True)
L = f"""
WITH lados AS (
  SELECT tp.period_label per, m.player_race_id rid, m.opponent_race_id rival,
         m.player_person_id pid,
         CAST(CASE WHEN m.draw THEN 0.5 WHEN m.winner_id=m.player_id THEN 1.0 ELSE 0.0 END AS DOUBLE) pts
  FROM matches m JOIN tournaments t ON t.id=m.tournament_id
  JOIN tournament_periods tp ON tp.tournament_id=t.id
  WHERE t.format_name='Racial Edición' AND m.reported AND NOT COALESCE(m.is_bye,FALSE) AND {V}
  UNION ALL
  SELECT tp.period_label, m.opponent_race_id, m.player_race_id, m.opponent_person_id,
         CAST(CASE WHEN m.draw THEN 0.5 WHEN m.winner_id=m.opponent_id THEN 1.0 ELSE 0.0 END AS DOUBLE)
  FROM matches m JOIN tournaments t ON t.id=m.tournament_id
  JOIN tournament_periods tp ON tp.tournament_id=t.id
  WHERE t.format_name='Racial Edición' AND m.reported AND NOT COALESCE(m.is_bye,FALSE) AND {V})
"""
D = {}

D["periodos"] = [{"label": r[0], "desde": str(r[1]), "hasta": str(r[2]) if r[2] else None,
                  "cambios": int(r[3])}
                 for r in con.execute("""
    SELECT p.label, p.effective_from, p.effective_to, count(c.card_name)
    FROM banlist_periods p LEFT JOIN banlist_changes c ON c.period_id=p.id
    WHERE p.label >= '2026-05' GROUP BY 1,2,3 ORDER BY p.effective_from""").fetchall()]

D["volumen"] = [{"periodo": r[0], "partidas": int(r[1]), "jugadores": int(r[2])}
                for r in con.execute(f"""{L}
    SELECT per, CAST(count(*)/2 AS BIGINT), CAST(count(DISTINCT pid) AS BIGINT)
    FROM lados GROUP BY 1 ORDER BY 1""", PV * 2).fetchall()]
D["total_partidas"] = sum(v["partidas"] for v in D["volumen"])

# Presencia con denominador completo, por periodo y en la ventana
crudo = con.execute(f"""{L}
  SELECT per, COALESCE(r.name,'?'), CAST(count(*) AS BIGINT)
  FROM lados l LEFT JOIN races r ON r.id=l.rid GROUP BY 1,2""", PV * 2).fetchall()
tot = {}
for per, _, n in crudo:
    tot[per] = tot.get(per, 0) + int(n)
D["presencia"] = {f"{per}|{raza}": round(100 * int(n) / tot[per], 1) for per, raza, n in crudo}
gran = sum(tot.values())
agg = {}
for _, raza, n in crudo:
    agg[raza] = agg.get(raza, 0) + int(n)

# Winrate por raza en la ventana
D["ventana"] = []
for raza, n, pts in con.execute(f"""{L}
    SELECT COALESCE(r.name,'?'), CAST(count(*) AS BIGINT), CAST(sum(l.pts) AS DOUBLE)
    FROM lados l LEFT JOIN races r ON r.id=l.rid
    GROUP BY 1 HAVING count(*)>=300 ORDER BY 2 DESC""", PV * 2).fetchall():
    n, pts = int(n), float(pts)
    lo, hi = wil(pts, n)
    D["ventana"].append({"raza": raza, "n": n, "presencia": round(100 * agg[raza] / gran, 1),
                         "wr": round(100 * pts / n, 1), "lo": round(lo, 1), "hi": round(hi, 1)})

# Winrate por raza y periodo (para la tabla)
D["razas"] = []
for per, raza, n, pts in con.execute(f"""{L}
    SELECT per, COALESCE(r.name,'?'), CAST(count(*) AS BIGINT), CAST(sum(l.pts) AS DOUBLE)
    FROM lados l LEFT JOIN races r ON r.id=l.rid GROUP BY 1,2 HAVING count(*)>=150""", PV * 2).fetchall():
    n, pts = int(n), float(pts)
    lo, hi = wil(pts, n)
    D["razas"].append({"periodo": per, "raza": raza, "n": n,
                       "wr": round(100 * pts / n, 1), "lo": round(lo, 1), "hi": round(hi, 1)})

# Matriz
razas = [v["raza"] for v in D["ventana"]][:7]
mm = con.execute(f"""{L}
  SELECT COALESCE(a.name,'?'), COALESCE(b.name,'?'), CAST(count(*) AS BIGINT), CAST(sum(l.pts) AS DOUBLE)
  FROM lados l JOIN races a ON a.id=l.rid JOIN races b ON b.id=l.rival
  WHERE a.name IN ({','.join('?'*len(razas))}) AND b.name IN ({','.join('?'*len(razas))})
  GROUP BY 1,2 HAVING count(*)>=100""", PV * 2 + razas + razas).fetchall()
D["matriz"] = {"razas": razas,
               "celdas": [{"a": a, "b": b, "n": int(n), "wr": round(100 * float(p) / int(n), 1)}
                          for a, b, n, p in mm]}

# Cruces mas desbalanceados de todo el formato (no solo del top 7)
desb = []
for a, b, n, pts in con.execute(f"""{L}
    SELECT COALESCE(ra.name,'?'), COALESCE(rb.name,'?'), CAST(count(*) AS BIGINT), CAST(sum(l.pts) AS DOUBLE)
    FROM lados l JOIN races ra ON ra.id=l.rid JOIN races rb ON rb.id=l.rival
    WHERE ra.name <> rb.name GROUP BY 1,2 HAVING count(*)>=200""", PV * 2).fetchall():
    n, pts = int(n), float(pts)
    lo, hi = wil(pts, n)
    if lo > 50:  # solo cruces cuya ventaja resiste la prueba
        desb.append({"a": a, "b": b, "n": n, "wr": round(100 * pts / n, 1),
                     "lo": round(lo, 1), "hi": round(hi, 1)})
desb.sort(key=lambda x: -x["wr"])
D["desbalanceados"] = desb[:12]

# Jugadores
D["jugadores"] = {}
for per in ("2026-07", "2026-06"):
    D["jugadores"][per] = [{"code": c, "n": int(n), "wr": round(100 * float(p) / int(n), 1)}
                           for c, n, p in con.execute(f"""{L}
        SELECT p.code, CAST(count(*) AS BIGINT), CAST(sum(l.pts) AS DOUBLE)
        FROM lados l JOIN players p ON p.id=l.pid WHERE l.per=? AND p.code IS NOT NULL
        GROUP BY 1 HAVING count(*)>=40 ORDER BY sum(l.pts)/count(*) DESC LIMIT 10""",
        PV * 2 + [per]).fetchall()]

# Campeones con significancia
camp = dict(con.execute(f"""
  WITH campeon AS (SELECT s.tournament_id, s.player_id FROM standings s
    JOIN tournaments t ON t.id=s.tournament_id JOIN tournament_periods tp ON tp.tournament_id=t.id
    WHERE s.position=1 AND {V} AND t.format_name='Racial Edición'),
  rz AS (SELECT c.tournament_id, COALESCE(ra.name, rb.name) raza FROM campeon c
    LEFT JOIN matches m ON m.tournament_id=c.tournament_id
      AND (m.player_id=c.player_id OR m.opponent_id=c.player_id)
    LEFT JOIN races ra ON ra.id = CASE WHEN m.player_id=c.player_id THEN m.player_race_id END
    LEFT JOIN races rb ON rb.id = CASE WHEN m.opponent_id=c.player_id THEN m.opponent_race_id END)
  SELECT raza, CAST(count(DISTINCT tournament_id) AS BIGINT) FROM rz WHERE raza IS NOT NULL
  GROUP BY 1""", PV).fetchall())
T = sum(int(v) for v in camp.values())
D["total_titulos"] = T
D["campeones"] = []
for r in D["ventana"]:
    t = int(camp.get(r["raza"], 0))
    p = r["presencia"] / 100
    esp = T * p
    sd = math.sqrt(T * p * (1 - p)) if 0 < p < 1 else 0
    z = (t - esp) / sd if sd else 0
    D["campeones"].append({"raza": r["raza"], "titulos": t,
                           "pct_titulos": round(100 * t / T, 1), "pct_campo": r["presencia"],
                           "indice": round((100 * t / T) / r["presencia"], 2) if r["presencia"] else 0,
                           "esperado": round(esp, 1), "z": round(z, 2), "solido": abs(z) >= 2})

# Dado y estadisticas de partida
d = con.execute(f"""SELECT CAST(count(*) AS BIGINT),
    CAST(sum(CASE WHEN m.loser_victories=1 THEN 1 ELSE 0 END) AS BIGINT)
  FROM matches m JOIN tournaments t ON t.id=m.tournament_id
  JOIN tournament_periods tp ON tp.tournament_id=t.id
  WHERE t.format_name='Racial Edición' AND m.reported AND NOT COALESCE(m.is_bye,FALSE) AND {V}
    AND m.winner_victories=2 AND m.loser_victories IN (0,1)""", PV).fetchone()
n, w = int(d[0]), int(d[1])
lo, hi = wil(w, n)
D["dado"] = {"n": n, "wr": round(100 * w / n, 2), "lo": round(lo, 2), "hi": round(hi, 2)}


def s_de(cond):
    r = con.execute(f"""SELECT CAST(count(*) AS BIGINT),
        CAST(sum(CASE WHEN m.loser_victories=1 THEN 1 ELSE 0 END) AS DOUBLE)
      FROM matches m JOIN rounds r ON r.id=m.round_id JOIN tournaments t ON t.id=m.tournament_id
      JOIN tournament_periods tp ON tp.tournament_id=t.id
      LEFT JOIN races ra ON ra.id=m.player_race_id LEFT JOIN races rb ON rb.id=m.opponent_race_id
      WHERE t.format_name='Racial Edición' AND m.reported AND NOT COALESCE(m.is_bye,FALSE)
        AND {V} AND m.winner_victories=2 AND m.loser_victories IN (0,1) AND {cond}""", PV).fetchone()
    n, w = int(r[0]), float(r[1])
    lo, hi = wil(w, n)
    return {"s": round(100 * w / n, 1), "lo": round(lo, 1), "hi": round(hi, 1), "n": n}


D["dado_rondas"] = [{"corte": "Ronda 1", **s_de("r.sort_order=1")},
                    {"corte": "Ronda 2", **s_de("r.sort_order=2")},
                    {"corte": "Ronda 3", **s_de("r.sort_order=3")},
                    {"corte": "Ronda 4 en adelante", **s_de("r.sort_order>=4")},
                    {"corte": "Espejo de raza, ronda 3+", **s_de("ra.name=rb.name AND r.sort_order>=3")}]


def lado(cond):
    r = con.execute(f"""SELECT CAST(count(*) AS BIGINT),
        CAST(sum(CASE WHEN m.draw THEN 0.5 WHEN m.winner_id=m.player_id THEN 1.0 ELSE 0.0 END) AS DOUBLE)
      FROM matches m JOIN rounds r ON r.id=m.round_id JOIN tournaments t ON t.id=m.tournament_id
      JOIN tournament_periods tp ON tp.tournament_id=t.id
      WHERE t.format_name='Racial Edición' AND m.reported AND NOT COALESCE(m.is_bye,FALSE)
        AND {V} AND {cond}""", PV).fetchone()
    n, w = int(r[0]), float(r[1])
    lo, hi = wil(w, n)
    return {"wr": round(100 * w / n, 2), "lo": round(lo, 2), "hi": round(hi, 2), "n": n}


D["lado"] = [{"corte": "Ronda 1 — emparejamiento al azar", **lado("r.sort_order=1")},
             {"corte": "Ronda 2", **lado("r.sort_order=2")},
             {"corte": "Ronda 3 en adelante — por clasificación", **lado("r.sort_order>=3")}]

e = con.execute(f"""SELECT CAST(count(*) AS BIGINT),
    CAST(sum(CASE WHEN m.draw THEN 1 ELSE 0 END) AS BIGINT),
    CAST(sum(CASE WHEN m.winner_victories IS NULL OR m.winner_victories<2 THEN 1 ELSE 0 END) AS BIGINT)
  FROM matches m JOIN tournaments t ON t.id=m.tournament_id
  JOIN tournament_periods tp ON tp.tournament_id=t.id
  WHERE t.format_name='Racial Edición' AND m.reported AND NOT COALESCE(m.is_bye,FALSE) AND {V}""", PV).fetchone()
D["empates_pct"] = round(100 * int(e[1]) / int(e[0]), 1)
D["cortadas_pct"] = round(100 * int(e[2]) / int(e[0]), 1)
D["torneos"] = con.execute(f"""SELECT count(DISTINCT t.id) FROM tournaments t
  JOIN tournament_periods tp ON tp.tournament_id=t.id
  WHERE t.format_name='Racial Edición' AND {V}""", PV).fetchone()[0]
# Se cuentan personas, no codigos: 358 filas de players comparten el codigo
# vacio (cadena, no NULL), y contar codigos distintos las colapsaba en una sola,
# subcontando ~350 jugadores.
D["jugadores_distintos"] = con.execute(f"""{L}
  SELECT count(DISTINCT pid) FROM lados WHERE pid IS NOT NULL""", PV * 2).fetchone()[0]

with open(args.out, "w", encoding="utf-8") as fh:
    json.dump(D, fh, ensure_ascii=False)
con.close()
print(f"{args.out}: {D['total_partidas']} partidas · {D['torneos']} torneos · "
      f"{D['jugadores_distintos']} jugadores · {T} titulos")
print("cruces desbalanceados con señal:", len(D["desbalanceados"]))
for x in D["desbalanceados"][:6]:
    print(f"   {x['a']:20s} sobre {x['b']:20s} {x['wr']:5.1f}%  n={x['n']}")
