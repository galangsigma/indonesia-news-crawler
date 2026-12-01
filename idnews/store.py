"""Crawl state (which URLs were already handled) and JSONL output."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS seen (
    url        TEXT PRIMARY KEY,
    source     TEXT NOT NULL,
    status     TEXT NOT NULL,   -- ok | empty | error | disallowed | blocked
    seen_at    TEXT NOT NULL
);
"""

# Statuses worth retrying on a later run; everything else is final.
RETRY_STATUSES = ("error", "blocked")


class Store:
    """SQLite record of handled URLs, so repeated runs only fetch new articles.

    Output records are appended to JSONL files and flushed one line at a time,
    so an interrupted run loses at most the article that was in flight.
    """

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.data_dir / "state.sqlite")
        self.db.executescript(SCHEMA)
        self._files: dict[str, object] = {}

    def close(self) -> None:
        for f in self._files.values():
            f.close()
        self.db.close()

    def is_new(self, url: str) -> bool:
        row = self.db.execute("SELECT status FROM seen WHERE url = ?", (url,)).fetchone()
        return row is None or row[0] in RETRY_STATUSES

    def mark(self, url: str, source: str, status: str) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO seen (url, source, status, seen_at) VALUES (?, ?, ?, ?)",
            (url, source, status, datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
        self.db.commit()

    def write(self, kind: str, record: dict) -> None:
        """Append `record` to data/<kind>-YYYY-MM-DD.jsonl (UTC date of the run)."""
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        name = f"{kind}-{day}.jsonl"
        if name not in self._files:
            self._files[name] = open(self.data_dir / name, "a", encoding="utf-8")
        f = self._files[name]
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
        f.flush()
