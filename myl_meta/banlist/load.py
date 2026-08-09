"""Carga del archivo curado a DuckDB. Reemplazo completo dentro de una
transaccion: el dataset es pequeno y curado, asi que reemplazarlo entero
hace la operacion idempotente y trivial de razonar."""
from dataclasses import dataclass
from datetime import timedelta

import duckdb

from myl_meta.banlist.model import BanlistFile
from myl_meta.banlist.validate import BanlistValidationError, validate


@dataclass(frozen=True)
class LoadResult:
    periods: int
    changes: int


def load_banlist(con: duckdb.DuckDBPyConnection, banlist: BanlistFile) -> LoadResult:
    problems = validate(banlist)
    if problems:
        raise BanlistValidationError(problems)

    con.execute("BEGIN TRANSACTION")
    try:
        con.execute("DELETE FROM banlist_changes")
        con.execute("DELETE FROM banlist_periods")
        _insert_periods(con, banlist)
        changes = _insert_changes(con, banlist)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return LoadResult(periods=len(banlist.periodos), changes=changes)


def _insert_periods(con: duckdb.DuckDBPyConnection, banlist: BanlistFile) -> None:
    """effective_to se deriva aqui, nunca se escribe a mano en el JSON: un
    campo escrito a mano que contradiga al periodo siguiente seria una fuente
    de bugs sin ninguna ventaja. El ultimo periodo queda en NULL, que la
    vista tournament_periods interpreta como 'hasta hoy'."""
    rows = []
    for index, period in enumerate(banlist.periodos):
        is_last = index == len(banlist.periodos) - 1
        effective_to = (
            None if is_last
            else banlist.periodos[index + 1].effective_from - timedelta(days=1)
        )
        rows.append([
            index + 1, period.label, period.post_date,
            period.effective_from, effective_to, period.source_url,
        ])
    con.executemany(
        "INSERT INTO banlist_periods"
        " (id, label, post_date, effective_from, effective_to, source_url)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        rows,
    )


def _insert_changes(con: duckdb.DuckDBPyConnection, banlist: BanlistFile) -> int:
    rows = []
    for index, period in enumerate(banlist.periodos):
        for change in period.cambios:
            rows.append([
                index + 1, change.card_name, change.copies_before,
                change.copies_after, change.change_type, change.raw_text,
            ])
    if rows:
        con.executemany(
            "INSERT INTO banlist_changes"
            " (period_id, card_name, copies_before, copies_after, change_type, raw_text)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            rows,
        )
    return len(rows)
