import pytest

from seo_workbench.analysis.ctr import (
    band_median,
    ctr_curve,
    is_brand,
    is_question,
    monthly_gain,
    position_bucket,
)


@pytest.mark.parametrize(
    ("position", "bucket"),
    [(0.4, 1), (1.49, 1), (2.5, 3), (3.5, 4), (4.5, 5), (5.51, 6), (19.99, 20)],
)
def test_position_bucket_rounds_half_up(position, bucket):
    # The original used round(), which rounds x.5 to the even neighbour: 2.5 -> 2, 3.5 -> 4.
    assert position_bucket(position) == bucket


def rows(bucket_ctrs):
    return [{"position": float(b), "ctr": c} for b, ctrs in bucket_ctrs.items() for c in ctrs]


def test_ctr_curve_borrows_from_group_when_bucket_is_thin():
    curve = ctr_curve(
        rows(
            {
                1: [0.30, 0.20],
                2: [0.15],
                3: [0.10, 0.08],
                4: [0.01, 0.02, 0.03, 0.04, 0.05, 0.06],
                5: [0.50, 0.60],
                6: [0.02, 0.03],
                7: [0.01, 0.02, 0.04],
            }
        )
    )
    # Positions 1-3 each have < 5 rows: all use the five values of the group, median 0.15.
    assert curve[1] == curve[2] == curve[3] == 0.15
    # Position 4 has six rows of its own: median of 0.01..0.06 is 0.035.
    assert curve[4] == pytest.approx(0.035)
    # Position 5 has two rows: borrows the 4-5 group (8 values), median of 0.04 and 0.05.
    assert curve[5] == pytest.approx(0.045)
    # Position 6 is its own group and has only 2 rows: no value.
    assert curve[6] is None
    # Position 7 has 3 rows (< 5) and is its own group: 3 rows are enough for a median.
    assert curve[7] == 0.02
    assert curve[8] is None


def test_band_median_uses_rounded_positions():
    data = [
        {"position": 2.6, "ctr": 0.1},
        {"position": 5.4, "ctr": 0.3},
        {"position": 5.6, "ctr": 0.9},
    ]
    assert band_median(data, 3, 5) == pytest.approx(0.2)
    assert band_median(data, 10, 12) is None


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("nord trail map", True),
        ("Nord tents", True),
        ("nord-trail jacket", True),
        ("nordic walking poles", False),
        ("ultranord", False),
    ],
)
def test_brand_matches_whole_words_only(query, expected):
    assert is_brand(query, ["nord"]) is expected


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("how to pitch a tent", True),
        ("kuidas telkida", True),
        ("сколько весит палатка", True),
        ("палатка ли нужна", True),
        ("howto tent", False),
        ("tent how to", False),
        ("", False),
    ],
)
def test_question_detection(query, expected):
    assert is_question(query) is expected


def test_monthly_gain():
    # 900 impressions * (0.05 - 0.02) / 3 months = 9.0
    assert monthly_gain({"impressions": 900, "ctr": 0.02}, 0.05, 3) == 9.0
    assert monthly_gain({"impressions": 900, "ctr": 0.08}, 0.05, 3) == 0.0
