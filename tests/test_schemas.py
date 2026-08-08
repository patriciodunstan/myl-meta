import json

from myl_meta.ingest.schemas import (
    parse_player,
    parse_race,
    parse_round,
    parse_round_detail,
    parse_standing,
    parse_tournament,
)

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
    "Game": {"id": 4, "name": "Primer Bloque"},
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
            "Player": {"id": 7, "raceId": 3, "Race": {"id": 3, "name": "Sombra"}, "Person": PERSON},
            "Opponent": {
                "id": 8,
                "raceId": 5,
                "Race": {"id": 5, "name": "Mestizo"},
                "Person": {**PERSON, "id": 8, "fullName": "Jugador Dos"},
            },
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
    assert tournament.game_id == 4
    assert tournament.start_date.year == 2026


def test_parse_tournament_tolerates_missing_nested_blocks():
    tournament = parse_tournament({"id": 1, "name": "Sin datos"})
    assert tournament.format_name is None
    assert tournament.start_date is None


def test_parse_round_detail_extracts_matches_players_and_rejects():
    matches, players, rejected, races = parse_round_detail(ROUND_DETAIL, tournament_id=100)
    assert [match.id for match in matches] == [900]
    assert matches[0].player_race_id == 3
    assert matches[0].opponent_race_id == 5
    assert matches[0].reported is True
    assert matches[0].draw is False
    assert {player.id for player in players} == {7, 8, 9, 10}
    assert len(rejected) == 1
    assert rejected[0][1] == "sin ganador ni empate"
    assert {(race.id, race.name) for race in races} == {(3, "Sombra"), (5, "Mestizo")}


def test_rejected_payload_never_carries_pii():
    tainted = {
        **ROUND_DETAIL,
        "TournamentMatches": [{**ROUND_DETAIL["TournamentMatches"][1], "id": 904}],
    }
    _matches, _players, rejected, _races = parse_round_detail(tainted, tournament_id=100)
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
    matches, _players, rejected, _races = parse_round_detail(bye, tournament_id=100)
    assert [match.id for match in matches] == [902]
    assert rejected == []


def test_a_draw_is_kept_without_winner():
    drawn = {
        **ROUND_DETAIL,
        "TournamentMatches": [{**ROUND_DETAIL["TournamentMatches"][1], "id": 903, "draw": 1}],
    }
    matches, _players, rejected, _races = parse_round_detail(drawn, tournament_id=100)
    assert [match.id for match in matches] == [903]
    assert rejected == []


# --- Fix 1/2: pin de cada mapeo campo-a-campo ---------------------------
#
# Los tests de arriba prueban forma y comportamiento (bye, draw, PII), pero
# ninguno pin-ea que cada campo llegue a su destino correcto: harian pasar
# igual una version de schemas.py que intercambiara winnerVictories con
# loserVictories, o pgw con ogw, invirtiendo en silencio el resultado
# central del proyecto (la estimacion de quien gana el primer juego, que se
# deriva de esa distribucion 2-0 vs 2-1).
#
# Cada fixture de aca usa un valor distinto y reconocible por campo -- no
# numeros repetidos -- para que CUALQUIER transposicion de dos campos rompa
# al menos un assert. (Ver el "mutation check" en el reporte final: se
# transpuso winner_victories/loser_victories a mano, se corrio la suite, y
# fallo un test de este bloque.)


def test_parse_tournament_maps_every_field_without_transposition():
    raw = {
        "id": 111,
        "name": "Tour-Name-A",
        "startDate": "2020-01-02T03:04:05.000Z",
        "rounds": 7,
        "maxPlayers": 64,
        "isPresential": True,
        "isPrivate": False,
        "statusId": 21,
        "TournamentStatus": {"name": "EstadoX"},
        "Store": {"name": "TiendaY"},
        "Format": {"name": "FormatoZ"},
        "TournamentType": {"name": "TipoW"},
        "Game": {"id": 4, "name": "Primer Bloque"},
    }
    tournament = parse_tournament(raw)
    assert tournament.id == 111
    assert tournament.name == "Tour-Name-A"
    assert (
        tournament.start_date.year,
        tournament.start_date.month,
        tournament.start_date.day,
        tournament.start_date.hour,
        tournament.start_date.minute,
        tournament.start_date.second,
    ) == (2020, 1, 2, 3, 4, 5)
    assert tournament.rounds == 7
    assert tournament.max_players == 64
    assert tournament.is_presential is True
    assert tournament.is_private is False
    assert tournament.status_id == 21
    assert tournament.status_name == "EstadoX"
    assert tournament.store_name == "TiendaY"
    assert tournament.format_name == "FormatoZ"
    assert tournament.type_name == "TipoW"
    assert tournament.game_id == 4
    assert tournament.game_name == "Primer Bloque"


def test_parse_round_maps_every_field_without_transposition():
    raw = {
        "id": 555,
        "name": "RondaQ",
        "sortOrder": 3,
        "statusId": 9,
        "totalMatches": 12,
    }
    round_ = parse_round(raw, tournament_id=111)
    assert round_.id == 555
    assert round_.tournament_id == 111
    assert round_.name == "RondaQ"
    assert round_.sort_order == 3
    assert round_.status_id == 9
    assert round_.total_matches == 12


def test_parse_round_detail_maps_every_match_field_without_transposition():
    raw = {
        "id": 555,
        "name": "RondaQ",
        "sortOrder": 3,
        "statusId": 9,
        "TournamentMatches": [
            {
                "id": 9001,
                "tournamentId": 111,
                "roundId": 556,  # distinto del "id" de la ronda (555): si el
                # parser cayera al fallback `raw["id"]` en vez de leer
                # roundId, este test lo detectaria.
                "table": 31,
                "reported": True,
                "draw": False,
                "playerId": 32,
                "opponentId": 33,
                "winnerId": 34,
                "loserId": 35,
                "winnerVictories": 36,
                "loserVictories": 37,
                # reported/draw/dropPlayer/dropOpponent son 4 booleanos: con
                # solo 2 valores posibles, algun par siempre va a coincidir
                # (pigeonhole). Esta combinacion minimiza el dano: separa
                # los dos pares mas propensos a transponerse por error --
                # reported/dropPlayer y draw/dropOpponent, cada uno mapeado
                # de forma independiente en parse_round_detail -- para que
                # intercambiar cualquiera de esos dos pares rompa un assert.
                "dropPlayer": False,
                "dropOpponent": True,
                "Player": {
                    "id": 32,
                    "raceId": 38,
                    "Race": {"id": 38, "name": "RazaPlayer"},
                    "Person": {"id": 32, "fullName": "P32"},
                },
                "Opponent": {
                    "id": 33,
                    "raceId": 39,
                    "Race": {"id": 39, "name": "RazaOpponent"},
                    "Person": {"id": 33, "fullName": "P33"},
                },
            }
        ],
    }
    matches, _players, rejected, races = parse_round_detail(raw, tournament_id=111)
    assert rejected == []
    assert len(matches) == 1
    match_ = matches[0]
    assert match_.id == 9001
    assert match_.tournament_id == 111
    assert match_.round_id == 556
    assert match_.table_no == 31
    assert match_.reported is True
    assert match_.draw is False
    assert match_.player_id == 32
    assert match_.opponent_id == 33
    assert match_.winner_id == 34
    assert match_.loser_id == 35
    assert match_.winner_victories == 36
    assert match_.loser_victories == 37
    assert match_.player_race_id == 38
    assert match_.opponent_race_id == 39
    assert match_.drop_player is False
    assert match_.drop_opponent is True
    assert {(race.id, race.name) for race in races} == {(38, "RazaPlayer"), (39, "RazaOpponent")}


def test_parse_standing_maps_every_field_without_transposition():
    raw = {
        "Standing": [
            {
                "id": 61,
                "playerId": 62,
                "position": 63,
                "points": 64,
                "omw": 0.65,
                "pgw": 0.66,
                "ogw": 0.67,
                "TournamentPlayer": {
                    "id": 62,
                    "raceId": 68,
                    "Person": {"id": 62, "fullName": "P62"},
                },
            }
        ]
    }
    standings, _players = parse_standing(raw, tournament_id=111, round_id=556)
    assert len(standings) == 1
    standing = standings[0]
    assert standing.tournament_id == 111
    assert standing.round_id == 556
    assert standing.player_id == 62
    assert standing.position == 63
    assert standing.points == 64
    assert standing.omw == 0.65
    assert standing.pgw == 0.66
    assert standing.ogw == 0.67
    assert standing.race_id == 68


# --- Race { id name }: resolucion de nombres de raza ---------------------


def test_parse_race_reads_id_and_name():
    race = parse_race({"id": 6, "name": "Eterno"})
    assert race.id == 6
    assert race.name == "Eterno"


def test_parse_race_tolerates_missing_block():
    assert parse_race(None) is None


def test_parse_race_tolerates_a_block_without_a_name():
    assert parse_race({"id": 6, "name": None}) is None


def test_parse_round_detail_dedupes_races_seen_more_than_once():
    """El mismo raceId aparece en decenas de matches por ronda; el parser no
    debe devolver una entrada de Race por match, sino una por id distinto."""
    raw = {
        "id": 500,
        "TournamentMatches": [
            {
                "id": 900,
                "roundId": 500,
                "winnerId": 7,
                "playerId": 7,
                "opponentId": 8,
                "Player": {"id": 7, "raceId": 3, "Race": {"id": 3, "name": "Sombra"}},
                "Opponent": {"id": 8, "raceId": 3, "Race": {"id": 3, "name": "Sombra"}},
            },
            {
                "id": 901,
                "roundId": 500,
                "winnerId": 9,
                "playerId": 9,
                "opponentId": 10,
                "Player": {"id": 9, "raceId": 3, "Race": {"id": 3, "name": "Sombra"}},
                "Opponent": {"id": 10, "raceId": 5, "Race": {"id": 5, "name": "Mestizo"}},
            },
        ],
    }
    _matches, _players, _rejected, races = parse_round_detail(raw, tournament_id=100)
    assert {(race.id, race.name) for race in races} == {(3, "Sombra"), (5, "Mestizo")}


def test_parse_round_detail_ignores_a_match_with_no_race_block_at_all():
    raw = {
        "id": 500,
        "TournamentMatches": [
            {
                "id": 902,
                "roundId": 500,
                "winnerId": 7,
                "playerId": 7,
                "opponentId": 8,
                "Player": {"id": 7, "raceId": 3},
                "Opponent": {"id": 8, "raceId": 5},
            }
        ],
    }
    matches, _players, _rejected, races = parse_round_detail(raw, tournament_id=100)
    assert matches[0].player_race_id == 3
    assert races == []


# --- player_person_id / opponent_person_id: TournamentPlayer.id vs Person.id --
#
# player_id/opponent_id son el id de inscripcion (TournamentPlayer), distinto
# por torneo para la misma persona; players.id es el Person.id estable. Sin
# player_person_id/opponent_person_id, matches no se puede unir contra
# players -- exactamente el defecto que este bloque fija.


def test_parse_round_detail_maps_person_ids_distinct_from_tournament_player_ids():
    raw = {
        "id": 184367,
        "TournamentMatches": [
            {
                "id": 1222716,
                "roundId": 184367,
                "table": 1,
                "reported": 1,
                "draw": 0,
                "playerId": 574128,  # TournamentPlayer.id, no Person.id
                "opponentId": 574040,
                "winnerId": 574128,
                "loserId": 574040,
                "Player": {"id": 574128, "raceId": 29, "Person": {"id": 19420, "code": "CL19420"}},
                "Opponent": {"id": 574040, "raceId": 3, "Person": {"id": 5865, "code": "CL5865"}},
            }
        ],
    }
    matches, _players, rejected, _races = parse_round_detail(raw, tournament_id=52584)
    assert rejected == []
    match_ = matches[0]
    assert match_.player_id == 574128
    assert match_.opponent_id == 574040
    assert match_.player_person_id == 19420
    assert match_.opponent_person_id == 5865


def test_parse_round_detail_tolerates_a_side_with_no_person_block():
    raw = {
        "id": 500,
        "TournamentMatches": [
            {
                "id": 900,
                "roundId": 500,
                "winnerId": 7,
                "playerId": 7,
                "opponentId": 8,
                "reported": 1,
                "draw": 0,
                "Player": {"id": 7, "raceId": 3},
                "Opponent": {"id": 8, "raceId": 5},
            }
        ],
    }
    matches, _players, _rejected, _races = parse_round_detail(raw, tournament_id=100)
    assert matches[0].player_person_id is None
    assert matches[0].opponent_person_id is None


# --- is_bye: replica la regla medida contra la base real -------------------
#
# Medido en produccion: opponent_race_id IS NULL AND reported = true AND
# draw = false describe exactamente los 3.851 byes (el lado Player gana
# 3.851 de 3.851). Cualquier consumidor que despivote matches en filas por
# lado sin excluir is_bye inventa un rival fantasma con 0% de victorias.


def _bye_match(match_id=902, reported=True, draw=False, opponent=None):
    return {
        "id": match_id,
        "roundId": 500,
        "table": 1,
        "reported": reported,
        "draw": draw,
        "playerId": 7,
        "opponentId": None,
        "winnerId": 7 if not draw else None,
        "loserId": None,
        "Player": {"id": 7, "raceId": 3, "Person": {"id": 70, "code": "A"}},
        "Opponent": opponent,
    }


def test_a_reported_match_with_no_opponent_is_flagged_as_bye():
    raw = {"id": 500, "TournamentMatches": [_bye_match()]}
    matches, _players, rejected, _races = parse_round_detail(raw, tournament_id=100)
    assert rejected == []
    assert matches[0].is_bye is True


def test_a_normal_two_sided_match_is_not_flagged_as_bye():
    raw = {
        "id": 500,
        "TournamentMatches": [
            {
                "id": 900,
                "roundId": 500,
                "reported": 1,
                "draw": 0,
                "playerId": 7,
                "opponentId": 8,
                "winnerId": 7,
                "loserId": 8,
                "Player": {"id": 7, "raceId": 3, "Person": {"id": 70}},
                "Opponent": {"id": 8, "raceId": 5, "Person": {"id": 80}},
            }
        ],
    }
    matches, _players, _rejected, _races = parse_round_detail(raw, tournament_id=100)
    assert matches[0].is_bye is False


def test_an_unreported_match_with_no_opponent_is_not_flagged_as_bye():
    """La regla medida exige reported = true; sin eso no cuenta como bye
    (aunque tampoco se rechaza: sigue siendo un bye funcionalmente, solo que
    is_bye no lo marca hasta que se reporte)."""
    raw = {"id": 500, "TournamentMatches": [_bye_match(reported=False)]}
    matches, _players, rejected, _races = parse_round_detail(raw, tournament_id=100)
    assert rejected == []
    assert matches[0].is_bye is False
