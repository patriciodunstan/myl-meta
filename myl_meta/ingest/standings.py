"""Ingesta del standing final (el de la ultima ronda) de cada torneo."""
from myl_meta.ingest.queries import STANDING
from myl_meta.ingest.result import SyncResult
from myl_meta.ingest.rounds import FINISHED_STATUSES, PBR_FORMAT
from myl_meta.ingest.schemas import parse_standing
from myl_meta.storage.repositories import save_raw, upsert


def _pending(con, format_name: str) -> list[tuple[int, int, str | None]]:
    rows = con.execute(
        """
        SELECT t.id, max_by(r.id, r.sort_order) AS last_round_id, any_value(t.status_name)
        FROM tournaments t
        JOIN rounds r ON r.tournament_id = t.id
        WHERE t.format_name = ? AND NOT COALESCE(t.standings_synced, FALSE)
        GROUP BY t.id
        ORDER BY t.id
        """,
        [format_name],
    ).fetchall()
    return [(row[0], row[1], row[2]) for row in rows]


def sync_standings(
    client,
    con,
    format_name: str = PBR_FORMAT,
    finished_statuses: set[str] | None = None,
) -> SyncResult:
    finished = finished_statuses if finished_statuses is not None else FINISHED_STATUSES
    result = SyncResult()
    for tournament_id, round_id, status_name in _pending(con, format_name):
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
    return result
