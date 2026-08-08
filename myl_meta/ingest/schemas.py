"""Modelos de dominio y parsers. La PII se descarta aqui, por construccion."""
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class Player(BaseModel):
    id: int
    code: str | None = None
    full_name: str | None = None
    avatar_url: str | None = None


class Tournament(BaseModel):
    id: int
    name: str | None = None
    start_date: datetime | None = None
    rounds: int | None = None
    max_players: int | None = None
    is_presential: bool | None = None
    is_private: bool | None = None
    status_id: int | None = None
    status_name: str | None = None
    store_name: str | None = None
    format_name: str | None = None
    type_name: str | None = None
    game_id: int | None = None
    game_name: str | None = None


class Round(BaseModel):
    id: int
    tournament_id: int
    name: str | None = None
    sort_order: int | None = None
    status_id: int | None = None
    total_matches: int | None = None


class Match(BaseModel):
    id: int
    tournament_id: int
    round_id: int
    table_no: int | None = None
    reported: bool = False
    draw: bool = False
    player_id: int | None = None
    opponent_id: int | None = None
    player_person_id: int | None = None
    opponent_person_id: int | None = None
    winner_id: int | None = None
    loser_id: int | None = None
    winner_victories: int | None = None
    loser_victories: int | None = None
    player_race_id: int | None = None
    opponent_race_id: int | None = None
    drop_player: bool = False
    drop_opponent: bool = False
    is_bye: bool = False


class Race(BaseModel):
    id: int
    name: str


class Standing(BaseModel):
    tournament_id: int
    round_id: int
    player_id: int
    position: int | None = None
    points: int | None = None
    omw: float | None = None
    pgw: float | None = None
    ogw: float | None = None
    race_id: int | None = None


def _nested(raw: dict[str, Any], block: str, field: str) -> Any:
    return (raw.get(block) or {}).get(field)


def parse_player(raw_person: dict[str, Any] | None) -> Player | None:
    """Solo copia campos publicos. email/phone/documentNumber nunca se leen."""
    if not raw_person or raw_person.get("id") is None:
        return None
    return Player(
        id=raw_person["id"],
        code=raw_person.get("code"),
        full_name=raw_person.get("fullName"),
        avatar_url=raw_person.get("urlAvatar"),
    )


def parse_race(raw_race: dict[str, Any] | None) -> Race | None:
    """Solo se acepta si trae id y name; un id sin name no sirve para
    resolver nada y no vale la pena persistirlo."""
    if not raw_race or raw_race.get("id") is None or not raw_race.get("name"):
        return None
    return Race(id=raw_race["id"], name=raw_race["name"])


def parse_tournament(raw: dict[str, Any]) -> Tournament:
    return Tournament(
        id=raw["id"],
        name=raw.get("name"),
        start_date=raw.get("startDate"),
        rounds=raw.get("rounds"),
        max_players=raw.get("maxPlayers"),
        is_presential=raw.get("isPresential"),
        is_private=raw.get("isPrivate"),
        status_id=raw.get("statusId"),
        status_name=_nested(raw, "TournamentStatus", "name"),
        store_name=_nested(raw, "Store", "name"),
        format_name=_nested(raw, "Format", "name"),
        type_name=_nested(raw, "TournamentType", "name"),
        game_id=_nested(raw, "Game", "id"),
        game_name=_nested(raw, "Game", "name"),
    )


def parse_round(raw: dict[str, Any], tournament_id: int) -> Round:
    return Round(
        id=raw["id"],
        tournament_id=tournament_id,
        name=raw.get("name"),
        sort_order=raw.get("sortOrder"),
        status_id=raw.get("statusId"),
        total_matches=raw.get("totalMatches"),
    )


def _is_playable(raw_match: dict[str, Any]) -> str | None:
    """Devuelve el motivo de rechazo, o None si la fila sirve."""
    if raw_match.get("draw"):
        return None
    if raw_match.get("winnerId"):
        return None
    if raw_match.get("opponentId") is None:
        return None  # bye
    return "sin ganador ni empate"


def _scrub_side_for_quarantine(raw_side: dict[str, Any] | None) -> dict[str, Any] | None:
    """Reduce un bloque Player/Opponent a los mismos campos que parse_player
    ya conserva. Nunca copia el bloque original: por eso el Person anidado
    tampoco puede filtrar email/phone/documentNumber a cuarentena."""
    if not raw_side:
        return None
    raw_person = raw_side.get("Person")
    return {
        "id": raw_side.get("id"),
        "raceId": raw_side.get("raceId"),
        "Person": None
        if not raw_person
        else {
            "id": raw_person.get("id"),
            "code": raw_person.get("code"),
            "fullName": raw_person.get("fullName"),
            "urlAvatar": raw_person.get("urlAvatar"),
        },
    }


def _scrub_match_for_quarantine(raw_match: dict[str, Any]) -> dict[str, Any]:
    """Payload de cuarentena reconstruido desde una whitelist de campos
    estructurales, igual que los parsers reales. No se arma borrando claves
    de raw_match: eso seria un blocklist, tan fragil como el bug que corrige."""
    return {
        "id": raw_match.get("id"),
        "tournamentId": raw_match.get("tournamentId"),
        "roundId": raw_match.get("roundId"),
        "table": raw_match.get("table"),
        "reported": raw_match.get("reported"),
        "draw": raw_match.get("draw"),
        "playerId": raw_match.get("playerId"),
        "opponentId": raw_match.get("opponentId"),
        "winnerId": raw_match.get("winnerId"),
        "loserId": raw_match.get("loserId"),
        "winnerVictories": raw_match.get("winnerVictories"),
        "loserVictories": raw_match.get("loserVictories"),
        "dropPlayer": raw_match.get("dropPlayer"),
        "dropOpponent": raw_match.get("dropOpponent"),
        "Player": _scrub_side_for_quarantine(raw_match.get("Player")),
        "Opponent": _scrub_side_for_quarantine(raw_match.get("Opponent")),
    }


def parse_round_detail(
    raw: dict[str, Any],
    tournament_id: int,
) -> tuple[list[Match], list[Player], list[tuple[dict[str, Any], str]], list[Race]]:
    matches: list[Match] = []
    players: dict[int, Player] = {}
    races: dict[int, Race] = {}
    rejected: list[tuple[dict[str, Any], str]] = []
    for raw_match in raw.get("TournamentMatches") or []:
        for side in ("Player", "Opponent"):
            raw_side = raw_match.get(side) or {}
            player = parse_player(raw_side.get("Person"))
            if player:
                players[player.id] = player
            race = parse_race(raw_side.get("Race"))
            if race:
                races[race.id] = race
        reason = _is_playable(raw_match)
        if reason:
            rejected.append((_scrub_match_for_quarantine(raw_match), reason))
            continue
        reported = bool(raw_match.get("reported"))
        draw = bool(raw_match.get("draw"))
        opponent_race_id = (raw_match.get("Opponent") or {}).get("raceId")
        # Regla medida contra la base real: opponent_race_id IS NULL AND
        # reported = true AND draw = false describe exactamente los byes
        # (el lado Player gana automaticamente, sin un Opponent real).
        is_bye = opponent_race_id is None and reported and not draw
        matches.append(
            Match(
                id=raw_match["id"],
                tournament_id=tournament_id,
                round_id=raw_match.get("roundId") or raw["id"],
                table_no=raw_match.get("table"),
                reported=reported,
                draw=draw,
                player_id=raw_match.get("playerId"),
                opponent_id=raw_match.get("opponentId"),
                player_person_id=_nested(raw_match.get("Player") or {}, "Person", "id"),
                opponent_person_id=_nested(raw_match.get("Opponent") or {}, "Person", "id"),
                winner_id=raw_match.get("winnerId"),
                loser_id=raw_match.get("loserId"),
                winner_victories=raw_match.get("winnerVictories"),
                loser_victories=raw_match.get("loserVictories"),
                player_race_id=(raw_match.get("Player") or {}).get("raceId"),
                opponent_race_id=opponent_race_id,
                drop_player=bool(raw_match.get("dropPlayer")),
                drop_opponent=bool(raw_match.get("dropOpponent")),
                is_bye=is_bye,
            )
        )
    return matches, list(players.values()), rejected, list(races.values())


def parse_standing(
    raw: dict[str, Any],
    tournament_id: int,
    round_id: int,
) -> tuple[list[Standing], list[Player]]:
    standings: list[Standing] = []
    players: dict[int, Player] = {}
    for row in raw.get("Standing") or []:
        tournament_player = row.get("TournamentPlayer") or {}
        player = parse_player(tournament_player.get("Person"))
        if player:
            players[player.id] = player
        if row.get("playerId") is None:
            continue
        standings.append(
            Standing(
                tournament_id=tournament_id,
                round_id=round_id,
                player_id=row["playerId"],
                position=row.get("position"),
                points=row.get("points"),
                omw=row.get("omw"),
                pgw=row.get("pgw"),
                ogw=row.get("ogw"),
                race_id=tournament_player.get("raceId"),
            )
        )
    return standings, list(players.values())
