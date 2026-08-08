"""Conexion y migracion de la base DuckDB."""
from pathlib import Path

import duckdb

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def connect(path: str | Path) -> duckdb.DuckDBPyConnection:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(target))


def migrate(con: duckdb.DuckDBPyConnection) -> None:
    """Aplica el esquema. Idempotente: tablas nuevas via CREATE TABLE IF NOT
    EXISTS, columnas nuevas sobre tablas ya existentes via ALTER TABLE ADD
    COLUMN IF NOT EXISTS (CREATE TABLE IF NOT EXISTS no altera una tabla que
    ya existe). Ambas formas son seguras de re-correr sobre una base nueva o
    sobre una que ya tiene datos."""
    for statement in SCHEMA_PATH.read_text(encoding="utf-8").split(";"):
        if statement.strip():
            con.execute(statement)
