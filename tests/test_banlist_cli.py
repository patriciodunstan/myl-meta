import json

from typer.testing import CliRunner

from myl_meta.cli.main import app

runner = CliRunner()

VALID = {
    "formato": "PBR",
    "generado": "2026-08-08",
    "periodos": [
        {
            "label": "2026-07",
            "post_date": "2026-07-06",
            "effective_from": "2026-07-07",
            "source_url": "https://blog.myl.cl/banlist-general-mitos-y-leyendas-06-07-2026/",
            "cambios": [{
                "card_name": "Carta A", "copies_before": 3, "copies_after": 2,
                "change_type": "restringida", "raw_text": "Carta A (antes 3)",
            }],
        },
        {
            "label": "2026-08",
            "post_date": "2026-08-05",
            "effective_from": "2026-08-06",
            "source_url": "https://blog.myl.cl/banlist-general-mitos-y-leyendas-05-08-2026/",
            "cambios": [{
                "card_name": "Carta A", "copies_before": 2, "copies_after": 0,
                "change_type": "prohibida", "raw_text": "Carta A (antes 2)",
            }],
        },
    ],
}


def _json_file(tmp_path, payload):
    target = tmp_path / "banlists.json"
    target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return str(target)


def test_load_reports_what_it_wrote(tmp_path):
    result = runner.invoke(app, [
        "banlist", "load",
        "--db", str(tmp_path / "t.duckdb"),
        "--json-path", _json_file(tmp_path, VALID),
    ])
    assert result.exit_code == 0
    assert "2 periodo" in result.stdout
    assert "2 cambio" in result.stdout


def test_load_fails_with_exit_code_and_lists_every_problem(tmp_path):
    broken = json.loads(json.dumps(VALID))
    broken["periodos"][1]["cambios"][0]["copies_before"] = 3   # rompe V9
    broken["periodos"][0]["effective_from"] = "2026-07-05"     # rompe V2
    result = runner.invoke(app, [
        "banlist", "load",
        "--db", str(tmp_path / "t.duckdb"),
        "--json-path", _json_file(tmp_path, broken),
    ])
    assert result.exit_code == 1
    assert "V9" in result.stdout
    assert "V2" in result.stdout


def test_show_lists_the_loaded_periods(tmp_path):
    db = str(tmp_path / "t.duckdb")
    runner.invoke(app, ["banlist", "load", "--db", db,
                        "--json-path", _json_file(tmp_path, VALID)])
    result = runner.invoke(app, ["banlist", "show", "--db", db])
    assert result.exit_code == 0
    assert "2026-07" in result.stdout
    assert "2026-08" in result.stdout
    assert "vigente" in result.stdout


def test_show_says_so_when_there_are_periods_but_no_tournaments(tmp_path):
    """Base recien cargada con banlists y sin ingesta: no es un error, pero
    imprimir nada dejaria al usuario sin saber por que no ve cobertura."""
    db = str(tmp_path / "t.duckdb")
    runner.invoke(app, ["banlist", "load", "--db", db,
                        "--json-path", _json_file(tmp_path, VALID)])
    result = runner.invoke(app, ["banlist", "show", "--db", db])
    assert result.exit_code == 0
    assert "sin torneos ingeridos" in result.stdout


def test_show_on_an_empty_database_does_not_crash(tmp_path):
    result = runner.invoke(app, ["banlist", "show", "--db", str(tmp_path / "t.duckdb")])
    assert result.exit_code == 0
    assert "sin periodos cargados" in result.stdout
