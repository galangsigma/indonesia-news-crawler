import httpx
import pytest

ROBOTS_OK = "User-agent: *\nAllow: /\n"

ARTICLE_BODY = " ".join(
    f"Kalimat ke-{i} dalam berita ini menjelaskan kebijakan pemerintah secara rinci." for i in range(30)
)


def article_html(title: str, extra: str = "") -> str:
    return f"""<html><head><title>{title}</title>
<meta property="og:title" content="{title}">
<meta name="author" content="Redaksi">
<meta property="og:image" content="https://img.ex.co.id/foto.jpg">
<meta property="article:published_time" content="2026-12-01T08:00:00+07:00">
</head><body><nav>Menu Home Nasional</nav><article><h1>{title}</h1>
<p>{ARTICLE_BODY}</p>{extra}<p>{ARTICLE_BODY}</p></article><footer>Copyright</footer></body></html>"""


class Router:
    """Map URLs to (status, body, headers) and record every request."""

    def __init__(self, routes: dict):
        self.routes = routes
        self.requests: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        if url in self.routes:
            status, body = self.routes[url][:2]
            return httpx.Response(status, text=body)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, text=ROBOTS_OK)
        return httpx.Response(404, text="not found")

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


@pytest.fixture
def router():
    def make(routes):
        return Router(routes)
    return make
