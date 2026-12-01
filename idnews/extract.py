"""Turn an article page into clean text plus metadata."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import urlparse

import trafilatura

from .discover import Candidate, parse_date
from .sources import Source

MIN_CHARS = 200  # shorter than this is almost always a video page or a teaser


def _tags(value) -> list[str]:
    # trafilatura returns tags as a list or a comma-separated string depending on version.
    items = value if isinstance(value, list) else (value or "").split(",")
    return [t.strip() for t in items if t and t.strip()]


# Path segments that are URL plumbing rather than a newsroom section.
NOT_A_SECTION = {"read", "berita", "news", "amp", "artikel", "detail", "post", "index"}
SECTION_RE = re.compile(r"^[a-z][a-z-]{2,30}$")


def category_from_url(url: str) -> str | None:
    """Newsroom section from the URL: /nasional/..., bola.okezone.com, etc.

    Most Indonesian sites put the section in the path or the subdomain, which
    is more consistent across sites than the page's own metadata.
    """
    p = urlparse(url)
    segments = [s.lower() for s in p.path.strip("/").split("/")[:-1]]
    for seg in segments:
        if seg not in NOT_A_SECTION and SECTION_RE.match(seg):
            return seg
    sub = p.netloc.lower().split(".")[0]
    if p.netloc.count(".") >= 2 and sub not in ("www", "m", "amp") and sub not in NOT_A_SECTION:
        return sub
    return "news" if "news" in segments or sub == "news" else None


def extract_article(html: str, candidate: Candidate, source: Source, final_url: str) -> dict | None:
    """Extract an article record, or None when the page holds no real article text."""
    doc = trafilatura.bare_extraction(
        html, url=final_url, with_metadata=True, include_comments=False, include_tables=False,
    )
    if doc is None:
        return None
    data = doc.as_dict() if hasattr(doc, "as_dict") else dict(doc)
    text = source.strip(data.get("text") or "")
    if len(text) < MIN_CHARS:
        return None

    # Feed/sitemap timestamps are exact; trafilatura often finds only a date (no time).
    published = candidate.published or parse_date(data.get("date"))

    return {
        "url": candidate.url,
        "canonical_url": data.get("url") or final_url,
        "source": source.key,
        "outlet": source.name,
        "title": data.get("title") or candidate.title,
        "author": data.get("author"),
        "published": published.isoformat() if published else None,
        "description": data.get("description"),
        "category": category_from_url(candidate.url) or (_tags(data.get("categories")) or [None])[0],
        "tags": _tags(data.get("tags")),
        "image": data.get("image"),
        "text": text,
        "chars": len(text),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
