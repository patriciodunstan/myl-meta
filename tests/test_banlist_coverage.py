from datetime import date, datetime

import pytest

from myl_meta.banlist.load import coverage
from myl_meta.storage.db import connect, migrate


@pytest.fixture
def con(tmp_path):
    connection = connect(tmp_path / "test.duckdb")
    migrate(connection)
    connection.executemany(
        "INSERT INTO banlist_periods"
        " (id, label, post_date, effective_from, effective_to, source_url)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        [[1, "2026-08", date(2026, 8, 5), date(2026, 8, 6), None, "https://e/1"]],
    )
    yield connection
    connection.close()


def _tournament(con, tournament_id, start_date, format_name="Racial Edicion"):
    con.execute(
        "INSERT INTO tournaments (id, name, start_date, format_name) VALUES (?, ?, ?, ?)",
        [tournament_id, f"T{tournament_id}", start_date, format_name],
    )


def _match(con, match_id, tournament_id):
    con.execute(
        "INSERT INTO matches (id, tournament_id, round_id) VALUES (?, ?, ?)",
        [match_id, tournament_id, 1],
    )


def test_counts_tournaments_and_matches_per_period(con):
    _tournament(con, 1, datetime(2026, 8, 10, 12, 0))  # noqa: DTZ001 -- naive UTC is the expected DB shape
    _match(con, 100, 1)
    _match(con, 101, 1)
    result = coverage(con, format_name="Racial Edicion")
    assert [(row.period_label, row.tournaments, row.matches) for row in result.rows] == [
        ("2026-08", 1, 2)
    ]


def test_tournaments_without_period_are_reported_first(con):
    _tournament(con, 1, datetime(2026, 8, 10, 12, 0))  # noqa: DTZ001 -- naive UTC is the expected DB shape
    _match(con, 100, 1)
    _tournament(con, 2, datetime(2026, 1, 1, 12, 0))  # noqa: DTZ001 -- naive UTC is the expected DB shape
    _match(con, 200, 2)
    _match(con, 201, 2)
    result = coverage(con, format_name="Racial Edicion")
    assert result.rows[0].period_label is None
    assert (result.rows[0].tournaments, result.rows[0].matches) == (1, 2)


def test_other_formats_are_excluded_from_the_per_period_rows(con):
    _tournament(con, 1, datetime(2026, 8, 10, 12, 0), format_name="Imperio")  # noqa: DTZ001 -- naive UTC is the expected DB shape
    _match(con, 100, 1)
    result = coverage(con, format_name="Racial Edicion")
    assert result.rows == []


def test_other_formats_are_counted_separately_as_excluded(con):
    """809 de 4002 torneos reales nunca aparecen en ninguna fila de
    'banlist show' porque son de otro formato - I3: ese numero tiene que ser
    visible, no fundirse en silencio con 'sin torneos'."""
    _tournament(con, 1, datetime(2026, 8, 10, 12, 0), format_name="Racial Edicion")  # noqa: DTZ001 -- naive UTC is the expected DB shape
    _match(con, 100, 1)
    _tournament(con, 2, datetime(2026, 8, 11, 12, 0), format_name="Imperio")  # noqa: DTZ001 -- naive UTC is the expected DB shape
    _match(con, 200, 2)
    _match(con, 201, 2)
    _tournament(con, 3, datetime(2026, 8, 12, 12, 0), format_name="Imperio")  # noqa: DTZ001 -- naive UTC is the expected DB shape
    result = coverage(con, format_name="Racial Edicion")
    assert [(row.period_label, row.tournaments, row.matches) for row in result.rows] == [
        ("2026-08", 1, 1)
    ]
    assert result.excluded_tournaments == 2
    assert result.excluded_matches == 2


def test_a_tournament_without_matches_still_counts_as_a_tournament(con):
    _tournament(con, 1, datetime(2026, 8, 10, 12, 0))  # noqa: DTZ001 -- naive UTC is the expected DB shape
    result = coverage(con, format_name="Racial Edicion")
    assert [(row.tournaments, row.matches) for row in result.rows] == [(1, 0)]
