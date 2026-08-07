"""Unico modulo que escribe SQL. Los llamadores pasan y reciben dicts."""
import json
from datetime import UTC, datetime
from typing import Any

import duckdb


def _now() -> datetime:
    """UTC sin tzinfo: DuckDB TIMESTAMP no lleva zona horaria."""
    return datetime.now(UTC).replace(tzinfo=None)


def _naive_utc(value: datetime) -> datetime:
    """Normaliza a UTC sin tzinfo, preservando el instante si venia con zona.

    Los callers no deberian tener que saber que DuckDB TIMESTAMP es naive:
    esa es la razon de ser de esta capa.
    """
    if value.tzinfo is not None:
        return value.astimezone(UTC).replace(tzinfo=None)
    return value


def save_raw(
    con: duckdb.DuckDBPyConnection,
    entity: str,
    entity_id: str,
    payload: dict[str, Any],
    fetched_at: datetime | None = None,
) -> None:
    con.execute(
        """
        INSERT INTO raw_responses (entity, entity_id, payload, fetched_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT (entity, entity_id)
        DO UPDATE SET payload = excluded.payload, fetched_at = excluded.fetched_at
        """,
        [
            entity,
            entity_id,
            json.dumps(payload, ensure_ascii=False),
            _naive_utc(fetched_at) if fetched_at is not None else _now(),
        ],
    )


def load_raw(con: duckdb.DuckDBPyConnection, entity: str, entity_id: str) -> dict[str, Any] | None:
    row = con.execute(
        "SELECT payload FROM raw_responses WHERE entity = ? AND entity_id = ?",
        [entity, entity_id],
    ).fetchone()
    return json.loads(row[0]) if row else None


def quarantine(
    con: duckdb.DuckDBPyConnection,
    entity: str,
    entity_id: str,
    reason: str,
    payload: dict[str, Any],
) -> None:
    con.execute(
        """
        INSERT INTO quarantine (entity, entity_id, reason, payload, detected_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT (entity, entity_id)
        DO UPDATE SET reason = excluded.reason, payload = excluded.payload, detected_at = excluded.detected_at
        """,
        [entity, entity_id, reason, json.dumps(payload, ensure_ascii=False), _now()],
    )


def upsert(
    con: duckdb.DuckDBPyConnection,
    table: str,
    rows: list[dict[str, Any]],
    keys: list[str],
) -> int:
    """Inserta o actualiza solo las columnas presentes en rows."""
    if not rows:
        return 0
    columns = list(rows[0].keys())
    placeholders = ", ".join("?" for _ in columns)
    updatable = [column for column in columns if column not in keys]
    conflict = (
        f"DO UPDATE SET {', '.join(f'{c} = excluded.{c}' for c in updatable)}"
        if updatable
        else "DO NOTHING"
    )
    con.executemany(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})"
        f" ON CONFLICT ({', '.join(keys)}) {conflict}",
        [[row[column] for column in columns] for row in rows],
    )
    return len(rows)
