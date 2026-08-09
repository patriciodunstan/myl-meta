from datetime import date

from myl_meta.banlist.model import BanlistFile, Change, Period
from myl_meta.banlist.validate import validate


def _change(name="Carta", before=2, after=1, kind="restringida"):
    return Change(
        card_name=name,
        copies_before=before,
        copies_after=after,
        change_type=kind,
        raw_text=f"{name} (antes {before})",
    )


def _period(label="2026-08", post="2026-08-05", eff="2026-08-06", cambios=None, url=None):
    day, month, year = post.split("-")[2], post.split("-")[1], post.split("-")[0]
    return Period(
        label=label,
        post_date=date.fromisoformat(post),
        effective_from=date.fromisoformat(eff),
        source_url=url or f"https://blog.myl.cl/banlist-general-mitos-y-leyendas-{day}-{month}-{year}/",
        cambios=cambios if cambios is not None else [_change()],
    )


def _file(periodos):
    return BanlistFile(formato="PBR", generado=date(2026, 8, 8), periodos=periodos)


def _rules(problems):
    return {problem.rule for problem in problems}


def test_a_correct_file_has_no_problems():
    """Cartas distintas en cada periodo a proposito: si ambos periodos tocaran
    la misma carta con el mismo copies_before, V9 saltaria con razon."""
    banlist = _file([
        _period("2026-07", "2026-07-06", "2026-07-07", [_change("Carta A")]),
        _period("2026-08", "2026-08-05", "2026-08-06", [_change("Carta B")]),
    ])
    assert validate(banlist) == []


def test_v1_dates_must_strictly_increase():
    problems = validate(_file([_period("a", "2026-08-05", "2026-08-06"),
                               _period("b", "2026-07-06", "2026-07-07")]))
    assert "V1" in _rules(problems)


def test_v1_rejects_two_periods_starting_the_same_day():
    problems = validate(_file([_period("a", "2026-08-05", "2026-08-06"),
                               _period("b", "2026-08-05", "2026-08-06")]))
    assert "V1" in _rules(problems)


def test_v2_effective_date_cannot_precede_the_post():
    problems = validate(_file([_period(eff="2026-08-04")]))
    assert "V2" in _rules(problems)


def test_v3_labels_must_be_unique():
    problems = validate(_file([_period("x", "2026-07-06", "2026-07-07"),
                               _period("x", "2026-08-05", "2026-08-06")]))
    assert "V3" in _rules(problems)


def test_v4_slug_date_must_match_post_date():
    problems = validate(_file([_period(url="https://blog.myl.cl/banlist-general-mitos-y-leyendas-01-01-2020/")]))
    assert "V4" in _rules(problems)


def test_v4_source_urls_must_be_unique():
    url = "https://blog.myl.cl/banlist-general-mitos-y-leyendas-05-08-2026/"
    problems = validate(_file([_period("a", "2026-08-05", "2026-08-06", url=url),
                               _period("b", "2026-08-05", "2026-08-07", url=url)]))
    assert "V4" in _rules(problems)


def test_v4_accepts_a_two_digit_year_slug_that_matches_post_date():
    """08-01-26 es el slug real del post de enero 2026 (2026-01-08)."""
    problems = validate(_file([_period(
        "2026-01", "2026-01-08", "2026-01-11",
        url="https://blog.myl.cl/banlist-general-mitos-y-leyendas-08-01-26/",
    )]))
    assert "V4" not in _rules(problems)


def test_v4_two_digit_year_slug_that_does_not_match_post_date_still_fails():
    """Aceptar el ano de dos digitos no debe relajar la comprobacion: el slug
    tiene que seguir coincidiendo con post_date."""
    problems = validate(_file([_period(
        "2026-01", "2026-01-09", "2026-01-11",
        url="https://blog.myl.cl/banlist-general-mitos-y-leyendas-08-01-26/",
    )]))
    assert "V4" in _rules(problems)


def test_v5_copies_out_of_range():
    problems = validate(_file([_period(cambios=[_change(after=7, kind="liberada")])]))
    assert "V5" in _rules(problems)


def test_v6_a_change_that_changes_nothing():
    problems = validate(_file([_period(cambios=[_change(before=2, after=2)])]))
    assert "V6" in _rules(problems)


def test_v7_type_inconsistent_with_the_numbers():
    problems = validate(_file([_period(cambios=[_change(before=1, after=2, kind="restringida")])]))
    assert "V7" in _rules(problems)


def test_v7_zero_copies_must_be_prohibida():
    problems = validate(_file([_period(cambios=[_change(before=1, after=0, kind="restringida")])]))
    assert "V7" in _rules(problems)


def test_v7_is_not_checked_when_the_previous_state_is_unknown():
    problems = validate(_file([_period(cambios=[_change(before=None, after=2, kind="liberada")])]))
    assert "V7" not in _rules(problems)


def test_v8_same_card_twice_in_one_period():
    problems = validate(_file([_period(cambios=[_change("Repetida"), _change("Repetida")])]))
    assert "V8" in _rules(problems)


def test_v9_broken_delta_chain():
    """El periodo 1 deja la carta en 1 copia, el 2 dice que antes tenia 2."""
    problems = validate(_file([
        _period("2026-07", "2026-07-06", "2026-07-07", [_change("X", before=2, after=1)]),
        _period("2026-08", "2026-08-05", "2026-08-06", [_change("X", before=2, after=0, kind="prohibida")]),
    ]))
    assert "V9" in _rules(problems)


def test_v9_consistent_chain_passes():
    problems = validate(_file([
        _period("2026-07", "2026-07-06", "2026-07-07", [_change("X", before=2, after=1)]),
        _period("2026-08", "2026-08-05", "2026-08-06", [_change("X", before=1, after=0, kind="prohibida")]),
    ]))
    assert "V9" not in _rules(problems)


def test_v9_first_appearance_is_not_checked():
    problems = validate(_file([_period(cambios=[_change("Nueva", before=3, after=1)])]))
    assert "V9" not in _rules(problems)


def test_v10_empty_card_name():
    problems = validate(_file([_period(cambios=[_change(name="   ")])]))
    assert "V10" in _rules(problems)


def test_all_problems_are_reported_not_just_the_first():
    problems = validate(_file([_period(eff="2026-08-04", cambios=[_change(before=2, after=2)])]))
    assert {"V2", "V6"} <= _rules(problems)


def test_v11_a_70_day_gap_between_periods_is_flagged():
    """Un hueco de dos meses (70 dias) es justo el modo de falla que dejo
    pasar el periodo 2026-01 sin detectarse: la serie real es mensual."""
    problems = validate(_file([
        _period("2025-12", "2025-12-03", "2025-12-04", [_change("Carta A")]),
        _period("2026-02", "2026-02-04", "2026-02-13", [_change("Carta B")]),
    ]))
    assert "V11" in _rules(problems)


def test_v11_a_38_day_gap_is_within_the_observed_range_and_not_flagged():
    """38 dias es el mayor salto observado en la serie real (ver comentario
    junto a GAP_WARN_DAYS)."""
    problems = validate(_file([
        _period("2026-06", "2026-06-03", "2026-06-04"),
        _period("2026-07", "2026-07-06", "2026-07-07"),
    ]))
    assert "V11" not in _rules(problems)


def test_v11_the_real_curated_file_never_triggers_it():
    from myl_meta.banlist.model import load_banlist_file
    problems = validate(load_banlist_file())
    assert "V11" not in _rules(problems)
