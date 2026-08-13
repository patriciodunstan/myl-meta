"""Generador unico de informes personales.

Uso:
    python scripts/generar_informe_personal.py CL23227 CL22961
    python scripts/generar_informe_personal.py --db otra.duckdb --out /tmp CL23227

Todos los informes personales salen de aqui, para que sigan el mismo estandar:
ventana de periodos para el campo, historial completo del jugador, Wilson al
95% en todo, n visible, y nada que se afirme con el intervalo cruzando el 50%.
Ver docs/estandar-informes.md.
"""
import argparse
import json
import math
from datetime import UTC, datetime
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parent.parent
CSS_PATH = Path(__file__).resolve().parent / "informe.css"
NOV = "(lower(t.name) LIKE '%novato%' OR lower(t.name) LIKE '%casual%')"


def wil(w, n):
    if n == 0:
        return 0.0, 0.0
    z = 1.96
    p = w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(100 * (c - m), 1), round(100 * (c + m), 1)


def nf(x, d=0):
    return f"{x:,.{d}f}".replace(",", "\u00a0").replace(".", ",").replace("\u00a0", ".")


def datos(con, pid, ventana, ciclo, desde_mes):
    """Historial completo del jugador, en la forma que espera la plantilla."""
    MIAS = f"""
    WITH mias AS (
      SELECT tp.period_label per, COALESCE(ra.name,'?') mia, COALESCE(rb.name,'?') rival,
             CAST(CASE WHEN m.draw THEN 0.5 WHEN m.winner_id=m.player_id THEN 1.0 ELSE 0.0 END AS DOUBLE) pts,
             CASE WHEN {NOV} THEN 'novatos' ELSE 'abierta' END circ,
             trim(t.store_name) tienda, t.name tnom, CAST(t.start_date AS DATE) fecha,
             m.player_id tp_id, m.tournament_id tid
      FROM matches m JOIN tournaments t ON t.id=m.tournament_id
      JOIN tournament_periods tp ON tp.tournament_id=t.id
      LEFT JOIN races ra ON ra.id=m.player_race_id LEFT JOIN races rb ON rb.id=m.opponent_race_id
      WHERE m.player_person_id=? AND m.reported AND NOT COALESCE(m.is_bye,FALSE)
      UNION ALL
      SELECT tp.period_label, COALESCE(rb.name,'?'), COALESCE(ra.name,'?'),
             CAST(CASE WHEN m.draw THEN 0.5 WHEN m.winner_id=m.opponent_id THEN 1.0 ELSE 0.0 END AS DOUBLE),
             CASE WHEN {NOV} THEN 'novatos' ELSE 'abierta' END,
             trim(t.store_name), t.name, CAST(t.start_date AS DATE),
             m.opponent_id, m.tournament_id
      FROM matches m JOIN tournaments t ON t.id=m.tournament_id
      JOIN tournament_periods tp ON tp.tournament_id=t.id
      LEFT JOIN races ra ON ra.id=m.player_race_id LEFT JOIN races rb ON rb.id=m.opponent_race_id
      WHERE m.opponent_person_id=? AND m.reported AND NOT COALESCE(m.is_bye,FALSE))
    """
    P = [pid, pid]
    d = {}
    fmt = {r[0]: (int(r[1]), float(r[2])) for r in con.execute("""
      WITH lados AS (
        SELECT m.player_race_id rid, CAST(CASE WHEN m.draw THEN 0.5 WHEN m.winner_id=m.player_id THEN 1.0 ELSE 0.0 END AS DOUBLE) pts
        FROM matches m JOIN tournaments t ON t.id=m.tournament_id JOIN tournament_periods tp ON tp.tournament_id=t.id
        WHERE t.format_name='Racial Edición' AND m.reported AND NOT COALESCE(m.is_bye,FALSE) AND tp.period_label>=?
        UNION ALL
        SELECT m.opponent_race_id, CAST(CASE WHEN m.draw THEN 0.5 WHEN m.winner_id=m.opponent_id THEN 1.0 ELSE 0.0 END AS DOUBLE)
        FROM matches m JOIN tournaments t ON t.id=m.tournament_id JOIN tournament_periods tp ON tp.tournament_id=t.id
        WHERE t.format_name='Racial Edición' AND m.reported AND NOT COALESCE(m.is_bye,FALSE) AND tp.period_label>=?)
      SELECT COALESCE(r.name,'?'), CAST(count(*) AS BIGINT), CAST(sum(l.pts) AS DOUBLE)
      FROM lados l LEFT JOIN races r ON r.id=l.rid GROUP BY 1""", [ventana, ventana]).fetchall()}

    d["razas"] = []
    for raza, n, pts in con.execute(f"{MIAS} SELECT mia, CAST(count(*) AS BIGINT), CAST(sum(pts) AS DOUBLE) FROM mias GROUP BY 1 ORDER BY 2 DESC", P).fetchall():
        n, pts = int(n), float(pts)
        lo, hi = wil(pts, n)
        fn, fp = fmt.get(raza, (0, 0.0))
        d["razas"].append({"raza": raza, "n": n, "wr": round(100 * pts / n, 1), "lo": lo, "hi": hi,
                           "fmt": round(100 * fp / fn, 1) if fn else None})
    tn = sum(r["n"] for r in d["razas"])
    tp = sum(r["n"] * r["wr"] / 100 for r in d["razas"])
    if tn == 0:
        # Jugador sin partidas reportadas: no hay nada que medir, pero el
        # generador no debe reventar por eso.
        d["global"] = {"n": 0, "wr": 0.0, "lo": 0.0, "hi": 0.0}
    else:
        lo, hi = wil(tp, tn)
        d["global"] = {"n": tn, "wr": round(100 * tp / tn, 1), "lo": lo, "hi": hi}

    d["circuito"] = []
    for c, n, pts in con.execute(f"{MIAS} SELECT circ, CAST(count(*) AS BIGINT), CAST(sum(pts) AS DOUBLE) FROM mias GROUP BY 1", P).fetchall():
        n, pts = int(n), float(pts)
        lo, hi = wil(pts, n)
        d["circuito"].append({"circ": c, "n": n, "wr": round(100 * pts / n, 1), "lo": lo, "hi": hi})

    d["matchups"] = []
    for rival, n, pts in con.execute(f"{MIAS} SELECT rival, CAST(count(*) AS BIGINT), CAST(sum(pts) AS DOUBLE) FROM mias GROUP BY 1 ORDER BY 2 DESC", P).fetchall():
        n, pts = int(n), float(pts)
        lo, hi = wil(pts, n)
        d["matchups"].append({"rival": rival, "n": n, "wr": round(100 * pts / n, 1), "lo": lo, "hi": hi,
                              "senal": lo > 50 or hi < 50})
    con6 = [m for m in d["matchups"] if m["n"] >= 6]
    d["mejor"] = max(con6, key=lambda m: m["wr"]) if con6 else None
    d["peor"] = min(con6, key=lambda m: m["wr"]) if con6 else None

    d["periodos"] = [{"per": r[0], "n": int(r[1]), "wr": round(100 * float(r[2]) / int(r[1]), 1)}
                     for r in con.execute(f"{MIAS} SELECT per, CAST(count(*) AS BIGINT), CAST(sum(pts) AS DOUBLE) FROM mias GROUP BY 1 ORDER BY 1 DESC", P).fetchall()]
    d["tiendas"] = [{"tienda": r[0], "circ": r[1], "n": int(r[2])}
                    for r in con.execute(f"{MIAS} SELECT tienda, circ, CAST(count(*) AS BIGINT) FROM mias GROUP BY 1,2 ORDER BY 3 DESC", P).fetchall()]

    # Ligas del mes en curso, por calendario
    ligas = {}
    for r in con.execute(f"{MIAS} SELECT fecha, tnom, tienda, per, mia, rival, pts FROM mias WHERE fecha >= ? ORDER BY 1", [*P, desde_mes]).fetchall():
        ligas.setdefault((str(r[0]), r[1], r[2], r[3]), []).append(
            {"mia": r[4], "rival": r[5], "pts": float(r[6])})
    d["mes"] = {"ligas": [], "total": 0, "pts": 0.0}
    for (f, nom, tienda, per), ps in sorted(ligas.items()):
        d["mes"]["ligas"].append({"fecha": f, "nombre": nom, "tienda": tienda,
                                  "nueva": per == ciclo, "partidas": ps, "n": len(ps),
                                  "pts": sum(p["pts"] for p in ps)})
        d["mes"]["total"] += len(ps)
        d["mes"]["pts"] += sum(p["pts"] for p in ps)

    # Posicion final normalizada
    filas = con.execute("""
      WITH ids AS (
        SELECT DISTINCT tournament_id tid, player_id tp FROM matches WHERE player_person_id=?
        UNION SELECT DISTINCT tournament_id, opponent_id FROM matches WHERE opponent_person_id=?),
      tam AS (SELECT tournament_id, count(*) n FROM standings GROUP BY 1)
      SELECT s.position, tam.n FROM standings s
      JOIN ids ON ids.tid=s.tournament_id AND ids.tp=s.player_id
      JOIN tam ON tam.tournament_id=s.tournament_id""", P).fetchall()
    if filas:
        pcts = [(int(a) - 1) / max(int(b) - 1, 1) for a, b in filas]
        d["posicion"] = {"torneos": len(filas), "percentil": round(100 * sum(pcts) / len(pcts), 1),
                         "mejor": min(int(a) for a, _ in filas),
                         "podios": sum(1 for a, _ in filas if int(a) <= 3),
                         "tam_medio": round(sum(int(b) for _, b in filas) / len(filas), 1)}
    d["rivales"] = [{"code": r[0], "n": int(r[1]), "pts": float(r[2]),
                     "wr": round(100 * float(r[2]) / int(r[1]), 1)}
                    for r in con.execute("""
      WITH m AS (
        SELECT p.code cod, CASE WHEN m.draw THEN 0.5 WHEN m.winner_id=m.player_id THEN 1.0 ELSE 0.0 END pts
        FROM matches m JOIN players p ON p.id=m.opponent_person_id
        WHERE m.player_person_id=? AND m.reported AND NOT COALESCE(m.is_bye,FALSE)
        UNION ALL
        SELECT p.code, CASE WHEN m.draw THEN 0.5 WHEN m.winner_id=m.opponent_id THEN 1.0 ELSE 0.0 END
        FROM matches m JOIN players p ON p.id=m.player_person_id
        WHERE m.opponent_person_id=? AND m.reported AND NOT COALESCE(m.is_bye,FALSE))
      SELECT cod, CAST(count(*) AS BIGINT), CAST(sum(pts) AS DOUBLE) FROM m GROUP BY 1
      HAVING count(*)>=3 ORDER BY 2 DESC LIMIT 8""", P).fetchall()]
    return d


def html(cod, d, F, ciclo, corte):
    CSS = CSS_PATH.read_text(encoding="utf-8")
    circ = {c["circ"]: c for c in d["circuito"]}
    ab, no = circ.get("abierta"), circ.get("novatos")
    principal = d["razas"][0]["raza"]

    # circuito
    if ab and no and ab["n"] >= 20 and no["n"] >= 20:
        firme = (no["lo"] > ab["hi"]) or (ab["lo"] > no["hi"])
        sec_circ = f"""
  <section>
    <h2>Dónde juegas cambia tu resultado</h2>
    <div class="card scroll">
      <table>
        <thead><tr><th>Circuito</th><th class="num">Partidas</th><th class="num">Rendimiento</th>
          <th class="num">IC 95%</th></tr></thead>
        <tbody>
          <tr><td>Ligas de novatos y casuales</td><td class="num">{no["n"]}</td>
              <td class="num"><strong>{nf(no["wr"],1)}%</strong></td>
              <td class="num ci">{nf(no["lo"],1)} – {nf(no["hi"],1)}</td></tr>
          <tr><td>Ligas abiertas y avanzado</td><td class="num">{ab["n"]}</td>
              <td class="num"><strong>{nf(ab["wr"],1)}%</strong></td>
              <td class="num ci">{nf(ab["lo"],1)} – {nf(ab["hi"],1)}</td></tr>
        </tbody>
      </table>
    </div>
    <p class="note">
      {"<strong>La diferencia es firme:</strong> los intervalos no se solapan." if firme else
       "<strong>Los intervalos se solapan</strong>, así que la diferencia todavía no se puede afirmar."}
      Son dos niveles de competencia distintos: en las abiertas el campo es más fuerte.
    </p>
  </section>
"""
    else:
        sec_circ = f"""
  <section>
    <h2>Dónde juegas</h2>
    <div class="card scroll">
      <table>
        <thead><tr><th>Tienda</th><th>Circuito</th><th class="num">Partidas</th></tr></thead>
        <tbody>{"".join(f'<tr><td>{t["tienda"]}</td><td>{t["circ"]}</td><td class="num">{t["n"]}</td></tr>' for t in d["tiendas"])}</tbody>
      </table>
    </div>
    <p class="note">
      Para comparar rendimiento entre circuitos hacen falta al menos 20 partidas en cada uno.
      Todavía no las hay, así que no se puede separar.
    </p>
  </section>
"""

    filas_razas = "".join(
        f'<tr><td>{r["raza"]}</td><td class="num">{r["n"]}</td>'
        f'<td class="num"><strong>{nf(r["wr"],1)}%</strong></td>'
        f'<td class="num ci">{nf(r["lo"],1)} – {nf(r["hi"],1)}</td>'
        f'<td class="num">{nf(r["fmt"],1)}%</td>'
        f'<td class="num ci">{"sin señal" if (r["hi"]-r["lo"])>18 else "—"}</td></tr>'
        for r in d["razas"] if r["fmt"])

    mu6 = [m for m in d["matchups"] if m["n"] >= 6]
    if len(mu6) >= 3:
        filas_mu = "".join(
            f'<tr><td>{m["rival"]}</td><td class="num">{m["n"]}</td>'
            f'<td class="num" style="color:{"var(--neg)" if m["hi"]<50 else "var(--pos)" if m["lo"]>50 else "var(--muted)"}">'
            f'<strong>{nf(m["wr"],1)}%</strong></td>'
            f'<td class="num ci">{nf(m["lo"],1)} – {nf(m["hi"],1)}</td>'
            f'<td class="num ci">{"comprobado" if m["senal"] else "sin señal"}</td></tr>'
            for m in mu6)
        sec_mu = f"""
  <section>
    <h2>Contra quién ganas y contra quién no</h2>
    <p class="prose">
      Tus cruces con 6 partidas o más. La última columna dice si la diferencia con el 50%
      resiste la prueba; en verde o rojo solo lo comprobado.
    </p>
    <div class="card scroll">
      <table>
        <thead><tr><th>Rival</th><th class="num">Partidas</th><th class="num">Tú</th>
          <th class="num">IC 95%</th><th class="num">¿Señal?</th></tr></thead>
        <tbody>{filas_mu}</tbody>
      </table>
    </div>
  </section>
"""
    else:
        sec_mu = f"""
  <section>
    <h2>Tus cruces todavía no se pueden leer</h2>
    <p class="note">
      Para saber contra qué razas ganas hacen falta al menos 6 partidas por rival, y hoy
      solo tienes {len(mu6)} cruce{"s" if len(mu6)!=1 else ""} que llegue{"n" if len(mu6)!=1 else ""} a eso.
      Cualquier ranking con estos datos sería inventado. La referencia útil son los números
      del formato completo, donde cada cruce tiene entre 200 y 2.900 partidas.
    </p>
  </section>
"""

    pos = d.get("posicion")
    sec_pos = "" if not pos else f"""
  <section>
    <h2>Dónde terminas en la tabla</h2>
    <div class="card scroll">
      <table>
        <thead><tr><th>Indicador</th><th class="num">Valor</th><th>Qué significa</th></tr></thead>
        <tbody>
          <tr><td>Torneos con clasificación</td><td class="num">{pos["torneos"]}</td>
              <td>De {nf(pos["tam_medio"],1)} jugadores en promedio.</td></tr>
          <tr><td>Posición promedio</td><td class="num"><strong>{nf(pos["percentil"],0)}%</strong></td>
              <td>50% es justo la mitad de la tabla; más bajo es mejor.</td></tr>
          <tr><td>Mejor resultado</td><td class="num">{pos["mejor"]}º</td><td></td></tr>
          <tr><td>Podios (top 3)</td><td class="num">{pos["podios"]}</td>
              <td>{nf(100*pos["podios"]/pos["torneos"],0)}% de tus torneos.</td></tr>
        </tbody>
      </table>
    </div>
    <p class="note">
      La posición va como porcentaje de la tabla y no como puesto, porque un 5º de 8 no es
      lo mismo que un 5º de 30.
    </p>
  </section>
"""

    bloques = ""
    for lg in d["mes"]["ligas"]:
        et = ('<span style="color:var(--pos)">banlist nueva</span>' if lg["nueva"]
              else '<span style="color:var(--muted)">banlist anterior</span>')
        fl = "".join(f'<tr><td>{p["mia"]}</td><td>vs {p["rival"]}</td>'
                     f'<td class="num">{"ganada" if p["pts"]==1 else ("empate" if p["pts"]==0.5 else "perdida")}</td></tr>'
                     for p in lg["partidas"])
        bloques += (f'<div class="card" style="margin-bottom:14px">'
                    f'<div style="display:flex;flex-wrap:wrap;gap:10px 18px;align-items:baseline;margin-bottom:12px">'
                    f'<strong>{lg["fecha"]}</strong><span style="color:var(--ink-2)">{lg["nombre"]}</span>'
                    f'<span style="color:var(--muted);font-size:.9em">{lg["tienda"]}</span>'
                    f'<span style="font-size:.85em">{et}</span>'
                    f'<span style="margin-left:auto;font-family:var(--mono)">{nf(lg["pts"],1)} de {lg["n"]}</span>'
                    f'</div><table><tbody>{fl}</tbody></table></div>')

    # campo del ciclo y como le va a su raza principal
    cam = sorted([r for r in F["razas"] if r["periodo"] == ciclo], key=lambda r: -r["n"])[:8]
    filas_campo = "".join(
        f'<tr><td>{r["raza"]}</td><td class="num">{nf(r["wr"],1)}%</td>'
        f'<td class="num">{r["n"]}</td></tr>' for r in cam)

    filas_riv = "".join(
        f'<tr><td style="font-family:var(--mono)">{r["code"]}</td><td class="num">{r["n"]}</td>'
        f'<td class="num">{nf(r["pts"],1)}</td><td class="num">{nf(r["wr"],1)}%</td></tr>'
        for r in d["rivales"])
    sec_riv = "" if not d["rivales"] else f"""
  <section>
    <h2>Los rivales que más repites</h2>
    <p class="prose">Jugadores que has enfrentado 3 veces o más.</p>
    <div class="card scroll">
      <table>
        <thead><tr><th>Rival</th><th class="num">Partidas</th><th class="num">Puntos</th>
          <th class="num">Rendimiento</th></tr></thead>
        <tbody>{filas_riv}</tbody>
      </table>
    </div>
    <p class="note">
      Muestras muy chicas, pero en un circuito local uno se cruza con la misma gente todo el
      tiempo y vale saber con quién.
    </p>
  </section>
"""

    filas_per = "".join(f'<tr><td>{p["per"]}</td><td class="num">{p["n"]}</td>'
                        f'<td class="num">{nf(p["wr"],1)}%</td></tr>' for p in d["periodos"])

    return f"""<title>Informe personal · {cod}</title>

{CSS}

<div class="wrap">
  <header class="top">
    <div class="eyebrow">Informe personal · {cod}</div>
    <h1>Tu juego, contra el formato</h1>
    <p class="lede">
      Tu historial completo cruzado con lo que hace el resto. Todo lo que se afirma acá trae
      su intervalo y su número de partidas — con muestras personales, la mayoría de las
      diferencias no alcanzan a significar nada, y el informe lo dice cuando así es.
    </p>
    <div class="fuente-top">
      <span class="et">Fuente</span>
      <span>Resultados oficiales publicados en <a href="https://torneos.myl.cl">torneos.myl.cl</a>,
      formato Primer Bloque · Racial Edición, al {corte}. Tu historial es
      completo; los promedios del formato usan los <strong>cuatro periodos de banlist más
      recientes</strong>.</span>
    </div>
    <div class="facts">
      <div class="fact"><span class="n">{d["global"]["n"]}</span><span class="k">partidas</span></div>
      <div class="fact"><span class="n">{nf(d["global"]["wr"],1)}%</span><span class="k">rendimiento</span></div>
      <div class="fact"><span class="n">{len(d["razas"])}</span><span class="k">razas jugadas</span></div>
      <div class="fact"><span class="n">{len({t["tienda"] for t in d["tiendas"]})}</span><span class="k">tiendas</span></div>
      <div class="fact"><span class="n">{d["mes"]["total"]}</span><span class="k">partidas en agosto</span></div>
    </div>
    <p class="note">
      Tu rendimiento global es {nf(d["global"]["wr"],1)}% con IC 95%
      {nf(d["global"]["lo"],1)}–{nf(d["global"]["hi"],1)}
      {"— indistinguible del 50%." if d["global"]["lo"] < 50 < d["global"]["hi"] else "."}
      Tu raza principal es <strong>{principal}</strong>.
    </p>
  </header>

{sec_circ}
  <section>
    <h2>Tus razas, contra el promedio del formato</h2>
    <div class="card scroll">
      <table>
        <thead><tr><th>Raza</th><th class="num">Tus partidas</th><th class="num">Tú</th>
          <th class="num">IC 95%</th><th class="num">El formato</th><th class="num">¿Señal?</th></tr></thead>
        <tbody>{filas_razas}</tbody>
      </table>
    </div>
    <p class="note">
      «Sin señal» significa que tu intervalo es tan ancho que tu número y el del formato no
      se distinguen. Con muestras personales eso es lo habitual: hacen falta del orden de 40
      a 50 partidas con una raza para empezar a medir algo tuyo.
    </p>
  </section>

{sec_mu}
{sec_pos}
  <section>
    <h2>Tu agosto, liga por liga</h2>
    <p class="prose">
      Las ligas que jugaste este mes: <strong>{d["mes"]["total"]} partidas,
      {nf(d["mes"]["pts"],1)} puntos</strong>. Las anteriores al 6 de agosto se jugaron bajo
      la <strong>banlist anterior</strong> y van marcadas.
    </p>
    {bloques if bloques else '<p class="note">Sin partidas registradas en agosto.</p>'}
  </section>

  <section>
    <h2>El campo que vas a enfrentar</h2>
    <p class="prose">
      Las razas más jugadas del ciclo de agosto y cómo les está yendo. Sirve para saber
      contra qué te vas a topar el próximo torneo.
    </p>
    <div class="card scroll">
      <table>
        <thead><tr><th>Raza</th><th class="num">Winrate del ciclo</th><th class="num">n</th></tr></thead>
        <tbody>{filas_campo}</tbody>
      </table>
    </div>
    <p class="note">
      El ciclo lleva pocas partidas, así que estos winrates son provisionales. La presencia
      de cada raza y el detalle completo están en el informe general del ciclo.
    </p>
  </section>

{sec_riv}
  <section>
    <h2>Cómo has ido en el tiempo</h2>
    <div class="card scroll">
      <table>
        <thead><tr><th>Periodo de banlist</th><th class="num">Partidas</th>
          <th class="num">Rendimiento</th></tr></thead>
        <tbody>{filas_per}</tbody>
      </table>
    </div>
    <p class="note">
      Con pocas partidas por periodo el vaivén es lo que se espera del azar. No conviene
      leer una tendencia hasta acumular varias decenas por periodo.
    </p>
  </section>

  <footer>
    <p><strong>Cómo leer esto.</strong> Historial completo del jugador, sin byes, con empates
    a medio punto. Los promedios del formato salen de los cuatro periodos de banlist más
    recientes. Intervalos de Wilson al 95%. Nada se afirma como hallazgo si su intervalo
    cruza el 50%.</p>
    <p>Datos públicos de torneos.myl.cl. Solo se usa el código público de jugador, sin
    nombres ni datos de contacto. Informe independiente, sin relación con Juego Organizado
    de Mitos y Leyendas.</p>
  </footer>
</div>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("codigos", nargs="+", help="Codigos publicos de jugador, ej. CL23227")
    ap.add_argument("--db", type=Path, default=RAIZ / "data" / "myl_meta.duckdb",
                    help="Base DuckDB (por defecto data/myl_meta.duckdb del repo).")
    ap.add_argument("--datos", type=Path, default=RAIZ / "reportes" / "final.json",
                    help="JSON del panorama general, salido de recalcular_general.py.")
    ap.add_argument("--out", type=Path, default=RAIZ / "reportes",
                    help="Carpeta donde escribir los informes.")
    ap.add_argument("--ventana", default="2026-05",
                    help="Primer periodo de banlist de la ventana del formato.")
    ap.add_argument("--ciclo", default="2026-08", help="Periodo de banlist vigente.")
    ap.add_argument("--corte", default=datetime.now(UTC).astimezone().strftime("%d-%m-%Y"),
                    help="Fecha de corte de los datos, para mostrar en el informe.")
    ap.add_argument("--desde-mes", default="2026-08-01",
                    help="Primer dia del mes a detallar liga por liga (YYYY-MM-DD).")
    args = ap.parse_args()

    if not args.db.exists():
        ap.error(f"no existe la base {args.db}")
    if not args.datos.exists():
        ap.error(f"no existe {args.datos}; corre antes scripts/recalcular_general.py")
    args.out.mkdir(parents=True, exist_ok=True)

    with open(args.datos, encoding="utf-8") as fh:
        F = json.load(fh)
    con = duckdb.connect(str(args.db), read_only=True)
    try:
        for cod in args.codigos:
            row = con.execute("SELECT id FROM players WHERE code=?", [cod]).fetchone()
            if not row:
                print(f"{cod}: no existe en la base")
                continue
            d = datos(con, int(row[0]), args.ventana, args.ciclo, args.desde_mes)
            if d["global"]["n"] == 0:
                print(f"{cod}: sin partidas reportadas, no se genera informe")
                continue
            (args.out / f"personal-{cod}.html").write_text(
                html(cod, d, F, args.ciclo, args.corte), encoding="utf-8")
            with open(args.out / f"personal-{cod}.json", "w", encoding="utf-8") as fh:
                json.dump(d, fh, ensure_ascii=False)
            print(f"{cod}: {d['global']['n']} partidas · {d['mes']['total']} en el mes · "
                  f"{len(d['razas'])} razas · informe en {args.out / f'personal-{cod}.html'}")
    finally:
        con.close()


if __name__ == "__main__":
    main()
