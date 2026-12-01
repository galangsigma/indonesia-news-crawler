"""Find new article URLs from RSS feeds and news sitemaps."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import unquote, urlparse

import feedparser

from .http import PoliteClient
from .logging_setup import log
from .sources import Source

WIB = timezone(timedelta(hours=7))


@dataclass
class Candidate:
    url: str
    source: str
    title: str | None = None
    published: datetime | None = None


def parse_date(value: str | None) -> datetime | None:
    """Parse ISO 8601 (sitemaps) or RFC 822 (RSS) dates into aware UTC datetimes."""
    if not value:
        return None
    value = value.strip()
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            dt = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
    if dt.tzinfo is None:
        # Indonesian sites that omit the offset publish in WIB (UTC+7).
        dt = dt.replace(tzinfo=WIB)
    return dt.astimezone(timezone.utc)


def looks_like_article(url: str, domain: str) -> bool:
    """Cheap filter that drops section fronts, tag pages and the like."""
    p = urlparse(url)
    if not p.netloc.endswith(domain):
        return False
    path = p.path.strip("/")
    if len(path) <= 25:
        return False
    # Date-style paths, numeric IDs, or a long hyphenated slug (e.g. kumparan).
    slug = path.rsplit("/", 1)[-1]
    return path.count("/") >= 2 or bool(re.search(r"\d{5,}", path)) or slug.count("-") >= 4


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_sitemap(xml_text: str) -> tuple[list[str], list[tuple[str, str | None, str | None]]]:
    """Return (child sitemap URLs, [(url, date, title)]) from a sitemap or index.

    Namespaces are ignored so plain sitemaps and Google News sitemaps both work.
    """
    root = ET.fromstring(xml_text.lstrip().encode("utf-8"))
    children, entries = [], []
    kind = _local(root.tag)
    for node in root:
        loc = date = title = None
        for el in node.iter():
            name = _local(el.tag)
            text = (el.text or "").strip()
            if name == "loc" and loc is None:
                loc = unquote(text).strip()
            elif name in ("publication_date", "lastmod") and text:
                # Prefer news:publication_date over lastmod.
                if date is None or name == "publication_date":
                    date = text
            elif name == "title" and text:
                title = text
        if not loc:
            continue
        if kind == "sitemapindex":
            children.append(loc)
        else:
            entries.append((loc, date, title))
    return children, entries


async def _from_sitemap(client: PoliteClient, source: Source) -> list[Candidate]:
    queue = list(source.urls)
    out: list[Candidate] = []
    expanded = 0
    while queue:
        url = queue.pop(0)
        resp = await client.get(url)
        if resp.status_code != 200:
            log.warning("sitemap %s -> %s", url, resp.status_code, extra={"source": source.key})
            continue
        try:
            children, entries = parse_sitemap(resp.text)
        except ET.ParseError as exc:
            log.warning("bad sitemap XML at %s: %s", url, exc, extra={"source": source.key})
            continue
        if children:
            if source.child_pattern:
                children = [c for c in children if re.search(source.child_pattern, c)]
            room = max(source.max_children - expanded, 0)
            queue.extend(children[:room])
            expanded += min(len(children), room)
        for loc, date, title in entries:
            out.append(Candidate(loc, source.key, title, parse_date(date)))
    return out


async def _from_rss(client: PoliteClient, source: Source) -> list[Candidate]:
    out: list[Candidate] = []
    for url in source.urls:
        resp = await client.get(url)
        if resp.status_code != 200:
            log.warning("feed %s -> %s", url, resp.status_code, extra={"source": source.key})
            continue
        feed = feedparser.parse(resp.content)
        for entry in feed.entries:
            link = (entry.get("link") or "").strip()
            if link:
                date = entry.get("published") or entry.get("updated")
                out.append(Candidate(link, source.key, entry.get("title"), parse_date(date)))
    return out


async def discover(client: PoliteClient, source: Source, since: datetime | None = None) -> list[Candidate]:
    """Article candidates for one source, newest first, deduplicated.

    Entries without a date are kept: dropping them would silently lose
    articles, and the seen-URL store stops them being fetched twice.
    """
    if source.kind == "rss":
        found = await _from_rss(client, source)
    elif source.kind == "sitemap":
        found = await _from_sitemap(client, source)
    else:
        raise ValueError(f"{source.key} is a {source.kind} source, not crawlable")

    seen: set[str] = set()
    result = []
    for c in found:
        if c.url in seen or not looks_like_article(c.url, source.domain):
            continue
        if since and c.published and c.published < since:
            continue
        seen.add(c.url)
        result.append(c)
    floor = datetime.min.replace(tzinfo=timezone.utc)
    result.sort(key=lambda c: c.published or floor, reverse=True)
    return result
