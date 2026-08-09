"""Modelos del archivo curado de banlists. Es la fuente de verdad del
proyecto - se transcribe a mano desde los posts del blog, no se parsea."""
from datetime import date
from importlib.resources import files
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

ChangeType = Literal["prohibida", "restringida", "liberada"]


class Change(BaseModel):
    """Cambio de restriccion de una carta. Rechaza claves desconocidas para
    detectar typos en la transcripcion manual del JSON."""

    model_config = ConfigDict(extra="forbid")

    card_name: str
    copies_before: int | None = None
    copies_after: int
    change_type: ChangeType
    raw_text: str


class Period(BaseModel):
    """Periodo de banlist. Rechaza claves desconocidas para detectar typos en
    la transcripcion manual del JSON."""

    model_config = ConfigDict(extra="forbid")

    label: str
    post_date: date
    effective_from: date
    source_url: str
    cambios: list[Change]


class BanlistFile(BaseModel):
    """periodos va en orden cronologico ascendente - el id de cada periodo en
    la base es su posicion en la lista (1..N), asi que el orden del archivo
    determina el orden en la base. Rechaza claves desconocidas para detectar
    typos en la transcripcion manual del JSON."""

    model_config = ConfigDict(extra="forbid")

    formato: str
    generado: date
    periodos: list[Period]


def default_banlist_path() -> Path:
    return Path(str(files("myl_meta") / "data" / "banlists.json"))


def load_banlist_file(path: Path | None = None) -> BanlistFile:
    target = default_banlist_path() if path is None else Path(path)
    return BanlistFile.model_validate_json(target.read_text(encoding="utf-8"))
