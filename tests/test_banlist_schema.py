from datetime import date, datetime

import pytest

from myl_meta.storage.db import connect, migrate


@pytest.fixture
def con(tmp_path):
    connection = connect(tmp_path / "test.duckdb")
    migrate(connection)
    yield connection
    connection.close()


def _periods(con):
    """Dos periodos contiguos. El primero cierra el dia antes de que empiece
    el segundo, el segundo es el vigente (effective_to NULL)."""
    con.executemany(
        "INSERT INTO banlist_periods"
        " (id, label, post_date, effective_from, effective_to, source_url)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        [
            [1, "2026-07", date(2026, 7, 6), date(2026, 7, 7), date(2026, 8, 5), "https://e/1"],
            [2, "2026-08", date(2026, 8, 5), date(2026, 8, 6), None, "https://e/2"],
        ],
    )


def _tournament(con, tournament_id, start_date):
    con.execute(
        "INSERT INTO tournaments (id, name, start_date) VALUES (?, ?, ?)",
        [tournament_id, f"T{tournament_id}", start_date],
    )


def _label(con, tournament_id):
    return con.execute(
        "SELECT period_label FROM tournament_periods WHERE tournament_id = ?",
        [tournament_id],
    ).fetchone()[0]


def test_tables_exist_after_migrate(con):
    tables = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
    assert {"banlist_periods", "banlist_changes"} <= tables


def test_tournament_on_the_effective_date_falls_in_the_new_period(con):
    _periods(con)
    _tournament(con, 10, datetime(2026, 8, 6, 10, 0))  # noqa: DTZ001 -- naive UTC is the expected DB shape
    assert _label(con, 10) == "2026-08"


def test_tournament_the_day_before_falls_in_the_old_period(con):
    _periods(con)
    _tournament(con, 11, datetime(2026, 8, 5, 23, 0))  # noqa: DTZ001 -- naive UTC is the expected DB shape
    assert _label(con, 11) == "2026-07"


def test_tournament_before_every_period_stays_visible_with_null_period(con):
    _periods(con)
    _tournament(con, 12, datetime(2026, 1, 1, 12, 0))  # noqa: DTZ001 -- naive UTC is the expected DB shape
    row = con.execute(
        "SELECT period_id, period_label FROM tournament_periods WHERE tournament_id = 12"
    ).fetchone()
    assert row == (None, None)


def test_tournament_far_after_the_last_start_falls_in_the_current_period(con):
    _periods(con)
    _tournament(con, 13, datetime(2026, 12, 31, 12, 0))  # noqa: DTZ001 -- naive UTC is the expected DB shape
    assert _label(con, 13) == "2026-08"


def test_every_tournament_appears_exactly_once(con):
    _periods(con)
    _tournament(con, 14, datetime(2026, 7, 10, 12, 0))  # noqa: DTZ001 -- naive UTC is the expected DB shape
    _tournament(con, 15, datetime(2026, 1, 1, 12, 0))  # noqa: DTZ001 -- naive UTC is the expected DB shape
    assert con.execute("SELECT count(*) FROM tournament_periods").fetchone()[0] == 2
