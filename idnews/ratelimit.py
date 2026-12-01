"""Per-host request pacing."""

from __future__ import annotations

import asyncio
import time


class RateLimiter:
    """Hand out request slots at least `interval` seconds apart.

    One limiter per host, shared by everything that talks to that host.
    `penalize()` pushes the next slot back, so a 429/503 slows the whole
    host down instead of each caller retrying on its own.
    """

    def __init__(self, interval: float):
        self.interval = interval
        self._next_slot = 0.0

    async def wait(self) -> None:
        # No await between reading and updating _next_slot, so this is atomic
        # under asyncio's single-threaded scheduling.
        now = time.monotonic()
        slot = max(now, self._next_slot)
        self._next_slot = slot + self.interval
        if slot > now:
            await asyncio.sleep(slot - now)

    def penalize(self, seconds: float) -> None:
        self._next_slot = max(self._next_slot, time.monotonic() + seconds)
