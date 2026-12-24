"""Size a topic: totals of the non-brand queries that match a regular expression."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence

from ..config import DEFAULT_THRESHOLDS, Thresholds
from ..errors import WorkbenchError
from .ctr import is_brand

LISTED_QUERIES = 15
LISTED_PAGES = 5


def topic_totals(
    pattern: str,
    queries: Sequence[dict],
    query_pages: Sequence[dict],
    brand_terms: Sequence[str],
    thresholds: Thresholds = DEFAULT_THRESHOLDS,
) -> dict:
    """Clicks, impressions, CTR and impression-weighted position of the matching queries."""
    try:
        regex = re.compile(pattern, re.I)
    except re.error as exc:
        raise WorkbenchError(f"invalid pattern /{pattern}/: {exc}") from None

    def matches(query: str) -> bool:
        return bool(regex.search(query)) and not is_brand(query, brand_terms)

    rows = [row for row in queries if row["impressions"] and matches(row["query"])]
    impressions = sum(row["impressions"] for row in rows)
    if not impressions:
        raise WorkbenchError(f"no non-brand queries match /{pattern}/")
    clicks = sum(row["clicks"] for row in rows)
    page_impressions: Counter = Counter()
    for row in query_pages:
        if matches(row["query"]):
            page_impressions[row["page"]] += row["impressions"]
    return {
        "pattern": pattern,
        "queries": len(rows),
        "clicks": clicks,
        "impressions": impressions,
        "ctr": clicks / impressions,
        "position_weighted": sum(row["position"] * row["impressions"] for row in rows)
        / impressions,
        "impressions_per_month": impressions / thresholds.months,
        "top_queries": [
            (row["query"], row["impressions"], row["position"]) for row in rows[:LISTED_QUERIES]
        ],
        "top_pages": page_impressions.most_common(LISTED_PAGES),
    }


def render_topic_text(totals: dict) -> str:
    lines = [
        f"/{totals['pattern']}/ queries={totals['queries']} clicks={int(totals['clicks'])} "
        f"impressions={int(totals['impressions'])} ctr={totals['ctr']:.4f} "
        f"pos_weighted={totals['position_weighted']:.1f} "
        f"per_month_impr={totals['impressions_per_month']:.0f}"
    ]
    lines += [f"  {query} | {int(impr)} | {pos}" for query, impr, pos in totals["top_queries"]]
    lines += [f"  page {url} | {int(impr)}" for url, impr in totals["top_pages"]]
    return "\n".join(lines)
