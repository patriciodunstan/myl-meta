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
POST_URL = re.compile(
    r"https://blog\.myl\.cl/banlist-general-mitos-y-leyendas-(\d{2})-(\d{2})-(\d{4})/?"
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


def discover_banlist_posts(sitemap_xml: str) -> list[PostRef]:
    """Funcion pura: recibe el XML, no lo baja. Devuelve del mas reciente al
    mas antiguo. El slug es DD-MM-YYYY, no MM-DD-YYYY."""
    posts: list[PostRef] = []
    for url in LOC.findall(sitemap_xml):
        match = POST_URL.fullmatch(url.strip())
        if match is None:
            continue
        day, month, year = (int(part) for part in match.groups())
        posts.append(PostRef(url=url.strip(), post_date=date(year, month, day)))
    return sorted(posts, key=lambda post: post.post_date, reverse=True)


def _slug(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1]


def fetch_posts(
    out_dir: Path, last: int = 7, rate_per_sec: float = 1.0
) -> FetchResult:
    """Baja los `last` posts mas recientes a out_dir. Un post caido no detiene
    a los demas: bajar seis de siete es un resultado util."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    limiter = RateLimiter(rate_per_sec=rate_per_sec)
    saved: list[Path] = []
    failed: list[tuple[str, str]] = []

    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        limiter.wait()
        sitemap = client.get(SITEMAP_URL)
        sitemap.raise_for_status()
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

    return FetchResult(saved=saved, failed=failed)
