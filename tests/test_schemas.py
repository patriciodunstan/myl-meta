import json

from myl_meta.ingest.schemas import parse_player, parse_round_detail, parse_tournament

PERSON = {
    "id": 7,
    "fullName": "Jugador Uno",
    "code": "ABC123",
    "urlAvatar": "https://cdn/avatar.png",
    "email": "secreto@example.com",
    "phone": "+56900000000",
    "documentNumber": "11111111-1",
}

TOURNAMENT = {
    "id": 100,
    "name": "Regional PBR",
    "startDate": "2026-03-14T18:00:00.000Z",
    "rounds": 5,
    "maxPlayers": 32,
    "isPresential": True,
    "isPrivate": False,
    "statusId": 4,
    "TournamentStatus": {"name": "Terminado"},
    "Store": {"name": "Tienda Central"},
    "Format": {"name": "Racial Edición"},
    "TournamentType": {"name": "Regional"},
    "Game": {"id": 1, "name": "Mitos y Leyendas"},
}

ROUND_DETAIL = {
    "id": 500,
    "name": "Ronda 1",
    "sortOrder": 1,
    "statusId": 3,
    "TournamentMatches": [
        {
            "id": 900,
            "tournamentId": 100,
            "roundId": 500,
            "table": 1,
            "reported": 1,
            "draw": 0,
            "playerId": 7,
            "opponentId": 8,
            "winnerId": 7,
            "loserId": 8,
            "winnerVictories": 2,
            "loserVictories": 1,
            "dropPlayer": False,
            "dropOpponent": False,
            "Player": {"id": 7, "raceId": 3, "Person": PERSON},
            "Opponent": {"id": 8, "raceId": 5, "Person": {**PERSON, "id": 8, "fullName": "Jugador Dos"}},
        },
        {
            "id": 901,
            "tournamentId": 100,
            "roundId": 500,
            "table": 2,
            "reported": 0,
            "draw": 0,
            "playerId": 9,
            "opponentId": 10,
            "winnerId": None,
            "loserId": None,
            "winnerVictories": None,
            "loserVictories": None,
            "dropPlayer": False,
            "dropOpponent": False,
            "Player": {"id": 9, "raceId": 2, "Person": {**PERSON, "id": 9}},
            "Opponent": {"id": 10, "raceId": 2, "Person": {**PERSON, "id": 10}},
        },
    ],
}


def test_player_drops_every_pii_field():
    player = parse_player(PERSON)
    dumped = player.model_dump()
    assert dumped == {
        "id": 7,
        "code": "ABC123",
        "full_name": "Jugador Uno",
        "avatar_url": "https://cdn/avatar.png",
    }
    assert "email" not in dumped and "phone" not in dumped and "document_number" not in dumped


def test_parse_tournament_flattens_nested_names():
    tournament = parse_tournament(TOURNAMENT)
    assert tournament.id == 100
    assert tournament.format_name == "Racial Edición"
    assert tournament.status_name == "Terminado"
    assert tournament.store_name == "Tienda Central"
    assert tournament.game_id == 1
    assert tournament.start_date.year == 2026


def test_parse_tournament_tolerates_missing_nested_blocks():
    tournament = parse_tournament({"id": 1, "name": "Sin datos"})
    assert tournament.format_name is None
    assert tournament.start_date is None


def test_parse_round_detail_extracts_matches_players_and_rejects():
    matches, players, rejected = parse_round_detail(ROUND_DETAIL, tournament_id=100)
    assert [match.id for match in matches] == [900]
    assert matches[0].player_race_id == 3
    assert matches[0].opponent_race_id == 5
    assert matches[0].reported is True
    assert matches[0].draw is False
    assert {player.id for player in players} == {7, 8, 9, 10}
    assert len(rejected) == 1
    assert rejected[0][1] == "sin ganador ni empate"


def test_rejected_payload_never_carries_pii():
    tainted = {
        **ROUND_DETAIL,
        "TournamentMatches": [{**ROUND_DETAIL["TournamentMatches"][1], "id": 904}],
    }
    _matches, _players, rejected = parse_round_detail(tainted, tournament_id=100)
    assert len(rejected) == 1
    payload, reason = rejected[0]
    assert reason == "sin ganador ni empate"
    serialised = json.dumps(payload)
    assert "secreto@example.com" not in serialised
    assert "+56900000000" not in serialised
    assert "11111111-1" not in serialised
    assert "email" not in serialised
    assert "phone" not in serialised
    assert "documentNumber" not in serialised


def test_a_bye_is_kept_not_rejected():
    bye = {
        **ROUND_DETAIL,
        "TournamentMatches": [
            {
                **ROUND_DETAIL["TournamentMatches"][1],
                "id": 902,
                "opponentId": None,
                "Opponent": None,
                "winnerId": None,
                "loserId": None,
            }
        ],
    }
    matches, _players, rejected = parse_round_detail(bye, tournament_id=100)
    assert [match.id for match in matches] == [902]
    assert rejected == []


def test_a_draw_is_kept_without_winner():
    drawn = {
        **ROUND_DETAIL,
        "TournamentMatches": [{**ROUND_DETAIL["TournamentMatches"][1], "id": 903, "draw": 1}],
    }
    matches, _players, rejected = parse_round_detail(drawn, tournament_id=100)
    assert [match.id for match in matches] == [903]
    assert rejected == []
