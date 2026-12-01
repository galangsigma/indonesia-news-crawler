"""Registry of the news sites the crawler knows about.

Each source says where new article URLs come from (an RSS feed or a news
sitemap) and how to tidy the extracted text. Sources whose sites refuse
automated access (403 / bot challenge) are listed as `blocked` so the coverage
gap is documented; the crawler never contacts them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    domain: str
    kind: str  # "rss", "sitemap" or "blocked"
    urls: tuple[str, ...] = ()
    # For sitemap indexes: only children whose URL matches this are expanded.
    child_pattern: str | None = None
    max_children: int = 4
    # Boilerplate lines/fragments to remove from the extracted text.
    strip_patterns: tuple[str, ...] = field(default=())

    def strip(self, text: str) -> str:
        for pattern in self.strip_patterns:
            text = re.sub(pattern, "", text, flags=re.MULTILINE | re.IGNORECASE)
        text = "\n".join(line.rstrip() for line in text.splitlines())
        return re.sub(r"\n{3,}", "\n\n", text).strip()


# Phrases that many Indonesian sites splice into the body as "read also" links.
COMMON_STRIP = (
    r"^\s*(baca juga|baca selengkapnya|simak juga|lihat juga|artikel terkait)\s*:.*$",
)


def _s(*args, **kwargs) -> Source:
    kwargs.setdefault("strip_patterns", ())
    kwargs["strip_patterns"] = COMMON_STRIP + tuple(kwargs["strip_patterns"])
    return Source(*args, **kwargs)


SOURCES: dict[str, Source] = {s.key: s for s in [
    # --- RSS feeds -----------------------------------------------------------
    _s("antara", "ANTARA News", "antaranews.com", "rss",
       ("https://www.antaranews.com/rss/terkini.xml",)),
    _s("cnnindonesia", "CNN Indonesia", "cnnindonesia.com", "rss",
       ("https://www.cnnindonesia.com/nasional/rss",
        "https://www.cnnindonesia.com/ekonomi/rss")),
    _s("cnbcindonesia", "CNBC Indonesia", "cnbcindonesia.com", "rss",
       ("https://www.cnbcindonesia.com/news/rss",)),
    _s("detik", "detikcom", "detik.com", "rss",
       ("https://news.detik.com/rss",)),
    _s("republika", "Republika", "republika.co.id", "rss",
       ("https://www.republika.co.id/rss",)),
    _s("okezone", "Okezone", "okezone.com", "rss",
       ("https://sindikasi.okezone.com/index.php/rss/0/RSS2.0",)),
    _s("kumparan", "kumparan", "kumparan.com", "rss",
       ("https://lapi.kumparan.com/v2.0/rss/",)),
    _s("liputan6", "Liputan6", "liputan6.com", "rss",
       ("https://feed.liputan6.com/rss/news",)),
    _s("sindonews", "SINDOnews", "sindonews.com", "rss",
       ("https://www.sindonews.com/feed",)),
    _s("jpnn", "JPNN", "jpnn.com", "rss",
       ("https://www.jpnn.com/index.php?mib=rss",)),
    _s("viva", "VIVA", "viva.co.id", "rss",
       ("https://www.viva.co.id/get/all",)),
    _s("inews", "iNews", "inews.id", "rss",
       ("https://www.inews.id/feed",)),
    _s("medcom", "Medcom", "medcom.id", "rss",
       ("https://www.medcom.id/feed",)),
    # --- News sitemaps -------------------------------------------------------
    _s("kompas", "Kompas.com", "kompas.com", "sitemap",
       ("https://www.kompas.com/sitemap.xml",), child_pattern=r"sitemap-news",
       strip_patterns=(r"^.*Baca berita tanpa iklan.*$", r"^.*Gabung Kompas\.com\+.*$",
                       r"^\s*Tumbuh bersama kekuatan mimpi perempuan Indonesia\s*$")),
    _s("suara", "Suara.com", "suara.com", "sitemap",
       ("https://www.suara.com/sitemap.xml",), child_pattern=r"/sitemap-news\.xml"),
    _s("katadata", "Katadata", "katadata.co.id", "sitemap",
       ("https://katadata.co.id/sitemap/berita/sitemap_news.xml",)),
    _s("merdeka", "Merdeka.com", "merdeka.com", "sitemap",
       ("https://www.merdeka.com/sitemap-news.xml",)),
    _s("idntimes", "IDN Times", "idntimes.com", "sitemap",
       ("https://www.idntimes.com/news/sitemap-news.xml",
        "https://www.idntimes.com/business/sitemap-news.xml")),
    _s("beritasatu", "BeritaSatu", "beritasatu.com", "sitemap",
       ("https://www.beritasatu.com/sitemap/nasional/news.xml",
        "https://www.beritasatu.com/sitemap/ekonomi/news.xml")),
    _s("jawapos", "Jawa Pos", "jawapos.com", "sitemap",
       ("https://www.jawapos.com/sitemap.xml",), child_pattern=r"sitemap-news"),
    _s("tvonenews", "tvOnenews", "tvonenews.com", "sitemap",
       ("https://www.tvonenews.com/sitemap/news/news-sitemap.xml",)),
    _s("rri", "RRI", "rri.co.id", "sitemap",
       ("https://rri.co.id/nasional/sitemap_news.xml",)),
    _s("investor", "Investor.id", "investor.id", "sitemap",
       ("https://investor.id/sitemap_news.xml",)),
    _s("kontan", "Kontan", "kontan.co.id", "sitemap",
       ("https://nasional.kontan.co.id/news/sitemap.xml",
        "https://keuangan.kontan.co.id/news/sitemap.xml"),
       strip_patterns=(r"^\s*(Reporter|Editor)\s*:.*$",)),
    _s("kompastv", "Kompas TV", "kompas.tv", "sitemap",
       ("https://www.kompas.tv/sitemap/news/sitemap.xml",)),
    # --- Not crawled: 403 / bot challenge for automated clients ---------------
    _s("tempo", "Tempo", "tempo.co", "blocked"),
    _s("tribunnews", "Tribunnews", "tribunnews.com", "blocked"),
    _s("tirto", "Tirto", "tirto.id", "blocked"),
    _s("bisnis", "Bisnis.com", "bisnis.com", "blocked"),
    _s("mediaindonesia", "Media Indonesia", "mediaindonesia.com", "blocked"),
    _s("voi", "VOI", "voi.id", "blocked"),
]}


def select(keys: list[str] | None = None) -> list[Source]:
    """Crawlable sources, all of them or the ones named in `keys`."""
    if keys:
        unknown = [k for k in keys if k not in SOURCES]
        if unknown:
            raise KeyError(f"unknown source(s): {', '.join(unknown)}")
        chosen = [SOURCES[k] for k in keys]
    else:
        chosen = list(SOURCES.values())
    blocked = [s.key for s in chosen if s.kind == "blocked"]
    if keys and blocked:
        raise KeyError(f"not crawlable (site blocks automated access): {', '.join(blocked)}")
    return [s for s in chosen if s.kind != "blocked"]
