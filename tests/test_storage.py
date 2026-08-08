from datetime import datetime, timedelta, timezone

import pytest

from myl_meta.storage.db import connect, migrate
from myl_meta.storage.repositories import load_raw, quarantine, save_raw, upsert


@pytest.fixture
def con(tmp_path):
    connection = connect(tmp_path / "test.duckdb")
    migrate(connection)
    yield connection
    connection.close()


def test_migrate_is_idempotent(con, tmp_path):
    migrate(con)
    tables = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
    assert {
        "tournaments",
        "matches",
        "standings",
        "games",
        "raw_responses",
        "quarantine",
        "races",
    } <= tables


def test_raw_roundtrip(con):
    save_raw(con, "tournament", "42", {"id": 42, "name": "Premier"})
    assert load_raw(con, "tournament", "42") == {"id": 42, "name": "Premier"}


def test_saving_raw_twice_overwrites_instead_of_duplicating(con):
    save_raw(con, "tournament", "42", {"v": 1})
    save_raw(con, "tournament", "42", {"v": 2})
    assert load_raw(con, "tournament", "42") == {"v": 2}
    assert con.execute("SELECT count(*) FROM raw_responses").fetchone()[0] == 1


def test_load_raw_returns_none_when_absent(con):
    assert load_raw(con, "tournament", "999") is None


def test_upsert_inserts_then_updates(con):
    row = {"id": 1, "name": "Local", "format_name": "Racial Edición"}
    assert upsert(con, "tournaments", [row], keys=["id"]) == 1
    upsert(con, "tournaments", [{**row, "name": "Regional"}], keys=["id"])
    assert con.execute("SELECT name FROM tournaments WHERE id = 1").fetchone()[0] == "Regional"
    assert con.execute("SELECT count(*) FROM tournaments").fetchone()[0] == 1


def test_upsert_does_not_clobber_columns_it_does_not_carry(con):
    upsert(con, "tournaments", [{"id": 1, "name": "Local"}], keys=["id"])
    con.execute("UPDATE tournaments SET rounds_synced = TRUE WHERE id = 1")
    upsert(con, "tournaments", [{"id": 1, "name": "Local v2"}], keys=["id"])
    assert con.execute("SELECT rounds_synced FROM tournaments WHERE id = 1").fetchone()[0] is True


def test_upsert_of_empty_list_is_a_noop(con):
    assert upsert(con, "tournaments", [], keys=["id"]) == 0


def test_quarantine_records_the_reason(con):
    quarantine(con, "match", "77", "sin ganador ni empate", {"id": 77})
    reason = con.execute("SELECT reason FROM quarantine WHERE entity_id = '77'").fetchone()[0]
    assert reason == "sin ganador ni empate"


def test_quarantining_the_same_entity_twice_overwrites_instead_of_duplicating(con):
    quarantine(con, "match", "77", "sin ganador ni empate", {"id": 77, "v": 1})
    quarantine(con, "match", "77", "otro motivo", {"id": 77, "v": 2})
    assert con.execute("SELECT count(*) FROM quarantine WHERE entity_id = '77'").fetchone()[0] == 1
    reason = con.execute("SELECT reason FROM quarantine WHERE entity_id = '77'").fetchone()[0]
    assert reason == "otro motivo"


def test_save_raw_normalizes_tz_aware_fetched_at_to_naive_utc(con):
    aware = datetime(2026, 8, 7, 10, 0, 0, tzinfo=timezone(timedelta(hours=-3)))
    save_raw(con, "tournament", "42", {"id": 42}, fetched_at=aware)
    stored = con.execute(
        "SELECT fetched_at FROM raw_responses WHERE entity = 'tournament' AND entity_id = '42'"
    ).fetchone()[0]
    assert stored == datetime(2026, 8, 7, 13, 0, 0)  # noqa: DTZ001 -- naive UTC is the expected DB shape


def test_upsert_composite_key_distinguishes_rows_and_updates_in_place(con):
    keys = ["tournament_id", "round_id", "player_id"]
    row_round_1 = {"tournament_id": 1, "round_id": 1, "player_id": 10, "points": 3}
    row_round_2 = {"tournament_id": 1, "round_id": 2, "player_id": 10, "points": 6}
    upsert(con, "standings", [row_round_1, row_round_2], keys=keys)
    assert con.execute("SELECT count(*) FROM standings").fetchone()[0] == 2

    upsert(con, "standings", [{**row_round_1, "points": 9}], keys=keys)

    assert con.execute("SELECT count(*) FROM standings").fetchone()[0] == 2
    updated = con.execute(
        "SELECT points FROM standings WHERE tournament_id = 1 AND round_id = 1 AND player_id = 10"
    ).fetchone()[0]
    assert updated == 9
    unchanged = con.execute(
        "SELECT points FROM standings WHERE tournament_id = 1 AND round_id = 2 AND player_id = 10"
    ).fetchone()[0]
    assert unchanged == 6
