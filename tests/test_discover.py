from datetime import datetime, timezone

from idnews.discover import discover, looks_like_article, parse_date, parse_sitemap
from idnews.http import PoliteClient
from idnews.sources import Source

NEWS_SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
  <url><loc>https://ex.co.id/read/2026/12/01/120000/berita-baru-tentang-sesuatu</loc>
    <lastmod>2026-11-01T00:00:00+07:00</lastmod>
    <news:news><news:publication_date>2026-12-01T12:00:00+07:00</news:publication_date>
    <news:title>Berita baru</news:title></news:news></url>
  <url><loc>https://ex.co.id/read/2020/01/01/000000/berita-lama-sekali-yang-sudah-basi</loc>
    <lastmod>2020-01-01T00:00:00Z</lastmod></url>
  <url><loc>https://ex.co.id/tag/politik</loc></url>
</urlset>"""

INDEX = """<?xml version="1.0"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://ex.co.id/sitemap-news.xml</loc></sitemap>
  <sitemap><loc>https://ex.co.id/sitemap-image.xml</loc></sitemap>
  <sitemap><loc> https://ex.co.id/sitemap%20news-2.xml </loc></sitemap>
</sitemapindex>"""

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>Ex</title>
<item><title>Satu</title><link>https://ex.co.id/nasional/20261201/berita-satu-yang-panjang</link>
<pubDate>Tue, 01 Dec 2026 10:00:00 +0700</pubDate></item>
<item><title>Satu lagi</title><link>https://ex.co.id/nasional/20261201/berita-satu-yang-panjang</link>
<pubDate>Tue, 01 Dec 2026 10:00:00 +0700</pubDate></item>
<item><title>Tanpa tanggal</title><link>https://ex.co.id/nasional/20261201/berita-tanpa-tanggal-ok</link></item>
</channel></rss>"""

SINCE = datetime(2026, 11, 30, tzinfo=timezone.utc)


def test_parse_date_formats():
    assert parse_date("2026-12-01T12:00:00+07:00") == datetime(2026, 12, 1, 5, tzinfo=timezone.utc)
    assert parse_date("2026-12-01T05:00:00Z") == datetime(2026, 12, 1, 5, tzinfo=timezone.utc)
    assert parse_date("Tue, 01 Dec 2026 10:00:00 +0700") == datetime(2026, 12, 1, 3, tzinfo=timezone.utc)
    # No offset: assume WIB.
    assert parse_date("2026-12-01 07:00:00") == datetime(2026, 12, 1, 0, tzinfo=timezone.utc)
    assert parse_date("bukan tanggal") is None
    assert parse_date(None) is None


def test_parse_sitemap_prefers_publication_date():
    children, entries = parse_sitemap(NEWS_SITEMAP)
    assert children == []
    assert entries[0] == ("https://ex.co.id/read/2026/12/01/120000/berita-baru-tentang-sesuatu",
                          "2026-12-01T12:00:00+07:00", "Berita baru")


def test_parse_sitemap_index_unquotes_children():
    children, entries = parse_sitemap(INDEX)
    assert entries == []
    assert children[2] == "https://ex.co.id/sitemap news-2.xml"


def test_looks_like_article():
    assert looks_like_article("https://www.ex.co.id/read/2026/12/01/berita-panjang-sekali", "ex.co.id")
    assert looks_like_article(
        "https://kumparan.com/kumparannews/jadwal-krl-berubah-penumpang-menumpuk-28gNio9asT7", "kumparan.com")
    assert not looks_like_article("https://ex.co.id/tag/politik", "ex.co.id")
    assert not looks_like_article("https://other.com/read/2026/12/01/berita-panjang-sekali", "ex.co.id")


async def test_sitemap_index_expansion_and_since(router):
    r = router({
        "https://ex.co.id/sitemap.xml": (200, INDEX),
        "https://ex.co.id/sitemap-news.xml": (200, NEWS_SITEMAP),
    })
    src = Source("ex", "Ex", "ex.co.id", "sitemap", ("https://ex.co.id/sitemap.xml",),
                 child_pattern=r"sitemap-news\.xml", max_children=1)
    async with PoliteClient(delay=0, transport=r.transport()) as client:
        found = await discover(client, src, SINCE)
    assert [c.url for c in found] == ["https://ex.co.id/read/2026/12/01/120000/berita-baru-tentang-sesuatu"]
    assert "https://ex.co.id/sitemap-image.xml" not in r.requests


async def test_rss_dedup_and_undated_kept(router):
    r = router({"https://ex.co.id/rss": (200, RSS)})
    src = Source("ex", "Ex", "ex.co.id", "rss", ("https://ex.co.id/rss",))
    async with PoliteClient(delay=0, transport=r.transport()) as client:
        found = await discover(client, src, SINCE)
    assert [c.title for c in found] == ["Satu", "Tanpa tanggal"]
