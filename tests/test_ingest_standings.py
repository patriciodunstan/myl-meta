from datetime import date, datetime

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


def test_non_terminal_tournament_is_not_fetched_for_standings_at_all(tmp_path):
    """Fix 3: un torneo no terminal ('Iniciado') tiene rondas pero ningun
    round es realmente 'el final' todavia. sync_standings no debe pedirle
    standing a la API para el, ni insertar filas para el: hacerlo produce
    una fila que nadie puede confiar en que sea la definitiva, y que ademas
    puede quedar huerfana bajo un round_id que ya no es el ultimo (ver el
    resto de este archivo)."""
    connection = connect(tmp_path / "non_terminal.duckdb")
    migrate(connection)
    upsert(
        connection,
        "tournaments",
        [{"id": 402, "format_name": "Racial Edición", "status_name": "Iniciado"}],
        keys=["id"],
    )
    upsert(
        connection,
        "rounds",
        [{"id": 920, "tournament_id": 402, "name": "R1", "sort_order": 1}],
        keys=["id"],
    )

    client = FakeClient({920: {"Standing": [standing_row(7, 1)]}})
    result = sync_standings(client, connection)

    assert client.calls == []
    assert result.fetched == 0
    assert connection.execute("SELECT count(*) FROM standings").fetchone()[0] == 0
    connection.close()


def test_rerunning_after_tournament_turns_terminal_ingests_it(tmp_path):
    """Complemento del test anterior: en cuanto el torneo pasa a un estado
    terminal, la siguiente corrida si debe traer y guardar su standing."""
    connection = connect(tmp_path / "turns_terminal.duckdb")
    migrate(connection)
    upsert(
        connection,
        "tournaments",
        [{"id": 403, "format_name": "Racial Edición", "status_name": "Iniciado"}],
        keys=["id"],
    )
    upsert(
        connection,
        "rounds",
        [{"id": 921, "tournament_id": 403, "name": "R1", "sort_order": 1}],
        keys=["id"],
    )

    client_1 = FakeClient({921: {"Standing": [standing_row(7, 1)]}})
    sync_standings(client_1, connection)
    assert client_1.calls == []

    connection.execute("UPDATE tournaments SET status_name = 'Terminado' WHERE id = 403")
    client_2 = FakeClient({921: {"Standing": [standing_row(7, 1)]}})
    result = sync_standings(client_2, connection)

    assert client_2.calls == [{"tournamentId": 403, "roundId": 921}]
    assert result.fetched == 1
    assert (
        connection.execute(
            "SELECT count(*) FROM standings WHERE tournament_id = 403"
        ).fetchone()[0]
        == 1
    )
    connection.close()


def test_empty_standing_list_does_not_crash(con):
    client = FakeClient({501: {"Standing": []}})
    result = sync_standings(client, con)
    assert result.fetched == 0
    assert con.execute("SELECT count(*) FROM standings").fetchone()[0] == 0


def test_sync_breaks_sort_order_ties_on_round_id(tmp_path):
    """Dos rondas del mismo torneo con el mismo sort_order: el desempate debe
    ser total (id de ronda mas alto), no arbitrario."""
    connection = connect(tmp_path / "tie.duckdb")
    migrate(connection)
    upsert(
        connection,
        "tournaments",
        [{"id": 400, "format_name": "Racial Edición", "status_name": "Terminado"}],
        keys=["id"],
    )
    upsert(
        connection,
        "rounds",
        [
            {"id": 905, "tournament_id": 400, "name": "R1", "sort_order": 4},
            {"id": 910, "tournament_id": 400, "name": "R2", "sort_order": 4},
        ],
        keys=["id"],
    )

    # Solo hay entrada para 910: si el desempate eligiera 905, el fake
    # cliente explotaria con KeyError en vez de devolver silenciosamente
    # el resultado equivocado.
    client = FakeClient({910: {"Standing": [standing_row(7, 1)]}})
    sync_standings(client, connection)

    assert client.calls == [{"tournamentId": 400, "roundId": 910}]
    connection.close()


def test_sync_twice_with_tied_rounds_fed_in_different_order_leaves_no_orphan(tmp_path):
    """Pin de la consecuencia real del hallazgo: si el desempate no fuera
    total, dos corridas que ven las rondas empatadas en distinto orden
    fisico podrian elegir round_id distintos, y como la PK de standings
    incluye round_id, la fila de la ronda descartada quedaria huerfana en
    vez de ser reemplazada. No basta con verificar que ronda se eligio una
    vez: hay que correr sync dos veces con orden distinto y verificar que
    standings no acumula filas huerfanas.

    El torneo es "Terminado" desde el principio (sync_standings ya no toca
    torneos no terminales, ver Fix 3); la segunda corrida se fuerza
    reseteando standings_synced a mano, igual que en
    test_sync_twice_does_not_duplicate_standings."""
    connection = connect(tmp_path / "tie_twice.duckdb")
    migrate(connection)
    upsert(
        connection,
        "tournaments",
        [{"id": 401, "format_name": "Racial Edición", "status_name": "Terminado"}],
        keys=["id"],
    )

    # Primera corrida: las rondas llegan en un orden.
    upsert(
        connection,
        "rounds",
        [
            {"id": 905, "tournament_id": 401, "name": "R1", "sort_order": 4},
            {"id": 910, "tournament_id": 401, "name": "R2", "sort_order": 4},
        ],
        keys=["id"],
    )
    client_1 = FakeClient({910: {"Standing": [standing_row(7, 1)]}})
    sync_standings(client_1, connection)
    assert client_1.calls == [{"tournamentId": 401, "roundId": 910}]
    assert (
        connection.execute(
            "SELECT count(*) FROM standings WHERE tournament_id = 401"
        ).fetchone()[0]
        == 1
    )

    # Segunda corrida: se fuerza reprocesar el torneo, y se borran y
    # reinsertan las mismas rondas en orden fisico inverso, simulando que
    # el orden de llegada de filas cambio.
    connection.execute("UPDATE tournaments SET standings_synced = FALSE WHERE id = 401")
    connection.execute("DELETE FROM rounds WHERE tournament_id = 401")
    upsert(
        connection,
        "rounds",
        [
            {"id": 910, "tournament_id": 401, "name": "R2", "sort_order": 4},
            {"id": 905, "tournament_id": 401, "name": "R1", "sort_order": 4},
        ],
        keys=["id"],
    )
    client_2 = FakeClient({910: {"Standing": [standing_row(7, 1)]}})
    sync_standings(client_2, connection)
    assert client_2.calls == [{"tournamentId": 401, "roundId": 910}]

    rows = connection.execute(
        "SELECT round_id, count(*) FROM standings WHERE tournament_id = 401 GROUP BY round_id"
    ).fetchall()
    assert rows == [(910, 1)]
    connection.close()


def test_since_excludes_tournaments_that_started_before_the_cutoff(con):
    """Sin este filtro, sync_standings hace un request por torneo sobre el
    historico completo: decenas de miles de requests para una ventana que en
    la practica son unos pocos miles."""
    upsert(
        con,
        "tournaments",
        [{"id": 100, "format_name": "Racial Edición", "status_name": "Terminado",
          "start_date": datetime(2024, 5, 1, 10, 0)}],  # noqa: DTZ001
        keys=["id"],
    )
    client = FakeClient({501: {"Standing": [standing_row(7, 1)]}})
    sync_standings(client, con, since=date(2026, 1, 1))
    assert client.calls == []
    assert con.execute("SELECT count(*) FROM standings").fetchone()[0] == 0


def test_since_keeps_tournaments_inside_the_window(con):
    upsert(
        con,
        "tournaments",
        [{"id": 100, "format_name": "Racial Edición", "status_name": "Terminado",
          "start_date": datetime(2026, 3, 1, 10, 0)}],  # noqa: DTZ001
        keys=["id"],
    )
    client = FakeClient({501: {"Standing": [standing_row(7, 1)]}})
    sync_standings(client, con, since=date(2026, 1, 1))
    assert client.calls == [{"tournamentId": 100, "roundId": 501}]
