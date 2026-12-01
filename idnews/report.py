"""Keyword monitoring report over crawled articles.

Answers the media-monitoring questions: how often was a topic covered, by
which outlets, on which days, who reported it first, and in which articles.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .discover import WIB

SNIPPET_RADIUS = 90


@dataclass(frozen=True)
class Topic:
    name: str
    terms: tuple[str, ...]

    @classmethod
    def parse(cls, spec: str) -> Topic:
        """`OJK` or `OJK=OJK|Otoritas Jasa Keuangan` (name = term|alias|...)."""
        name, _, terms = spec.partition("=")
        terms = terms or name
        parts = tuple(t.strip() for t in terms.split("|") if t.strip())
        if not name.strip() or not parts:
            raise ValueError(f"empty topic: {spec!r}")
        return cls(name.strip(), parts)

    @property
    def pattern(self) -> re.Pattern:
        # Whole-word, case-insensitive; longest alias first so it wins the match.
        alts = sorted((re.escape(t) for t in self.terms), key=len, reverse=True)
        return re.compile(r"(?<!\w)(?:" + "|".join(alts) + r")(?!\w)", re.IGNORECASE)


def load_articles(data_dir: Path, since: datetime | None = None, until: datetime | None = None) -> list[dict]:
    """Articles from data/articles-*.jsonl published in [since, until), one per canonical URL."""
    seen: set[str] = set()
    out = []
    for path in sorted(Path(data_dir).glob("articles-*.jsonl")):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    art = json.loads(line)
                except json.JSONDecodeError:
                    continue  # a line cut off by an interrupted run
                key = art.get("canonical_url") or art["url"]
                when = _when(art)
                if key in seen or when is None:
                    continue
                if (since and when < since) or (until and when >= until):
                    continue
                seen.add(key)
                out.append(art)
    return out


def _when(article: dict) -> datetime | None:
    value = article.get("published") or article.get("fetched_at")
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None


def _snippet(text: str, match: re.Match) -> str:
    start = max(match.start() - SNIPPET_RADIUS, 0)
    end = min(match.end() + SNIPPET_RADIUS, len(text))
    snippet = " ".join(text[start:end].split())
    return ("…" if start else "") + snippet + ("…" if end < len(text) else "")


def match_article(article: dict, topic: Topic) -> dict | None:
    pattern = topic.pattern
    title = article.get("title") or ""
    text = article.get("text") or ""
    in_title = bool(pattern.search(title))
    hits = list(pattern.finditer(text))
    if not in_title and not hits:
        return None
    when = _when(article)
    return {
        "title": title,
        "outlet": article.get("outlet") or article.get("source"),
        "category": article.get("category"),
        "published": when.isoformat() if when else None,
        "url": article.get("canonical_url") or article["url"],
        "in_title": in_title,
        "mentions": len(hits) + in_title,
        "snippet": _snippet(text, hits[0]) if hits else title,
    }


def build_report(articles: list[dict], topic: Topic) -> dict:
    matches = [m for a in articles if (m := match_article(a, topic))]
    matches.sort(key=lambda m: m["published"] or "", reverse=True)
    outlets_total = len({a.get("source") for a in articles})
    by_outlet = Counter(m["outlet"] for m in matches)
    by_day = Counter(_wib_day(m["published"]) for m in matches if m["published"])
    by_category = Counter(m["category"] or "-" for m in matches)
    first = min((m for m in matches if m["published"]), key=lambda m: m["published"], default=None)
    return {
        "topic": topic.name,
        "terms": list(topic.terms),
        "articles_scanned": len(articles),
        "outlets_scanned": outlets_total,
        "matches": len(matches),
        "in_title": sum(m["in_title"] for m in matches),
        "outlets_covering": len(by_outlet),
        "by_outlet": by_outlet.most_common(),
        "by_day": sorted(by_day.items()),
        "by_category": by_category.most_common(),
        "first_reported": first,
        "articles": matches,
    }


def _wib_day(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(WIB).strftime("%Y-%m-%d")


def _wib(iso: str | None) -> str:
    if not iso:
        return "-"
    return datetime.fromisoformat(iso).astimezone(WIB).strftime("%d %b %Y %H:%M WIB")


def _bar(n: int, top: int, width: int = 20) -> str:
    return "█" * max(1, round(width * n / top)) if top else ""


def _md_cell(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ")


def render_markdown(reports: list[dict], window: tuple[datetime, datetime], snippets: bool = True) -> str:
    since, until = window
    lines = [
        "# Media monitoring report",
        "",
        f"Period: {_wib(since.isoformat())} to {_wib(until.isoformat())}  ",
        f"Scanned: {reports[0]['articles_scanned']} articles from {reports[0]['outlets_scanned']} outlets"
        if reports else "",
        "",
    ]
    if len(reports) > 1:
        lines += ["## Comparison", "", "| Topic | Articles | In headline | Outlets |", "|---|--:|--:|--:|"]
        for r in reports:
            lines.append(f"| {_md_cell(r['topic'])} | {r['matches']} | {r['in_title']} | "
                         f"{r['outlets_covering']}/{r['outlets_scanned']} |")
        lines.append("")

    for r in reports:
        lines += [f"## {r['topic']}", "", f"Terms: {', '.join(f'`{t}`' for t in r['terms'])}", ""]
        if not r["matches"]:
            lines += ["No articles matched in this period.", ""]
            continue
        lines += [
            f"- **{r['matches']} articles** mention it ({r['in_title']} in the headline)",
            f"- Covered by **{r['outlets_covering']} of {r['outlets_scanned']} outlets**",
        ]
        first = r["first_reported"]
        if first:
            lines.append(f"- Earliest article in this period: **{first['outlet']}** at "
                         f"{_wib(first['published'])}, [{_md_cell(first['title'])}]({first['url']})")
        lines.append("")

        top = r["by_outlet"][0][1]
        lines += ["### By outlet", "", "| Outlet | Articles | |", "|---|--:|---|"]
        lines += [f"| {_md_cell(o)} | {n} | {_bar(n, top)} |" for o, n in r["by_outlet"]]
        lines.append("")

        if len(r["by_day"]) > 1:
            top = max(n for _, n in r["by_day"])
            lines += ["### By day (WIB)", "", "| Day | Articles | |", "|---|--:|---|"]
            lines += [f"| {d} | {n} | {_bar(n, top)} |" for d, n in r["by_day"]]
            lines.append("")

        lines += ["### Articles", ""]
        for m in r["articles"]:
            lines += [
                f"- **[{_md_cell(m['title'])}]({m['url']})**  ",
                f"  {m['outlet']} · {_wib(m['published'])}"
                + (f" · {m['category']}" if m["category"] else "") + "  ",
            ]
            if snippets:
                lines.append(f"  > {_md_cell(m['snippet'])}")
        lines.append("")
    return "\n".join(lines)


def default_window(days: float, now: datetime | None = None) -> tuple[datetime, datetime]:
    until = now or datetime.now(timezone.utc)
    return until - timedelta(days=days), until
