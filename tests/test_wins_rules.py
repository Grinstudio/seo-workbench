import pytest

from seo_workbench.analysis.wins import (
    INSPECT_HINT,
    cannibal_groups,
    compute_wins,
    decay_cause,
    drop_cause,
    query_threshold,
)
from seo_workbench.config import DEFAULT_THRESHOLDS as T

URL = "https://example.com/a/"


def page_row(**values):
    row = {
        "page": URL,
        "clicks": 0,
        "impressions": 0,
        "ctr": 0,
        "position": None,
        "prev_clicks": 0,
        "prev_impressions": 0,
        "prev_ctr": 0,
        "prev_position": None,
    }
    row.update(values)
    return row


@pytest.mark.parametrize(
    ("values", "cause"),
    [
        # Position 6.5 -> 8.0 is 1.5 worse, at least decay_pos_worse = 1.0.
        (
            {"position": 8.0, "prev_position": 6.5, "impressions": 900, "prev_impressions": 1000},
            "position",
        ),
        # Position held (+0.1); 700 < 0.8 * 1000 impressions: demand fell.
        (
            {"position": 6.6, "prev_position": 6.5, "impressions": 700, "prev_impressions": 1000},
            "demand",
        ),
        # Position and demand held: the CTR fell.
        (
            {"position": 6.6, "prev_position": 6.5, "impressions": 900, "prev_impressions": 1000},
            "ctr",
        ),
        # Exactly 1.0 worse counts as a position loss.
        (
            {"position": 7.5, "prev_position": 6.5, "impressions": 900, "prev_impressions": 1000},
            "position",
        ),
        # No previous position: cannot be a position loss.
        (
            {"position": 9.0, "prev_position": None, "impressions": 900, "prev_impressions": 1000},
            "ctr",
        ),
    ],
)
def test_decay_cause(values, cause):
    assert decay_cause(page_row(**values), T) == cause


@pytest.mark.parametrize(
    ("inspection", "expected"),
    [
        (None, ("unclassified", INSPECT_HINT)),
        (
            {"redirects": [301], "final_url": "https://example.com/b/"},
            ("moved", "[301] -> https://example.com/b/"),
        ),
        ({"redirects": [], "http_status": 410}, ("removed", "410")),
        (
            {"redirects": [], "http_status": 200, "googleCanonical": "https://example.com/b/"},
            ("canonical", "Google canonical https://example.com/b/"),
        ),
        # A trailing-slash difference is the same URL.
        (
            {
                "redirects": [],
                "http_status": 200,
                "googleCanonical": "https://example.com/a",
                "coverageState": "Crawled - currently not indexed",
            },
            ("lost", "Crawled - currently not indexed"),
        ),
        (
            {"redirects": [], "http_status": 200, "indexingState": "BLOCKED_BY_META_TAG"},
            ("noindex", "BLOCKED_BY_META_TAG"),
        ),
        ({"redirects": [], "http_status": 200}, ("lost", "")),
    ],
)
def test_drop_cause(inspection, expected):
    inspections = {URL: inspection} if inspection else {}
    assert drop_cause(URL, inspections) == expected


def qp(query, page, impressions, clicks=0, position=5.0):
    return {
        "query": query,
        "page": page,
        "impressions": impressions,
        "clicks": clicks,
        "position": position,
    }


def test_cannibal_groups_share_and_minimum():
    rows = [
        qp("tent", "/a", 600, 30, 4.0),
        qp("tent", "/b", 300, 6, 7.0),
        qp("tent", "/c", 100, 1, 3.5),  # 100 / 1015 < 0.10: not a rival
        qp("tent", "/d", 15, 0, 2.0),  # under cannibal_min_impr = 20
        qp("stove", "/a", 500),
        qp("stove", "/b", 40),  # 40 / 540 = 0.074 < 0.10
        qp("nord tent", "/a", 300),
        qp("nord tent", "/b", 300),  # brand query: skipped
    ]
    groups = cannibal_groups(rows, ["nord"], T)
    assert len(groups) == 1
    query, aggregate, rivals = groups[0]
    assert query == "tent"
    assert [r["page"] for r in rivals] == ["/a", "/b"]
    assert aggregate == {
        "clicks": 37,
        "impressions": 1015,
        "ctr": round(37 / 1015, 4),
        "position": 4.0,
    }


def test_cannibal_share_boundary_is_inclusive():
    rows = [qp("tent", "/a", 900), qp("tent", "/b", 100)]  # exactly 10 %
    assert len(cannibal_groups(rows, [], T)) == 1


def test_query_threshold_falls_back_for_small_sites():
    rows = [{"impressions": 150}] * 29 + [{"impressions": 50}]
    assert query_threshold(rows, T) == T.min_impr_fallback
    assert query_threshold([*rows, {"impressions": 100}], T) == T.min_impr


def test_dropped_moved_page_has_no_gain_and_lost_page_has():
    meta = {
        "current": ["2026-01-01", "2026-03-31"],
        "query_coverage": {},
        "current_totals": {},
        "previous_totals": {},
    }
    pages = [
        page_row(
            page="https://example.com/moved/", impressions=2, prev_impressions=500, prev_clicks=30
        ),
        page_row(
            page="https://example.com/lost/", impressions=0, prev_impressions=500, prev_clicks=30
        ),
    ]
    inspections = {
        "https://example.com/moved/": {"redirects": [301], "final_url": "https://example.com/new/"},
    }
    result = compute_wins(
        site_key="example",
        brand_terms=[],
        snapshot_name="2026-04-03",
        queries=[],
        pages=pages,
        query_pages=[],
        meta=meta,
        inspections=inspections,
    )
    by_page = {item["page"]: item for item in result["items"]}
    assert by_page["https://example.com/moved/"]["est_clicks_month"] == 0
    assert by_page["https://example.com/moved/"]["cause"] == "moved"
    # 30 previous clicks / 3 months
    assert by_page["https://example.com/lost/"]["est_clicks_month"] == 10.0
    assert by_page["https://example.com/lost/"]["cause"] == "unclassified"
