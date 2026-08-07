import pytest

from myl_meta.ingest.rounds import pending_tournament_ids, sync_rounds
from myl_meta.storage.db import connect, migrate
from myl_meta.storage.repositories import upsert


class FakeClient:
    def __init__(self, rounds_by_tournament, detail_by_round):
        self.rounds_by_tournament = rounds_by_tournament
        self.detail_by_round = detail_by_round
        self.detail_calls = []

    def execute(self, query, variables=None):
        if "allTournamentRounds" in query:
            return {"allTournamentRounds": self.rounds_by_tournament[variables["tournamentId"]]}
        self.detail_calls.append(variables["id"])
        return {"TournamentRound": self.detail_by_round[variables["id"]]}


class RaisingOnRoundClient(FakeClient):
    """Igual que FakeClient, pero explota al pedir el detalle de una ronda
    puntual -- simula un fallo de red a mitad de un torneo."""

    def __init__(self, rounds_by_tournament, detail_by_round, fail_round_id):
        super().__init__(rounds_by_tournament, detail_by_round)
        self.fail_round_id = fail_round_id

    def execute(self, query, variables=None):
        if "allTournamentRounds" not in query and variables["id"] == self.fail_round_id:
            raise RuntimeError("fallo de red simulado")
        return super().execute(query, variables)


def match(identifier, winner_id=7, loser_id=8, draw=False):
    return {
        "id": identifier,
        "roundId": 500,
        "table": 1,
        "reported": 1,
        "draw": draw,
        "playerId": 7,
        "opponentId": 8,
        "winnerId": winner_id,
        "loserId": loser_id,
        "winnerVictories": 2,
        "loserVictories": 1,
        "dropPlayer": False,
        "dropOpponent": False,
        "Player": {"id": 7, "raceId": 3, "Person": {"id": 7, "fullName": "Uno", "code": "A"}},
        "Opponent": {"id": 8, "raceId": 5, "Person": {"id": 8, "fullName": "Dos", "code": "B"}},
    }


@pytest.fixture
def con(tmp_path):
    connection = connect(tmp_path / "test.duckdb")
    migrate(connection)
    upsert(
        connection,
        "tournaments",
        [
            {"id": 100, "name": "PBR final", "format_name": "Racial Edición", "status_name": "Terminado"},
            {"id": 101, "name": "PBR en curso", "format_name": "Racial Edición", "status_name": "Iniciado"},
            {"id": 102, "name": "Otro formato", "format_name": "Libre", "status_name": "Terminado"},
        ],
        keys=["id"],
    )
    yield connection
    connection.close()


def test_pending_ids_only_include_the_target_format(con):
    assert pending_tournament_ids(con, "Racial Edición") == [100, 101]


def test_sync_stores_rounds_and_matches(con):
    client = FakeClient(
        rounds_by_tournament={
            100: [{"id": 500, "name": "Ronda 1", "sortOrder": 1, "statusId": 3, "totalMatches": 1}],
            101: [],
        },
        detail_by_round={500: {"id": 500, "TournamentMatches": [match(900)]}},
    )
    result = sync_rounds(client, con)
    assert result.fetched == 1
    assert con.execute("SELECT count(*) FROM rounds").fetchone()[0] == 1
    assert con.execute("SELECT player_race_id FROM matches WHERE id = 900").fetchone()[0] == 3
    assert con.execute("SELECT count(*) FROM players").fetchone()[0] == 2


def test_unreportable_match_goes_to_quarantine_without_stopping_the_batch(con):
    broken = {**match(901), "winnerId": None, "loserId": None}
    client = FakeClient(
        rounds_by_tournament={
            100: [{"id": 500, "name": "Ronda 1", "sortOrder": 1, "statusId": 3, "totalMatches": 2}],
            101: [],
        },
        detail_by_round={500: {"id": 500, "TournamentMatches": [match(900), broken]}},
    )
    result = sync_rounds(client, con)
    assert result.quarantined == 1
    assert con.execute("SELECT count(*) FROM matches").fetchone()[0] == 1
    assert con.execute("SELECT reason FROM quarantine").fetchone()[0] == "sin ganador ni empate"


def test_finished_tournament_is_not_refetched_but_ongoing_one_is(con):
    rounds = {
        100: [{"id": 500, "name": "R1", "sortOrder": 1, "statusId": 3, "totalMatches": 1}],
        101: [{"id": 501, "name": "R1", "sortOrder": 1, "statusId": 3, "totalMatches": 1}],
    }
    details = {
        500: {"id": 500, "TournamentMatches": [match(900)]},
        501: {"id": 501, "TournamentMatches": [{**match(902), "roundId": 501}]},
    }
    sync_rounds(FakeClient(rounds, details), con)
    second = FakeClient(rounds, details)
    sync_rounds(second, con)
    assert second.detail_calls == [501]


def test_sync_twice_does_not_duplicate_matches(con):
    rounds = {100: [{"id": 500, "name": "R1", "sortOrder": 1, "statusId": 3, "totalMatches": 1}], 101: []}
    details = {500: {"id": 500, "TournamentMatches": [match(900)]}}
    sync_rounds(FakeClient(rounds, details), con)
    sync_rounds(FakeClient(rounds, details), con)
    assert con.execute("SELECT count(*) FROM matches").fetchone()[0] == 1


def test_persistently_broken_match_in_a_non_terminal_tournament_does_not_duplicate_quarantine(con):
    """Torneo 101 (Iniciado) nunca se marca rounds_synced, asi que se
    re-sincroniza completo en cada corrida. Un match roto que persiste ahi
    no debe insertar una fila nueva de cuarentena cada vez."""
    broken = {**match(903, winner_id=None, loser_id=None), "roundId": 501}
    rounds = {
        100: [],
        101: [{"id": 501, "name": "R1", "sortOrder": 1, "statusId": 3, "totalMatches": 1}],
    }
    details = {501: {"id": 501, "TournamentMatches": [broken]}}
    sync_rounds(FakeClient(rounds, details), con)
    sync_rounds(FakeClient(rounds, details), con)
    assert con.execute("SELECT count(*) FROM quarantine").fetchone()[0] == 1


def test_exception_mid_tournament_leaves_it_unmarked_for_retry(con):
    """Si el request de detalle de una ronda falla a mitad de un torneo
    terminado, la excepcion debe propagar sin marcar rounds_synced -- de lo
    contrario las rondas restantes se perderian para siempre."""
    rounds = {
        100: [
            {"id": 500, "name": "R1", "sortOrder": 1, "statusId": 3, "totalMatches": 1},
            {"id": 510, "name": "R2", "sortOrder": 2, "statusId": 3, "totalMatches": 1},
        ],
        101: [],
    }
    details = {500: {"id": 500, "TournamentMatches": [match(900)]}}
    client = RaisingOnRoundClient(rounds, details, fail_round_id=510)

    with pytest.raises(RuntimeError):
        sync_rounds(client, con)

    stored = con.execute("SELECT rounds_synced FROM tournaments WHERE id = 100").fetchone()[0]
    assert not stored
