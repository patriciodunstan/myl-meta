import pytest

from myl_meta.ingest.tournaments import sync_tournaments
from myl_meta.storage.db import connect, migrate
from myl_meta.storage.repositories import load_raw


class FakeClient:
    """Devuelve respuestas encoladas y registra las variables recibidas."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def execute(self, query, variables=None):
        self.calls.append(variables)
        return self.responses.pop(0)


def page(tournaments, pages=1, total=None):
    return {
        "TournamentListV2": {
            "status": {"success": True, "name": "OK", "detail": ""},
            "total": total if total is not None else len(tournaments),
            "pages": pages,
            "Tournaments": tournaments,
        }
    }


def tournament(identifier, format_name="Racial Edición"):
    return {
        "id": identifier,
        "name": f"Torneo {identifier}",
        "startDate": "2026-03-14T18:00:00.000Z",
        "Format": {"name": format_name},
        "TournamentStatus": {"name": "Terminado"},
        "Game": {"id": 1, "name": "Mitos y Leyendas"},
    }


@pytest.fixture
def con(tmp_path):
    connection = connect(tmp_path / "test.duckdb")
    migrate(connection)
    yield connection
    connection.close()


def test_sync_stores_tournaments_from_a_single_page(con):
    client = FakeClient([page([tournament(1), tournament(2)])])
    result = sync_tournaments(client, con)
    assert result.fetched == 2
    assert con.execute("SELECT count(*) FROM tournaments").fetchone()[0] == 2


def test_sync_follows_pagination(con):
    client = FakeClient([page([tournament(1)], pages=2), page([tournament(2)], pages=2)])
    sync_tournaments(client, con, limit=1)
    assert [call["TournamentListInputV2"]["page"] for call in client.calls] == [1, 2]
    assert con.execute("SELECT count(*) FROM tournaments").fetchone()[0] == 2


def test_sync_sends_the_configured_game_and_limit(con):
    client = FakeClient([page([tournament(1)])])
    sync_tournaments(client, con, game_id=4, limit=50)
    sent = client.calls[0]["TournamentListInputV2"]
    assert sent == {"gameId": 4, "page": 1, "limit": 50, "date": "DESC"}


def test_sync_persists_the_raw_page(con):
    client = FakeClient([page([tournament(1)])])
    sync_tournaments(client, con)
    assert load_raw(con, "tournament_list", "1:1") is not None


def test_sync_twice_leaves_the_same_row_count(con):
    sync_tournaments(FakeClient([page([tournament(1), tournament(2)])]), con)
    sync_tournaments(FakeClient([page([tournament(1), tournament(2)])]), con)
    assert con.execute("SELECT count(*) FROM tournaments").fetchone()[0] == 2


def test_max_pages_stops_early(con):
    client = FakeClient([page([tournament(1)], pages=5)])
    sync_tournaments(client, con, max_pages=1)
    assert len(client.calls) == 1
