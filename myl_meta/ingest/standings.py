"""Ingesta del standing final (el de la ultima ronda) de cada torneo."""
import time
from datetime import date

from myl_meta.ingest.progress import Progress, ProgressCallback
from myl_meta.ingest.queries import STANDING
from myl_meta.ingest.result import SyncResult
from myl_meta.ingest.rounds import FINISHED_STATUSES, PBR_FORMAT
from myl_meta.ingest.schemas import parse_standing
from myl_meta.storage.repositories import save_raw, upsert

# standings avanza de a un torneo por request, asi que reportar cada uno seria
# ruido. Cada 25 da una linea cada ~25 segundos al ritmo por defecto.
PROGRESS_EVERY = 25


def _pending(
    con, format_name: str, finished_statuses: set[str], since: date | None = None
) -> list[tuple[int, int, str | None]]:
    # ORDER BY r.sort_order DESC, r.id DESC makes the pick total: if two
    # rounds of the same tournament share a sort_order, the higher round id
    # wins on every run, regardless of the order rows come back from the DB.
    #
    # t.status_name IN (...) restricts to terminal tournaments: a "final
    # standing" is only meaningful once the tournament is over. Without this,
    # a tournament synced mid-event gets a standing for whatever round was
    # last at that moment; a later run picks a higher sort_order round and
    # inserts under a *new* round_id (the PK is tournament_id, round_id,
    # player_id), so the earlier intermediate-round rows are never replaced
    # and accumulate as orphans nobody can tell apart from the real final one.
    #
    # since acota por fecha de inicio del torneo, igual que en rounds: sin el
    # filtro se recorre el historico completo, un request por torneo. Los
    # torneos sin start_date quedan fuera cuando se pasa since, por la misma
    # razon que alli.
    placeholders = ", ".join("?" for _ in finished_statuses)
    date_filter = " AND t.start_date >= ?" if since is not None else ""
    rows = con.execute(
        f"""
        SELECT t.id, r.id AS last_round_id, t.status_name
        FROM tournaments t
        JOIN rounds r ON r.tournament_id = t.id
        WHERE t.format_name = ?
          AND NOT COALESCE(t.standings_synced, FALSE)
          AND t.status_name IN ({placeholders}){date_filter}
        QUALIFY row_number() OVER (
            PARTITION BY t.id ORDER BY r.sort_order DESC, r.id DESC
        ) = 1
        ORDER BY t.id
        """,
        [format_name, *finished_statuses, *([since] if since is not None else [])],
    ).fetchall()
    return [(row[0], row[1], row[2]) for row in rows]


def sync_standings(
    client,
    con,
    format_name: str = PBR_FORMAT,
    finished_statuses: set[str] | None = None,
    since: date | None = None,
    on_progress: ProgressCallback | None = None,
) -> SyncResult:
    """since acota por fecha de inicio del torneo, ver _pending.

    on_progress se llama cada PROGRESS_EVERY torneos y una vez al terminar, para
    que el ultimo tramo incompleto tambien se vea.
    """
    finished = finished_statuses if finished_statuses is not None else FINISHED_STATUSES
    pending = _pending(con, format_name, finished, since)
    started = time.monotonic()
    result = SyncResult()
    for done, (tournament_id, round_id, status_name) in enumerate(pending, start=1):
        data = client.execute(
            STANDING, {"TournamentStandingInput": {"tournamentId": tournament_id, "roundId": round_id}}
        )["TournamentStanding"]
        save_raw(con, "standing", f"{tournament_id}:{round_id}", data)
        standings, players = parse_standing(data, tournament_id, round_id)
        upsert(con, "players", [player.model_dump() for player in players], keys=["id"])
        upsert(
            con,
            "standings",
            [standing.model_dump() for standing in standings],
            keys=["tournament_id", "round_id", "player_id"],
        )
        result = result + SyncResult(fetched=len(standings), upserted=len(standings))
        if status_name in finished:
            con.execute(
                "UPDATE tournaments SET standings_synced = TRUE WHERE id = ?", [tournament_id]
            )
        if on_progress is not None and (done % PROGRESS_EVERY == 0 or done == len(pending)):
            on_progress(
                Progress(
                    done=done,
                    total=len(pending),
                    rows=result.upserted,
                    elapsed_seconds=time.monotonic() - started,
                )
            )
    return result
