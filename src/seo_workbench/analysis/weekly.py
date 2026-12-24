"""Last 7 days against the 7 before, plus which wins appeared or went away since last snapshot."""

from __future__ import annotations

from collections.abc import Sequence

from .ctr import is_brand

MOVERS = 5  # biggest losses and biggest gains listed per report
WINS_DIFF_LIMIT = 15
NOISE_NOTE = (
    "7 days is noisy: act on a trend only if it repeats next week or is above ~30% on 50+ clicks."
)


def click_movers(rows: Sequence[dict], count: int = MOVERS) -> list[dict]:
    """The ``count`` biggest click losses, then the ``count`` biggest gains, without repeats.

    Rows whose clicks did not change are left out. Each returned row gets a ``delta`` key.
    """
    with_delta = [{**row, "delta": row["clicks"] - (row["prev_clicks"] or 0)} for row in rows]
    with_delta.sort(key=lambda row: row["delta"])
    losses = with_delta[:count]
    gains = [row for row in with_delta[-count:][::-1] if row not in losses]
    return [row for row in losses + gains if row["delta"]]


def wins_diff(previous_items: Sequence[dict], current_items: Sequence[dict]) -> dict[str, list]:
    """(kind, object) pairs new in the current wins and gone from the previous, in list order."""

    def key(item: dict) -> tuple[str, str]:
        return item["kind"], item["object"]

    old = dict.fromkeys(key(item) for item in previous_items)
    new = dict.fromkeys(key(item) for item in current_items)
    return {
        "new": [k for k in new if k not in old][:WINS_DIFF_LIMIT],
        "gone": [k for k in old if k not in new][:WINS_DIFF_LIMIT],
    }


def compute_weekly(
    *,
    meta: dict,
    page_rows: Sequence[dict],
    query_rows: Sequence[dict],
    brand_terms: Sequence[str],
    previous_wins: dict | None = None,
    current_wins: dict | None = None,
    previous_snapshot: str | None = None,
) -> dict:
    non_brand_queries = [row for row in query_rows if not is_brand(row["query"], brand_terms)]
    result = {
        "current": meta["current"],
        "previous": meta["previous"],
        "current_totals": meta["current_totals"],
        "previous_totals": meta["previous_totals"],
        "page_movers": click_movers(page_rows),
        "query_movers": click_movers(non_brand_queries),
        "wins_diff": None,
    }
    if previous_wins is not None and current_wins is not None:
        result["wins_diff"] = {
            "previous_snapshot": previous_snapshot,
            **wins_diff(previous_wins["items"], current_wins["items"]),
        }
    return result


def render_weekly_markdown(site_key: str, weekly: dict) -> str:
    current, previous = weekly["current"], weekly["previous"]
    now, before = weekly["current_totals"], weekly["previous_totals"]
    lines = [
        f"# Weekly {site_key} {current[0]}..{current[1]} vs {previous[0]}..{previous[1]}",
        "",
        f"clicks {before['clicks']} -> {now['clicks']}, "
        f"impressions {before['impressions']} -> {now['impressions']}",
        "",
    ]
    for name in ("page", "query"):
        lines += [f"## {name}: biggest losses / gains in clicks", ""]
        lines += [
            f"- {row[name]}: {int(row['prev_clicks'] or 0)} -> {int(row['clicks'])} "
            f"(pos {row['prev_position'] or '-'} -> {row['position'] or '-'})"
            for row in weekly[f"{name}_movers"]
        ]
        lines.append("")
    diff = weekly["wins_diff"]
    if diff is not None:
        lines += [f"## wins vs {diff['previous_snapshot']}", ""]
        lines += [f"- new {kind}: {obj}" for kind, obj in diff["new"]]
        lines += [f"- gone {kind}: {obj}" for kind, obj in diff["gone"]]
    lines.append(NOISE_NOTE)
    return "\n".join(lines)
