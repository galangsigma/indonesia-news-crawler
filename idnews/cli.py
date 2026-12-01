"""Command-line entry point: `python -m idnews <command>` or `idnews <command>`."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from .crawl import CrawlConfig, run
from .logging_setup import setup_logging
from .report import Topic, build_report, default_window, load_articles, render_markdown
from .sources import SOURCES, select

COMMANDS = ("crawl", "report", "sources")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="idnews",
        description="Crawl Indonesian online news and report on topics across outlets.",
    )
    sub = p.add_subparsers(dest="command", required=True)

    c = sub.add_parser("crawl", help="fetch new articles (robots.txt-respecting, rate-limited)")
    c.add_argument("--sources", help="comma-separated source keys (default: all)")
    c.add_argument("--hours", type=float, default=24.0, help="look back this many hours (default 24)")
    c.add_argument("--per-source", type=int, default=50, help="max new articles per source per run")
    c.add_argument("--delay", type=float, default=2.0, help="min seconds between requests to one host")
    c.add_argument("--data-dir", type=Path, default=Path("data"), help="output + state directory")
    c.add_argument("--log-level", default="INFO")

    r = sub.add_parser("report", help="media-monitoring report for one or more topics")
    r.add_argument("--topic", action="append", required=True, metavar="SPEC",
                   help='topic to track, e.g. "OJK" or "OJK=OJK|Otoritas Jasa Keuangan"; repeat to compare')
    r.add_argument("--days", type=float, default=1.0, help="report on the last N days (default 1)")
    r.add_argument("--data-dir", type=Path, default=Path("data"), help="where crawled articles are")
    r.add_argument("--output", type=Path,
                   help="Markdown file to write (default data/reports/report-<time>.md); "
                        "a .json with the same name is written next to it")
    r.add_argument("--no-snippets", action="store_true",
                   help="leave article excerpts out (for reports you share or publish)")

    sub.add_parser("sources", help="list known sources")
    return p


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    # `idnews --hours 6` (no command) keeps working as a crawl.
    if not argv or (argv[0] not in COMMANDS and argv[0] not in ("-h", "--help")):
        argv = ["crawl", *argv]
    args = build_parser().parse_args(argv)
    {"crawl": cmd_crawl, "report": cmd_report, "sources": cmd_sources}[args.command](args)


def cmd_sources(args) -> None:
    for s in SOURCES.values():
        print(f"{s.key:15} {s.kind:8} {s.domain:22} {s.name}")


def cmd_crawl(args) -> None:
    setup_logging(args.log_level)
    try:
        sources = select(args.sources.split(",") if args.sources else None)
    except KeyError as exc:
        sys.exit(f"error: {exc.args[0]} (see `idnews sources`)")

    cfg = CrawlConfig(data_dir=args.data_dir, hours=args.hours, per_source=args.per_source,
                      delay=args.delay)
    started = time.monotonic()
    reports = asyncio.run(run(sources, cfg))
    summary = {"elapsed_s": round(time.monotonic() - started, 1), "sources": reports}
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def cmd_report(args) -> None:
    try:
        topics = [Topic.parse(spec) for spec in args.topic]
    except ValueError as exc:
        sys.exit(f"error: {exc}")
    window = default_window(args.days)
    articles = load_articles(args.data_dir, *window)
    if not articles:
        sys.exit(f"error: no articles in {args.data_dir} for the last {args.days:g} day(s); "
                 "run `idnews crawl` first")

    reports = [build_report(articles, t) for t in topics]
    output = args.output or (args.data_dir / "reports" / f"report-{datetime.now():%Y%m%d-%H%M}.md")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_markdown(reports, window, snippets=not args.no_snippets), encoding="utf-8")
    if args.no_snippets:
        for r in reports:
            for m in r["articles"]:
                m.pop("snippet")
    output.with_suffix(".json").write_text(
        json.dumps({"from": window[0].isoformat(), "to": window[1].isoformat(), "topics": reports},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    for r in reports:
        covering = f"{r['outlets_covering']}/{r['outlets_scanned']}"
        print(f"{r['topic']}: {r['matches']} articles, {covering} outlets")
    print(f"report: {output}")
