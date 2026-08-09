"""El archivo curado es dato, no codigo, pero se rompe igual que el codigo.
Estos tests corren en CI para que una edicion a mano no pase inadvertida."""
from myl_meta.banlist.model import load_banlist_file
from myl_meta.banlist.validate import validate


def test_the_real_file_passes_every_rule():
    problems = validate(load_banlist_file())
    assert problems == [], "\n".join(
        f"{problem.rule} {problem.where}: {problem.detail}" for problem in problems
    )


def test_it_covers_at_least_seven_periods():
    assert len(load_banlist_file().periodos) >= 7


def test_periods_are_in_ascending_chronological_order():
    dates = [period.effective_from for period in load_banlist_file().periodos]
    assert dates == sorted(dates)
    assert len(set(dates)) == len(dates)


def test_every_change_carries_its_evidence():
    for period in load_banlist_file().periodos:
        for change in period.cambios:
            assert change.raw_text.strip(), f"{period.label}/{change.card_name} sin raw_text"
