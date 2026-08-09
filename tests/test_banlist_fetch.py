from datetime import date

import httpx
import respx

from myl_meta.banlist.fetch import (
    SITEMAP_URL,
    discover_banlist_posts,
    fetch_posts,
    unrecognized_banlist_urls,
)

SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://blog.myl.cl/banlist-general-mitos-y-leyendas-06-04-2026/</loc></url>
  <url><loc>https://blog.myl.cl/banlist-general-mitos-y-leyendas-05-08-2026/</loc></url>
  <url><loc>https://blog.myl.cl/banlist-general-mitos-y-leyendas-07-07-2026/</loc></url>
  <url><loc>https://blog.myl.cl/banlists-actualizadas/</loc></url>
  <url><loc>https://blog.myl.cl/banlist-racial-edicion-primer-bloque/</loc></url>
  <url><loc>https://blog.myl.cl/como-jugar-mitos-y-leyendas/</loc></url>
</urlset>"""

# Sitemap real (verificado en vivo) con las cuatro URLs de banlist general que
# el regex viejo (solo ano de 4 digitos) descartaba en silencio. La ultima es
# el post de enero 2026 (08-01-26 = 8 de enero de 2026); las otras tres no
# calzan con ninguna forma de fecha conocida y deben quedar en unrecognized.
SITEMAP_WITH_GAPS = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://blog.myl.cl/banlist-general-mitos-y-leyendas/</loc></url>
  <url><loc>https://blog.myl.cl/banlist-general-mitos-y-leyendas-12-24/</loc></url>
  <url><loc>https://blog.myl.cl/banlist-general-mitos-y-leyendas-2-25/</loc></url>
  <url><loc>https://blog.myl.cl/banlist-general-mitos-y-leyendas-08-01-26/</loc></url>
</urlset>"""


def test_keeps_only_the_general_banlist_posts():
    posts = discover_banlist_posts(SITEMAP)
    assert len(posts) == 3
    assert all("banlist-general-mitos-y-leyendas-" in post.url for post in posts)


def test_imperio_and_current_state_pages_are_excluded():
    urls = {post.url for post in discover_banlist_posts(SITEMAP)}
    assert not any("banlists-actualizadas" in url for url in urls)
    assert not any("banlist-racial-edicion-primer-bloque" in url for url in urls)


def test_orders_newest_first():
    posts = discover_banlist_posts(SITEMAP)
    assert [post.post_date for post in posts] == [
        date(2026, 8, 5), date(2026, 7, 7), date(2026, 4, 6)
    ]


def test_parses_the_date_as_day_month_year():
    """06-04-2026 es 6 de abril, no 4 de junio."""
    posts = discover_banlist_posts(SITEMAP)
    assert posts[-1].post_date == date(2026, 4, 6)


@respx.mock
def test_fetch_saves_the_requested_number_of_posts(tmp_path):
    respx.get(SITEMAP_URL).mock(return_value=httpx.Response(200, text=SITEMAP))
    for slug in ("05-08-2026", "07-07-2026"):
        respx.get(f"https://blog.myl.cl/banlist-general-mitos-y-leyendas-{slug}/").mock(
            return_value=httpx.Response(200, text=f"<html>{slug}</html>")
        )
    result = fetch_posts(tmp_path, last=2, rate_per_sec=1000.0)
    assert len(result.saved) == 2
    assert result.failed == []
    names = sorted(path.name for path in result.saved)
    assert names == [
        "banlist-general-mitos-y-leyendas-05-08-2026.html",
        "banlist-general-mitos-y-leyendas-07-07-2026.html",
    ]
    assert (tmp_path / names[0]).read_text(encoding="utf-8") == "<html>05-08-2026</html>"


def test_two_digit_year_is_parsed_as_20yy():
    """08-01-26 es el 8 de enero de 2026, no el ano 26."""
    posts = discover_banlist_posts(SITEMAP_WITH_GAPS)
    assert len(posts) == 1
    assert posts[0].post_date == date(2026, 1, 8)
    assert posts[0].url == "https://blog.myl.cl/banlist-general-mitos-y-leyendas-08-01-26/"


def test_urls_without_a_recognized_date_are_reported_as_unrecognized():
    """Las tres URLs que no calzan con DD-MM-YYYY ni DD-MM-YY se reportan en
    vez de desaparecer sin dejar rastro."""
    unrecognized = unrecognized_banlist_urls(SITEMAP_WITH_GAPS)
    assert set(unrecognized) == {
        "https://blog.myl.cl/banlist-general-mitos-y-leyendas/",
        "https://blog.myl.cl/banlist-general-mitos-y-leyendas-12-24/",
        "https://blog.myl.cl/banlist-general-mitos-y-leyendas-2-25/",
    }


def test_no_general_banlist_url_is_lost_between_posts_and_unrecognized():
    posts = discover_banlist_posts(SITEMAP_WITH_GAPS)
    unrecognized = unrecognized_banlist_urls(SITEMAP_WITH_GAPS)
    total = len(posts) + len(unrecognized)
    assert total == 4


@respx.mock
def test_fetch_reports_unrecognized_urls(tmp_path):
    respx.get(SITEMAP_URL).mock(return_value=httpx.Response(200, text=SITEMAP_WITH_GAPS))
    respx.get("https://blog.myl.cl/banlist-general-mitos-y-leyendas-08-01-26/").mock(
        return_value=httpx.Response(200, text="<html>08-01-26</html>")
    )
    result = fetch_posts(tmp_path, last=9, rate_per_sec=1000.0)
    assert len(result.saved) == 1
    assert set(result.unrecognized) == {
        "https://blog.myl.cl/banlist-general-mitos-y-leyendas/",
        "https://blog.myl.cl/banlist-general-mitos-y-leyendas-12-24/",
        "https://blog.myl.cl/banlist-general-mitos-y-leyendas-2-25/",
    }


@respx.mock
def test_one_failing_post_does_not_stop_the_others(tmp_path):
    respx.get(SITEMAP_URL).mock(return_value=httpx.Response(200, text=SITEMAP))
    respx.get("https://blog.myl.cl/banlist-general-mitos-y-leyendas-05-08-2026/").mock(
        return_value=httpx.Response(404)
    )
    respx.get("https://blog.myl.cl/banlist-general-mitos-y-leyendas-07-07-2026/").mock(
        return_value=httpx.Response(200, text="<html>ok</html>")
    )
    result = fetch_posts(tmp_path, last=2, rate_per_sec=1000.0)
    assert len(result.saved) == 1
    assert len(result.failed) == 1
    assert "05-08-2026" in result.failed[0][0]
