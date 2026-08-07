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
    winner_id: int | None = None
    loser_id: int | None = None
    winner_victories: int | None = None
    loser_victories: int | None = None
    player_race_id: int | None = None
    opponent_race_id: int | None = None
    drop_player: bool = False
    drop_opponent: bool = False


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


def parse_round_detail(
    raw: dict[str, Any],
    tournament_id: int,
) -> tuple[list[Match], list[Player], list[tuple[dict[str, Any], str]]]:
    matches: list[Match] = []
    players: dict[int, Player] = {}
    rejected: list[tuple[dict[str, Any], str]] = []
    for raw_match in raw.get("TournamentMatches") or []:
        for side in ("Player", "Opponent"):
            player = parse_player((raw_match.get(side) or {}).get("Person"))
            if player:
                players[player.id] = player
        reason = _is_playable(raw_match)
        if reason:
            rejected.append((raw_match, reason))
            continue
        matches.append(
            Match(
                id=raw_match["id"],
                tournament_id=tournament_id,
                round_id=raw_match.get("roundId") or raw["id"],
                table_no=raw_match.get("table"),
                reported=bool(raw_match.get("reported")),
                draw=bool(raw_match.get("draw")),
                player_id=raw_match.get("playerId"),
                opponent_id=raw_match.get("opponentId"),
                winner_id=raw_match.get("winnerId"),
                loser_id=raw_match.get("loserId"),
                winner_victories=raw_match.get("winnerVictories"),
                loser_victories=raw_match.get("loserVictories"),
                player_race_id=(raw_match.get("Player") or {}).get("raceId"),
                opponent_race_id=(raw_match.get("Opponent") or {}).get("raceId"),
                drop_player=bool(raw_match.get("dropPlayer")),
                drop_opponent=bool(raw_match.get("dropOpponent")),
            )
        )
    return matches, list(players.values()), rejected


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
