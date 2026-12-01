import time

import pytest

from idnews.http import USER_AGENT, Blocked, Disallowed, PoliteClient
from idnews.ratelimit import RateLimiter


async def test_robots_disallow_blocks_request(router):
    r = router({"https://ex.co.id/robots.txt": (200, "User-agent: *\nDisallow: /private/\n")})
    async with PoliteClient(delay=0, transport=r.transport()) as client:
        with pytest.raises(Disallowed):
            await client.get("https://ex.co.id/private/page")
    assert r.requests == ["https://ex.co.id/robots.txt"]


async def test_robots_fetched_once_per_host(router):
    r = router({})
    async with PoliteClient(delay=0, transport=r.transport()) as client:
        for i in range(3):
            await client.get(f"https://ex.co.id/page{i}")
    assert r.requests.count("https://ex.co.id/robots.txt") == 1


async def test_robots_5xx_means_disallow_all(router):
    r = router({"https://ex.co.id/robots.txt": (500, "oops")})
    async with PoliteClient(delay=0, transport=r.transport()) as client:
        assert not await client.allowed("https://ex.co.id/anything")


async def test_challenge_page_raises_blocked(router):
    r = router({"https://ex.co.id/a": (503, "<title>Just a moment...</title> cf-chl")})
    async with PoliteClient(delay=0, transport=r.transport()) as client:
        with pytest.raises(Blocked):
            await client.get("https://ex.co.id/a")
    # Not retried.
    assert r.requests.count("https://ex.co.id/a") == 1


async def test_403_raises_blocked(router):
    r = router({"https://ex.co.id/a": (403, "Forbidden")})
    async with PoliteClient(delay=0, transport=r.transport()) as client:
        with pytest.raises(Blocked):
            await client.get("https://ex.co.id/a")


def test_user_agent_is_honest():
    assert USER_AGENT.startswith("idnews-crawler/")
    assert "github.com" in USER_AGENT


async def test_rate_limiter_spaces_requests():
    limiter = RateLimiter(0.05)
    start = time.monotonic()
    for _ in range(4):
        await limiter.wait()
    assert time.monotonic() - start >= 0.15
