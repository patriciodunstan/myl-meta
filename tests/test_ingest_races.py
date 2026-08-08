"""Backfill de nombres de raza sobre matches ya ingeridos (player_race_id /
opponent_race_id son solo enteros porque se guardaron antes de que la query
pidiera Race { id name }). sync_races no debe volver a tocar rounds/matches:
solo lee los ids que faltan en matches y los resuelve reconsultando torneos ya
sincronizados con la misma query por lotes (allTournamentRounds), hasta
resolver todo lo que necesita o agotar un numero acotado de lotes."""
import pytest

from myl_meta.ingest.races import needed_race_ids, sync_races
from myl_meta.storage.db import connect, migrate
from myl_meta.storage.repositories import upsert


class FakeClient:
    """Igual que el FakeClient de test_ingest_rounds.py: simula
    allTournamentRounds(filter: {tournamentId_in: $ids})."""

    def __init__(self, rounds_by_tournament):
        self.rounds_by_tournament = rounds_by_tournament
        self.calls: list[list[int]] = []

    def execute(self, query, variables=None):
        ids = variables["ids"]
        self.calls.append(list(ids))
        rounds = []
        for tournament_id in ids:
            rounds.extend(self.rounds_by_tournament.get(tournament_id, []))
        return {"allTournamentRounds": rounds}


def _side(player_id, race_id, race_name=None):
    block = {"id": player_id, "raceId": race_id}
    if race_name is not None:
        block["Race"] = {"id": race_id, "name": race_name}
    return block


def match(identifier, tournament_id, round_id, player_race_id, opponent_race_id, race_name=None):
    return {
        "id": identifier,
        "tournamentId": tournament_id,
        "roundId": round_id,
        "winnerId": identifier * 10,
        "playerId": identifier * 10,
        "opponentId": identifier * 10 + 1,
        "Player": _side(identifier * 10, player_race_id, race_name),
        "Opponent": _side(identifier * 10 + 1, opponent_race_id, race_name),
    }


def round_(round_id, tournament_id, matches):
    return {"id": round_id, "tournamentId": tournament_id, "TournamentMatches": matches}


@pytest.fixture
def con(tmp_path):
    connection = connect(tmp_path / "test.duckdb")
    migrate(connection)
    yield connection
    connection.close()


def _seed_tournaments(con, ids, format_name="Racial Edición"):
    upsert(
        con,
        "tournaments",
        [
            {"id": i, "name": f"T{i}", "format_name": format_name, "rounds_synced": True}
            for i in ids
        ],
        keys=["id"],
    )


def _seed_matches(con, rows):
    """rows: list of (id, player_race_id, opponent_race_id)."""
    upsert(
        con,
        "matches",
        [
            {
                "id": row[0],
                "tournament_id": 1,
                "round_id": 1,
                "player_race_id": row[1],
                "opponent_race_id": row[2],
            }
            for row in rows
        ],
        keys=["id"],
    )


def test_needed_race_ids_reads_distinct_ids_from_matches(con):
    _seed_matches(con, [(1, 3, 5), (2, 6, 3)])
    assert needed_race_ids(con) == {3, 5, 6}


def test_needed_race_ids_excludes_nulls_left_by_byes(con):
    _seed_matches(con, [(1, 3, None)])
    assert needed_race_ids(con) == {3}


def test_needed_race_ids_is_empty_on_a_fresh_database(con):
    assert needed_race_ids(con) == set()


def test_sync_races_resolves_ids_found_in_the_first_batch(con):
    _seed_tournaments(con, [100])
    _seed_matches(con, [(1, 3, 5)])
    client = FakeClient(
        {100: [round_(500, 100, [match(900, 100, 500, 3, 5, race_name="X")])]}
    )
    # cada match trae un solo nombre por raceId compartido en el fixture:
    # sobreescribimos para que 3 y 5 tengan nombres distintos y reconocibles.
    client.rounds_by_tournament[100][0]["TournamentMatches"][0]["Player"]["Race"] = {
        "id": 3,
        "name": "Sombra",
    }
    client.rounds_by_tournament[100][0]["TournamentMatches"][0]["Opponent"]["Race"] = {
        "id": 5,
        "name": "Mestizo",
    }

    result = sync_races(client, con)

    assert result.resolved == {3: "Sombra", 5: "Mestizo"}
    assert result.unresolved == ()
    assert len(client.calls) == 1
    rows = con.execute("SELECT id, name FROM races ORDER BY id").fetchall()
    assert rows == [(3, "Sombra"), (5, "Mestizo")]


def test_sync_races_stops_calling_once_everything_needed_is_resolved(con):
    _seed_tournaments(con, [100, 200])
    _seed_matches(con, [(1, 3, None)])
    client = FakeClient(
        {
            100: [round_(500, 100, [match(900, 100, 500, 3, None, race_name="Sombra")])],
            200: [round_(501, 200, [match(901, 200, 501, 9, None, race_name="Otra")])],
        }
    )
    result = sync_races(client, con, batch_size=1)
    assert result.resolved == {3: "Sombra"}
    assert result.unresolved == ()
    assert client.calls == [[100]]  # nunca pidio el lote de 200: ya tenia todo lo que necesitaba


def test_sync_races_tries_a_second_batch_when_the_first_is_insufficient(con):
    _seed_tournaments(con, [100, 200])
    _seed_matches(con, [(1, 3, 9)])
    client = FakeClient(
        {
            100: [round_(500, 100, [match(900, 100, 500, 3, None, race_name="Sombra")])],
            200: [round_(501, 200, [match(901, 200, 501, 9, None, race_name="Otra")])],
        }
    )
    result = sync_races(client, con, batch_size=1)
    assert result.resolved == {3: "Sombra", 9: "Otra"}
    assert client.calls == [[100], [200]]


def test_sync_races_reports_unresolved_ids_when_batches_run_out(con):
    _seed_tournaments(con, [100])
    _seed_matches(con, [(1, 3, 99)])  # 99 nunca aparece en ningun torneo consultado
    client = FakeClient({100: [round_(500, 100, [match(900, 100, 500, 3, None, race_name="Sombra")])]})

    result = sync_races(client, con, batch_size=1, max_batches=1)

    assert result.resolved == {3: "Sombra"}
    assert result.unresolved == (99,)
    assert len(client.calls) == 1  # no siguio insistiendo mas alla de max_batches


def test_sync_races_makes_no_api_calls_when_nothing_is_needed(con):
    client = FakeClient({})
    result = sync_races(client, con)
    assert client.calls == []
    assert result.resolved == {}
    assert result.unresolved == ()


def test_sync_races_is_idempotent_on_rerun(con):
    _seed_tournaments(con, [100])
    _seed_matches(con, [(1, 3, None)])
    client = FakeClient({100: [round_(500, 100, [match(900, 100, 500, 3, None, race_name="Sombra")])]})

    sync_races(client, con)
    sync_races(FakeClient({100: [round_(500, 100, [match(900, 100, 500, 3, None, race_name="Sombra")])]}), con)

    rows = con.execute("SELECT id, name FROM races").fetchall()
    assert rows == [(3, "Sombra")]


def test_sync_races_does_not_touch_rounds_or_matches_tables(con):
    """El backfill solo persiste races; no debe reinsertar/alterar rounds o
    matches al reconsultar allTournamentRounds."""
    _seed_tournaments(con, [100])
    _seed_matches(con, [(1, 3, None)])
    before_matches = con.execute("SELECT count(*) FROM matches").fetchone()[0]
    before_rounds = con.execute("SELECT count(*) FROM rounds").fetchone()[0]
    client = FakeClient({100: [round_(500, 100, [match(900, 100, 500, 3, None, race_name="Sombra")])]})

    sync_races(client, con)

    assert con.execute("SELECT count(*) FROM matches").fetchone()[0] == before_matches
    assert con.execute("SELECT count(*) FROM rounds").fetchone()[0] == before_rounds
