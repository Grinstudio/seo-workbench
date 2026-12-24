"""The crawler against a real HTTP server on 127.0.0.1 (no network beyond the loopback)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

import pytest

from seo_workbench.crawler import crawl, make_session, parse_sitemap
from seo_workbench.errors import WorkbenchError

USER_AGENT = "seo-workbench-test/1.0"


class Site(BaseHTTPRequestHandler):
    """A tiny site. Class attributes are set per test; every request is recorded."""

    pages: ClassVar[dict[str, tuple[int, str, str]]] = {}  # path -> (status, type, body)
    requests: ClassVar[list[tuple[str, str]]] = []

    def do_GET(self):
        self.requests.append((self.path, self.headers.get("User-Agent", "")))
        status, content_type, body = self.pages.get(self.path, (404, "text/plain", "missing"))
        self.send_response(status)
        if status in (301, 302):
            self.send_header("Location", body)
            body = ""
        self.send_header("Content-Type", content_type)
        data = body.encode()
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    Site.requests = []
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def html(links: list[str]) -> tuple[int, str, str]:
    anchors = "".join(f'<a href="{href}">link</a>' for href in links)
    return (
        200,
        "text/html; charset=utf-8",
        f"<html><head><title>T</title></head><body><h1>H</h1>{anchors}</body></html>",
    )


def build_site(base: str) -> None:
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"<url><loc>{base}/</loc></url>"
        f"<url><loc>{base}/old/</loc></url>"
        f"<url><loc>{base}/private/page/</loc></url>"
        "<url><loc>http://other.invalid/x/</loc></url>"
        "</urlset>"
    )
    port = base.rsplit(":", 1)[1]
    Site.pages = {
        "/robots.txt": (
            200,
            "text/plain",
            f"User-agent: *\nDisallow: /private/\nSitemap: {base}/sitemap.xml\n",
        ),
        "/sitemap.xml": (200, "application/xml", sitemap),
        # localhost is the same machine but another host name: not followed.
        "/": html(["/a/", "/doc.pdf", f"http://localhost:{port}/elsewhere/", "/private/hidden/"]),
        "/old/": (301, "text/html", f"{base}/a/"),
        "/a/": html(["/"]),
    }


def run_crawl(base, tmp_path, **options):
    session = make_session(USER_AGENT)
    session.trust_env = False  # no proxy for the loopback
    summary = crawl(
        base + "/",
        tmp_path,
        session=session,
        user_agent=USER_AGENT,
        sleep=lambda seconds: None,
        progress=lambda message: None,
        **options,
    )
    records = [json.loads(line) for line in (tmp_path / "crawl.jsonl").read_text().splitlines()]
    return summary, {record["url"].removeprefix(base): record for record in records}


def test_crawl_obeys_robots_follows_redirects_and_stays_on_host(server, tmp_path):
    build_site(server)
    summary, records = run_crawl(server, tmp_path)

    assert list(records) == ["/", "/old/", "/private/page/", "/a/", "/private/hidden/"]
    assert records["/old/"]["redirects"] == [301]
    assert records["/old/"]["final_url"] == server + "/a/"
    assert records["/private/page/"] == {
        "url": server + "/private/page/",
        "robots_blocked": True,
        "in_sitemap": True,
    }
    assert records["/private/hidden/"]["in_sitemap"] is False
    assert (summary.crawled, summary.robots_blocked, summary.sitemap_urls) == (3, 2, 4)

    fetched = [path for path, _ in Site.requests]
    assert not [p for p in fetched if p.startswith(("/private/", "/elsewhere/", "/doc.pdf"))]
    assert {agent for _, agent in Site.requests} == {USER_AGENT}
    # The off-host sitemap entry is listed but never fetched.
    assert "http://other.invalid/x/" in (tmp_path / "sitemap.txt").read_text()


def test_ignore_robots_fetches_disallowed_paths(server, tmp_path):
    build_site(server)
    summary, records = run_crawl(server, tmp_path, obey_robots=False)
    assert summary.robots_blocked == 0
    assert records["/private/page/"]["status"] == 404
    assert "/private/page/" in [path for path, _ in Site.requests]


def test_robots_404_allows_everything(server, tmp_path):
    build_site(server)
    del Site.pages["/robots.txt"]  # the sitemap is then looked for at /sitemap.xml
    summary, records = run_crawl(server, tmp_path)
    assert summary.robots_blocked == 0
    assert "/private/page/" in records
    assert (tmp_path / "robots.txt").read_text() == ""


def test_robots_5xx_stops_the_crawl(server, tmp_path):
    build_site(server)
    Site.pages["/robots.txt"] = (503, "text/plain", "busy")
    with pytest.raises(WorkbenchError, match="503"):
        run_crawl(server, tmp_path)
    assert [path for path, _ in Site.requests] == ["/robots.txt"]


def test_max_urls_caps_the_crawl(server, tmp_path):
    build_site(server)
    summary, _ = run_crawl(server, tmp_path, max_urls=1)
    assert summary.crawled == 1
    assert summary.capped is True


def test_sitemap_with_dtd_is_refused():
    content = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><urlset>&a;</urlset>'
    with pytest.raises(ValueError, match="DTD"):
        parse_sitemap(content)


def test_sitemap_index_is_recognised():
    content = (
        b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        b"<sitemap><loc> https://example.com/a.xml </loc></sitemap></sitemapindex>"
    )
    assert parse_sitemap(content) == (True, ["https://example.com/a.xml"])
