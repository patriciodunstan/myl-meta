"""Descubre los posts de banlist general en el sitemap del blog y los baja a
disco. Esta capa cruda cumple el mismo rol que raw_responses en la ingesta:
si hay que revisar o rehacer una transcripcion, no se vuelve a pegarle al
blog. No parsea el HTML - la transcripcion es manual, por diseno."""
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import httpx

from myl_meta.client.ratelimit import RateLimiter

SITEMAP_URL = "https://blog.myl.cl/wp-sitemap-posts-post-1.xml"

# Solo la serie general. banlists-actualizadas es la banlist de Imperio (otro
# formato) y banlist-racial-edicion-primer-bloque es la foto del estado actual
# sin historico - ninguna de las dos sirve para construir periodos.
#
# El slug es DD-MM-YYYY o DD-MM-YY (el post de enero 2026 solo tiene ano de
# dos digitos: 08-01-26). El grupo del ano acepta ambas formas; YY se
# normaliza a 20YY en _normalize_year. Nunca es MM-DD.
GENERAL_BANLIST_SLUG = "banlist-general-mitos-y-leyendas"
POST_URL = re.compile(
    r"https://blog\.myl\.cl/" + GENERAL_BANLIST_SLUG + r"-(\d{2})-(\d{2})-(\d{2}|\d{4})/?"
)
LOC = re.compile(r"<loc>\s*(.*?)\s*</loc>", re.DOTALL)


@dataclass(frozen=True)
class PostRef:
    url: str
    post_date: date


@dataclass(frozen=True)
class FetchResult:
    saved: list[Path]
    failed: list[tuple[str, str]]
    unrecognized: list[str]


def _normalize_year(year: str) -> int:
    """YY -> 20YY. El proyecto solo cubre banlists desde 2025 en adelante, asi
    que no hay ambiguedad de siglo que resolver."""
    value = int(year)
    return 2000 + value if len(year) == 2 else value


def _is_general_banlist_url(url: str) -> bool:
    return GENERAL_BANLIST_SLUG in url


def discover_banlist_posts(sitemap_xml: str) -> list[PostRef]:
    """Funcion pura: recibe el XML, no lo baja. Devuelve del mas reciente al
    mas antiguo. Las URLs de la serie general que no calzan con ninguna forma
    de fecha conocida no aparecen aqui - se reportan via
    unrecognized_banlist_urls en vez de perderse en silencio (ver C1a)."""
    posts: list[PostRef] = []
    for url in LOC.findall(sitemap_xml):
        url = url.strip()
        if not _is_general_banlist_url(url):
            continue
        match = POST_URL.fullmatch(url)
        if match is None:
            continue
        day, month, year = match.groups()
        posts.append(PostRef(
            url=url, post_date=date(_normalize_year(year), int(month), int(day)),
        ))
    return sorted(posts, key=lambda post: post.post_date, reverse=True)


def unrecognized_banlist_urls(sitemap_xml: str) -> list[str]:
    """URLs que contienen el slug de banlist general pero no calzan con
    ninguna forma de fecha conocida (DD-MM-YYYY o DD-MM-YY). Funcion pura,
    misma entrada que discover_banlist_posts - las dos juntas cubren todas
    las URLs de la serie general del sitemap, sin que ninguna se pierda."""
    urls: list[str] = []
    for url in LOC.findall(sitemap_xml):
        url = url.strip()
        if not _is_general_banlist_url(url):
            continue
        if POST_URL.fullmatch(url) is None:
            urls.append(url)
    return urls


def _slug(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1]


def fetch_posts(
    out_dir: Path, last: int = 9, rate_per_sec: float = 1.0
) -> FetchResult:
    """Baja los `last` posts mas recientes a out_dir. Un post caido no detiene
    a los demas: bajar seis de siete es un resultado util. last=9 es la
    ventana curada actual (ver M7)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    limiter = RateLimiter(rate_per_sec=rate_per_sec)
    saved: list[Path] = []
    failed: list[tuple[str, str]] = []

    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        limiter.wait()
        sitemap = client.get(SITEMAP_URL)
        sitemap.raise_for_status()
        unrecognized = unrecognized_banlist_urls(sitemap.text)
        for post in discover_banlist_posts(sitemap.text)[:last]:
            limiter.wait()
            try:
                response = client.get(post.url)
                response.raise_for_status()
            except httpx.HTTPError as exc:
                failed.append((post.url, str(exc)))
                continue
            target = out_dir / f"{_slug(post.url)}.html"
            target.write_text(response.text, encoding="utf-8")
            saved.append(target)

    return FetchResult(saved=saved, failed=failed, unrecognized=unrecognized)
