import json
from datetime import datetime, timedelta, timezone

import pytest
from conftest import article_html

from idnews.crawl import CrawlConfig, run
from idnews.sources import Source, select

NOW = datetime.now(timezone.utc)


def rss(*items):
    body = "".join(
        f"<item><title>{t}</title><link>{u}</link>"
        f"<pubDate>{(NOW - timedelta(hours=1)).strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate></item>"
        for t, u in items
    )
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>{body}</channel></rss>'


A1 = "https://ex.co.id/nasional/2026/12/01/berita-pertama-yang-cukup-panjang"
A2 = "https://ex.co.id/nasional/2026/12/01/berita-kedua-yang-cukup-panjang"

FULL = Source("ex", "Ex", "ex.co.id", "rss", ("https://ex.co.id/rss",),
              strip_patterns=(r"^\s*Baca juga:.*$",))


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


async def test_full_run_writes_articles_and_skips_seen(router, tmp_path):
    routes = {
        "https://ex.co.id/rss": (200, rss(("Pertama", A1), ("Kedua", A2))),
        A1: (200, article_html("Berita pertama", "<p>Baca juga: tautan lain</p>")),
        A2: (200, "<html><body><p>video saja</p></body></html>"),
    }
    r = router(routes)
    cfg = CrawlConfig(data_dir=tmp_path, delay=0)
    reports = await run([FULL], cfg, transport=r.transport())

    by_source = {rep["source"]: rep for rep in reports}
    assert by_source["ex"]["ok"] == 1 and by_source["ex"]["empty"] == 1

    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    articles = read_jsonl(tmp_path / f"articles-{day}.jsonl")
    assert len(articles) == 1
    assert articles[0]["title"] == "Berita pertama"
    assert "Baca juga" not in articles[0]["text"]
    assert articles[0]["chars"] > 200
    assert articles[0]["image"] == "https://img.ex.co.id/foto.jpg"
    assert articles[0]["category"] == "nasional"

    # Second run: nothing new is fetched.
    r2 = router(routes)
    reports = await run([FULL], cfg, transport=r2.transport())
    assert all(rep["new"] == 0 for rep in reports)
    assert A1 not in r2.requests and A2 not in r2.requests


async def test_blocked_source_stops_without_retry(router, tmp_path):
    r = router({
        "https://ex.co.id/rss": (200, rss(("Pertama", A1), ("Kedua", A2))),
        A1: (403, "Forbidden"),
    })
    reports = await run([FULL], CrawlConfig(data_dir=tmp_path, delay=0), transport=r.transport())
    assert reports[0]["stopped"] == "blocked"
    assert A2 not in r.requests


def test_blocked_sources_are_never_selected():
    keys = {s.key for s in select()}
    assert "tempo" not in keys and "kompas" in keys
    with pytest.raises(KeyError):
        select(["tempo"])
