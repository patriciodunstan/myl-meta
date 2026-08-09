from datetime import date

import httpx
import respx

from myl_meta.banlist.fetch import SITEMAP_URL, discover_banlist_posts, fetch_posts

SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://blog.myl.cl/banlist-general-mitos-y-leyendas-06-04-2026/</loc></url>
  <url><loc>https://blog.myl.cl/banlist-general-mitos-y-leyendas-05-08-2026/</loc></url>
  <url><loc>https://blog.myl.cl/banlist-general-mitos-y-leyendas-07-07-2026/</loc></url>
  <url><loc>https://blog.myl.cl/banlists-actualizadas/</loc></url>
  <url><loc>https://blog.myl.cl/banlist-racial-edicion-primer-bloque/</loc></url>
  <url><loc>https://blog.myl.cl/como-jugar-mitos-y-leyendas/</loc></url>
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
