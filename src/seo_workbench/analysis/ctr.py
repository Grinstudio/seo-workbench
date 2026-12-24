"""The site's own CTR curve and the query classifiers built on it."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from statistics import median

from ..config import QUESTION_PARTICLE, QUESTION_WORDS

CURVE_POSITIONS = range(1, 21)
MIN_BUCKET_ROWS = 5  # fewer rows than this in a position: borrow from the neighbouring group
MIN_MEDIAN_ROWS = 3  # fewer rows than this even after borrowing: no value for the position


def position_bucket(position: float) -> int:
    """Round an average position half-up to a whole position, never below 1."""
    return max(1, math.floor(position + 0.5))


def _borrow_group(bucket: int) -> tuple[int, ...]:
    if bucket <= 3:
        return (1, 2, 3)
    if bucket <= 5:
        return (4, 5)
    return (bucket,)


def ctr_curve(rows: Iterable[dict]) -> dict[int, float | None]:
    """Median CTR per rounded position 1-20, from the site's own rows.

    A position with fewer than five rows uses all rows of its group (1-3 or 4-5) instead;
    positions below 6 are steep enough that a single neighbour would distort them less than
    noise does. A position with fewer than three rows even then has no value.
    """
    by_bucket: dict[int, list[float]] = defaultdict(list)
    for row in rows:
        by_bucket[position_bucket(row["position"])].append(row["ctr"])
    curve: dict[int, float | None] = {}
    for bucket in CURVE_POSITIONS:
        values = by_bucket.get(bucket, [])
        if len(values) < MIN_BUCKET_ROWS:
            values = [
                v for group_bucket in _borrow_group(bucket) for v in by_bucket.get(group_bucket, [])
            ]
        curve[bucket] = median(values) if len(values) >= MIN_MEDIAN_ROWS else None
    return curve


def band_median(rows: Iterable[dict], low: int, high: int) -> float | None:
    """Median CTR of the rows whose rounded position is within [low, high]."""
    values = [row["ctr"] for row in rows if low <= position_bucket(row["position"]) <= high]
    return median(values) if values else None


def is_brand(query: str, brand_terms: Sequence[str]) -> bool:
    """True if a brand term occurs as a whole word or phrase ("kett" does not match "kettle")."""
    query = query.lower()
    return any(re.search(rf"(?<!\w){re.escape(term)}(?!\w)", query) for term in brand_terms)


def is_question(query: str) -> bool:
    lowered = query.lower()
    words = lowered.split()
    return bool(words) and (words[0] in QUESTION_WORDS or QUESTION_PARTICLE in f" {lowered} ")


def monthly_gain(row: dict, target_ctr: float, months: int) -> float:
    """Extra clicks per month if the row's CTR rose to ``target_ctr``; never negative."""
    return round(max(0.0, row["impressions"] * (target_ctr - row["ctr"]) / months), 1)
