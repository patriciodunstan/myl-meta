import json
from datetime import date

import pytest
from pydantic import ValidationError

from myl_meta.banlist.model import BanlistFile, load_banlist_file

VALID = {
    "formato": "Primer Bloque - Racial Edicion",
    "generado": "2026-08-08",
    "periodos": [
        {
            "label": "2026-08",
            "post_date": "2026-08-05",
            "effective_from": "2026-08-06",
            "source_url": "https://blog.myl.cl/banlist-general-mitos-y-leyendas-05-08-2026/",
            "cambios": [
                {
                    "card_name": "Carta Ejemplo",
                    "copies_before": 1,
                    "copies_after": 0,
                    "change_type": "prohibida",
                    "raw_text": "Carta Ejemplo (anteriormente permitia 1 copia)",
                }
            ],
        }
    ],
}


def _write(tmp_path, payload):
    target = tmp_path / "banlists.json"
    target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return target


def test_reads_a_valid_file(tmp_path):
    banlist = load_banlist_file(_write(tmp_path, VALID))
    assert banlist.periodos[0].effective_from == date(2026, 8, 6)
    assert banlist.periodos[0].cambios[0].copies_after == 0


def test_copies_before_may_be_absent(tmp_path):
    payload = json.loads(json.dumps(VALID))
    del payload["periodos"][0]["cambios"][0]["copies_before"]
    banlist = load_banlist_file(_write(tmp_path, payload))
    assert banlist.periodos[0].cambios[0].copies_before is None


def test_unknown_change_type_is_rejected(tmp_path):
    payload = json.loads(json.dumps(VALID))
    payload["periodos"][0]["cambios"][0]["change_type"] = "erratada"
    with pytest.raises(ValidationError):
        load_banlist_file(_write(tmp_path, payload))


def test_missing_effective_from_is_rejected(tmp_path):
    payload = json.loads(json.dumps(VALID))
    del payload["periodos"][0]["effective_from"]
    with pytest.raises(ValidationError):
        load_banlist_file(_write(tmp_path, payload))


def test_missing_raw_text_is_rejected(tmp_path):
    payload = json.loads(json.dumps(VALID))
    del payload["periodos"][0]["cambios"][0]["raw_text"]
    with pytest.raises(ValidationError):
        BanlistFile.model_validate(payload)


def test_unknown_key_in_cambio_is_rejected(tmp_path):
    payload = json.loads(json.dumps(VALID))
    payload["periodos"][0]["cambios"][0]["copies_befor"] = 1  # typo
    with pytest.raises(ValidationError):
        load_banlist_file(_write(tmp_path, payload))


def test_unknown_key_in_periodo_is_rejected(tmp_path):
    payload = json.loads(json.dumps(VALID))
    payload["periodos"][0]["effective_fron"] = "2026-08-06"  # typo
    with pytest.raises(ValidationError):
        load_banlist_file(_write(tmp_path, payload))


def test_unknown_key_at_root_is_rejected(tmp_path):
    payload = json.loads(json.dumps(VALID))
    payload["formato_version"] = "1.0"  # unknown key at root
    with pytest.raises(ValidationError):
        load_banlist_file(_write(tmp_path, payload))
