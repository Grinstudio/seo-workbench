import datetime as dt

import pytest

from seo_workbench.analysis.updates import (
    DROP,
    HIT,
    INSUFFICIENT,
    NO_SIGNS,
    NOTE_NO_STEP,
    NOTE_SEEN_BEFORE,
    judge_segment,
    update_windows,
    url_group,
)
from seo_workbench.config import DEFAULT_THRESHOLDS as T
from seo_workbench.errors import WorkbenchError

REGISTRY = {
    "core": {"name": "core", "released": "2026-03-15", "completed": "2026-03-20"},
    "other": {"name": "other", "released": "2026-03-01", "completed": "2026-03-10"},
    "future": {"name": "future", "released": None, "completed": None},
}
FIRST = dt.date(2026, 1, 1)
LAST = dt.date(2026, 3, 31)
RELEASE = dt.date(2026, 3, 15)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://example.com/de/tools/x", ("de", "/tools/")),
        ("https://example.com/en/blog/post?utm=1", ("en", "/blog/")),
        ("https://example.com/blog/post", ("root", "/blog/")),
        ("https://example.com/pt-br/guides/a", ("pt-br", "/guides/")),
        ("https://example.com/en/", ("en", "(top level)")),
        ("https://example.com/about", ("root", "(top level)")),
        ("https://example.com/", ("root", "(top level)")),
    ],
)
def test_url_group(url, expected):
    assert url_group(url) == expected


def series(impressions_on):
    """Daily series FIRST..LAST; clicks are a tenth of impressions."""
    days = (FIRST + dt.timedelta(days=i) for i in range((LAST - FIRST).days + 1))
    return {str(d): [impressions_on(d) / 10, impressions_on(d)] for d in days}


def step_down(day):
    return 1000 if day < RELEASE else 500


def judge(kind, impressions_on, last_day=LAST):
    windows = update_windows("core", REGISTRY, FIRST, last_day, T)
    return judge_segment(kind, "x", series(impressions_on), windows, T)


def test_windows_and_overlap():
    windows = update_windows("core", REGISTRY, FIRST, LAST, T)
    assert windows.before == (dt.date(2026, 3, 8), dt.date(2026, 3, 14))
    assert windows.after == (dt.date(2026, 3, 21), dt.date(2026, 3, 27))
    assert windows.overlaps == ["other"]
    # The latest full week before the release that ends before "other" began on 03-01.
    assert windows.clean == (dt.date(2026, 2, 22), dt.date(2026, 2, 28))
    assert windows.ready


def test_unknown_and_preannounced_updates_raise():
    with pytest.raises(WorkbenchError):
        update_windows("nope", REGISTRY, FIRST, LAST, T)
    with pytest.raises(WorkbenchError):
        update_windows("future", REGISTRY, FIRST, LAST, T)


def test_hit():
    segment = judge("folder", step_down)
    # before 7 * 1000, after 7 * 500; three days either side: 1500 / 3000.
    assert segment["before"] == [700, 7000]
    assert segment["after"] == [350, 3500]
    assert (segment["ratio"], segment["step"], segment["worst_normal_week"]) == (0.5, 0.5, 1.0)
    assert segment["verdict"] == HIT
    assert "note" not in segment


def test_page_and_country_get_drop_not_hit():
    assert judge("page", step_down)["verdict"] == DROP
    assert judge("country", step_down)["verdict"] == DROP


def test_fall_before_the_release_is_not_a_step():
    def fell_early(day):
        return 1000 if day < dt.date(2026, 3, 12) else 500

    segment = judge("folder", fell_early)
    # before: 4 * 1000 + 3 * 500 = 5500, after 3500 -> 0.64; but 1500 / 1500 at the step.
    assert (segment["ratio"], segment["step"]) == (0.64, 1.0)
    assert segment["verdict"] == NO_SIGNS
    assert segment["note"] == NOTE_NO_STEP


def test_drop_no_worse_than_an_earlier_week():
    def with_dip(day):
        if dt.date(2026, 2, 8) <= day <= dt.date(2026, 2, 14):
            return 300
        return step_down(day)

    segment = judge("folder", with_dip)
    # Week 02-08..14 (2100) against 02-01..07 (7000) = 0.3, below the 0.5 now.
    assert segment["worst_normal_week"] == 0.3
    assert segment["verdict"] == NO_SIGNS
    assert segment["note"] == NOTE_SEEN_BEFORE


def test_zero_week_counts_as_worst_week():
    # The original wrote `ratio < (worst or 1)`, so a 0.0 week counted as no data and the
    # verdict became "hit".
    def with_empty_week(day):
        if dt.date(2026, 2, 8) <= day <= dt.date(2026, 2, 14):
            return 0
        return step_down(day)

    segment = judge("folder", with_empty_week)
    assert segment["worst_normal_week"] == 0.0
    assert segment["verdict"] == NO_SIGNS
    assert segment["note"] == NOTE_SEEN_BEFORE


def test_after_window_not_complete():
    segment = judge("site", step_down, last_day=dt.date(2026, 3, 25))
    assert segment["after"] is None
    assert segment["verdict"] == INSUFFICIENT


def test_small_segments_are_hidden_but_site_is_not():
    def small(day):
        return 40  # 280 a week, under update_min_impr = 300

    assert judge("folder", small) is None
    assert judge("site", small)["verdict"] == INSUFFICIENT
