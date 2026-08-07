import pytest

from myl_meta.ingest.standings import sync_standings
from myl_meta.storage.db import connect, migrate
from myl_meta.storage.repositories import upsert


class FakeClient:
    def __init__(self, standing_by_round):
        self.standing_by_round = standing_by_round
        self.calls = []

    def execute(self, query, variables=None):
        payload = variables["TournamentStandingInput"]
        self.calls.append(payload)
        return {"TournamentStanding": self.standing_by_round[payload["roundId"]]}


def standing_row(player_id, position):
    return {
        "id": position,
        "playerId": player_id,
        "position": position,
        "points": 9,
        "omw": 0.66,
        "pgw": 0.7,
        "ogw": 0.6,
        "TournamentPlayer": {
            "id": player_id,
            "drop": False,
            "raceId": 3,
            "Person": {"id": player_id, "fullName": f"Jugador {player_id}", "code": f"C{player_id}"},
        },
    }


@pytest.fixture
def con(tmp_path):
    connection = connect(tmp_path / "test.duckdb")
    migrate(connection)
    upsert(
        connection,
        "tournaments",
        [{"id": 100, "format_name": "Racial Edición", "status_name": "Terminado"}],
        keys=["id"],
    )
    upsert(
        connection,
        "rounds",
        [
            {"id": 500, "tournament_id": 100, "name": "R1", "sort_order": 1},
            {"id": 501, "tournament_id": 100, "name": "R2", "sort_order": 2},
        ],
        keys=["id"],
    )
    yield connection
    connection.close()


def test_sync_uses_the_last_round_of_the_tournament(con):
    client = FakeClient({501: {"Standing": [standing_row(7, 1), standing_row(8, 2)]}})
    sync_standings(client, con)
    assert client.calls == [{"tournamentId": 100, "roundId": 501}]


def test_sync_stores_standings_and_players(con):
    client = FakeClient({501: {"Standing": [standing_row(7, 1), standing_row(8, 2)]}})
    result = sync_standings(client, con)
    assert result.fetched == 2
    assert con.execute("SELECT race_id FROM standings WHERE player_id = 7").fetchone()[0] == 3
    assert con.execute("SELECT count(*) FROM players").fetchone()[0] == 2


def test_finished_tournament_is_not_refetched(con):
    payload = {501: {"Standing": [standing_row(7, 1)]}}
    sync_standings(FakeClient(payload), con)
    second = FakeClient(payload)
    sync_standings(second, con)
    assert second.calls == []


def test_sync_twice_does_not_duplicate_standings(con):
    payload = {501: {"Standing": [standing_row(7, 1)]}}
    sync_standings(FakeClient(payload), con)
    con.execute("UPDATE tournaments SET standings_synced = FALSE WHERE id = 100")
    sync_standings(FakeClient(payload), con)
    assert con.execute("SELECT count(*) FROM standings").fetchone()[0] == 1


def test_sync_selects_round_with_highest_sort_order_not_last_inserted(tmp_path):
    """Los rounds se insertan a proposito de forma que 'ultimo insertado' y
    'id mas alto' apuntan a una ronda distinta de la de mayor sort_order, para
    que este test no pueda pasar por accidente por el orden de insercion."""
    connection = connect(tmp_path / "order.duckdb")
    migrate(connection)
    upsert(
        connection,
        "tournaments",
        [{"id": 200, "format_name": "Racial Edición", "status_name": "Terminado"}],
        keys=["id"],
    )
    # id=700, sort_order=5: id mas alto, insertada primera.
    upsert(
        connection,
        "rounds",
        [{"id": 700, "tournament_id": 200, "name": "R1", "sort_order": 5}],
        keys=["id"],
    )
    # id=200, sort_order=9: sort_order mas alto (la correcta), ni id mas alto
    # ni insertada al final.
    upsert(
        connection,
        "rounds",
        [{"id": 200, "tournament_id": 200, "name": "R2", "sort_order": 9}],
        keys=["id"],
    )
    # id=999, sort_order=1: id mas alto y ultima insertada, pero sort_order
    # mas bajo de las tres.
    upsert(
        connection,
        "rounds",
        [{"id": 999, "tournament_id": 200, "name": "R3", "sort_order": 1}],
        keys=["id"],
    )

    client = FakeClient({200: {"Standing": [standing_row(7, 1)]}})
    sync_standings(client, connection)

    assert client.calls == [{"tournamentId": 200, "roundId": 200}]
    connection.close()


def test_tournament_without_rounds_does_not_crash(tmp_path):
    """Un torneo sin rondas no tiene standing que buscar: no debe reventar
    ni generar llamadas al cliente."""
    connection = connect(tmp_path / "no_rounds.duckdb")
    migrate(connection)
    upsert(
        connection,
        "tournaments",
        [{"id": 300, "format_name": "Racial Edición", "status_name": "Terminado"}],
        keys=["id"],
    )

    client = FakeClient({})
    result = sync_standings(client, connection)

    assert client.calls == []
    assert result.fetched == 0
    connection.close()


def test_empty_standing_list_does_not_crash(con):
    client = FakeClient({501: {"Standing": []}})
    result = sync_standings(client, con)
    assert result.fetched == 0
    assert con.execute("SELECT count(*) FROM standings").fetchone()[0] == 0
