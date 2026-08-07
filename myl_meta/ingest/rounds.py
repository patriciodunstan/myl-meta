"""Ingesta de rondas y matches. Solo para el formato objetivo: es la parte
cara (un request por ronda)."""
from myl_meta.ingest.queries import ROUND_DETAIL, ROUNDS
from myl_meta.ingest.result import SyncResult
from myl_meta.ingest.schemas import parse_round, parse_round_detail
from myl_meta.storage.repositories import quarantine, save_raw, upsert

PBR_FORMAT = "Racial Edición"
FINISHED_STATUSES = {"Terminado", "Reportado"}


def pending_tournament_ids(con, format_name: str) -> list[int]:
    rows = con.execute(
        """
        SELECT id FROM tournaments
        WHERE format_name = ? AND NOT COALESCE(rounds_synced, FALSE)
        ORDER BY start_date NULLS LAST, id
        """,
        [format_name],
    ).fetchall()
    return [row[0] for row in rows]


def _is_finished(con, tournament_id: int, finished_statuses: set[str]) -> bool:
    row = con.execute(
        "SELECT status_name FROM tournaments WHERE id = ?", [tournament_id]
    ).fetchone()
    return bool(row) and row[0] in finished_statuses


def sync_rounds(
    client,
    con,
    format_name: str = PBR_FORMAT,
    finished_statuses: set[str] | None = None,
) -> SyncResult:
    finished = finished_statuses if finished_statuses is not None else FINISHED_STATUSES
    result = SyncResult()
    for tournament_id in pending_tournament_ids(con, format_name):
        raw_rounds = client.execute(
            ROUNDS, {"tournamentId": tournament_id, "paginate": 999}
        )["allTournamentRounds"] or []
        upsert(
            con,
            "rounds",
            [parse_round(raw, tournament_id).model_dump() for raw in raw_rounds],
            keys=["id"],
        )
        for raw_round in raw_rounds:
            detail = client.execute(ROUND_DETAIL, {"id": raw_round["id"]})["TournamentRound"]
            save_raw(con, "round", str(raw_round["id"]), detail)
            matches, players, rejected = parse_round_detail(detail, tournament_id)
            upsert(con, "players", [player.model_dump() for player in players], keys=["id"])
            upsert(con, "matches", [m.model_dump() for m in matches], keys=["id"])
            for scrubbed_match, reason in rejected:
                quarantine(con, "match", str(scrubbed_match.get("id")), reason, scrubbed_match)
            result = result + SyncResult(
                fetched=len(matches), upserted=len(matches), quarantined=len(rejected)
            )
        if _is_finished(con, tournament_id, finished):
            con.execute("UPDATE tournaments SET rounds_synced = TRUE WHERE id = ?", [tournament_id])
    return result
