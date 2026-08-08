"""reprocess_rounds relee los payloads 'round' ya guardados en raw_responses
(entity='round') y los reparsea con los parsers actuales, sin red: existen
82.709 matches reales cuyo player_id/opponent_id son el TournamentPlayer.id
y no el Person.id, y la unica forma de rellenar player_person_id/
opponent_person_id/is_bye sin re-descargar todo es reprocesar lo que ya esta
guardado localmente."""
from myl_meta.ingest.reprocess import ReprocessResult, reprocess_rounds
from myl_meta.storage.db import connect, migrate
from myl_meta.storage.repositories import save_raw, upsert


def _stale_match_row(match_id, tournament_id, round_id, player_id, opponent_id):
    """Simula una fila de matches como la dejaba el codigo con el bug: sin
    player_person_id/opponent_person_id, is_bye NULL."""
    return {
        "id": match_id,
        "tournament_id": tournament_id,
        "round_id": round_id,
        "table_no": 1,
        "reported": True,
        "draw": False,
        "player_id": player_id,
        "opponent_id": opponent_id,
        "winner_id": player_id,
        "loser_id": opponent_id,
        "winner_victories": 2,
        "loser_victories": 0,
        "player_race_id": 3,
        "opponent_race_id": 5,
        "drop_player": False,
        "drop_opponent": False,
    }


def _round_payload(round_id, tournament_id, match_id, player_id, opponent_id, person_id, opp_person_id):
    """Forma real de un payload 'round' guardado por sync_rounds: cada match
    trae Player.id/Opponent.id (TournamentPlayer) y Player.Person.id/
    Opponent.Person.id (Person, estable) anidados."""
    return {
        "id": round_id,
        "name": "Ronda 1",
        "sortOrder": 1,
        "statusId": 3,
        "TournamentMatches": [
            {
                "id": match_id,
                "tournamentId": tournament_id,
                "roundId": round_id,
                "table": 1,
                "reported": 1,
                "draw": 0,
                "playerId": player_id,
                "opponentId": opponent_id,
                "winnerId": player_id,
                "loserId": opponent_id,
                "winnerVictories": 2,
                "loserVictories": 0,
                "dropPlayer": False,
                "dropOpponent": False,
                "Player": {
                    "id": player_id,
                    "raceId": 3,
                    "Person": {"id": person_id, "fullName": "Uno", "code": "A"},
                },
                "Opponent": {
                    "id": opponent_id,
                    "raceId": 5,
                    "Person": {"id": opp_person_id, "fullName": "Dos", "code": "B"},
                },
            }
        ],
    }


def _seed(con, *, round_id=500, tournament_id=100, match_id=900, player_id=574128,
          opponent_id=574040, person_id=19420, opp_person_id=5865):
    """Deja la base en el estado post-bug: tournaments/rounds sincronizados,
    matches con player_id/opponent_id pero sin person_id, y el payload crudo
    (con ambos ids) ya guardado en raw_responses -- exactamente lo que hay
    hoy en data/myl_meta.duckdb."""
    upsert(con, "tournaments", [{"id": tournament_id, "name": "T", "rounds_synced": True}], keys=["id"])
    upsert(
        con,
        "rounds",
        [{"id": round_id, "tournament_id": tournament_id, "name": "R1"}],
        keys=["id"],
    )
    upsert(
        con,
        "matches",
        [_stale_match_row(match_id, tournament_id, round_id, player_id, opponent_id)],
        keys=["id"],
    )
    payload = _round_payload(round_id, tournament_id, match_id, player_id, opponent_id, person_id, opp_person_id)
    save_raw(con, "round", str(round_id), payload)
    return payload


def _con(tmp_path):
    connection = connect(tmp_path / "test.duckdb")
    migrate(connection)
    return connection


def test_reprocess_rounds_requires_no_client_argument(tmp_path):
    """La firma solo recibe la conexion: no hay forma de que el comando
    construya o use un MylClient, ni de que haga una llamada de red."""
    import inspect

    params = list(inspect.signature(reprocess_rounds).parameters)
    assert params == ["con"]


def test_reprocess_backfills_person_ids_from_the_stored_raw_payload(tmp_path):
    con = _con(tmp_path)
    _seed(con)

    result = reprocess_rounds(con)

    row = con.execute(
        "SELECT player_id, opponent_id, player_person_id, opponent_person_id FROM matches WHERE id = 900"
    ).fetchone()
    assert row == (574128, 574040, 19420, 5865)
    assert isinstance(result, ReprocessResult)
    con.close()


def test_reprocess_populates_is_bye_using_the_measured_rule(tmp_path):
    con = _con(tmp_path)
    upsert(con, "tournaments", [{"id": 100, "name": "T", "rounds_synced": True}], keys=["id"])
    upsert(con, "rounds", [{"id": 500, "tournament_id": 100, "name": "R1"}], keys=["id"])
    upsert(
        con,
        "matches",
        [_stale_match_row(901, 100, 500, 574128, None) | {"opponent_race_id": None}],
        keys=["id"],
    )
    payload = {
        "id": 500,
        "TournamentMatches": [
            {
                "id": 901,
                "tournamentId": 100,
                "roundId": 500,
                "reported": 1,
                "draw": 0,
                "playerId": 574128,
                "opponentId": None,
                "winnerId": 574128,
                "loserId": None,
                "Player": {"id": 574128, "raceId": 3, "Person": {"id": 19420, "code": "A"}},
                "Opponent": None,
            }
        ],
    }
    save_raw(con, "round", "500", payload)

    reprocess_rounds(con)

    is_bye = con.execute("SELECT is_bye FROM matches WHERE id = 901").fetchone()[0]
    assert is_bye is True
    con.close()


def test_reprocess_reports_payloads_and_rows_touched(tmp_path):
    con = _con(tmp_path)
    _seed(con)

    result = reprocess_rounds(con)

    assert result.payloads_processed == 1
    assert result.matches_upserted == 1
    assert result.players_upserted == 2
    con.close()


def test_reprocess_is_idempotent(tmp_path):
    con = _con(tmp_path)
    _seed(con)

    reprocess_rounds(con)
    matches_after_first = con.execute("SELECT count(*) FROM matches").fetchone()[0]
    players_after_first = con.execute("SELECT count(*) FROM players").fetchone()[0]

    result_second = reprocess_rounds(con)

    assert con.execute("SELECT count(*) FROM matches").fetchone()[0] == matches_after_first
    assert con.execute("SELECT count(*) FROM players").fetchone()[0] == players_after_first
    assert result_second.payloads_processed == 1
    assert result_second.matches_upserted == 1
    con.close()


def test_reprocess_leaves_tournaments_rounds_and_standings_untouched(tmp_path):
    con = _con(tmp_path)
    _seed(con)
    upsert(
        con,
        "standings",
        [{"tournament_id": 100, "round_id": 500, "player_id": 574128, "points": 3}],
        keys=["tournament_id", "round_id", "player_id"],
    )
    tournaments_before = con.execute("SELECT * FROM tournaments ORDER BY id").fetchall()
    rounds_before = con.execute("SELECT * FROM rounds ORDER BY id").fetchall()
    standings_before = con.execute("SELECT * FROM standings ORDER BY player_id").fetchall()

    reprocess_rounds(con)

    assert con.execute("SELECT * FROM tournaments ORDER BY id").fetchall() == tournaments_before
    assert con.execute("SELECT * FROM rounds ORDER BY id").fetchall() == rounds_before
    assert con.execute("SELECT * FROM standings ORDER BY player_id").fetchall() == standings_before
    con.close()


def test_reprocess_over_several_stored_rounds_covers_all_of_them(tmp_path):
    con = _con(tmp_path)
    _seed(con, round_id=500, tournament_id=100, match_id=900, player_id=574128, opponent_id=574040)
    _seed(con, round_id=501, tournament_id=101, match_id=901, player_id=574200, opponent_id=574201,
          person_id=30001, opp_person_id=30002)

    result = reprocess_rounds(con)

    assert result.payloads_processed == 2
    assert result.matches_upserted == 2
    row = con.execute(
        "SELECT player_person_id, opponent_person_id FROM matches WHERE id = 901"
    ).fetchone()
    assert row == (30001, 30002)
    con.close()


def test_reprocess_on_an_empty_database_does_nothing(tmp_path):
    con = _con(tmp_path)
    result = reprocess_rounds(con)
    assert result.payloads_processed == 0
    assert result.matches_upserted == 0
    con.close()
