import pytest
from typer.testing import CliRunner

import myl_meta.cli.main as cli_main
from myl_meta.cli.main import app
from myl_meta.ingest.races import DEFAULT_MAX_BATCHES, RaceSyncResult
from myl_meta.ingest.reprocess import ReprocessResult
from myl_meta.ingest.result import SyncResult
from myl_meta.storage.db import connect, migrate
from myl_meta.storage.repositories import upsert

runner = CliRunner()


def _score_rows(bo3_count: int, non_bo3_count: int) -> list[dict]:
    """bo3_count filas 2-0 (al mejor de 3), non_bo3_count filas 1-0 (no lo son)."""
    rows = [
        {"id": i, "tournament_id": 1, "round_id": 1, "winner_victories": 2, "loser_victories": 0}
        for i in range(bo3_count)
    ]
    rows += [
        {
            "id": bo3_count + i,
            "tournament_id": 1,
            "round_id": 1,
            "winner_victories": 1,
            "loser_victories": 0,
        }
        for i in range(non_bo3_count)
    ]
    return rows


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
    # Compliant case (100% bo3): the "not best-of-3" warning must stay quiet.
    assert "AVISO" not in result.stdout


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


def test_check_bo3_does_not_warn_exactly_at_the_ninety_percent_threshold(tmp_path):
    db_path = tmp_path / "meta.duckdb"
    con = connect(db_path)
    migrate(con)
    upsert(con, "matches", _score_rows(bo3_count=90, non_bo3_count=10), keys=["id"])
    con.close()
    result = runner.invoke(app, ["check", "bo3", "--db", str(db_path)])
    assert result.exit_code == 0
    assert "AVISO" not in result.stdout


def test_check_bo3_warns_just_below_the_ninety_percent_threshold(tmp_path):
    db_path = tmp_path / "meta.duckdb"
    con = connect(db_path)
    migrate(con)
    upsert(con, "matches", _score_rows(bo3_count=89, non_bo3_count=11), keys=["id"])
    con.close()
    result = runner.invoke(app, ["check", "bo3", "--db", str(db_path)])
    assert "AVISO" in result.stdout
    assert "no son al mejor de 3" in result.stdout


def test_check_bo3_on_an_empty_database_does_not_divide_by_zero(tmp_path):
    db_path = tmp_path / "meta.duckdb"
    con = connect(db_path)
    migrate(con)
    con.close()
    result = runner.invoke(app, ["check", "bo3", "--db", str(db_path)])
    assert result.exit_code == 0
    assert "sin matches con marcador registrado" in result.stdout


SYNC_COMMANDS = [
    ["sync", "tournaments"],
    ["sync", "rounds"],
    ["sync", "standings"],
    ["sync", "races"],
    ["sync", "all"],
]

# 0 y negativos colapsan RateLimiter a "sin intervalo"; inf/-inf y un finito
# enorme (1e300) hacen lo mismo al dividir 1.0 / rate_per_sec; nan no falla
# ninguna comparacion de rango de Click y se cuela si no hay un chequeo
# explicito de finitud. Los seis deben quedar fuera de cualquier comando de
# sync, no solo de "sync tournaments".
BAD_RATES = ["0", "-1", "inf", "-inf", "nan", "1e300"]


@pytest.mark.parametrize("bad_rate", BAD_RATES)
@pytest.mark.parametrize("command", SYNC_COMMANDS, ids=lambda c: "_".join(c))
def test_sync_rejects_rates_that_would_remove_the_rate_limit(tmp_path, monkeypatch, command, bad_rate):
    db_path = tmp_path / "meta.duckdb"
    called = []
    monkeypatch.setattr(cli_main, "sync_tournaments", lambda *a, **k: called.append("tournaments"))
    monkeypatch.setattr(cli_main, "sync_rounds", lambda *a, **k: called.append("rounds"))
    monkeypatch.setattr(cli_main, "sync_standings", lambda *a, **k: called.append("standings"))
    monkeypatch.setattr(cli_main, "sync_races", lambda *a, **k: called.append("races"))

    result = runner.invoke(app, [*command, "--db", str(db_path), "--rate", bad_rate])

    assert result.exit_code != 0
    assert called == []


MAX_PAGES_COMMANDS = [
    ["sync", "tournaments"],
    ["sync", "all"],
]


def _capture_tournaments_call(monkeypatch, calls):
    def fake_sync_tournaments(*args, **kwargs):
        calls.append(kwargs)
        return SyncResult()

    monkeypatch.setattr(cli_main, "sync_tournaments", fake_sync_tournaments)
    monkeypatch.setattr(cli_main, "sync_rounds", lambda *a, **k: SyncResult())
    monkeypatch.setattr(cli_main, "sync_standings", lambda *a, **k: SyncResult())


@pytest.mark.parametrize("command", MAX_PAGES_COMMANDS, ids=lambda c: "_".join(c))
def test_sync_passes_max_pages_through_to_sync_tournaments(tmp_path, monkeypatch, command):
    db_path = tmp_path / "meta.duckdb"
    calls = []
    _capture_tournaments_call(monkeypatch, calls)

    result = runner.invoke(app, [*command, "--db", str(db_path), "--max-pages", "3"])

    assert result.exit_code == 0
    assert len(calls) == 1
    assert calls[0]["max_pages"] == 3


@pytest.mark.parametrize("command", MAX_PAGES_COMMANDS, ids=lambda c: "_".join(c))
def test_sync_omitting_max_pages_passes_none(tmp_path, monkeypatch, command):
    db_path = tmp_path / "meta.duckdb"
    calls = []
    _capture_tournaments_call(monkeypatch, calls)

    result = runner.invoke(app, [*command, "--db", str(db_path)])

    assert result.exit_code == 0
    assert len(calls) == 1
    assert calls[0]["max_pages"] is None


@pytest.mark.parametrize("command", MAX_PAGES_COMMANDS, ids=lambda c: "_".join(c))
@pytest.mark.parametrize("bad_max_pages", ["0", "-1"])
def test_sync_rejects_non_positive_max_pages(tmp_path, monkeypatch, command, bad_max_pages):
    db_path = tmp_path / "meta.duckdb"
    calls = []
    _capture_tournaments_call(monkeypatch, calls)

    result = runner.invoke(app, [*command, "--db", str(db_path), "--max-pages", bad_max_pages])

    assert result.exit_code != 0
    assert calls == []


BATCH_SIZE_COMMANDS = [
    ["sync", "rounds"],
    ["sync", "all"],
]


def _capture_rounds_call(monkeypatch, calls):
    def fake_sync_rounds(*args, **kwargs):
        calls.append(kwargs)
        return SyncResult()

    monkeypatch.setattr(cli_main, "sync_tournaments", lambda *a, **k: SyncResult())
    monkeypatch.setattr(cli_main, "sync_rounds", fake_sync_rounds)
    monkeypatch.setattr(cli_main, "sync_standings", lambda *a, **k: SyncResult())


@pytest.mark.parametrize("command", BATCH_SIZE_COMMANDS, ids=lambda c: "_".join(c))
def test_sync_passes_batch_size_through_to_sync_rounds(tmp_path, monkeypatch, command):
    db_path = tmp_path / "meta.duckdb"
    calls = []
    _capture_rounds_call(monkeypatch, calls)

    result = runner.invoke(app, [*command, "--db", str(db_path), "--batch-size", "25"])

    assert result.exit_code == 0
    assert len(calls) == 1
    assert calls[0]["batch_size"] == 25


@pytest.mark.parametrize("command", BATCH_SIZE_COMMANDS, ids=lambda c: "_".join(c))
def test_sync_omitting_batch_size_passes_the_default_of_100(tmp_path, monkeypatch, command):
    db_path = tmp_path / "meta.duckdb"
    calls = []
    _capture_rounds_call(monkeypatch, calls)

    result = runner.invoke(app, [*command, "--db", str(db_path)])

    assert result.exit_code == 0
    assert len(calls) == 1
    assert calls[0]["batch_size"] == 100


@pytest.mark.parametrize("command", BATCH_SIZE_COMMANDS, ids=lambda c: "_".join(c))
@pytest.mark.parametrize("bad_batch_size", ["0", "-1"])
def test_sync_rejects_non_positive_batch_size(tmp_path, monkeypatch, command, bad_batch_size):
    db_path = tmp_path / "meta.duckdb"
    calls = []
    _capture_rounds_call(monkeypatch, calls)

    result = runner.invoke(app, [*command, "--db", str(db_path), "--batch-size", bad_batch_size])

    assert result.exit_code != 0
    assert calls == []


# --- sync races ------------------------------------------------------------


def _capture_races_call(monkeypatch, calls, race_result=None):
    def fake_sync_races(*args, **kwargs):
        calls.append(kwargs)
        return race_result if race_result is not None else RaceSyncResult()

    monkeypatch.setattr(cli_main, "sync_races", fake_sync_races)


def test_sync_races_passes_batch_size_and_max_batches_through(tmp_path, monkeypatch):
    db_path = tmp_path / "meta.duckdb"
    calls = []
    _capture_races_call(monkeypatch, calls)

    result = runner.invoke(
        app,
        ["sync", "races", "--db", str(db_path), "--batch-size", "25", "--max-batches", "2"],
    )

    assert result.exit_code == 0
    assert len(calls) == 1
    assert calls[0]["batch_size"] == 25
    assert calls[0]["max_batches"] == 2


def test_sync_races_omitting_options_passes_the_defaults(tmp_path, monkeypatch):
    db_path = tmp_path / "meta.duckdb"
    calls = []
    _capture_races_call(monkeypatch, calls)

    result = runner.invoke(app, ["sync", "races", "--db", str(db_path)])

    assert result.exit_code == 0
    assert calls[0]["batch_size"] == 100
    assert calls[0]["max_batches"] == DEFAULT_MAX_BATCHES


def test_sync_races_rejects_non_positive_batch_size_or_max_batches(tmp_path, monkeypatch):
    db_path = tmp_path / "meta.duckdb"
    calls = []
    _capture_races_call(monkeypatch, calls)

    result = runner.invoke(app, ["sync", "races", "--db", str(db_path), "--max-batches", "0"])

    assert result.exit_code != 0
    assert calls == []


def test_sync_races_reports_the_resolved_id_to_name_table(tmp_path, monkeypatch):
    db_path = tmp_path / "meta.duckdb"
    _capture_races_call(
        monkeypatch,
        [],
        race_result=RaceSyncResult(resolved={6: "Eterno", 3: "Sombra"}, unresolved=(), batches_used=1),
    )

    result = runner.invoke(app, ["sync", "races", "--db", str(db_path)])

    assert result.exit_code == 0
    assert "3 -> Sombra" in result.stdout
    assert "6 -> Eterno" in result.stdout
    assert "AVISO" not in result.stdout


def test_sync_races_flags_unresolved_ids_by_name_loudly(tmp_path, monkeypatch):
    db_path = tmp_path / "meta.duckdb"
    _capture_races_call(
        monkeypatch,
        [],
        race_result=RaceSyncResult(resolved={3: "Sombra"}, unresolved=(29, 99), batches_used=1),
    )

    result = runner.invoke(app, ["sync", "races", "--db", str(db_path)])

    assert result.exit_code == 0
    assert "AVISO" in result.stdout
    assert "29" in result.stdout
    assert "99" in result.stdout


# --- reprocess rounds --------------------------------------------------------
#
# reprocess rounds relee raw_responses (entity='round') local y no debe
# construir un MylClient bajo ninguna circunstancia: es la garantia de que
# el comando no puede hacer una llamada de red, no solo que no la hace hoy.


def test_reprocess_rounds_never_constructs_a_client(tmp_path, monkeypatch):
    db_path = tmp_path / "meta.duckdb"
    connect(db_path).close()

    class ExplodingClient:
        def __init__(self, *args, **kwargs):
            raise AssertionError("reprocess rounds no debe construir un MylClient")

    monkeypatch.setattr(cli_main, "MylClient", ExplodingClient)
    calls = []
    monkeypatch.setattr(
        cli_main,
        "reprocess_rounds",
        lambda con: calls.append(con) or ReprocessResult(payloads_processed=0, matches_upserted=0),
    )

    result = runner.invoke(app, ["reprocess", "rounds", "--db", str(db_path)])

    assert result.exit_code == 0
    assert len(calls) == 1


def test_reprocess_rounds_reports_payload_and_row_counts(tmp_path, monkeypatch):
    db_path = tmp_path / "meta.duckdb"
    connect(db_path).close()
    monkeypatch.setattr(
        cli_main,
        "reprocess_rounds",
        lambda con: ReprocessResult(
            payloads_processed=10141, matches_upserted=82709, players_upserted=5270, races_upserted=17
        ),
    )

    result = runner.invoke(app, ["reprocess", "rounds", "--db", str(db_path)])

    assert result.exit_code == 0
    assert "10141" in result.stdout
    assert "82709" in result.stdout


def test_reprocess_rounds_creates_the_schema_if_missing(tmp_path, monkeypatch):
    """--db apunta a un archivo que todavia no existe: el comando debe
    poder correr igual (crea/migra el esquema) en vez de fallar."""
    db_path = tmp_path / "brand_new.duckdb"
    calls = []
    monkeypatch.setattr(
        cli_main,
        "reprocess_rounds",
        lambda con: calls.append(con) or ReprocessResult(),
    )

    result = runner.invoke(app, ["reprocess", "rounds", "--db", str(db_path)])

    assert result.exit_code == 0
    assert len(calls) == 1


def test_sync_rounds_rejects_a_malformed_since(tmp_path):
    result = runner.invoke(app, ["sync", "rounds", "--db", str(tmp_path / "t.duckdb"),
                                 "--since", "ayer"])
    assert result.exit_code != 0
    assert "YYYY-MM-DD" in result.output


def test_sync_rounds_accepts_a_well_formed_since_and_does_no_work_when_empty(tmp_path):
    """Base recien creada: no hay torneos, asi que no se construye ningun
    cliente contra la API y el comando termina limpio."""
    result = runner.invoke(app, ["sync", "rounds", "--db", str(tmp_path / "t.duckdb"),
                                 "--since", "2025-12-04"])
    assert result.exit_code == 0
    assert "matches: 0 guardados" in result.output
