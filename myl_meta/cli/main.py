"""CLI de myl-meta."""
import math
import os
from datetime import date
from pathlib import Path

import typer

from myl_meta.banlist.fetch import fetch_posts
from myl_meta.banlist.load import coverage, load_banlist
from myl_meta.banlist.model import default_banlist_path, load_banlist_file
from myl_meta.banlist.validate import BanlistValidationError
from myl_meta.client.graphql import MylClient
from myl_meta.ingest.progress import Progress, format_progress
from myl_meta.ingest.races import DEFAULT_MAX_BATCHES, sync_races
from myl_meta.ingest.reprocess import reprocess_rounds
from myl_meta.ingest.rounds import DEFAULT_BATCH_SIZE, PBR_FORMAT, sync_rounds
from myl_meta.ingest.standings import sync_standings
from myl_meta.ingest.tournaments import sync_tournaments
from myl_meta.storage.db import connect, migrate

app = typer.Typer(help="Analitica del metajuego competitivo de Mitos y Leyendas")
sync_app = typer.Typer(help="Ingesta desde torneos.myl.cl")
check_app = typer.Typer(help="Verificaciones sobre la data ingerida")
reprocess_app = typer.Typer(help="Reprocesa datos ya guardados localmente en raw_responses, sin red")
banlist_app = typer.Typer(help="Periodos de banlist para segmentar el metajuego")
app.add_typer(sync_app, name="sync")
app.add_typer(check_app, name="check")
app.add_typer(reprocess_app, name="reprocess")
app.add_typer(banlist_app, name="banlist")

DEFAULT_DB = "data/myl_meta.duckdb"
DEFAULT_BANLIST_RAW_DIR = "data/banlists/raw"


def _validate_finite_rate(value: float) -> float:
    """min=/max= en RateOption no bastan: Click compara con < y >, y toda
    comparacion con NaN es False, asi que un FloatRange con solo min/max deja
    pasar `nan` sin fallar. RateLimiter ya rechaza esto como ultima linea de
    defensa, pero la CLI debe fallar temprano con un mensaje claro en vez de
    una excepcion cruda."""
    if not math.isfinite(value):
        raise typer.BadParameter("la tasa debe ser un numero finito (no infinito ni NaN)")
    return value


# min=0.01 evita que --rate 0 (o negativo) desactive el rate limiting: en
# RateLimiter, rate_per_sec <= 0 se traduce en intervalo 0, es decir sin
# limite. max=100 descarta valores enormes (--rate 1e300) que colapsan el
# intervalo a ~0 en la practica. El callback cubre el hueco que min/max no
# cubren: --rate inf y --rate nan. No debe existir forma de pedirle a la CLI
# que desactive el rate limiting contra la API en vivo.
RateOption = typer.Option(
    1.0,
    min=0.01,
    max=100.0,
    callback=_validate_finite_rate,
    help="Requests por segundo contra la API (0.01-100).",
)

# None (el default) significa "recorrer todas las paginas" -- el comportamiento
# actual, sin acotar. min=1 rechaza 0 y negativos: no tiene sentido pedir un
# recorrido de cero o menos paginas, y dejarlo pasar en silencio terminaria
# recorriendo cero paginas (0) o todas (negativos, si algun llamador tratara
# el valor como "sin limite"). Igual que RateOption, la validacion vive en el
# borde de la CLI para fallar temprano con un mensaje claro.
MaxPagesOption = typer.Option(
    None,
    min=1,
    help="Limite de paginas a recorrer contra la API (por defecto: todas).",
)

# 100 es el tamano de lote medido como el mejor compromiso entre numero de
# requests y duracion de cada uno (100 torneos: ~4.9s por request; 300: ~14.7s,
# server-side mas pesado). min=1 rechaza 0 y negativos por la misma razon que
# MaxPagesOption: dejarlos pasar terminaria pidiendo lotes vacios o con un
# significado ambiguo de "sin limite".
BatchSizeOption = typer.Option(
    DEFAULT_BATCH_SIZE,
    min=1,
    help="Torneos por lote al sincronizar rondas (por defecto: 100).",
)

# El backfill de razas se detiene apenas resuelve todos los ids que matches
# necesita: en la practica 1-2 lotes bastan (un lote de 100 torneos trae
# ~9600 matches). max_batches acota cuanto puede insistir si algun id quedara
# sin aparecer, para no terminar recorriendo todo el historico. min=1 por la
# misma razon que BatchSizeOption: 0 o negativos no tienen un significado util.
MaxBatchesOption = typer.Option(
    DEFAULT_MAX_BATCHES,
    min=1,
    help="Limite de lotes a intentar al resolver nombres de raza (por defecto: 5).",
)


# Acotar la ingesta por fecha es lo normal, no la excepcion: el historico
# completo son mas de 22.000 torneos y horas de ingesta, y el analisis trabaja
# siempre sobre una ventana de periodos de banlist. Se recibe como texto y se
# parsea aca para fallar temprano con un mensaje claro en vez de una excepcion
# cruda a mitad de la corrida.
SinceOption = typer.Option(
    None,
    help="Solo torneos que empiezan en esta fecha o despues (YYYY-MM-DD).",
)


def _parse_since(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise typer.BadParameter(f"fecha invalida {value!r}, se espera YYYY-MM-DD") from exc


def _printer(rows_label: str):
    """Imprime una linea por lote. Es la unica forma de ver el avance: DuckDB
    admite un escritor o varios lectores, nunca ambos, asi que mientras la
    ingesta corre ningun otro proceso puede abrir la base para consultarla."""

    def report(progress: Progress) -> None:
        typer.echo(format_progress(progress, rows_label=rows_label))

    return report


def _open(db: str):
    con = connect(Path(db))
    migrate(con)
    return con


def _client(rate: float) -> MylClient:
    return MylClient(token=os.environ.get("MYL_TOKEN"), rate_per_sec=rate)


@app.command()
def init(db: str = DEFAULT_DB) -> None:
    """Crea la base y su esquema."""
    _open(db).close()
    typer.echo(f"base lista en {db}")


@sync_app.command("tournaments")
def sync_tournaments_command(
    db: str = DEFAULT_DB,
    rate: float = RateOption,
    game_id: int = 4,
    limit: int = 50,
    max_pages: int | None = MaxPagesOption,
) -> None:
    con = _open(db)
    result = sync_tournaments(_client(rate), con, game_id=game_id, limit=limit, max_pages=max_pages)
    con.close()
    typer.echo(f"torneos: {result.fetched} traidos, {result.upserted} guardados")


@sync_app.command("rounds")
def sync_rounds_command(
    db: str = DEFAULT_DB,
    rate: float = RateOption,
    format_name: str = PBR_FORMAT,
    batch_size: int = BatchSizeOption,
    since: str | None = SinceOption,
) -> None:
    con = _open(db)
    result = sync_rounds(
        _client(rate), con, format_name=format_name, batch_size=batch_size,
        since=_parse_since(since), on_progress=_printer("matches"),
    )
    con.close()
    typer.echo(
        f"matches: {result.upserted} guardados, {result.quarantined} en cuarentena"
        f" ({result.failed_batches} lotes fallidos)"
    )


@sync_app.command("standings")
def sync_standings_command(
    db: str = DEFAULT_DB,
    rate: float = RateOption,
    format_name: str = PBR_FORMAT,
    since: str | None = SinceOption,
) -> None:
    con = _open(db)
    result = sync_standings(
        _client(rate), con, format_name=format_name, since=_parse_since(since),
        on_progress=_printer("standings"),
    )
    con.close()
    typer.echo(f"standings: {result.upserted} guardados")


@sync_app.command("races")
def sync_races_command(
    db: str = DEFAULT_DB,
    rate: float = RateOption,
    batch_size: int = BatchSizeOption,
    max_batches: int = MaxBatchesOption,
) -> None:
    """Backfill de nombres de raza sobre matches ya ingeridos. No re-sincroniza
    rounds ni matches: solo resuelve los ids de raza que matches ya tiene."""
    con = _open(db)
    result = sync_races(_client(rate), con, batch_size=batch_size, max_batches=max_batches)
    con.close()
    typer.echo(f"razas: {len(result.resolved)} resueltas en {result.batches_used} lote(s)")
    for race_id in sorted(result.resolved):
        typer.echo(f"  {race_id} -> {result.resolved[race_id]}")
    if result.unresolved:
        typer.echo(f"AVISO: ids de raza sin resolver: {list(result.unresolved)}")


@sync_app.command("all")
def sync_all_command(
    db: str = DEFAULT_DB,
    rate: float = RateOption,
    format_name: str = PBR_FORMAT,
    max_pages: int | None = MaxPagesOption,
    batch_size: int = BatchSizeOption,
    since: str | None = SinceOption,
) -> None:
    """Corre las tres ingestas en orden. Repetirlo es seguro: tournaments es
    idempotente pero no reanudable (siempre vuelve a la pagina 1); rounds y
    standings si retoman solo lo pendiente (reanudables)."""
    con = _open(db)
    client = _client(rate)
    window = _parse_since(since)
    tournaments = sync_tournaments(client, con, max_pages=max_pages)
    rounds = sync_rounds(
        client, con, format_name=format_name, batch_size=batch_size, since=window,
        on_progress=_printer("matches"),
    )
    standings = sync_standings(
        client, con, format_name=format_name, since=window, on_progress=_printer("standings")
    )
    con.close()
    typer.echo(
        f"torneos {tournaments.upserted} | matches {rounds.upserted}"
        f" (cuarentena {rounds.quarantined}, {rounds.failed_batches} lotes fallidos)"
        f" | standings {standings.upserted}"
    )


@reprocess_app.command("rounds")
def reprocess_rounds_command(db: str = DEFAULT_DB) -> None:
    """Re-parsea los payloads 'round' ya guardados en raw_responses con los
    parsers actuales (rellena player_person_id, opponent_person_id, is_bye)
    y hace upsert de matches/players/races. No construye ningun MylClient:
    no puede hacer ninguna llamada de red, ni siquiera por accidente."""
    con = _open(db)
    result = reprocess_rounds(con)
    con.close()
    typer.echo(
        f"payloads reprocesados: {result.payloads_processed}"
        f" | matches: {result.matches_upserted}"
        f" | players: {result.players_upserted}"
        f" | races: {result.races_upserted}"
        f" | cuarentena: {result.quarantined}"
    )
    if result.skipped_unknown_tournament:
        typer.echo(
            f"AVISO: {result.skipped_unknown_tournament} rondas guardadas sin fila"
            " correspondiente en rounds; se omitieron"
        )


@check_app.command("bo3")
def check_bo3(db: str = DEFAULT_DB) -> None:
    """Valida el supuesto del spec: los matches se juegan al mejor de 3."""
    con = _open(db)
    rows = con.execute(
        """
        SELECT winner_victories, loser_victories, count(*) AS total
        FROM matches
        WHERE winner_victories IS NOT NULL
        GROUP BY 1, 2
        ORDER BY total DESC
        """
    ).fetchall()
    con.close()
    total = sum(row[2] for row in rows)
    if total == 0:
        typer.echo("sin matches con marcador registrado")
        return
    for winner_victories, loser_victories, count in rows:
        share = 100 * count / total
        typer.echo(f"{winner_victories}-{loser_victories}: {count} ({share:.1f}%)")
    bo3 = sum(row[2] for row in rows if row[0] == 2 and row[1] in (0, 1))
    if bo3 / total < 0.9:
        typer.echo(
            f"AVISO: solo {100 * bo3 / total:.1f}% de los matches son 2-0 o 2-1;"
            " no son al mejor de 3 y la metrica del dado derivado no aplica a todos"
        )


@banlist_app.command("fetch")
def banlist_fetch_command(
    out: str = DEFAULT_BANLIST_RAW_DIR,
    last: int = typer.Option(9, min=1, help="Cuantos posts recientes bajar."),
    rate: float = RateOption,
) -> None:
    """Baja los posts de banlist general del blog a la capa cruda en disco.
    Solo se usa al preparar o revisar la transcripcion."""
    result = fetch_posts(Path(out), last=last, rate_per_sec=rate)
    typer.echo(f"posts guardados: {len(result.saved)} en {out}")
    for path in result.saved:
        typer.echo(f"  {path.name}")
    for url, error in result.failed:
        typer.echo(f"AVISO: no se pudo bajar {url}: {error}")
    for url in result.unrecognized:
        typer.echo(f"AVISO: url no reconocida (no calza con ninguna fecha valida): {url}")


@banlist_app.command("load")
def banlist_load_command(
    db: str = DEFAULT_DB,
    json_path: str | None = typer.Option(
        None, help="Ruta del archivo curado (por defecto: el del paquete)."
    ),
) -> None:
    """Valida el archivo curado y lo carga. Si la validacion falla no se toca
    la base y se listan todos los problemas de una vez."""
    source = Path(json_path) if json_path else default_banlist_path()
    banlist = load_banlist_file(source)
    con = _open(db)
    try:
        result = load_banlist(con, banlist)
    except BanlistValidationError as exc:
        for problem in exc.problems:
            typer.echo(f"{problem.rule}  {problem.where}: {problem.detail}")
        typer.echo(f"ERROR: {len(exc.problems)} problema(s); la base quedo intacta")
        raise typer.Exit(code=1) from exc
    finally:
        con.close()
    typer.echo(f"banlists: {result.periods} periodo(s), {result.changes} cambio(s)")


@banlist_app.command("show")
def banlist_show_command(db: str = DEFAULT_DB, format_name: str = PBR_FORMAT) -> None:
    """Periodos cargados y cobertura sobre los datos ingeridos."""
    con = _open(db)
    periods = con.execute(
        """
        SELECT p.label, p.effective_from, p.effective_to, count(c.card_name)
        FROM banlist_periods p
        LEFT JOIN banlist_changes c ON c.period_id = p.id
        GROUP BY 1, 2, 3
        ORDER BY p.effective_from
        """
    ).fetchall()
    if not periods:
        con.close()
        typer.echo("sin periodos cargados; corre 'myl-meta banlist load'")
        return
    for label, effective_from, effective_to, changes in periods:
        hasta = effective_to if effective_to is not None else "vigente"
        typer.echo(f"{label}  {effective_from} -> {hasta}  ({changes} cambios)")
    typer.echo("")
    result = coverage(con, format_name=format_name)
    con.close()
    if not result.rows:
        typer.echo("sin torneos ingeridos en el formato; corre 'myl-meta sync all'")
    else:
        for row in result.rows:
            label = row.period_label if row.period_label is not None else "sin periodo"
            typer.echo(f"{label:14s} torneos={row.tournaments:5d}  partidas={row.matches:7d}")
    typer.echo(
        f"{'excluidos por formato':14s} torneos={result.excluded_tournaments:5d}"
        f"  partidas={result.excluded_matches:7d}  (formato != {format_name!r})"
    )
