# indonesia-news-crawler

[![CI](https://github.com/galangsigma/indonesia-news-crawler/actions/workflows/ci.yml/badge.svg)](https://github.com/galangsigma/indonesia-news-crawler/actions/workflows/ci.yml)

A polite crawler that collects full-text articles from **25 Indonesian online news outlets**
into clean, structured JSONL: ready for media monitoring, topic and sentiment analysis, or
building an Indonesian-language NLP corpus.

## How it works

1. **Find new articles.** For each outlet the crawler reads its RSS feed or Google News
   sitemap, the lists sites publish for search engines, and keeps the articles published
   within the last `--hours` (default 24).
2. **Skip what it already has.** A SQLite state file remembers every URL handled in earlier
   runs, so only new articles are fetched.
3. **Fetch and extract.** Each article page is downloaded and its main text and metadata are
   extracted with [trafilatura](https://trafilatura.readthedocs.io/), then cleaned with small
   per-outlet rules (e.g. removing "Baca juga:" links).
4. **Save.** Every article becomes one line of JSON in `data/articles-YYYY-MM-DD.jsonl`.

All outlets are crawled concurrently in a single command.

### What one run collects

A run collects the **recent articles each outlet lists in its feed or sitemap**, not every
article the outlet has ever published. Feeds only show the latest items, typically 30 to
200 depending on the outlet. Some feeds cover one or two sections only (for example national
and economy news). For high-volume outlets such as detikcom, one run a day misses articles
that dropped off the feed. Run it every one or two hours (e.g. with cron or Task Scheduler)
to get close to the full day. Repeated runs never fetch the same article twice.

## Responsible crawling

The crawler is deliberately well-behaved, and that is a design goal, not an afterthought:

- Checks **robots.txt** before every request (RFC 9309) and honours `Crawl-delay`.
- Sends an **honest User-Agent** (`idnews-crawler/<version> (+https://github.com/galangsigma)`).
- **Rate-limits per host** (2 s between requests by default). A 429/503 backs off the whole host.
- A **403 or bot-challenge page stops that source**. It is never retried or worked around:
  no browser impersonation, no proxies, no CAPTCHA solving.

Because of this, six outlets that block automated clients are listed but **not crawled**:
Tempo, Tribunnews, Tirto, Bisnis.com, Media Indonesia and VOI. (Google News RSS was evaluated
as a metadata-only fallback, but its robots.txt disallows `/rss/search`, so it is not used.)

## Outlets

| Discovery | Outlets |
|---|---|
| RSS (13) | ANTARA, CNN Indonesia, CNBC Indonesia, detikcom, Republika, Okezone, kumparan, Liputan6, SINDOnews, JPNN, VIVA, iNews, Medcom |
| News sitemap (12) | Kompas.com, Suara.com, Katadata, Merdeka.com, IDN Times, BeritaSatu, Jawa Pos, tvOnenews, RRI, Investor.id, Kontan, Kompas TV |
| Not crawled (6) | Tempo, Tribunnews, Tirto, Bisnis.com, Media Indonesia, VOI (block automated access) |

`python -m idnews --list` prints the full registry. Adding an outlet is one entry in
[`idnews/sources.py`](idnews/sources.py).

## Install

Requires Python 3.10+.

```bash
git clone https://github.com/galangsigma/indonesia-news-crawler
cd indonesia-news-crawler
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e .
```

## Usage

```bash
# Everything published in the last 24 hours, up to 50 new articles per outlet
python -m idnews

# Selected outlets, last 6 hours
python -m idnews --sources kompas,detik,antara --hours 6

# Quick smoke test: 2 articles per outlet
python -m idnews --per-source 2
```

| Option | Default | Meaning |
|---|---|---|
| `--sources` | all | Comma-separated source keys (see `--list`) |
| `--hours` | 24 | Only articles published within this many hours |
| `--per-source` | 50 | Max new articles fetched per outlet per run |
| `--delay` | 2.0 | Min seconds between requests to the same host |
| `--data-dir` | `data` | Where output and crawl state are written |
| `--log-level` | INFO | Logs go to stderr as one JSON object per line |

At the end of a run a summary is printed to stdout:

```json
{"elapsed_s": 26.9, "sources": [{"source": "antara", "discovered": 50, "new": 2, "ok": 2}, ...]}
```

`discovered` = candidates in the feed/sitemap window, `new` = not seen in earlier runs, then
one count per outcome (`ok`, `empty` for pages with no article text, `error`, `disallowed`, ...).
A `stopped` field says why an outlet was skipped (`blocked`, `robots`, `error`).

## Output

Articles are appended to `data/articles-YYYY-MM-DD.jsonl`, one JSON object per line
(text shortened here):

```json
{
  "url": "https://www.antaranews.com/berita/5892267/terpuruk-di-zona-degradasi-mu-berpisah-dengan-jason-wilcox",
  "canonical_url": "https://www.antaranews.com/berita/5892267/terpuruk-di-zona-degradasi-mu-berpisah-dengan-jason-wilcox",
  "source": "antara",
  "outlet": "ANTARA News",
  "title": "Terpuruk di zona degradasi, MU berpisah dengan Jason Wilcox",
  "author": "Antaranews Com; Aldi Sultan",
  "published": "2026-12-01T18:43:52+00:00",
  "description": "Klub Liga Inggris Manchester United (MU) resmi berpisah dengan direktur sepak bola ...",
  "category": "Indonesia",
  "tags": ["Manchester United", "Liga Inggris"],
  "image": "https://cdn.antaranews.com/cache/1200x800/2025/09/02/Senne.jpg",
  "text": "Jakarta (ANTARA) - Klub Liga Inggris Manchester United (MU) resmi berpisah dengan direktur…",
  "chars": 2741,
  "fetched_at": "2026-12-01T18:53:56+00:00"
}
```

- `published` is UTC, taken from the feed/sitemap when available (exact to the second).
  Timestamps without an offset are read as WIB (UTC+7).
- `category` comes from the URL section (`/nasional/`, `bola.okezone.com`) and falls back to
  the page's own metadata.
- Writes are flushed line by line, so an interrupted run loses at most one article.

## Results

Live trial on 2 December 2026 with `--per-source 2`: **all 25 outlets returned full text**,
50 articles in **27 seconds**. Typical article length is 1,000–8,000 characters.

## Project layout

```
idnews/
  http.py        PoliteClient: robots.txt, per-host rate limiting, block detection
  ratelimit.py   Per-host request slots with shared back-off
  discover.py    RSS + sitemap (and sitemap index) parsing, date handling
  extract.py     trafilatura extraction, category from URL, cleanup
  sources.py     Outlet registry and per-site cleanup rules
  store.py       SQLite seen-URL state + JSONL writer
  crawl.py       Runs all outlets concurrently, one report per outlet
  cli.py         Command-line interface
tests/           pytest suite against a mocked HTTP transport (no network)
```

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

CI runs ruff and the test suite on Python 3.10 and 3.12.

## Copyright and data use

News articles are copyrighted by their publishers. This repository contains **code only**:
crawled data goes to `data/`, which is gitignored and never published. Use the full text for
local processing and research (search, statistics, NLP); publish metadata, links and your
own analysis rather than the articles themselves. Many outlets also opt out of AI training
in their robots.txt. Check the terms of each outlet before any other use.

## Known limitations

- `author` sometimes includes the publisher name (`"Kompas Cyber Media; ..."`) because that
  is what the site's metadata says.
- Section names are each outlet's own (`ekonomi` vs `business`), not a shared taxonomy.
- Sitemaps and feeds only cover recent articles, so this collects news going forward, not
  historical archives.
