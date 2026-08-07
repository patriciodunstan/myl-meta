from typer.testing import CliRunner

from myl_meta.cli.main import app
from myl_meta.storage.db import connect, migrate
from myl_meta.storage.repositories import upsert

runner = CliRunner()


def test_init_creates_the_schema(tmp_path):
    db_path = tmp_path / "meta.duckdb"
    result = runner.invoke(app, ["init", "--db", str(db_path)])
    assert result.exit_code == 0
    con = connect(db_path)
    tables = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
    assert "tournaments" in tables
    con.close()


def test_check_bo3_reports_the_score_distribution(tmp_path):
    db_path = tmp_path / "meta.duckdb"
    con = connect(db_path)
    migrate(con)
    upsert(
        con,
        "matches",
        [
            {"id": 1, "tournament_id": 1, "round_id": 1, "winner_victories": 2, "loser_victories": 0},
            {"id": 2, "tournament_id": 1, "round_id": 1, "winner_victories": 2, "loser_victories": 1},
            {"id": 3, "tournament_id": 1, "round_id": 1, "winner_victories": 2, "loser_victories": 1},
        ],
        keys=["id"],
    )
    con.close()
    result = runner.invoke(app, ["check", "bo3", "--db", str(db_path)])
    assert result.exit_code == 0
    assert "2-0" in result.stdout
    assert "2-1" in result.stdout
    assert "66.7%" in result.stdout


def test_check_bo3_warns_when_scores_are_not_best_of_three(tmp_path):
    db_path = tmp_path / "meta.duckdb"
    con = connect(db_path)
    migrate(con)
    upsert(
        con,
        "matches",
        [{"id": 1, "tournament_id": 1, "round_id": 1, "winner_victories": 1, "loser_victories": 0}],
        keys=["id"],
    )
    con.close()
    result = runner.invoke(app, ["check", "bo3", "--db", str(db_path)])
    assert "no son al mejor de 3" in result.stdout


def test_sync_rejects_a_rate_that_would_disable_rate_limiting(tmp_path):
    db_path = tmp_path / "meta.duckdb"
    result = runner.invoke(app, ["sync", "tournaments", "--db", str(db_path), "--rate", "0"])
    assert result.exit_code != 0
