"""Quick wins from a 90-day GSC snapshot: CTR gaps, striking distance, losses, cannibalisation.

Every item carries an estimated monthly click gain so the list can be sorted. The estimate is
arithmetic on the site's own CTR curve, not a forecast.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence

from ..config import DEFAULT_THRESHOLDS, EFFORT, Thresholds
from .ctr import band_median, ctr_curve, is_brand, is_question, monthly_gain, position_bucket

INSPECT_HINT = "run: seo-workbench inspect <site> --dropped"
# Drop causes that are real losses; "moved" and "canonical" pages live on under another URL.
LOSS_CAUSES = ("lost", "noindex", "removed", "unclassified")


def drop_cause(url: str, inspections: dict[str, dict]) -> tuple[str, str]:
    """Classify a page that fell to ~0 impressions using its URL Inspection result.

    Moved pages are not losses: their traffic is expected to show up at the target URL.
    """
    result = inspections.get(url)
    if not result:
        return "unclassified", INSPECT_HINT
    if result.get("redirects"):
        return "moved", f"{result['redirects']} -> {result['final_url']}"
    if result.get("http_status") in (404, 410):
        return "removed", str(result["http_status"])
    google_canonical = result.get("googleCanonical")
    if google_canonical and google_canonical.rstrip("/") != url.rstrip("/"):
        return "canonical", f"Google canonical {google_canonical}"
    if "BLOCKED" in str(result.get("indexingState")):
        return "noindex", result["indexingState"]
    return "lost", result.get("coverageState") or ""


def decay_cause(row: dict, thresholds: Thresholds) -> str:
    """Why a page lost clicks: its position worsened, demand fell, or CTR fell at the same spot."""
    prev_position = row["prev_position"]
    prev_impressions = row["prev_impressions"] or 0
    position_worse = (
        prev_position
        and row["position"]
        and row["position"] - prev_position >= thresholds.decay_pos_worse
    )
    if position_worse:
        return "position"
    if row["impressions"] < thresholds.decay_demand_ratio * prev_impressions:
        return "demand"
    return "ctr"


def query_threshold(queries: Sequence[dict], thresholds: Thresholds) -> int:
    """Minimum impressions for a query to count; small sites fall back to a lower bar."""
    qualifying = sum(row["impressions"] >= thresholds.min_impr for row in queries)
    return (
        thresholds.min_impr if qualifying >= thresholds.min_rows else thresholds.min_impr_fallback
    )


def weighted_ctr(rows: Sequence[dict]) -> float:
    """Clicks over impressions: a median would be 0 on a long tail of zero-click queries."""
    return sum(row["clicks"] for row in rows) / (sum(row["impressions"] for row in rows) or 1)


def top_page_by_query(query_pages: Sequence[dict]) -> dict[str, str]:
    top: dict[str, str] = {}
    for row in sorted(query_pages, key=lambda r: -r["impressions"]):
        top.setdefault(row["query"], row["page"])
    return top


class _Items:
    """Collects findings in the order they are found; the report sorts them stably later."""

    def __init__(self, top_page: dict[str, str]):
        self.items: list[dict] = []
        self._top_page = top_page

    def add(self, kind: str, obj: str, row: dict, est_clicks_month, **extra) -> None:
        page = extra.pop("page") if "page" in extra else self._top_page.get(obj)
        self.items.append(
            {
                "kind": kind,
                "object": obj,
                "page": page,
                "clicks": row["clicks"],
                "impressions": row["impressions"],
                "ctr": row["ctr"],
                "position": row["position"],
                "est_clicks_month": est_clicks_month,
                "time": EFFORT[kind],
                **extra,
            }
        )


def _query_ctr_items(items: _Items, queries, curve, target_ctr, t: Thresholds) -> None:
    """Striking distance (multi-word, positions 8-20) or, failing that, low CTR in the top 5."""
    low, high = t.striking
    for row in queries:
        bucket = position_bucket(row["position"])
        words = len(row["query"].split())
        if low <= row["position"] <= high and words > 1 and target_ctr:
            gain = monthly_gain(row, target_ctr, t.months)
            items.add("striking", row["query"], row, gain, target_ctr=round(target_ctr, 4))
        elif (
            bucket <= t.low_ctr_top
            and curve.get(bucket)
            and row["ctr"] < t.low_ctr_ratio * curve[bucket]
        ):
            gain = monthly_gain(row, curve[bucket], t.months)
            items.add("low_ctr", row["query"], row, gain, median_ctr=round(curve[bucket], 4))


def _question_items(items: _Items, queries, curve, site_ctr: float, t: Thresholds) -> None:
    """Question queries below the site's CTR; they live in the long tail, so the low bar applies."""
    for row in queries:
        if row["impressions"] < t.min_impr_fallback:
            continue
        if is_question(row["query"]) and row["ctr"] < site_ctr:
            bucket = position_bucket(row["position"])
            target = curve.get(min(bucket, 20)) or site_ctr
            gain = monthly_gain(row, target, t.months)
            items.add("question", row["query"], row, gain, site_ctr=round(site_ctr, 4))


def _page_ctr_items(items: _Items, pages, t: Thresholds) -> None:
    curve = ctr_curve(pages)
    for row in pages:
        bucket = position_bucket(row["position"])
        if (
            bucket <= t.page_low_ctr_top
            and curve.get(bucket)
            and row["ctr"] < t.page_low_ctr_ratio * curve[bucket]
        ):
            gain = monthly_gain(row, curve[bucket], t.months)
            items.add(
                "page_low_ctr",
                row["page"],
                row,
                gain,
                page=row["page"],
                median_ctr=round(curve[bucket], 4),
            )


def _page_loss_items(items: _Items, pages, inspections, t: Thresholds) -> None:
    """Pages that fell to ~0 impressions (dropped) or lost a share of their clicks (decay)."""
    for row in pages:
        prev_clicks = row["prev_clicks"] or 0
        prev_impressions = row["prev_impressions"] or 0
        dropped = (
            prev_impressions >= t.dropped_prev_impr and row["impressions"] <= t.dropped_now_impr
        )
        if dropped:
            cause, note = drop_cause(row["page"], inspections)
            gain = round(prev_clicks / t.months, 1) if cause in LOSS_CAUSES else 0
            items.add(
                "dropped",
                row["page"],
                row,
                gain,
                page=row["page"],
                prev_impressions=prev_impressions,
                cause=cause,
                note=note,
            )
        elif (
            prev_clicks >= t.decay_min_prev_clicks
            and row["clicks"] <= (1 - t.decay_drop) * prev_clicks
        ):
            cause = decay_cause(row, t)
            items.add(
                "decay",
                row["page"],
                row,
                round((prev_clicks - row["clicks"]) / t.months, 1),
                page=row["page"],
                cause=cause,
                prev_clicks=prev_clicks,
                prev_position=row["prev_position"],
                prev_impressions=prev_impressions,
                note="demand fell, position held: do not touch" if cause == "demand" else "",
            )


def cannibal_groups(query_pages, brand_terms, t: Thresholds) -> list[tuple[str, dict, list[dict]]]:
    """Non-brand queries where two or more pages each hold a real share of the impressions.

    Returns (query, aggregate row, rival rows). The aggregate's position is the best rival's.
    """
    by_query: dict[str, list[dict]] = defaultdict(list)
    for row in query_pages:
        if not is_brand(row["query"], brand_terms):
            by_query[row["query"]].append(row)
    groups = []
    for query, rows in by_query.items():
        total = sum(row["impressions"] for row in rows)
        rivals = [
            row
            for row in rows
            if row["impressions"] >= t.cannibal_min_impr
            and row["impressions"] / total >= t.cannibal_share
        ]
        if len(rivals) < 2:
            continue
        clicks = sum(row["clicks"] for row in rows)
        aggregate = {
            "clicks": clicks,
            "impressions": total,
            "ctr": round(clicks / total, 4),
            "position": min(row["position"] for row in rivals),
        }
        groups.append((query, aggregate, rivals))
    return groups


def compute_wins(
    *,
    site_key: str,
    brand_terms: Sequence[str],
    snapshot_name: str,
    queries: Sequence[dict],
    pages: Sequence[dict],
    query_pages: Sequence[dict],
    meta: dict,
    inspections: dict[str, dict] | None = None,
    thresholds: Thresholds = DEFAULT_THRESHOLDS,
) -> dict:
    """All quick-win findings for one snapshot, sorted by estimated monthly gain.

    Pages missing from GSC entirely are invisible here; the audit compares the sitemap with
    the GSC page report for that.
    """
    t = thresholds
    inspections = inspections or {}
    total_impressions = sum(row["impressions"] for row in queries) or 1
    brand_impressions = sum(
        row["impressions"] for row in queries if is_brand(row["query"], brand_terms)
    )
    brand_share = round(brand_impressions / total_impressions, 3)
    non_brand = [
        row for row in queries if not is_brand(row["query"], brand_terms) and row["position"]
    ]
    min_impressions = query_threshold(non_brand, t)
    qualified = [row for row in non_brand if row["impressions"] >= min_impressions]
    curve = ctr_curve(qualified)
    target_ctr = band_median(qualified, *t.target_band)
    site_ctr = weighted_ctr(qualified)

    items = _Items(top_page_by_query(query_pages))
    _query_ctr_items(items, qualified, curve, target_ctr, t)
    _question_items(items, non_brand, curve, site_ctr, t)
    qualified_pages = [
        row for row in pages if row["impressions"] >= min_impressions and row["position"]
    ]
    _page_ctr_items(items, qualified_pages, t)
    _page_loss_items(items, pages, inspections, t)
    for query, aggregate, rivals in cannibal_groups(query_pages, brand_terms, t):
        rival_pages = [
            {key: row[key] for key in ("page", "clicks", "impressions", "position")}
            for row in rivals
        ]
        items.add("cannibal", query, aggregate, None, page=None, pages=rival_pages)

    ranked = sorted(items.items, key=lambda item: -(item["est_clicks_month"] or 0))
    return {
        "site": site_key,
        "snapshot": snapshot_name,
        "period": meta["current"],
        "thresholds": {**t.as_dict(), "min_impr_used": min_impressions},
        "brand_share": brand_share,
        "brand_stop": brand_share > t.brand_stop_share,
        "query_coverage": meta["query_coverage"],
        "totals": meta["current_totals"],
        "prev_totals": meta["previous_totals"],
        "ctr_curve": curve,
        "items": ranked,
    }


def _table_row(rank: int, item: dict) -> str:
    page = "" if item["page"] in (None, item["object"]) else item["page"]
    return (
        f"| {rank} | {item['kind']} | {item['object']} | {page} | {int(item['impressions'])} | "
        f"{item['ctr']:.3f} | {item['position'] or '-'} | {item['est_clicks_month']} | "
        f"{item['time']} |"
    )


def _detail_line(item: dict) -> str:
    if item["kind"] == "cannibal":
        rivals = ", ".join(f"{p['page']} ({int(p['impressions'])})" for p in item["pages"])
        return f"- {item['object']}: {rivals}"
    return (
        f"- {item['object']}: {item['cause']} ({item['note']}), "
        f"prev impressions {int(item['prev_impressions'])}"
    )


def render_wins_markdown(result: dict, top: int = 10) -> str:
    period = result["period"]
    stop = " STOP: ask owner" if result["brand_stop"] else ""
    lines = [
        f"# Wins {result['site']} {result['snapshot']} (period {period[0]}..{period[1]})",
        "",
        f"totals {result['totals']} prev {result['prev_totals']} | query coverage "
        f"{result['query_coverage']} | brand share {result['brand_share']}{stop} | "
        f"min impressions {result['thresholds']['min_impr_used']}",
        "",
        "| # | kind | object | page | impr | ctr | pos | +clicks/mo | time |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    items = result["items"]
    lines += [_table_row(rank, item) for rank, item in enumerate(items[:top], 1)]
    for kind in ("cannibal", "dropped"):
        rows = [item for item in items if item["kind"] == kind][:top]
        if rows:
            lines += ["", f"## {kind}", ""] + [_detail_line(item) for item in rows]
    counts = Counter(item["kind"] for item in items)
    lines += [
        "",
        "Counts: " + ", ".join(f"{kind}={count}" for kind, count in counts.items()),
        "Full list with extra fields: wins.json",
    ]
    return "\n".join(lines)
