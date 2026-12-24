"""Facts from raw HTML: title, meta robots, canonical, hreflang, links, body text, JSON-LD.

Only the HTML as served is parsed, which is what a crawler that does not run JavaScript sees.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlparse

from .analysis.duplicates import shingle_signature

# Boilerplate containers: their text is not body text.
BOILERPLATE_TAGS = frozenset({"svg", "nav", "header", "footer", "aside"})
# Hidden from what a reader sees as the content. <header> is handled separately: an article's
# own header holds the H1 and the byline, a site header holds neither.
HIDDEN_TAGS = BOILERPLATE_TAGS - {"header"}
CAPTURED_TAGS = ("title", "h1", "script", "style", "noscript")
ANCHOR_MAX = 120


class PageParser(HTMLParser):
    """One pass over a page, collecting the fields the audit needs."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.description: str | None = None
        self.robots = ""
        self.canonical: str | None = None
        self.h1: list[str] = []
        self.hreflang: list[tuple[str, str | None]] = []
        self.jsonld: list[str] = []
        self.links: list[dict] = []
        self.body_text: list[str] = []  # text outside boilerplate: input for near-duplicates
        self.visible_text: list[str] = []  # what a reader sees, incl. the article's <header>
        # Elements with data-nosnippet are kept out of snippets and AI answers.
        self.nosnippet_tags = 0
        self._capture: tuple[str, str] | None = None  # (tag, script type) being captured
        self._capture_buffer: list[str] = []
        self._anchor: dict | None = None
        self._open_headers: list[tuple[list[str], bool]] = []  # (text buffer, contains an H1)
        self._boilerplate_depth = 0
        self._hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if "data-nosnippet" in attributes:
            self.nosnippet_tags += 1
        if tag in BOILERPLATE_TAGS:
            self._boilerplate_depth += 1
        if tag == "header":
            self._open_headers.append(([], False))
        elif tag in HIDDEN_TAGS:
            self._hidden_depth += 1
        if tag == "h1" and self._open_headers:
            self._open_headers[-1] = (self._open_headers[-1][0], True)
        if tag == "title" and (self.title or self._boilerplate_depth):
            return  # an <svg><title> or a second <title> is not the page title
        if tag in CAPTURED_TAGS:
            self._capture = (tag, attributes.get("type") or "")
            self._capture_buffer = []
        if tag == "meta":
            self._handle_meta(attributes)
        elif tag == "link":
            self._handle_link(attributes)
        elif tag == "a" and attributes.get("href"):
            rel = (attributes.get("rel") or "").lower()
            self._anchor = {"href": attributes["href"], "rel": rel, "anchor": ""}

    def _handle_meta(self, attributes: dict) -> None:
        name = (attributes.get("name") or "").lower()
        if name == "description":
            self.description = attributes.get("content", "")
        if name in ("robots", "googlebot"):
            # Both apply to Google; keep every directive.
            content = (attributes.get("content") or "").lower()
            self.robots = ",".join(part for part in (self.robots, content) if part)

    def _handle_link(self, attributes: dict) -> None:
        rel = (attributes.get("rel") or "").lower()
        if rel == "canonical":
            self.canonical = attributes.get("href")
        if rel == "alternate" and attributes.get("hreflang"):
            self.hreflang.append((attributes["hreflang"], attributes.get("href")))

    def handle_endtag(self, tag: str) -> None:
        if tag == "header":
            if self._open_headers:  # a stray </header> closes nothing
                self._boilerplate_depth = max(0, self._boilerplate_depth - 1)
                # A <header> with the H1 is the article's (the byline lives there), else the site's.
                buffer, has_h1 = self._open_headers.pop()
                if has_h1:
                    self.visible_text += buffer
        elif tag in HIDDEN_TAGS:
            self._boilerplate_depth = max(0, self._boilerplate_depth - 1)
            self._hidden_depth = max(0, self._hidden_depth - 1)
        if self._capture and tag == self._capture[0]:
            self._finish_capture()
        if tag == "a" and self._anchor:
            self._anchor["anchor"] = re.sub(r"\s+", " ", self._anchor["anchor"]).strip()[
                :ANCHOR_MAX
            ]
            self.links.append(self._anchor)
            self._anchor = None

    def _finish_capture(self) -> None:
        tag, script_type = self._capture
        text = "".join(self._capture_buffer).strip()
        if tag == "title":
            self.title = text
        elif tag == "h1":
            self.h1.append(re.sub(r"\s+", " ", text))
        elif tag == "script" and "ld+json" in script_type:
            self.jsonld.append(text)
        self._capture = None

    def handle_data(self, data: str) -> None:
        if self._capture:
            self._capture_buffer.append(data)
        if self._anchor is not None:
            self._anchor["anchor"] += data
        readable = not self._capture or self._capture[0] == "h1"
        if readable and not self._hidden_depth:
            target = self._open_headers[-1][0] if self._open_headers else self.visible_text
            target.append(data)
        if readable and not self._boilerplate_depth:
            self.body_text.append(data)


def _as_list(value) -> list:
    if isinstance(value, list):
        return value
    return [] if value in (None, "") else [value]


def _walk_dicts(obj) -> Iterator[dict]:
    """Every dict nested anywhere in a JSON value, children before parents."""
    children = obj.values() if isinstance(obj, dict) else obj if isinstance(obj, list) else ()
    for child in children:
        yield from _walk_dicts(child)
    if isinstance(obj, dict):
        yield obj


def _types(node: dict) -> list[str]:
    return [str(t) for t in _as_list(node.get("@type"))]


def _normalise_text(text: str) -> str:
    """Lower-case words separated by single spaces, padded so substring tests match whole words."""
    return " " + " ".join(re.findall(r"\w+", unescape(text).casefold())) + " "


def jsonld_types(blocks: list[str]) -> list[str]:
    """@type of each top-level item; 'INVALID' for unparsable blocks, 'NO_TYPE' for untyped ones."""
    types: list[str] = []
    for block in blocks:
        try:
            data = json.loads(block)
        except ValueError:
            types.append("INVALID")
            continue
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict):
            items = data.get("@graph", [data])
        else:
            items = []
        types += [str(i.get("@type", "NO_TYPE")) for i in items if isinstance(i, dict)] or [
            "NO_TYPE"
        ]
    return types


def _parse_blocks(blocks: list[str]) -> tuple[list[dict], list[dict]]:
    """(top-level nodes incl. @graph members and mainEntity, every nested node)."""
    top: list = []
    nodes: list[dict] = []
    for block in blocks:
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for item in _as_list(data):
            if isinstance(item, dict):
                top += _as_list(item.get("@graph", item))
        nodes += list(_walk_dicts(data))
    top = [node for node in top if isinstance(node, dict)]
    top += [m for node in top for m in _as_list(node.get("mainEntity")) if isinstance(m, dict)]
    return top, nodes


def _author_names(article: dict, nodes: list[dict]) -> tuple[list[str], list]:
    """Names the Article gives as author, following {"@id": ...} references to other nodes."""
    refs = _as_list(article.get("author"))
    names: list = []
    for ref in refs:
        if not isinstance(ref, dict) or "name" in ref:
            targets = [ref]
        else:
            targets = [n for n in nodes if n.get("@id") == ref.get("@id") and n.get("name")]
        for target in targets:
            if isinstance(target, dict):
                names += _as_list(target.get("name")) + _as_list(target.get("alternateName"))
            else:
                names.append(target)
    return list(dict.fromkeys(str(n) for n in names)), refs


def article_facts(blocks: list[str], visible: list[str]) -> tuple[dict | None, list[str]]:
    """(article, hidden FAQ questions).

    article: who the page's Article/BlogPosting names as author, whether a reader can see that
    name in the visible text, and its dates; None when the page has no article.
    hidden FAQ questions: Question names present in JSON-LD but not in the visible text.
    """
    top, nodes = _parse_blocks(blocks)
    text = _normalise_text(" ".join(visible))
    hidden = []
    for node in nodes:
        question = str(node.get("name") or "")
        if "Question" in _types(node) and question and _normalise_text(question) not in text:
            hidden.append(question)
    article = next(
        (n for n in top if any(t.endswith("Article") or t == "BlogPosting" for t in _types(n))),
        None,
    )
    if article is None:
        return None, hidden
    names, refs = _author_names(article, nodes)
    page = next(
        (n for n in top if any(t.endswith("Page") for t in _types(n)) and n.get("dateModified")),
        {},
    )
    return {
        "author": names,
        "author_ref": json.dumps(refs, ensure_ascii=False)[:200],
        "author_visible": any(_normalise_text(n) in text for n in names),
        "published": article.get("datePublished"),
        "modified": article.get("dateModified"),
        "page_modified": page.get("dateModified"),
    }, hidden


def same_site(netloc: str, host: str) -> bool:
    return netloc.removeprefix("www.") == host.removeprefix("www.")


def internal_links(page_url: str, links: list[dict], host: str) -> list[dict]:
    """Absolute, fragment-free links to the same host (www-insensitive)."""
    out = []
    for link in links:
        url = urldefrag(urljoin(page_url, link["href"]))[0]
        parsed = urlparse(url)
        if parsed.path == "":
            url += "/"  # https://host and https://host/ are the same page
        if same_site(parsed.netloc, host):
            out.append({"to": url, "anchor": link["anchor"], "nofollow": "nofollow" in link["rel"]})
    return out


def page_facts(html: str, page_url: str, host: str) -> dict:
    """The crawl record fields for one HTML page."""
    parser = PageParser()
    parser.feed(html)
    article, faq_hidden = article_facts(parser.jsonld, parser.visible_text)
    body = re.findall(r"\w+", " ".join(parser.body_text).casefold())
    return {
        "title": parser.title,
        "title_len": len(parser.title),
        "description": parser.description,
        "desc_len": len(parser.description) if parser.description is not None else None,
        "robots": parser.robots,
        "canonical": urljoin(page_url, parser.canonical) if parser.canonical else None,
        "h1": parser.h1,
        "hreflang": parser.hreflang,
        "jsonld": jsonld_types(parser.jsonld),
        "words_body": len(body),
        "sig": shingle_signature(body),
        "article": article,
        "faq_hidden": faq_hidden,
        "nosnippet_tags": parser.nosnippet_tags,
        "links": internal_links(page_url, parser.links, host),
    }
