"""Command-line entry point: `python -m idnews` or `idnews`."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

from .crawl import CrawlConfig, run
from .logging_setup import setup_logging
from .sources import SOURCES, select


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="idnews",
        description="Polite crawler for Indonesian online news (robots.txt-respecting, rate-limited).",
    )
    p.add_argument("--sources", help="comma-separated source keys (default: all)")
    p.add_argument("--hours", type=float, default=24.0, help="look back this many hours (default 24)")
    p.add_argument("--per-source", type=int, default=50, help="max new articles per source per run")
    p.add_argument("--delay", type=float, default=2.0, help="min seconds between requests to one host")
    p.add_argument("--data-dir", type=Path, default=Path("data"), help="output + state directory")
    p.add_argument("--list", action="store_true", help="list known sources and exit")
    p.add_argument("--log-level", default="INFO")
    return p


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    if args.list:
        for s in SOURCES.values():
            print(f"{s.key:15} {s.kind:8} {s.domain:22} {s.name}")
        return

    setup_logging(args.log_level)
    try:
        sources = select(args.sources.split(",") if args.sources else None)
    except KeyError as exc:
        sys.exit(f"error: {exc.args[0]} (see --list)")

    cfg = CrawlConfig(data_dir=args.data_dir, hours=args.hours, per_source=args.per_source,
                      delay=args.delay)
    started = time.monotonic()
    reports = asyncio.run(run(sources, cfg))
    summary = {"elapsed_s": round(time.monotonic() - started, 1), "sources": reports}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
