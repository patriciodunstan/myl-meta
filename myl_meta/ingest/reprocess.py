"""Reprocesa payloads 'round' ya guardados en raw_responses con los parsers
actuales, sin red. Existe para reparar defectos de mapeo (player_person_id/
opponent_person_id/is_bye) sobre datos ya ingeridos sin volver a golpear la
API: raw_responses ya trae todo lo que ROUNDS_BATCH pedia en el momento de
la ingesta original, Person { id fullName urlAvatar code } incluido.

No recibe (ni construye) un client: la firma de reprocess_rounds es prueba
en si misma de que no puede hacer ninguna llamada de red. Tampoco toca
tournaments, rounds ni standings -- el tournament_id de cada ronda se
resuelve leyendo la fila que ya existe en rounds, no re-ingiriendola."""
from dataclasses import dataclass

from myl_meta.ingest.schemas import parse_round_detail
from myl_meta.storage.repositories import load_raw, quarantine, upsert


@dataclass
class ReprocessResult:
    payloads_processed: int = 0
    matches_upserted: int = 0
    players_upserted: int = 0
    races_upserted: int = 0
    quarantined: int = 0
    skipped_unknown_tournament: int = 0


def _stored_round_ids(con) -> list[str]:
    rows = con.execute(
        "SELECT entity_id FROM raw_responses WHERE entity = 'round' ORDER BY entity_id"
    ).fetchall()
    return [row[0] for row in rows]


def _tournament_id_for_round(con, round_id: int) -> int | None:
    """rounds ya tiene el tournament_id de cada ronda desde la ingesta
    original (parse_round lo fija al vuelo). Reusarlo evita depender de que
    el payload crudo de la ronda traiga su propio tournamentId a nivel de
    raiz -- en la practica solo viaja dentro de cada match."""
    row = con.execute("SELECT tournament_id FROM rounds WHERE id = ?", [round_id]).fetchone()
    return row[0] if row else None


def reprocess_rounds(con) -> ReprocessResult:
    """Re-parsea cada payload 'round' guardado y hace upsert de matches,
    players y races. Corre en una unica transaccion: si algo falla a mitad
    de camino, no queda un reprocesamiento parcial a medias."""
    result = ReprocessResult()
    con.execute("BEGIN TRANSACTION")
    try:
        for round_id_str in _stored_round_ids(con):
            payload = load_raw(con, "round", round_id_str)
            if payload is None:
                continue
            tournament_id = _tournament_id_for_round(con, int(round_id_str))
            if tournament_id is None:
                result.skipped_unknown_tournament += 1
                continue
            matches, players, rejected, races = parse_round_detail(payload, tournament_id)
            result.players_upserted += upsert(
                con, "players", [player.model_dump() for player in players], keys=["id"]
            )
            result.races_upserted += upsert(
                con, "races", [race.model_dump() for race in races], keys=["id"]
            )
            result.matches_upserted += upsert(
                con, "matches", [match.model_dump() for match in matches], keys=["id"]
            )
            for scrubbed_match, reason in rejected:
                quarantine(con, "match", str(scrubbed_match.get("id")), reason, scrubbed_match)
                result.quarantined += 1
            result.payloads_processed += 1
    except Exception:
        con.execute("ROLLBACK")
        raise
    else:
        con.execute("COMMIT")
    return result
