"""Technical audit of one crawl: status codes, indexability, metadata, links, structured data.

Input is ``crawl.jsonl`` as written by the crawler (one record per URL), the sitemap URL list,
``robots.txt`` and optionally the GSC page report and PSI results.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from urllib.robotparser import RobotFileParser

from ..config import AI_BOTS, DEFAULT_THRESHOLDS, Thresholds
from .duplicates import near_duplicate_groups

Issue = tuple[str, object]


def robots_directives(page: dict) -> str:
    """Meta robots/googlebot plus the X-Robots-Tag header, lower case, comma separated."""
    return page["robots"] + "," + page.get("x_robots", "").lower()


def is_indexable(page: dict) -> bool:
    """False if meta robots or X-Robots-Tag says noindex, or "none" (= noindex, nofollow)."""
    directives = {d.strip() for d in re.split(r"[,\s]+", robots_directives(page)) if d.strip()}
    return "noindex" not in robots_directives(page) and "none" not in directives


def snippet_limit(page: dict, snippet_min: int) -> str | None:
    """'nosnippet', or the smallest max-snippet below ``snippet_min`` characters, else None.

    A page without a snippet cannot be linked from an AI Overview either.
    """
    directives = robots_directives(page)
    if "nosnippet" in directives.replace("data-nosnippet", ""):
        return "nosnippet"
    limits = [int(m) for m in re.findall(r"max-snippet\s*:\s*(-?\d+)", directives)]
    limits = [m for m in limits if 0 <= m < snippet_min]
    return f"max-snippet:{min(limits)}" if limits else None


def article_flags(article: dict | None) -> Iterator[tuple[str, str | None]]:
    """Author and date problems of a page's Article/BlogPosting (see html_facts.article_facts)."""
    if not article:
        return
    if not article["author"]:
        # No author at all, or an @id reference that resolves to nothing.
        yield "article_author_missing", article["author_ref"]
    elif not article["author_visible"]:
        yield "article_author_not_visible", article["author"][0]
    modified, published, page_modified = (
        article["modified"],
        article["published"],
        article["page_modified"],
    )
    if not modified and not published:
        yield "article_date_missing", None
    elif modified and page_modified and modified[:10] != page_modified[:10]:
        yield "article_date_mismatch", f"article {modified[:10]}, page {page_modified[:10]}"


def is_html_page(record: dict) -> bool:
    """A 200 HTML response at its own URL; a redirected URL is not a page."""
    return record.get("status") == 200 and "title" in record and not record["redirects"]


def count_inlinks(pages: Sequence[dict]) -> Counter:
    """Followed internal links per target URL, at most one per source page, self-links excluded."""
    inlinks: Counter = Counter()
    for page in pages:
        targets = dict.fromkeys(link["to"] for link in page["links"] if not link["nofollow"])
        for target in targets:
            if target != page["url"]:
                inlinks[target] += 1
    return inlinks


def status_issues(record: dict, sitemap: set[str]) -> Iterator[Issue]:
    url = record["url"]
    if record.get("robots_blocked"):
        yield "robots_blocked", [url, url in sitemap]
        return
    if record.get("status") != 200:
        yield "non_200", [url, record.get("status"), record.get("final_url")]
    if len(record.get("redirects", [])) > 1:
        yield "redirect_chain", [url, record["redirects"]]
    if url in sitemap and (record.get("redirects") or record.get("status") != 200):
        yield "sitemap_not_200", url


@dataclass
class _PageContext:
    sitemap: set[str]
    inlinks: Counter
    by_url: dict[str, dict]
    title_counts: Counter
    description_counts: Counter
    thresholds: Thresholds


def page_issues(page: dict, ctx: _PageContext) -> Iterator[Issue]:
    """Issues of one 200 HTML page, in report order."""
    url, t = page["url"], ctx.thresholds
    indexable = is_indexable(page)
    if not indexable and url in ctx.sitemap:
        yield "sitemap_noindex", url
    if indexable and (limit := snippet_limit(page, t.snippet_min)) is not None:
        yield "snippet_limited", [url, limit]
    if indexable and page.get("nosnippet_tags"):
        yield "data_nosnippet", [url, page["nosnippet_tags"]]
    if page["canonical"] and page["canonical"].rstrip("/") != page["final_url"].rstrip("/"):
        yield "canonical_elsewhere", [url, page["canonical"]]
    if not indexable:
        return
    yield from _metadata_issues(page, ctx)
    if len(page["h1"]) != 1:
        yield "h1_not_one", [url, len(page["h1"])]
    if "INVALID" in page["jsonld"]:
        yield "jsonld_invalid", url
    if not page["jsonld"]:
        yield "jsonld_none", url
    for question in page.get("faq_hidden", []):
        yield "faq_not_visible", [url, question]
    for flag, detail in article_flags(page.get("article")):
        yield flag, [url, detail] if detail else url
    if page["words_body"] < t.thin_words:
        yield "few_body_words", [url, page["words_body"]]  # a signal, not a thin-content verdict
    if url in ctx.sitemap and ctx.inlinks[url] == 0:
        yield "orphan", url
    yield from _hreflang_issues(page, ctx.by_url)


def _metadata_issues(page: dict, ctx: _PageContext) -> Iterator[Issue]:
    url, t = page["url"], ctx.thresholds
    if not page["title"]:
        yield "title_missing", url
    elif ctx.title_counts[page["title"]] > 1:
        yield "title_duplicate", [url, page["title"]]
    if page["title_len"] > t.title_max:
        yield "title_long", [url, page["title_len"]]
    if not page["description"]:
        yield "desc_missing", url
    elif ctx.description_counts[page["description"]] > 1:
        yield "desc_duplicate", url
    elif page["desc_len"] > t.desc_max:
        yield "desc_long", [url, page["desc_len"]]


def _hreflang_issues(page: dict, by_url: dict[str, dict]) -> Iterator[Issue]:
    """An hreflang target that was crawled as a page but does not link back."""
    url = page["url"]
    for lang, href in page["hreflang"]:
        target = by_url.get(href)
        if target and "hreflang" in target:
            returns = any(h.rstrip("/") == url.rstrip("/") for _, h in target["hreflang"])
            if not returns:
                yield "hreflang_no_return", [url, lang, href]


def link_issues(pages: Sequence[dict], by_url: dict[str, dict]) -> Iterator[Issue]:
    """Internal links whose target redirects or fails (blocked targets were not fetched)."""
    for page in pages:
        for link in page["links"]:
            target = by_url.get(link["to"])
            if not target or target.get("robots_blocked"):
                continue
            if target.get("status") != 200 or target.get("redirects"):
                problem = target.get("redirects") or target.get("status")
                yield "links_to_redirect_or_error", [page["url"], link["to"], problem]


def robots_access(robots_txt: str, home_url: str) -> dict[str, bool]:
    """Whether each known crawler may fetch the home page."""
    parser = RobotFileParser()
    parser.parse(robots_txt.splitlines())
    return {bot: parser.can_fetch(bot, home_url) for bot in AI_BOTS}


@dataclass
class AuditResult:
    report: dict  # written to audit.json
    near_duplicates: list[dict]
    article_count: int
    article_authors: list[tuple[str, int]]
    article_measured: bool


def compute_audit(
    *,
    site_key: str,
    home_url: str,
    snapshot_name: str,
    records: Sequence[dict],
    sitemap: set[str],
    robots_txt: str,
    gsc_pages: dict[str, dict] | None = None,
    psi: list | None = None,
    thresholds: Thresholds = DEFAULT_THRESHOLDS,
) -> AuditResult:
    t = thresholds
    gsc_pages = gsc_pages or {}
    fetched = [r for r in records if not r.get("robots_blocked")]
    pages = [r for r in fetched if is_html_page(r)]
    inlinks = count_inlinks(pages)
    by_url = {record["url"]: record for record in records}
    issues: dict[str, list] = defaultdict(list)
    for record in records:
        for name, value in status_issues(record, sitemap):
            issues[name].append(value)
    ctx = _PageContext(
        sitemap=sitemap,
        inlinks=inlinks,
        by_url=by_url,
        title_counts=Counter(p["title"] for p in pages),
        description_counts=Counter(p["description"] for p in pages if p["description"]),
        thresholds=t,
    )
    for page in pages:
        for name, value in page_issues(page, ctx):
            issues[name].append(value)
    for name, value in link_issues(pages, by_url):
        issues[name].append(value)

    duplicates = near_duplicate_groups(
        [p for p in pages if is_indexable(p)], t.near_dup, t.near_dup_min_sig
    )
    for group in duplicates:
        for metric in ("clicks", "impressions"):
            group[metric] = int(sum(gsc_pages[u][metric] for u in group["urls"] if u in gsc_pages))
    issues["near_duplicate"] = duplicates
    if gsc_pages:
        # Not in the GSC page report for either period.
        issues["sitemap_zero_impressions"] = sorted(u for u in sitemap if u not in gsc_pages)
        issues["gsc_page_not_in_sitemap"] = sorted(
            [u, int(row["impressions"])]
            for u, row in gsc_pages.items()
            if u not in sitemap and row["impressions"] >= t.min_impr
        )
    # Sitemap URLs never fetched (crawl cap): orphan/title/description counts are partial.
    not_crawled = sorted(sitemap - set(by_url))
    report = {
        "site": site_key,
        "snapshot": snapshot_name,
        "crawled": len(fetched),
        "sitemap": len(sitemap),
        "ok_html": len(pages),
        "sitemap_not_crawled": len(not_crawled),
        "robots_home_allowed": robots_access(robots_txt, home_url),
        "inlinks": dict(inlinks.most_common()),
        "issues": {name: values for name, values in issues.items() if values},
    }
    if psi is not None:
        report["psi"] = psi
    articles = [p["article"] for p in pages if p.get("article")]
    authors = Counter((a["author"] or ["none"])[0] for a in articles).most_common(5)
    return AuditResult(
        report=report,
        near_duplicates=duplicates,
        article_count=len(articles),
        article_authors=authors,
        article_measured=not pages or "article" in pages[0],
    )


def render_audit_markdown(result: AuditResult, near_dup: float) -> str:
    report = result.report
    partial = " (PARTIAL: raise --max or re-crawl)" if report["sitemap_not_crawled"] else ""
    bots = report["robots_home_allowed"]
    lines = [
        f"# Audit {report['site']} {report['snapshot']}",
        "",
        f"crawled {report['crawled']}, sitemap {report['sitemap']}, html 200 {report['ok_html']}, "
        f"sitemap not crawled {report['sitemap_not_crawled']}{partial}",
        "robots (home allowed): "
        + ", ".join(f"{bot}={'yes' if allowed else 'NO'}" for bot, allowed in bots.items()),
        "",
        "| issue | count | first example |",
        "|---|---|---|",
    ]
    for name, values in sorted(report["issues"].items(), key=lambda kv: -len(kv[1])):
        lines.append(f"| {name} | {len(values)} | {str(values[0])[:200]} |")
    groups = result.near_duplicates
    if groups:
        lines += [
            "",
            f"Near-duplicate groups (>= {near_dup:.0%} of common 4-word runs in the body): "
            f"{len(groups)}, pages {sum(g['n'] for g in groups)}",
            "",
            "| pages | similarity | clicks / impressions | examples |",
            "|---|---|---|---|",
        ]
        lines += [
            f"| {g['n']} | {g['similarity']} | {g['clicks']} / {g['impressions']} | "
            f"{' '.join(g['urls'][:3])} |"
            for g in groups[:15]
        ]
    if "psi" in report:
        lines += ["", "PSI mobile: " + "; ".join(_psi_cell(p) for p in report["psi"])]
    if result.article_count:
        authors = ", ".join(f"{name} ({count})" for name, count in result.article_authors)
        lines += ["", f"Articles {result.article_count}; authors in JSON-LD: {authors}"]
    if not result.article_measured:
        lines += [
            "",
            "Article author, dates and FAQ visibility: not measured (old crawl, re-crawl).",
        ]
    lines.append(
        "Not measured here: JS-rendered content, Core Web Vitals per template beyond psi.json, "
        "backlinks."
    )
    return "\n".join(lines)


def _psi_cell(entry: dict) -> str:
    return (
        f"{entry['url']} lab={entry.get('lab_score')} lcp={entry.get('lcp_ms')} "
        f"inp={entry.get('inp_ms')} cls={entry.get('cls_x100')} ({entry.get('field_scope')})"
    )
