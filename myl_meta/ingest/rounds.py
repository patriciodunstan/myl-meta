"""Ingesta de rondas y matches, en lotes de torneos: un unico
allTournamentRounds(tournamentId_in: [...]) por lote trae las rondas de
varios torneos con TournamentMatches ya anidado, en vez de un request por
torneo mas un request por ronda."""
import time
from collections.abc import Iterable
from datetime import date

from myl_meta.ingest.progress import Progress, ProgressCallback
from myl_meta.ingest.queries import ROUNDS_BATCH
from myl_meta.ingest.result import SyncResult
from myl_meta.ingest.schemas import parse_round, parse_round_detail
from myl_meta.storage.repositories import quarantine, save_raw, upsert

PBR_FORMAT = "Racial Edición"
FINISHED_STATUSES = {"Terminado", "Reportado"}
DEFAULT_BATCH_SIZE = 100


def pending_tournament_ids(con, format_name: str, since: date | None = None) -> list[int]:
    """since acota la ingesta por fecha de inicio del torneo.

    Sin since se recorre el historico completo, que son decenas de miles de
    torneos y horas de ingesta. El analisis trabaja siempre sobre una ventana
    de periodos de banlist, asi que acotar es lo normal y no la excepcion.

    Los torneos sin start_date quedan FUERA cuando se pasa since: no hay forma
    de saber si caen en la ventana, y sin fecha tampoco son asignables a un
    periodo de banlist, o sea que no entran en ninguna metrica segmentada.
    """
    sql = """
        SELECT id FROM tournaments
        WHERE format_name = ? AND NOT COALESCE(rounds_synced, FALSE)
    """
    params: list[object] = [format_name]
    if since is not None:
        # start_date es TIMESTAMP y since es DATE: DuckDB promueve la fecha a
        # medianoche, asi que un torneo del mismo dia de la vigencia entra.
        sql += " AND start_date >= ?"
        params.append(since)
    sql += " ORDER BY start_date NULLS LAST, id"
    rows = con.execute(sql, params).fetchall()
    return [row[0] for row in rows]


def _is_finished(con, tournament_id: int, finished_statuses: set[str]) -> bool:
    row = con.execute(
        "SELECT status_name FROM tournaments WHERE id = ?", [tournament_id]
    ).fetchone()
    return bool(row) and row[0] in finished_statuses


def _batches(ids: list[int], batch_size: int) -> Iterable[list[int]]:
    for start in range(0, len(ids), batch_size):
        yield ids[start : start + batch_size]


def _sync_batch(client, con, batch_ids: list[int], finished: set[str]) -> SyncResult:
    """Trae y persiste un lote. Corre dentro de una transaccion: si algo
    falla a mitad de camino, nada de lo que este lote iba a escribir queda
    a medias, y el llamador puede reintentar el lote completo mas tarde."""
    raw_rounds = client.execute(ROUNDS_BATCH, {"ids": batch_ids})["allTournamentRounds"] or []
    rounds_by_tournament: dict[int, list] = {tournament_id: [] for tournament_id in batch_ids}
    for raw_round in raw_rounds:
        rounds_by_tournament.setdefault(raw_round.get("tournamentId"), []).append(raw_round)

    result = SyncResult()
    for tournament_id in batch_ids:
        tournament_rounds = rounds_by_tournament.get(tournament_id, [])
        upsert(
            con,
            "rounds",
            [parse_round(raw, tournament_id).model_dump() for raw in tournament_rounds],
            keys=["id"],
        )
        for raw_round in tournament_rounds:
            # Clave estable: el id de la ronda, no el lote (la membresia de
            # un lote varia entre corridas y rompería la idempotencia de la
            # capa raw si se usara como parte de la clave).
            save_raw(con, "round", str(raw_round["id"]), raw_round)
            matches, players, rejected, races = parse_round_detail(raw_round, tournament_id)
            upsert(con, "players", [player.model_dump() for player in players], keys=["id"])
            upsert(con, "races", [race.model_dump() for race in races], keys=["id"])
            upsert(con, "matches", [m.model_dump() for m in matches], keys=["id"])
            for scrubbed_match, reason in rejected:
                quarantine(con, "match", str(scrubbed_match.get("id")), reason, scrubbed_match)
            result = result + SyncResult(
                fetched=len(matches), upserted=len(matches), quarantined=len(rejected)
            )
        if _is_finished(con, tournament_id, finished):
            con.execute("UPDATE tournaments SET rounds_synced = TRUE WHERE id = ?", [tournament_id])
    return result


def sync_rounds(
    client,
    con,
    format_name: str = PBR_FORMAT,
    finished_statuses: set[str] | None = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    since: date | None = None,
    on_progress: ProgressCallback | None = None,
) -> SyncResult:
    """since acota por fecha de inicio del torneo, ver pending_tournament_ids.

    on_progress se llama al cerrar cada lote, tambien cuando el lote fallo: una
    corrida que se esta rompiendo lote a lote tiene que verse mientras pasa, no
    al final.
    """
    finished = finished_statuses if finished_statuses is not None else FINISHED_STATUSES
    pending = pending_tournament_ids(con, format_name, since)
    all_batches = list(_batches(pending, batch_size))
    started = time.monotonic()
    result = SyncResult()
    done = 0
    for index, batch_ids in enumerate(all_batches, start=1):
        con.execute("BEGIN TRANSACTION")
        try:
            result = result + _sync_batch(client, con, batch_ids, finished)
        except Exception as exc:  # noqa: BLE001 - un lote no debe tumbar la corrida completa
            con.execute("ROLLBACK")
            print(f"lote fallido (torneos {batch_ids}): {exc}")
            result = result + SyncResult(failed_batches=1)
        else:
            con.execute("COMMIT")
        done += len(batch_ids)
        if on_progress is not None:
            on_progress(
                Progress(
                    done=done,
                    total=len(pending),
                    rows=result.upserted,
                    elapsed_seconds=time.monotonic() - started,
                    batch=index,
                    batches=len(all_batches),
                )
            )
    return result
