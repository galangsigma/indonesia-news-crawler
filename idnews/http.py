"""A polite HTTP client: robots.txt, per-host pacing, and block detection."""

from __future__ import annotations

import asyncio
import re
import urllib.robotparser
from urllib.parse import urlparse

import httpx

from . import __version__
from .logging_setup import log, log_response
from .ratelimit import RateLimiter

AGENT_TOKEN = "idnews-crawler"
USER_AGENT = f"{AGENT_TOKEN}/{__version__} (+https://github.com/galangsigma)"

MAX_RETRIES = 3
RETRYABLE_STATUS = (429, 503)

# Bot-protection interstitials (Cloudflare and similar). Seeing one means the
# site does not want automated access, so the source is stopped, not retried.
CHALLENGE_RE = re.compile(
    r"(?i)(cf-chl|/cdn-cgi/challenge-platform|just a moment\.\.\.|attention required|"
    r"you have been blocked|verify you are human)"
)


class Blocked(Exception):
    """The site answered with a bot-protection page or a 403."""


class Disallowed(Exception):
    """robots.txt does not allow this URL for our user agent."""


class PoliteClient:
    """Async HTTP client that every crawler request goes through.

    - robots.txt is fetched once per host and checked before every request
      (RFC 9309: 4xx means no rules, 5xx/network errors mean disallow all).
    - Requests to one host are spaced at least `delay` seconds apart, or the
      site's Crawl-delay if that is longer.
    - 429/503 back off for the whole host; 403 or a challenge page raises
      Blocked and is never retried or worked around.
    """

    def __init__(self, delay: float = 2.0, transport: httpx.AsyncBaseTransport | None = None):
        self.delay = delay
        self._client = httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT, "Accept-Language": "id,en;q=0.8"},
            timeout=httpx.Timeout(25.0, connect=10.0),
            follow_redirects=True,
            transport=transport,
            event_hooks={"response": [log_response]},
        )
        self._limiters: dict[str, RateLimiter] = {}
        self._robots: dict[str, asyncio.Future] = {}

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.aclose()

    def _limiter(self, host: str) -> RateLimiter:
        if host not in self._limiters:
            self._limiters[host] = RateLimiter(self.delay)
        return self._limiters[host]

    async def _load_robots(self, origin: str) -> urllib.robotparser.RobotFileParser:
        rp = urllib.robotparser.RobotFileParser()
        try:
            resp = await self._send(f"{origin}/robots.txt")
        except httpx.HTTPError as exc:
            log.warning("robots.txt unreachable for %s (%s); treating as disallow-all", origin, exc)
            rp.disallow_all = True
            return rp
        if resp.status_code >= 500:
            rp.disallow_all = True
        elif resp.status_code >= 400:
            rp.allow_all = True
        else:
            rp.parse(resp.text.splitlines())
            crawl_delay = rp.crawl_delay(AGENT_TOKEN) or rp.crawl_delay("*")
            if crawl_delay and float(crawl_delay) > self.delay:
                self._limiter(urlparse(origin).netloc).interval = float(crawl_delay)
                log.info("Honouring Crawl-delay %ss for %s", crawl_delay, origin)
        return rp

    async def robots(self, url: str) -> urllib.robotparser.RobotFileParser:
        p = urlparse(url)
        origin = f"{p.scheme}://{p.netloc}"
        # One fetch per host even when many tasks ask at once.
        if origin not in self._robots:
            self._robots[origin] = asyncio.ensure_future(self._load_robots(origin))
        return await asyncio.shield(self._robots[origin])

    async def allowed(self, url: str) -> bool:
        return (await self.robots(url)).can_fetch(AGENT_TOKEN, url)

    async def get(self, url: str) -> httpx.Response:
        """Fetch `url` if robots.txt allows it. Raises Disallowed or Blocked."""
        if not await self.allowed(url):
            raise Disallowed(url)
        return await self._send(url)

    async def _send(self, url: str) -> httpx.Response:
        limiter = self._limiter(urlparse(url).netloc)
        for attempt in range(1, MAX_RETRIES + 1):
            await limiter.wait()
            try:
                resp = await self._client.get(url)
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                if attempt == MAX_RETRIES:
                    raise
                log.warning("GET %s failed (%s), retrying", url, exc)
                limiter.penalize(2.0 ** attempt)
                continue

            if resp.status_code == 403 or (
                resp.status_code in (403, 429, 503) and CHALLENGE_RE.search(resp.text[:5000])
            ):
                raise Blocked(f"{resp.status_code} from {url}")
            if resp.status_code in RETRYABLE_STATUS:
                wait = 5.0 * 2 ** (attempt - 1)
                log.warning("%s -> %s, backing off %.0fs for this host", url, resp.status_code, wait)
                limiter.penalize(wait)
                continue
            if resp.status_code == 200 and CHALLENGE_RE.search(resp.text[:3000]):
                raise Blocked(f"challenge page served at {url}")
            return resp
        return resp
