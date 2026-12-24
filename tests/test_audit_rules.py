import pytest

from seo_workbench.analysis.audit import (
    count_inlinks,
    is_indexable,
    snippet_limit,
    status_issues,
)
from seo_workbench.analysis.duplicates import near_duplicate_groups, signature_similarity


@pytest.mark.parametrize(
    ("robots", "x_robots", "expected"),
    [
        ("max-snippet:159", "", "max-snippet:159"),
        ("max-snippet:160", "", None),  # the limit is "below 160"
        ("max-snippet:-1", "", None),  # -1 means no limit
        ("max-snippet:0", "", "max-snippet:0"),
        ("max-snippet:120", "max-snippet: 40", "max-snippet:40"),  # the smallest wins
        ("index,nosnippet", "", "nosnippet"),
        ("index,follow", "", None),
    ],
)
def test_snippet_limit(robots, x_robots, expected):
    assert snippet_limit({"robots": robots, "x_robots": x_robots}, 160) == expected


@pytest.mark.parametrize(
    ("robots", "x_robots", "expected"),
    [
        ("index,follow", "", True),
        ("noindex,follow", "", False),
        ("none", "", False),  # "none" = noindex, nofollow; the original missed it
        ("index", "NOINDEX", False),
        ("", "", True),
    ],
)
def test_is_indexable(robots, x_robots, expected):
    assert is_indexable({"robots": robots, "x_robots": x_robots}) is expected


def test_blocked_url_is_reported_once_and_not_as_error():
    record = {"url": "https://example.com/private/", "robots_blocked": True, "in_sitemap": True}
    issues = list(status_issues(record, {"https://example.com/private/"}))
    assert issues == [("robots_blocked", ["https://example.com/private/", True])]


def test_redirected_sitemap_url_and_chain():
    record = {
        "url": "https://example.com/old/",
        "status": 200,
        "final_url": "https://example.com/new/",
        "redirects": [301, 301],
    }
    issues = dict(status_issues(record, {"https://example.com/old/"}))
    assert issues == {
        "redirect_chain": ["https://example.com/old/", [301, 301]],
        "sitemap_not_200": "https://example.com/old/",
    }


def test_count_inlinks_one_per_source_no_self_no_nofollow():
    def link(to, nofollow=False):
        return {"to": to, "nofollow": nofollow}

    pages = [
        {"url": "/a", "links": [link("/b"), link("/b"), link("/a"), link("/c", nofollow=True)]},
        {"url": "/c", "links": [link("/b"), link("/a")]},
    ]
    assert count_inlinks(pages) == {"/b": 2, "/a": 1}


def page(url, sig):
    return {"url": url, "sig": list(sig)}


FULL = range(128)
HALF_SHARED = [*range(64), *range(1000, 1064)]


def test_similarity_exactly_at_threshold_groups():
    # The 128 lowest hashes of the union are 0..127; 64 of them occur in both: 64/128 = 0.5.
    assert signature_similarity(FULL, HALF_SHARED) == 0.5
    groups = near_duplicate_groups([page("/a", FULL), page("/b", HALF_SHARED)], 0.5, 64)
    assert groups == [{"n": 2, "similarity": 0.5, "urls": ["/a", "/b"]}]


def test_similarity_just_below_threshold_does_not_group():
    sig_b = [*range(63), *range(1000, 1065)]
    assert signature_similarity(FULL, sig_b) == pytest.approx(63 / 128)
    assert near_duplicate_groups([page("/a", FULL), page("/b", sig_b)], 0.5, 64) == []


def test_short_signatures_are_skipped():
    assert near_duplicate_groups([page("/a", range(63)), page("/b", range(63))], 0.5, 64) == []


def test_groups_are_transitive():
    sig_c = [*range(1000, 1064), *range(2000, 2064)]
    pages = [page("/a", FULL), page("/b", HALF_SHARED), page("/c", sig_c)]
    groups = near_duplicate_groups(pages, 0.5, 64)
    assert groups == [{"n": 3, "similarity": 0.5, "urls": ["/a", "/b", "/c"]}]


def test_prefilter_follows_threshold_below_point_three():
    # 32 of the 128 lowest hashes shared: similarity 0.25. The original prefilter skipped any
    # pair sharing fewer than 0.3 * 128 hashes, so a 0.25 threshold could never match.
    sig_b = [*range(32), *range(5000, 5096)]
    assert signature_similarity(FULL, sig_b) == 0.25
    groups = near_duplicate_groups([page("/a", FULL), page("/b", sig_b)], 0.25, 64)
    assert [g["urls"] for g in groups] == [["/a", "/b"]]
