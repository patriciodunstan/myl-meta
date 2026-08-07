"""Headers de acceso que exige api2.myl.cl.

Las constantes SECRET_KEY / SECRET_IV estan hardcodeadas en el bundle publico
de torneos.myl.cl; el header 'jiatan' es AES-256-CBC de "origin||timestamp_ms".
"""
import base64
import hashlib
import time

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

SECRET_KEY = "c628921165c3a971dbc5eb9a03086f7d"
SECRET_IV = "4c2041164af103c8d526619e4f8ed319"

ENDPOINT = "https://api2.myl.cl/graphql"
DEFAULT_ORIGIN = "https://torneos.myl.cl"
USER_AGENT = "myl-meta/0.1 (analitica personal)"


def _key() -> bytes:
    return hashlib.sha512(SECRET_KEY.encode()).hexdigest()[:32].encode()


def _iv() -> bytes:
    return hashlib.sha512(SECRET_IV.encode()).hexdigest()[:16].encode()


def build_jiatan(origin: str, now_ms: int) -> str:
    cipher = AES.new(_key(), AES.MODE_CBC, _iv())
    payload = pad(f"{origin}||{now_ms}".encode(), AES.block_size)
    return base64.b64encode(cipher.encrypt(payload)).decode()


def decrypt_jiatan(token: str) -> str:
    """Inverso de build_jiatan. Solo se usa en tests y diagnostico."""
    cipher = AES.new(_key(), AES.MODE_CBC, _iv())
    return unpad(cipher.decrypt(base64.b64decode(token)), AES.block_size).decode()


def build_headers(
    origin: str = DEFAULT_ORIGIN,
    token: str | None = None,
    now_ms: int | None = None,
) -> dict[str, str]:
    stamp = now_ms if now_ms is not None else int(time.time() * 1000)
    return {
        "content-type": "application/json",
        "user-agent": USER_AGENT,
        "app-referer": origin,
        "seck1": "bk1k3",
        "jiatan": build_jiatan(origin, stamp),
        "authorization": f"Bearer {token}" if token else "",
    }
