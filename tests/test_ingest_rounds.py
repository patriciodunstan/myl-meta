import json
from datetime import date, datetime

import pytest

from myl_meta.ingest.rounds import pending_tournament_ids, sync_rounds
from myl_meta.storage.db import connect, migrate
from myl_meta.storage.repositories import upsert


class FakeClient:
    """Simula allTournamentRounds(filter: {tournamentId_in: $ids}). Cada
    llamada recibe una lista de ids y devuelve la union de sus rondas
    (con TournamentMatches ya anidado, tal cual la API real)."""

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


class RaisingOnBatchClient(FakeClient):
    """Igual que FakeClient, pero explota si el lote pedido incluye alguno
    de fail_ids -- simula un fallo de red a mitad de una corrida por lotes."""

    def __init__(self, rounds_by_tournament, fail_ids):
        super().__init__(rounds_by_tournament)
        self.fail_ids = set(fail_ids)

    def execute(self, query, variables=None):
        ids = variables["ids"]
        self.calls.append(list(ids))
        if self.fail_ids & set(ids):
            raise RuntimeError("fallo de red simulado")
        rounds = []
        for tournament_id in ids:
            rounds.extend(self.rounds_by_tournament.get(tournament_id, []))
        return {"allTournamentRounds": rounds}


def match(identifier, tournament_id=100, round_id=500, winner_id=7, loser_id=8, draw=False):
    return {
        "id": identifier,
        "tournamentId": tournament_id,
        "roundId": round_id,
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


def round_(round_id, tournament_id, matches, name="R1", sort_order=1, status_id=3):
    return {
        "id": round_id,
        "name": name,
        "sortOrder": sort_order,
        "statusId": status_id,
        "totalMatches": len(matches),
        "tournamentId": tournament_id,
        "TournamentMatches": matches,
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
            100: [round_(500, 100, [match(900)])],
            101: [],
        }
    )
    result = sync_rounds(client, con)
    assert result.fetched == 1
    assert con.execute("SELECT count(*) FROM rounds").fetchone()[0] == 1
    assert con.execute("SELECT player_race_id FROM matches WHERE id = 900").fetchone()[0] == 3
    assert con.execute("SELECT count(*) FROM players").fetchone()[0] == 2


def test_sync_persists_race_names_seen_in_player_and_opponent_blocks(con):
    with_races = match(900)
    with_races["Player"]["Race"] = {"id": 3, "name": "Sombra"}
    with_races["Opponent"]["Race"] = {"id": 5, "name": "Mestizo"}
    client = FakeClient(rounds_by_tournament={100: [round_(500, 100, [with_races])], 101: []})
    sync_rounds(client, con)
    rows = con.execute("SELECT id, name FROM races ORDER BY id").fetchall()
    assert rows == [(3, "Sombra"), (5, "Mestizo")]


def test_sync_tolerates_matches_with_no_race_block_at_all(con):
    """El fixture generico match() no trae Race: cubre el caso normal de una
    respuesta sin ese bloque, sin que sync_rounds explote ni inserte basura."""
    client = FakeClient(rounds_by_tournament={100: [round_(500, 100, [match(900)])], 101: []})
    sync_rounds(client, con)
    assert con.execute("SELECT count(*) FROM races").fetchone()[0] == 0


def test_batch_spanning_multiple_tournaments_ingests_rounds_matches_and_players_for_each(con):
    client = FakeClient(
        rounds_by_tournament={
            100: [round_(500, 100, [match(900, tournament_id=100, round_id=500)])],
            101: [
                round_(
                    501,
                    101,
                    [
                        match(
                            901,
                            tournament_id=101,
                            round_id=501,
                            winner_id=70,
                            loser_id=80,
                        )
                        | {
                            "playerId": 70,
                            "opponentId": 80,
                            "Player": {
                                "id": 70,
                                "raceId": 1,
                                "Person": {"id": 70, "fullName": "Tres", "code": "C"},
                            },
                            "Opponent": {
                                "id": 80,
                                "raceId": 2,
                                "Person": {"id": 80, "fullName": "Cuatro", "code": "D"},
                            },
                        }
                    ],
                )
            ],
        }
    )
    result = sync_rounds(client, con)
    assert result.fetched == 2
    assert con.execute("SELECT count(*) FROM rounds").fetchone()[0] == 2
    assert con.execute("SELECT tournament_id FROM matches WHERE id = 900").fetchone()[0] == 100
    assert con.execute("SELECT tournament_id FROM matches WHERE id = 901").fetchone()[0] == 101
    assert con.execute("SELECT count(*) FROM players").fetchone()[0] == 4


def test_raw_round_is_keyed_by_round_id_not_by_batch_membership(con):
    """La capa raw se indexa por el id estable de la ronda. Si se indexara
    por el lote, la misma ronda podria guardarse bajo claves distintas segun
    con que otros torneos viajo, rompiendo la idempotencia de raw_responses."""
    rounds = {100: [round_(500, 100, [match(900)])], 101: []}
    sync_rounds(FakeClient(rounds), con, batch_size=1)
    row = con.execute(
        "SELECT entity, entity_id FROM raw_responses WHERE entity = 'round'"
    ).fetchall()
    assert row == [("round", "500")]

    # Reagrupar el mismo torneo con otros distintos (otro lote) no debe
    # generar una segunda fila ni una clave distinta para la misma ronda.
    con.execute("UPDATE tournaments SET rounds_synced = FALSE WHERE id = 100")
    sync_rounds(FakeClient(rounds), con, batch_size=2)
    row = con.execute(
        "SELECT entity, entity_id FROM raw_responses WHERE entity = 'round'"
    ).fetchall()
    assert row == [("round", "500")]


def test_pending_tournaments_are_split_into_batches_of_the_requested_size(con):
    upsert(
        con,
        "tournaments",
        [
            {"id": i, "name": f"T{i}", "format_name": "Racial Edición", "status_name": "Terminado"}
            for i in range(200, 203)
        ],
        keys=["id"],
    )
    # Pendientes ahora: 100, 101, 200, 201, 202 -> 5 torneos.
    client = FakeClient(rounds_by_tournament={})
    sync_rounds(client, con, batch_size=2)
    assert len(client.calls) == 3
    assert sorted(id_ for batch in client.calls for id_ in batch) == [100, 101, 200, 201, 202]


def test_terminal_tournament_with_zero_rounds_in_the_response_is_still_marked_synced(con):
    client = FakeClient(rounds_by_tournament={100: [], 101: []})
    sync_rounds(client, con)
    stored = con.execute("SELECT rounds_synced FROM tournaments WHERE id = 100").fetchone()[0]
    assert stored


def test_unreportable_match_goes_to_quarantine_without_stopping_the_batch(con):
    broken = match(901, winner_id=None, loser_id=None)
    client = FakeClient(
        rounds_by_tournament={
            100: [round_(500, 100, [match(900), broken])],
            101: [],
        }
    )
    result = sync_rounds(client, con)
    assert result.quarantined == 1
    assert con.execute("SELECT count(*) FROM matches").fetchone()[0] == 1
    assert con.execute("SELECT reason FROM quarantine").fetchone()[0] == "sin ganador ni empate"


def test_malformed_match_is_quarantined_without_pii_at_any_depth(con):
    tainted = match(905, winner_id=None, loser_id=None)
    tainted["Player"]["Person"]["email"] = "uno@example.com"
    tainted["Player"]["Person"]["phone"] = "+56911111111"
    tainted["Player"]["Person"]["documentNumber"] = "11111111-1"
    tainted["Opponent"]["Person"]["email"] = "dos@example.com"
    tainted["Opponent"]["Person"]["phone"] = "+56922222222"
    tainted["Opponent"]["Person"]["documentNumber"] = "22222222-2"
    client = FakeClient(rounds_by_tournament={100: [round_(500, 100, [tainted])], 101: []})

    sync_rounds(client, con)

    payload = con.execute(
        "SELECT payload FROM quarantine WHERE entity_id = ?", ["905"]
    ).fetchone()[0]
    serialized = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    for banned in ("email", "phone", "documentNumber", "uno@example.com", "56911111111", "11111111-1"):
        assert banned not in serialized


def test_finished_tournament_is_not_refetched_but_ongoing_one_is(con):
    rounds = {
        100: [round_(500, 100, [match(900)])],
        101: [round_(501, 101, [match(902, tournament_id=101, round_id=501)])],
    }
    sync_rounds(FakeClient(rounds), con)
    second = FakeClient(rounds)
    sync_rounds(second, con)
    assert second.calls == [[101]]


def test_sync_twice_does_not_duplicate_matches(con):
    rounds = {100: [round_(500, 100, [match(900)])], 101: []}
    sync_rounds(FakeClient(rounds), con)
    sync_rounds(FakeClient(rounds), con)
    assert con.execute("SELECT count(*) FROM matches").fetchone()[0] == 1


def test_persistently_broken_match_in_a_non_terminal_tournament_does_not_duplicate_quarantine(con):
    """Torneo 101 (Iniciado) nunca se marca rounds_synced, asi que se
    re-sincroniza completo en cada corrida. Un match roto que persiste ahi
    no debe insertar una fila nueva de cuarentena cada vez."""
    broken = match(903, tournament_id=101, round_id=501, winner_id=None, loser_id=None)
    rounds = {100: [], 101: [round_(501, 101, [broken])]}
    sync_rounds(FakeClient(rounds), con)
    sync_rounds(FakeClient(rounds), con)
    assert con.execute("SELECT count(*) FROM quarantine").fetchone()[0] == 1


def test_failing_batch_does_not_abort_the_run_and_leaves_its_tournaments_unmarked(con):
    """Con batch_size=1, el lote de 100 explota y el de 101 no. 101 (no
    terminal) igual debe ingestarse; 100 (terminal) debe quedar sin marcar
    para reintentarse en la proxima corrida, y sin datos huerfanos."""
    rounds = {
        100: [round_(500, 100, [match(900)])],
        101: [round_(501, 101, [match(902, tournament_id=101, round_id=501)])],
    }
    client = RaisingOnBatchClient(rounds, fail_ids={100})

    result = sync_rounds(client, con, batch_size=1)

    assert result.failed_batches == 1
    stored = con.execute("SELECT rounds_synced FROM tournaments WHERE id = 100").fetchone()[0]
    assert not stored
    assert con.execute("SELECT count(*) FROM matches WHERE tournament_id = 100").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM matches WHERE tournament_id = 101").fetchone()[0] == 1


def test_batch_that_previously_failed_is_retried_and_succeeds_on_a_later_run(con):
    rounds = {100: [round_(500, 100, [match(900)])], 101: []}
    failing = RaisingOnBatchClient(rounds, fail_ids={100})
    first = sync_rounds(failing, con, batch_size=1)
    assert first.failed_batches == 1

    healthy = FakeClient(rounds)
    second = sync_rounds(healthy, con, batch_size=1)

    assert second.failed_batches == 0
    # 101 (Iniciado) nunca se marca, asi que sigue pendiente y se refetchea
    # en cada corrida junto al 100, que si se reintenta tras el fallo previo.
    assert healthy.calls == [[100], [101]]
    stored = con.execute("SELECT rounds_synced FROM tournaments WHERE id = 100").fetchone()[0]
    assert stored


def test_since_excludes_tournaments_that_started_before_the_cutoff(con):
    upsert(
        con,
        "tournaments",
        [
            {"id": 200, "name": "Viejo", "format_name": "Racial Edición",
             "status_name": "Terminado", "start_date": datetime(2024, 5, 1, 10, 0)},  # noqa: DTZ001
            {"id": 201, "name": "Nuevo", "format_name": "Racial Edición",
             "status_name": "Terminado", "start_date": datetime(2026, 3, 1, 10, 0)},  # noqa: DTZ001
        ],
        keys=["id"],
    )
    assert pending_tournament_ids(con, "Racial Edición", since=date(2026, 1, 1)) == [201]


def test_since_includes_a_tournament_starting_the_same_day_as_the_cutoff(con):
    """El borde importa: una banlist entra en vigencia un dia concreto y los
    torneos de ese mismo dia ya se juegan bajo ella."""
    upsert(
        con,
        "tournaments",
        [{"id": 202, "format_name": "Racial Edición", "status_name": "Terminado",
          "start_date": datetime(2026, 1, 1, 9, 0)}],  # noqa: DTZ001
        keys=["id"],
    )
    assert pending_tournament_ids(con, "Racial Edición", since=date(2026, 1, 1)) == [202]


def test_without_since_no_tournament_is_filtered_by_date(con):
    upsert(
        con,
        "tournaments",
        [{"id": 203, "format_name": "Racial Edición", "status_name": "Terminado",
          "start_date": datetime(2020, 1, 1, 9, 0)}],  # noqa: DTZ001
        keys=["id"],
    )
    # El orden es start_date NULLS LAST: 203 tiene fecha y va antes que los
    # dos del fixture, que no la tienen.
    assert pending_tournament_ids(con, "Racial Edición") == [203, 100, 101]


def test_since_leaves_out_tournaments_without_start_date(con):
    """Sin fecha no hay forma de saber si caen en la ventana, y tampoco son
    asignables a un periodo de banlist. Los del fixture no tienen start_date."""
    assert pending_tournament_ids(con, "Racial Edición", since=date(2020, 1, 1)) == []


def test_sync_rounds_only_visits_tournaments_within_the_window(con):
    upsert(
        con,
        "tournaments",
        [
            {"id": 300, "format_name": "Racial Edición", "status_name": "Terminado",
             "start_date": datetime(2024, 5, 1, 10, 0)},  # noqa: DTZ001
            {"id": 301, "format_name": "Racial Edición", "status_name": "Terminado",
             "start_date": datetime(2026, 3, 1, 10, 0)},  # noqa: DTZ001
        ],
        keys=["id"],
    )
    client = FakeClient(rounds_by_tournament={300: [], 301: []})
    sync_rounds(client, con, since=date(2026, 1, 1))
    assert client.calls == [[301]]


def test_progress_is_reported_after_every_batch(con):
    upsert(
        con,
        "tournaments",
        [{"id": 400 + i, "format_name": "Racial Edición", "status_name": "Terminado",
          "start_date": datetime(2026, 3, 1, 10, 0)} for i in range(5)],  # noqa: DTZ001
        keys=["id"],
    )
    seen = []
    client = FakeClient(rounds_by_tournament={})
    sync_rounds(client, con, batch_size=2, since=date(2026, 1, 1), on_progress=seen.append)
    # 5 torneos en lotes de 2 -> 3 lotes, y el acumulado llega al total.
    assert [(p.batch, p.batches, p.done) for p in seen] == [(1, 3, 2), (2, 3, 4), (3, 3, 5)]
    assert seen[-1].total == 5


def test_progress_is_reported_even_when_a_batch_fails(con):
    """Una corrida que se rompe lote a lote tiene que verse mientras pasa."""
    upsert(
        con,
        "tournaments",
        [{"id": 410 + i, "format_name": "Racial Edición", "status_name": "Terminado",
          "start_date": datetime(2026, 3, 1, 10, 0)} for i in range(2)],  # noqa: DTZ001
        keys=["id"],
    )
    seen = []
    client = RaisingOnBatchClient(rounds_by_tournament={}, fail_ids=[410])
    result = sync_rounds(
        client, con, batch_size=1, since=date(2026, 1, 1), on_progress=seen.append
    )
    assert result.failed_batches == 1
    assert len(seen) == 2
