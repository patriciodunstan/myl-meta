from datetime import date

import pytest

from myl_meta.banlist.load import load_banlist
from myl_meta.banlist.model import BanlistFile, Change, Period
from myl_meta.banlist.validate import BanlistValidationError
from myl_meta.storage.db import connect, migrate


@pytest.fixture
def con(tmp_path):
    connection = connect(tmp_path / "test.duckdb")
    migrate(connection)
    yield connection
    connection.close()


def _change(name="Carta", before=2, after=1, kind="restringida"):
    return Change(
        card_name=name, copies_before=before, copies_after=after,
        change_type=kind, raw_text=f"{name} (antes {before})",
    )


def _period(label, post, eff, cambios=None):
    day, month, year = post.split("-")[2], post.split("-")[1], post.split("-")[0]
    return Period(
        label=label,
        post_date=date.fromisoformat(post),
        effective_from=date.fromisoformat(eff),
        source_url=f"https://blog.myl.cl/banlist-general-mitos-y-leyendas-{day}-{month}-{year}/",
        cambios=cambios if cambios is not None else [_change()],
    )


def _valid():
    return BanlistFile(formato="PBR", generado=date(2026, 8, 8), periodos=[
        _period("2026-07", "2026-07-06", "2026-07-07", [_change("A", 3, 2)]),
        _period("2026-08", "2026-08-05", "2026-08-06", [_change("A", 2, 0, "prohibida")]),
    ])


def test_load_writes_periods_and_changes(con):
    result = load_banlist(con, _valid())
    assert (result.periods, result.changes) == (2, 2)
    assert con.execute("SELECT count(*) FROM banlist_periods").fetchone()[0] == 2
    assert con.execute("SELECT count(*) FROM banlist_changes").fetchone()[0] == 2


def test_ids_follow_the_order_of_the_file(con):
    load_banlist(con, _valid())
    rows = con.execute("SELECT id, label FROM banlist_periods ORDER BY id").fetchall()
    assert rows == [(1, "2026-07"), (2, "2026-08")]


def test_effective_to_is_derived_as_the_day_before_the_next_period(con):
    load_banlist(con, _valid())
    rows = con.execute(
        "SELECT label, effective_to FROM banlist_periods ORDER BY id"
    ).fetchall()
    assert rows == [("2026-07", date(2026, 8, 5)), ("2026-08", None)]


def test_loading_twice_leaves_the_same_rows(con):
    load_banlist(con, _valid())
    load_banlist(con, _valid())
    assert con.execute("SELECT count(*) FROM banlist_periods").fetchone()[0] == 2
    assert con.execute("SELECT count(*) FROM banlist_changes").fetchone()[0] == 2


def test_invalid_file_raises_and_leaves_the_database_untouched(con):
    load_banlist(con, _valid())
    broken = BanlistFile(formato="PBR", generado=date(2026, 8, 8), periodos=[
        _period("2026-09", "2026-09-05", "2026-09-06", [_change("B", 2, 2)]),
    ])
    with pytest.raises(BanlistValidationError) as excinfo:
        load_banlist(con, broken)
    assert {problem.rule for problem in excinfo.value.problems} == {"V6"}
    assert con.execute("SELECT count(*) FROM banlist_periods").fetchone()[0] == 2


def test_a_failure_midway_rolls_back_to_the_previous_content(con, monkeypatch):
    """Si la insercion de cambios explota despues de borrar y reinsertar
    periodos, la transaccion debe restaurar lo que habia antes."""
    load_banlist(con, _valid())
    import myl_meta.banlist.load as module

    def boom(*args, **kwargs):
        raise RuntimeError("fallo simulado")

    monkeypatch.setattr(module, "_insert_changes", boom)
    with pytest.raises(RuntimeError):
        load_banlist(con, _valid())
    assert con.execute("SELECT count(*) FROM banlist_periods").fetchone()[0] == 2
    assert con.execute("SELECT count(*) FROM banlist_changes").fetchone()[0] == 2


def test_single_period_has_effective_to_null_and_loads_correctly(con):
    """Un archivo de un solo periodo debe dejar effective_to en NULL
    y devolver periods=1."""
    single = BanlistFile(formato="PBR", generado=date(2026, 8, 8), periodos=[
        _period("2026-06", "2026-06-04", "2026-06-05", [_change("CartaUnica", 3, 2)]),
    ])
    result = load_banlist(con, single)
    assert result.periods == 1
    assert result.changes == 1
    rows = con.execute(
        "SELECT id, label, effective_to FROM banlist_periods ORDER BY id"
    ).fetchall()
    assert rows == [(1, "2026-06", None)]


def test_three_periods_with_staggered_dates_assigns_periods_correctly(con):
    """Tres periodos con fechas no consecutivas deben derivar effective_to
    correctamente. Cada cambio debe quedar en su periodo exacto, no en
    un vecino: test fundamental de que los period_id se asignan en el orden
    correcto durante la insercion."""
    three = BanlistFile(formato="PBR", generado=date(2026, 8, 8), periodos=[
        _period("2026-06", "2026-06-04", "2026-06-05", [_change("CartaA", 3, 2)]),
        _period("2026-07", "2026-07-07", "2026-07-08", [_change("CartaB", 2, 1)]),
        _period("2026-08", "2026-08-06", "2026-08-07", [_change("CartaC", 1, 0, "prohibida")]),
    ])
    result = load_banlist(con, three)
    assert result.periods == 3
    assert result.changes == 3

    # Verificar que los periods tienen los effective_to correctos
    periods = con.execute(
        "SELECT id, label, effective_from, effective_to FROM banlist_periods ORDER BY id"
    ).fetchall()
    assert periods == [
        (1, "2026-06", date(2026, 6, 5), date(2026, 7, 7)),
        (2, "2026-07", date(2026, 7, 8), date(2026, 8, 6)),
        (3, "2026-08", date(2026, 8, 7), None),
    ]

    # Verificar que cada cambio quedo en su periodo correcto
    changes = con.execute(
        "SELECT period_id, card_name FROM banlist_changes ORDER BY period_id"
    ).fetchall()
    assert changes == [
        (1, "CartaA"),
        (2, "CartaB"),
        (3, "CartaC"),
    ]
