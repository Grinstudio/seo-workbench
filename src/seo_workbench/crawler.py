"""Polite read-only crawl of one site, starting from its sitemap. Raw HTML only.

Writes ``robots.txt``, ``sitemap.txt`` and ``crawl.jsonl`` (one record per URL) to a snapshot
folder. The crawler identifies itself honestly, obeys robots.txt for its own user agent unless
told otherwise, queues only URLs on the site's host and never exceeds MAX_RPS or MAX_URLS.
"""

from __future__ import annotations

import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests

from . import __version__
from .errors import WorkbenchError
from .html_facts import page_facts, same_site

log = logging.getLogger(__name__)

DEFAULT_USER_AGENT = f"seo-workbench/{__version__} (+site owner audit)"
# Hard caps: the command-line flags can lower these, never raise them.
MAX_RPS = 4.0
MAX_URLS = 1500
DEFAULT_RPS = 3.0
TIMEOUT_SECONDS = 30
# Files, admin and search URLs are not pages worth auditing.
SKIP_URL = re.compile(
    r"\.(jpe?g|png|gif|webp|svg|pdf|zip|mp4)$|/wp-(json|admin|login\.php)|[?&](s|replytocom)=",
    re.I,
)
# Sitemaps come from the network: cap their size and number, refuse DTDs (no sitemap needs one,
# and entity tricks need them).
MAX_SITEMAP_BYTES = 50 * 1024 * 1024  # the sitemap protocol's own limit, uncompressed
MAX_SITEMAP_FILES = 200
SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def make_session(user_agent: str = DEFAULT_USER_AGENT) -> requests.Session:
    session = requests.Session()
    session.headers["User-Agent"] = user_agent
    return session


@dataclass
class RobotsRules:
    """robots.txt as fetched, and whether a URL may be crawled by our user agent."""

    text: str
    status: int
    parser: RobotFileParser | None  # None: no usable rules, everything allowed

    def allows(self, url: str, user_agent: str) -> bool:
        return self.parser is None or self.parser.can_fetch(user_agent, url)


def fetch_robots(session: requests.Session, base_url: str) -> RobotsRules:
    """Fetch and parse robots.txt the way Google documents it.

    2xx: parse. 4xx: no rules, everything allowed. 5xx or no answer: the site is temporarily
    unreachable for crawlers, so stop rather than guess.
    """
    url = urljoin(base_url, "/robots.txt")
    try:
        response = session.get(url, timeout=TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        raise WorkbenchError(f"robots.txt not reachable ({exc}); crawl stopped") from None
    if response.status_code >= 500:
        raise WorkbenchError(f"robots.txt returned {response.status_code}; crawl stopped")
    if response.status_code >= 400:
        return RobotsRules(text="", status=response.status_code, parser=None)
    parser = RobotFileParser()
    parser.parse(response.text.splitlines())
    return RobotsRules(text=response.text, status=response.status_code, parser=parser)


def parse_sitemap(content: bytes) -> tuple[bool, list[str]]:
    """(is a sitemap index, <loc> URLs). Raises ValueError on input we refuse to parse."""
    if len(content) > MAX_SITEMAP_BYTES:
        raise ValueError(f"larger than {MAX_SITEMAP_BYTES} bytes")
    if b"<!DOCTYPE" in content[:4096].upper() or b"<!ENTITY" in content.upper():
        raise ValueError("contains a DTD")
    root = ET.fromstring(content)
    locations = [loc.text.strip() for loc in root.iter(SITEMAP_NS + "loc") if loc.text]
    return root.tag.endswith("sitemapindex"), locations


def sitemap_urls(session: requests.Session, url: str, seen: set[str] | None = None) -> list[str]:
    """Page URLs of a sitemap, following sitemap indexes. Errors are logged and skipped."""
    seen = set() if seen is None else seen
    if url in seen or len(seen) >= MAX_SITEMAP_FILES:
        return []
    seen.add(url)
    try:
        response = session.get(url, timeout=TIMEOUT_SECONDS)
        is_index, locations = parse_sitemap(response.content)
    except (requests.RequestException, ET.ParseError, ValueError) as exc:
        log.warning("sitemap error %s %s", url, exc)
        return []
    if is_index:
        return [page for child in locations for page in sitemap_urls(session, child, seen)]
    return locations


def _is_html(response: requests.Response) -> bool:
    return "html" in response.headers.get("Content-Type", "")


def fetch_page(session: requests.Session, url: str, host: str) -> dict:
    """One crawl record. Only HTML bodies are downloaded; other types are sized by header."""
    started = time.time()
    try:
        with session.get(url, timeout=TIMEOUT_SECONDS, allow_redirects=True, stream=True) as resp:
            size = int(resp.headers.get("Content-Length") or 0)
            if _is_html(resp):
                size = len(resp.content)
    except requests.RequestException as exc:
        return {"url": url, "status": "ERR", "error": str(exc)[:200]}
    record = {
        "url": url,
        "status": resp.status_code,
        "final_url": resp.url,
        "ms": int((time.time() - started) * 1000),
        "redirects": [step.status_code for step in resp.history],
        "bytes": size,
        "x_robots": resp.headers.get("X-Robots-Tag", ""),
    }
    if not _is_html(resp) or resp.status_code != 200:
        return record
    if "charset" not in resp.headers.get("Content-Type", "").lower():
        resp.encoding = "utf-8"  # requests would assume latin-1
    record.update(page_facts(resp.text, resp.url, host))
    return record


@dataclass
class CrawlSummary:
    sitemap_urls: int
    crawled: int
    robots_blocked: int
    capped: bool
    seconds: int


def crawl(
    base_url: str,
    out_dir: Path,
    *,
    session: requests.Session | None = None,
    user_agent: str = DEFAULT_USER_AGENT,
    max_urls: int = MAX_URLS,
    rps: float = DEFAULT_RPS,
    obey_robots: bool = True,
    sleep: Callable[[float], None] = time.sleep,
    progress: Callable[[str], None] = log.info,
) -> CrawlSummary:
    """Crawl the sitemap URLs, then internal links found on the way, breadth first.

    URLs that robots.txt disallows for ``user_agent`` are recorded with ``robots_blocked``
    and not fetched. ``obey_robots=False`` is meant for one's own site only.
    """
    max_urls, rps = min(max_urls, MAX_URLS), min(rps, MAX_RPS)
    session = session or make_session(user_agent)
    host = urlparse(base_url).netloc
    out_dir = Path(out_dir)
    robots = fetch_robots(session, base_url)
    (out_dir / "robots.txt").write_text(robots.text, encoding="utf-8")
    declared = re.findall(r"(?im)^sitemap:\s*(\S+)", robots.text) or [
        urljoin(base_url, "/sitemap.xml")
    ]
    sitemap = list(dict.fromkeys(u for m in declared for u in sitemap_urls(session, m)))
    in_sitemap = set(sitemap)
    (out_dir / "sitemap.txt").write_text("\n".join(sitemap), encoding="utf-8")

    # Sitemap entries on other hosts are listed in sitemap.txt but never fetched.
    queue = deque(u for u in sitemap if same_site(urlparse(u).netloc, host))
    if not queue:
        queue.append(base_url)
    queued = set(queue)
    crawled = blocked = 0
    started = time.time()
    with open(out_dir / "crawl.jsonl", "w", encoding="utf-8", newline="\n") as out:
        while queue and crawled < max_urls:
            url = queue.popleft()
            if obey_robots and not robots.allows(url, user_agent):
                record = {"url": url, "robots_blocked": True, "in_sitemap": url in in_sitemap}
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
                blocked += 1
                continue
            request_started = time.time()
            record = fetch_page(session, url, host)
            record["in_sitemap"] = url in in_sitemap
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            crawled += 1
            if crawled % 100 == 0:
                progress(f"crawled={crawled} queue={len(queue)}")
            # Internal targets missing from the sitemap are checked too.
            for link in record.get("links", []):
                target = link["to"]
                if (
                    target not in queued
                    and same_site(urlparse(target).netloc, host)
                    and not SKIP_URL.search(target)
                ):
                    queue.append(target)
                    queued.add(target)
            sleep(max(0.0, 1 / rps - (time.time() - request_started)))
    return CrawlSummary(
        sitemap_urls=len(sitemap),
        crawled=crawled,
        robots_blocked=blocked,
        capped=bool(queue),
        seconds=int(time.time() - started),
    )
