"""Backfill de myl_meta.storage.races. Los 82k+ matches ya ingeridos solo
tienen player_race_id/opponent_race_id (enteros); ROUNDS_BATCH ahora trae
Race { id name } anidado, pero re-sincronizar rounds/matches para conseguir
los nombres no es aceptable. sync_races resuelve el gap sin volver a tocar
rounds ni matches: reconsulta allTournamentRounds sobre torneos ya
sincronizados, cosecha los bloques Race que trae, y se detiene apenas resuelve
todos los ids que matches necesita o al agotar un numero acotado de lotes."""
from dataclasses import dataclass, field

from myl_meta.ingest.queries import ROUNDS_BATCH
from myl_meta.ingest.rounds import DEFAULT_BATCH_SIZE
from myl_meta.ingest.schemas import parse_round_detail
from myl_meta.storage.repositories import upsert

DEFAULT_MAX_BATCHES = 5


@dataclass
class RaceSyncResult:
    resolved: dict[int, str] = field(default_factory=dict)
    unresolved: tuple[int, ...] = ()
    batches_used: int = 0


def needed_race_ids(con) -> set[int]:
    """ids de raza que matches necesita resolver: distinct player_race_id y
    opponent_race_id, sin NULL (opponent_race_id es NULL en los byes)."""
    rows = con.execute(
        """
        SELECT player_race_id AS race_id FROM matches WHERE player_race_id IS NOT NULL
        UNION
        SELECT opponent_race_id FROM matches WHERE opponent_race_id IS NOT NULL
        """
    ).fetchall()
    return {row[0] for row in rows}


def _candidate_tournament_ids(con) -> list[int]:
    """Solo torneos con rounds ya sincronizados pueden traer de vuelta un
    raceId que ya vimos en matches -- son la unica fuente relevante."""
    rows = con.execute(
        "SELECT id FROM tournaments WHERE COALESCE(rounds_synced, FALSE) ORDER BY id"
    ).fetchall()
    return [row[0] for row in rows]


def sync_races(
    client,
    con,
    batch_size: int = DEFAULT_BATCH_SIZE,
    max_batches: int = DEFAULT_MAX_BATCHES,
) -> RaceSyncResult:
    needed = needed_race_ids(con)
    tournament_ids = _candidate_tournament_ids(con)
    resolved: dict[int, str] = {}
    batches_used = 0
    for start in range(0, len(tournament_ids), batch_size):
        if batches_used >= max_batches or needed <= resolved.keys():
            break
        batch_ids = tournament_ids[start : start + batch_size]
        raw_rounds = client.execute(ROUNDS_BATCH, {"ids": batch_ids})["allTournamentRounds"] or []
        batches_used += 1
        for raw_round in raw_rounds:
            _matches, _players, _rejected, races = parse_round_detail(
                raw_round, tournament_id=raw_round.get("tournamentId")
            )
            for race in races:
                resolved[race.id] = race.name
    if resolved:
        upsert(
            con,
            "races",
            [{"id": race_id, "name": name} for race_id, name in resolved.items()],
            keys=["id"],
        )
    unresolved = tuple(sorted(needed - resolved.keys()))
    return RaceSyncResult(resolved=resolved, unresolved=unresolved, batches_used=batches_used)
