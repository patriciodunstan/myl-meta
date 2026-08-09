"""Reglas de integridad del archivo curado.

Elegimos transcribir los posts en vez de parsearlos, asi que el riesgo se
traslada a errores de transcripcion. Estas reglas son la red que los caza.
V7 y V9 son las que justifican el enfoque: V7 atrapa invertir antes/despues,
que daria una lectura del metajuego exactamente al reves, y V9 aprovecha que
cada post declara el estado anterior para cruzar cada periodo con el previo.
"""
import re
from dataclasses import dataclass

from myl_meta.banlist.model import BanlistFile

SLUG_DATE = re.compile(r"-(\d{2})-(\d{2})-(\d{4})/?$")
VALID_COPIES = {0, 1, 2, 3}


@dataclass(frozen=True)
class Problem:
    rule: str
    where: str
    detail: str


class BanlistValidationError(Exception):
    def __init__(self, problems: list[Problem]) -> None:
        super().__init__(f"{len(problems)} problema(s) en el archivo de banlists")
        self.problems = problems


def validate(banlist: BanlistFile) -> list[Problem]:
    """Recorre todas las reglas y devuelve todos los problemas. No aborta en
    el primero: corregir una transcripcion de siete posts en una pasada es
    mucho mas barato que en siete."""
    problems: list[Problem] = []
    problems += _periods_rules(banlist)
    problems += _changes_rules(banlist)
    problems += _chain_rule(banlist)
    return problems


def _periods_rules(banlist: BanlistFile) -> list[Problem]:
    problems: list[Problem] = []
    seen_labels: set[str] = set()
    seen_urls: set[str] = set()

    for index, period in enumerate(banlist.periodos):
        where = f"periodo {period.label}"

        if index > 0:
            previous = banlist.periodos[index - 1]
            if period.effective_from <= previous.effective_from:
                problems.append(Problem(
                    "V1", where,
                    f"effective_from {period.effective_from} no es posterior al del periodo"
                    f" anterior ({previous.effective_from}); la lista va en orden cronologico"
                    " ascendente y sin empates",
                ))

        if period.effective_from < period.post_date:
            problems.append(Problem(
                "V2", where,
                f"la vigencia {period.effective_from} es anterior al post {period.post_date}",
            ))

        if period.label in seen_labels:
            problems.append(Problem("V3", where, "label repetido"))
        seen_labels.add(period.label)

        if period.source_url in seen_urls:
            problems.append(Problem("V4", where, "source_url repetida"))
        seen_urls.add(period.source_url)

        match = SLUG_DATE.search(period.source_url)
        if match is None:
            problems.append(Problem(
                "V4", where, f"la url no termina en DD-MM-YYYY: {period.source_url}",
            ))
        else:
            day, month, year = (int(part) for part in match.groups())
            if (year, month, day) != (
                period.post_date.year, period.post_date.month, period.post_date.day
            ):
                problems.append(Problem(
                    "V4", where,
                    f"la fecha del slug ({day:02d}-{month:02d}-{year}) no coincide con"
                    f" post_date ({period.post_date})",
                ))

    return problems


def _changes_rules(banlist: BanlistFile) -> list[Problem]:
    problems: list[Problem] = []

    for period in banlist.periodos:
        seen_cards: set[str] = set()
        for change in period.cambios:
            where = f"periodo {period.label} / carta {change.card_name!r}"

            if change.copies_after not in VALID_COPIES:
                problems.append(Problem(
                    "V5", where, f"copies_after {change.copies_after} fuera de 0-3",
                ))
            if change.copies_before is not None and change.copies_before not in VALID_COPIES:
                problems.append(Problem(
                    "V5", where, f"copies_before {change.copies_before} fuera de 0-3",
                ))

            if change.copies_before is not None and change.copies_before == change.copies_after:
                problems.append(Problem(
                    "V6", where,
                    f"copies_before y copies_after son iguales ({change.copies_after});"
                    " un cambio que no cambia nada es un error de copiado",
                ))

            expected = _expected_type(change.copies_before, change.copies_after)
            if expected is not None and change.change_type != expected:
                problems.append(Problem(
                    "V7", where,
                    f"change_type dice {change.change_type!r} pero"
                    f" {change.copies_before} -> {change.copies_after} es {expected!r}",
                ))

            key = change.card_name.strip().casefold()
            if key in seen_cards:
                problems.append(Problem("V8", where, "la carta aparece dos veces en el periodo"))
            seen_cards.add(key)

            if not change.card_name.strip():
                problems.append(Problem("V10", where, "card_name vacio"))
            if not change.raw_text.strip():
                problems.append(Problem("V10", where, "raw_text vacio"))

    return problems


def _expected_type(before: int | None, after: int) -> str | None:
    """None significa que no se puede derivar y no se verifica."""
    if after == 0:
        return "prohibida"
    if before is None or before == after:
        return None
    return "restringida" if after < before else "liberada"


def _chain_rule(banlist: BanlistFile) -> list[Problem]:
    """Los posts declaran el estado anterior de cada carta. Si una carta ya
    cambio en un periodo previo dentro del archivo, aquel copies_after tiene
    que ser este copies_before. Si es su primera aparicion no se verifica: el
    estado venia de antes de la ventana."""
    problems: list[Problem] = []
    last_seen: dict[str, tuple[str, int]] = {}

    for period in banlist.periodos:
        for change in period.cambios:
            key = change.card_name.strip().casefold()
            previous = last_seen.get(key)
            if (
                previous is not None
                and change.copies_before is not None
                and previous[1] != change.copies_before
            ):
                problems.append(Problem(
                    "V9", f"periodo {period.label} / carta {change.card_name!r}",
                    f"declara copies_before {change.copies_before} pero el periodo"
                    f" {previous[0]} la dejo en {previous[1]}",
                ))
            last_seen[key] = (period.label, change.copies_after)

    return problems
