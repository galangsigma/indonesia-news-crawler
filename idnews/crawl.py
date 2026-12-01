"""Run one crawl across the selected sources."""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from .discover import discover
from .extract import extract_article
from .http import Blocked, Disallowed, PoliteClient
from .logging_setup import log
from .sources import Source
from .store import Store


@dataclass
class CrawlConfig:
    data_dir: Path = Path("data")
    hours: float = 24.0          # only articles published in the last N hours
    per_source: int = 50         # max new articles fetched per source per run
    delay: float = 2.0           # min seconds between requests to one host
    parallel_sources: int = 8


@dataclass
class SourceReport:
    source: str
    discovered: int = 0
    new: int = 0
    statuses: Counter = field(default_factory=Counter)
    stopped: str | None = None

    def as_dict(self) -> dict:
        return {"source": self.source, "discovered": self.discovered, "new": self.new,
                **dict(self.statuses), **({"stopped": self.stopped} if self.stopped else {})}


async def crawl_source(client: PoliteClient, store: Store, source: Source, cfg: CrawlConfig) -> SourceReport:
    report = SourceReport(source.key)
    since = datetime.now(timezone.utc) - timedelta(hours=cfg.hours)
    try:
        candidates = await discover(client, source, since)
        report.discovered = len(candidates)
        todo = [c for c in candidates if store.is_new(c.url)][: cfg.per_source]
        report.new = len(todo)
        for cand in todo:
            status = await _fetch_one(client, store, source, cand)
            report.statuses[status] += 1
            if status == "blocked":
                report.stopped = "blocked"
                break
    except Blocked as exc:
        report.stopped = "blocked"
        log.warning("%s refuses automated access (%s); skipping source", source.key, exc,
                    extra={"source": source.key})
    except Disallowed as exc:
        report.stopped = "robots"
        log.warning("robots.txt disallows %s; skipping source", exc, extra={"source": source.key})
    except httpx.HTTPError as exc:
        report.stopped = "error"
        log.error("%s failed: %s", source.key, exc, extra={"source": source.key})
    return report


async def _fetch_one(client: PoliteClient, store: Store, source: Source, cand) -> str:
    try:
        resp = await client.get(cand.url)
    except Disallowed:
        status = "disallowed"
    except Blocked:
        status = "blocked"
    except httpx.HTTPError as exc:
        log.warning("fetch failed %s: %s", cand.url, exc, extra={"source": source.key})
        status = "error"
    else:
        if resp.status_code != 200:
            status = "error" if resp.status_code >= 500 else "gone"
        else:
            article = extract_article(resp.text, cand, source, str(resp.url))
            if article:
                store.write("articles", article)
                status = "ok"
            else:
                status = "empty"
    store.mark(cand.url, source.key, status)
    return status


async def run(sources: list[Source], cfg: CrawlConfig, transport=None) -> list[dict]:
    store = Store(cfg.data_dir)
    sem = asyncio.Semaphore(cfg.parallel_sources)

    async def guarded(src: Source) -> SourceReport:
        async with sem:
            report = await crawl_source(client, store, src, cfg)
            log.info("done %s: %s", src.key, report.as_dict(), extra={"source": src.key})
            return report

    try:
        async with PoliteClient(cfg.delay, transport=transport) as client:
            reports = await asyncio.gather(*(guarded(s) for s in sources))
    finally:
        store.close()
    return [r.as_dict() for r in reports]
