"""Write a synthetic, deterministic snapshot for the fictional site example.com.

    python examples/make_sample.py --out sample

Creates ``<out>/sites.json`` and two snapshots under ``<out>/data/example/``:

* ``2026-12-15``: GSC query/page/query_page files only (the previous week's wins).
* ``2026-12-22``: GSC 90-day and 7-day files, daily series around Google updates,
  ``gsc_inspect.json``, ``crawl.jsonl``, ``robots.txt``, ``sitemap.txt``, ``psi.json``.

All numbers are invented. The scenarios are chosen so that every finding the analysis
can produce appears at least once. Standard library only, so the script also runs
against older versions of the tools.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import random
import zlib
from pathlib import Path

SEED = 20261222
DOMAIN = "example.com"
BASE = f"https://{DOMAIN}"
CURRENT_SNAPSHOT = dt.date(2026, 12, 22)
PREVIOUS_SNAPSHOT = dt.date(2026, 12, 15)
GSC_LAG_DAYS = 3
WINDOW_DAYS = 90

SITES = {
    "sites": {
        "example": {
            "domain": DOMAIN,
            "gsc": f"sc-domain:{DOMAIN}",
            "brand": ["nordtrail", "nord trail"],
        }
    }
}

# Expected CTR by rounded position, before per-query factors.
CTR_MODEL = {1: 0.28, 2: 0.16, 3: 0.11, 4: 0.08, 5: 0.06, 6: 0.045, 7: 0.035, 8: 0.028}

# (query, impressions over 90 days, position, ctr factor, [(page path, share)])
QUERIES = [
    ("how to pitch a tent", 2400, 4.2, 1.0, [("/en/guides/tent-pitching/", 1.0)]),
    ("tent pitching guide", 1800, 3.1, 1.1, [("/en/guides/tent-pitching/", 1.0)]),
    ("pitch tent in wind", 900, 9.4, 1.0, [("/en/guides/tent-pitching/", 1.0)]),
    (
        "tent setup tips",
        1500,
        6.3,
        1.0,
        [("/en/guides/tent-pitching/", 0.5), ("/en/blog/gear-list-2026/", 0.35), ("/", 0.15)],
    ),
    ("tent guy lines", 420, 12.6, 1.0, [("/en/guides/tent-pitching/", 1.0)]),
    ("kuidas telkida", 160, 7.8, 0.4, [("/en/guides/tent-pitching/", 1.0)]),
    ("hiking layering system", 2100, 2.4, 1.0, [("/en/guides/layering/", 1.0)]),
    ("base layer for hiking", 1300, 5.2, 0.3, [("/en/guides/layering/", 1.0)]),
    ("what to wear hiking in winter", 1700, 8.8, 0.9, [("/en/guides/layering/", 1.0)]),
    ("layering for cold weather", 640, 11.3, 1.0, [("/en/guides/layering/", 1.0)]),
    ("best water filter for hiking", 2600, 6.7, 1.0, [("/en/guides/water-filter/", 1.0)]),
    ("how does a water filter work", 880, 3.8, 0.5, [("/en/guides/water-filter/", 1.0)]),
    ("water filter vs purifier", 760, 14.2, 1.0, [("/en/guides/water-filter/", 1.0)]),
    ("backpacking water filter", 1100, 9.9, 1.0, [("/en/guides/water-filter/", 1.0)]),
    ("map reading basics", 1400, 2.2, 1.0, [("/en/guides/map-reading/", 1.0)]),
    ("how to read a topographic map", 1900, 4.6, 0.9, [("/en/guides/map-reading/", 1.0)]),
    ("contour lines explained", 1200, 1.8, 1.2, [("/en/guides/map-reading/", 1.0)]),
    ("compass and map", 520, 16.4, 1.0, [("/en/guides/map-reading/", 1.0)]),
    ("hiking knots", 1600, 3.4, 0.25, [("/en/guides/knots/", 1.0)]),
    ("taut line hitch", 1250, 2.9, 0.2, [("/en/guides/knots/", 1.0)]),
    ("bowline knot", 980, 5.3, 0.25, [("/en/guides/knots/", 1.0)]),
    ("knots for tarp", 340, 8.3, 1.0, [("/en/guides/knots/", 1.0)]),
    ("hiking first aid kit", 1150, 4.1, 1.0, [("/en/guides/first-aid-kit/", 1.0)]),
    ("first aid kit checklist", 860, 6.1, 1.0, [("/en/guides/first-aid-kit/", 1.0)]),
    ("what to put in a first aid kit", 690, 7.4, 0.6, [("/en/guides/first-aid-kit/", 1.0)]),
    (
        "winter hiking tips",
        2000,
        3.6,
        1.0,
        [("/en/blog/winter-hike/", 0.55), ("/en/guides/layering/", 0.45)],
    ),
    ("winter hike checklist", 700, 10.6, 1.0, [("/en/blog/winter-hike/", 1.0)]),
    ("hiking in snow", 1300, 5.8, 1.0, [("/en/blog/winter-hike/", 1.0)]),
    ("trail food ideas", 1450, 4.4, 1.0, [("/en/blog/trail-food/", 1.0)]),
    ("lightweight trail food", 820, 9.2, 1.0, [("/en/blog/trail-food/", 1.0)]),
    ("no cook hiking meals", 990, 2.7, 1.1, [("/en/blog/trail-food/", 1.0)]),
    ("hiking gear list", 2900, 5.4, 1.0, [("/en/blog/gear-list-2026/", 1.0)]),
    ("day hike gear list", 1350, 8.6, 1.0, [("/en/blog/gear-list-2026/", 1.0)]),
    ("hiking gear checklist 2026", 610, 3.3, 1.0, [("/en/blog/gear-list-2026/", 1.0)]),
    ("nordic walking poles", 1250, 7.3, 1.0, [("/en/blog/gear-list-2026/", 1.0)]),
    ("nordic walking technique", 430, 13.7, 1.0, [("/en/blog/gear-list-2026/", 1.0)]),
    ("rain gear for hiking", 1550, 6.9, 1.0, [("/en/blog/rain-gear/", 1.0)]),
    ("best rain jacket hiking", 2300, 12.2, 1.0, [("/en/blog/rain-gear/", 1.0)]),
    ("ponchos vs rain jacket", 540, 4.9, 1.0, [("/en/blog/rain-gear/", 1.0)]),
    ("hiking pace calculator", 1700, 1.6, 1.0, [("/en/tools/pace-calculator/", 1.0)]),
    ("naismith rule calculator", 900, 2.1, 1.0, [("/en/tools/pace-calculator/", 1.0)]),
    ("how long to hike 10 km", 1250, 6.2, 0.7, [("/en/tools/pace-calculator/", 1.0)]),
    (
        "packing list hiking",
        1100,
        7.1,
        1.0,
        [("/en/tools/packing-list/", 0.6), ("/en/blog/gear-list-2026/", 0.4)],
    ),
    ("backpacking packing list", 780, 11.8, 1.0, [("/en/tools/packing-list/", 1.0)]),
    ("zelt aufbauen", 1900, 2.6, 1.0, [("/de/guides/zelt-aufbauen/", 1.0)]),
    ("zelt aufbauen anleitung", 820, 4.3, 1.0, [("/de/guides/zelt-aufbauen/", 1.0)]),
    ("zelt bei wind aufbauen", 450, 10.2, 1.0, [("/de/guides/zelt-aufbauen/", 1.0)]),
    ("zwiebelprinzip wandern", 1300, 3.7, 1.0, [("/de/guides/schichten/", 1.0)]),
    ("kleidung wandern winter", 1600, 9.6, 1.0, [("/de/guides/schichten/", 1.0)]),
    ("winterwanderung tipps", 2200, 3.2, 1.0, [("/de/blog/winterwanderung/", 1.0)]),
    ("wandern im schnee", 1700, 5.6, 1.0, [("/de/blog/winterwanderung/", 1.0)]),
    ("nordtrail", 1900, 1.2, 1.0, [("/", 1.0)]),
    ("nord trail guides", 520, 1.4, 1.0, [("/", 1.0)]),
    ("nordtrail tent review", 310, 3.2, 1.0, [("/en/guides/tent-pitching/", 1.0)]),
    ("old trail map", 900, 6.4, 1.0, [("/en/guides/lost-page/", 1.0)]),
    ("hiking tag", 300, 18.3, 1.0, [("/en/tag/hiking/", 1.0)]),
]

# Long-tail variants: question words and modifiers on the main queries, low volume.
TAIL_SUFFIXES = [" for beginners", " uk", " reddit"]
TAIL_QUESTIONS = [
    ("why does my tent leak", "/en/guides/tent-pitching/", 70, 11.4),
    ("when to use a base layer", "/en/guides/layering/", 45, 9.1),
    ("is a water filter necessary", "/en/guides/water-filter/", 60, 8.4),
    ("can you hike in snow without spikes", "/en/blog/winter-hike/", 38, 12.8),
    ("which knot for a tarp", "/en/guides/knots/", 52, 6.6),
    ("should i bring a poncho", "/en/blog/rain-gear/", 25, 15.3),
]

PAGE_EXTRA = 1.3  # page totals include anonymised queries that never show up per query
# path -> (prev_clicks factor, prev_impressions factor, prev position delta)
DECAY_SCENARIOS = {
    "/en/blog/winter-hike/": (2.0, 1.05, -2.4),  # position fell
    "/en/guides/first-aid-kit/": (2.1, 1.7, -0.2),  # demand fell
    "/en/tools/pace-calculator/": (1.8, 1.0, 0.1),  # CTR fell at the same position
}
# path -> (prev impressions, prev clicks, current impressions)
DROPPED = {
    "/en/blog/old-post/": (820, 40, 0),
    "/en/blog/removed-post/": (450, 22, 2),
    "/en/blog/canonical-dup/": (640, 18, 4),
    "/de/blog/alt-seite/": (380, 12, 0),
    "/en/guides/lost-page/": (1180, 61, 3),
    "/en/blog/unchecked/": (260, 9, 1),
}
COUNTRIES = [("deu", 0.35), ("usa", 0.30), ("gbr", 0.20), ("est", 0.15)]


def shingle_signature(words: list[str], n: int = 4, k: int = 128) -> list[int]:
    return sorted(
        {zlib.crc32(" ".join(words[i : i + n]).encode()) for i in range(len(words) - n + 1)}
    )[:k]


def clean_position(value: float) -> float:
    """Two decimals, never exactly x.50: keeps rounding mode out of the reference numbers."""
    pos = round(max(1.0, value), 2)
    if round(pos * 100) % 100 == 50:
        pos = round(pos + 0.01, 2)
    return pos


def expected_ctr(position: float) -> float:
    return CTR_MODEL.get(max(1, int(position + 0.5)), 0.012)


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_json(path: Path, obj: object) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def daterange(start: dt.date, end: dt.date) -> list[dt.date]:
    return [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]


def periods(
    snapshot: dt.date, days: int
) -> tuple[tuple[dt.date, dt.date], tuple[dt.date, dt.date]]:
    end = snapshot - dt.timedelta(days=GSC_LAG_DAYS)
    current = (end - dt.timedelta(days=days - 1), end)
    previous = (current[0] - dt.timedelta(days=days), current[0] - dt.timedelta(days=1))
    return current, previous


METRIC_FIELDS = [
    "clicks",
    "impressions",
    "ctr",
    "position",
    "prev_clicks",
    "prev_impressions",
    "prev_ctr",
    "prev_position",
]


def metric_row(clicks, impressions, position, prev_clicks, prev_impressions, prev_position) -> dict:
    return {
        "clicks": clicks,
        "impressions": impressions,
        "ctr": round(clicks / impressions, 5) if impressions else 0,
        "position": position if impressions else "",
        "prev_clicks": prev_clicks,
        "prev_impressions": prev_impressions,
        "prev_ctr": round(prev_clicks / prev_impressions, 5) if prev_impressions else 0,
        "prev_position": prev_position if prev_impressions else "",
    }


def build_query_pages(rng: random.Random, variant: str) -> list[dict]:
    """One row per (query, page) with current and previous metrics."""
    rows = []
    specs = list(QUERIES)
    for query, impressions, position, factor, pages in QUERIES[:12]:
        for suffix in TAIL_SUFFIXES:
            specs.append(
                (query + suffix, int(impressions * 0.04), position + 3.1, factor, [pages[0]])
            )
    for query, path, impressions, position in TAIL_QUESTIONS:
        specs.append((query, impressions, position, 0.3, [(path, 1.0)]))
    for query, impressions, position, factor, pages in specs:
        if variant == "previous":
            if query.startswith("hiking knots"):
                factor = 1.0
            if query == "best water filter for hiking":
                factor = 0.3
                position = 4.4
        for index, (path, share) in enumerate(pages):
            page_impr = int(impressions * share * rng.uniform(0.9, 1.1))
            page_pos = clean_position(position + 2.7 * index + rng.uniform(-0.3, 0.3))
            page_clicks = round(
                page_impr * expected_ctr(page_pos) * factor * rng.uniform(0.85, 1.15)
            )
            if path in DROPPED:
                prev_impr, page_impr, page_clicks = page_impr, DROPPED[path][2], 0
                prev_clicks = round(prev_impr * expected_ctr(page_pos))
            else:
                prev_impr = int(page_impr * rng.uniform(0.75, 1.25))
                prev_clicks = round(prev_impr * expected_ctr(page_pos) * rng.uniform(0.8, 1.2))
            prev_pos = clean_position(page_pos + rng.uniform(-1.0, 1.0))
            rows.append(
                {
                    "query": query,
                    "page": BASE + path,
                    **metric_row(
                        page_clicks, page_impr, page_pos, prev_clicks, prev_impr, prev_pos
                    ),
                }
            )
    # A query seen only in the previous period, and one seen only in the current one.
    rows.append(
        {
            "query": "trail running shoes",
            "page": BASE + "/en/blog/gear-list-2026/",
            **metric_row(0, 0, "", 14, 520, 8.2),
        }
    )
    rows.append(
        {
            "query": "hiking poles height",
            "page": BASE + "/en/blog/gear-list-2026/",
            **metric_row(9, 240, 6.9, 0, 0, ""),
        }
    )
    return rows


def weighted_position(rows: list[dict], impr_key: str, pos_key: str) -> float | str:
    total = sum(r[impr_key] for r in rows)
    if not total:
        return ""
    return clean_position(sum(r[impr_key] * r[pos_key] for r in rows if r[impr_key]) / total)


def aggregate(rows: list[dict], key: str, extra: float = 1.0) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(row[key], []).append(row)
    out = []
    for name, group in groups.items():
        impressions = int(sum(r["impressions"] for r in group) * extra)
        clicks = int(sum(r["clicks"] for r in group) * (1 + (extra - 1) * 0.6))
        prev_impressions = int(sum(r["prev_impressions"] for r in group) * extra)
        prev_clicks = int(sum(r["prev_clicks"] for r in group) * (1 + (extra - 1) * 0.6))
        out.append(
            {
                key: name,
                **metric_row(
                    clicks,
                    impressions,
                    weighted_position(group, "impressions", "position"),
                    prev_clicks,
                    prev_impressions,
                    weighted_position(group, "prev_impressions", "prev_position"),
                ),
            }
        )
    return out


def apply_page_scenarios(pages: list[dict]) -> list[dict]:
    by_path = {row["page"].removeprefix(BASE): row for row in pages}
    for path, (click_factor, impr_factor, pos_delta) in DECAY_SCENARIOS.items():
        row = by_path[path]
        row.update(
            metric_row(
                row["clicks"],
                row["impressions"],
                row["position"],
                int(row["clicks"] * click_factor),
                int(row["impressions"] * impr_factor),
                clean_position(row["position"] + pos_delta),
            )
        )
    for path, (prev_impressions, prev_clicks, impressions) in DROPPED.items():
        row = by_path.get(path)
        position = row["position"] if row and row["position"] != "" else 9.3
        new_row = {
            "page": BASE + path,
            **metric_row(0, impressions, position, prev_clicks, prev_impressions, 6.8),
        }
        if row:
            row.update(new_row)
        else:
            pages.append(new_row)
    return sorted(pages, key=lambda r: -r["impressions"])


def totals(rows: list[dict], prefix: str = "") -> dict:
    clicks = sum(r[prefix + "clicks"] for r in rows)
    impressions = sum(r[prefix + "impressions"] for r in rows)
    position = weighted_position(rows, prefix + "impressions", prefix + "position")
    return {
        "clicks": clicks,
        "impressions": impressions,
        "ctr": round(clicks / impressions, 5) if impressions else 0,
        "position": position,
    }


def write_gsc_period_files(snapshot_dir: Path, rng: random.Random, variant: str) -> list[dict]:
    snapshot = PREVIOUS_SNAPSHOT if variant == "previous" else CURRENT_SNAPSHOT
    current, previous = periods(snapshot, WINDOW_DAYS)
    query_pages = sorted(build_query_pages(rng, variant), key=lambda r: -r["impressions"])
    queries = sorted(aggregate(query_pages, "query"), key=lambda r: -r["impressions"])
    pages = apply_page_scenarios(aggregate(query_pages, "page", PAGE_EXTRA))
    write_csv(snapshot_dir / "gsc_query.csv", queries, ["query", *METRIC_FIELDS])
    write_csv(snapshot_dir / "gsc_page.csv", pages, ["page", *METRIC_FIELDS])
    write_csv(snapshot_dir / "gsc_query_page.csv", query_pages, ["query", "page", *METRIC_FIELDS])
    current_totals, previous_totals = totals(pages), totals(pages, "prev_")
    meta = {
        "site": "example",
        "property": f"sc-domain:{DOMAIN}",
        "days": WINDOW_DAYS,
        "current": [str(current[0]), str(current[1])],
        "previous": [str(previous[0]), str(previous[1])],
        "current_totals": current_totals,
        "previous_totals": previous_totals,
        "rows_query": len(queries),
        "query_coverage": {
            m: round(sum(r[m] for r in queries) / current_totals[m], 3)
            for m in ("clicks", "impressions")
        },
        "rows_page": len(pages),
        "rows_query_page": len(query_pages),
    }
    write_json(snapshot_dir / "gsc_meta.json", meta)
    return pages


# Daily multipliers per page path, as a function of the date.
CORE_RELEASE, CORE_DONE = dt.date(2026, 11, 10), dt.date(2026, 11, 24)


def blog_effect(day: dt.date) -> float:
    if day < CORE_RELEASE:
        return 1.0
    if day > CORE_DONE:
        return 0.5
    return 1.0 - 0.5 * (day - CORE_RELEASE).days / (CORE_DONE - CORE_RELEASE).days


def daily_effect(path: str, day: dt.date) -> float:
    if path == "/de/blog/winterwanderung/":
        if dt.date(2026, 10, 13) <= day <= dt.date(2026, 10, 19):
            return 0.2  # an outage week long before the update
        return 0.6 if day >= dt.date(2026, 11, 12) else 1.0
    if path.startswith("/en/blog/"):
        return blog_effect(day)
    if path == "/en/guides/map-reading/":
        return 0.35 if day >= dt.date(2026, 11, 12) else 1.0
    if path.startswith("/en/tools/"):
        return 0.4 if day >= dt.date(2026, 11, 6) else 1.0
    return 1.0


def write_daily_files(snapshot_dir: Path, rng: random.Random, pages: list[dict]) -> None:
    current, previous = periods(CURRENT_SNAPSHOT, WINDOW_DAYS)
    daily_page_rows, site_by_day = [], {}
    for row in pages:
        path = row["page"].removeprefix(BASE)
        if path in DROPPED or not row["impressions"]:
            continue
        base_impr = row["impressions"] / WINDOW_DAYS
        base_ctr = row["clicks"] / row["impressions"]
        for day in daterange(*current):
            weekday = 0.8 if day.weekday() >= 5 else 1.08
            impressions = round(
                base_impr * weekday * daily_effect(path, day) * rng.uniform(0.92, 1.08)
            )
            if impressions <= 0:
                continue
            clicks = round(impressions * base_ctr * rng.uniform(0.8, 1.2))
            position = clean_position(row["position"] + rng.uniform(-0.6, 0.6))
            daily_page_rows.append(
                {
                    "date": str(day),
                    "page": row["page"],
                    "clicks": clicks,
                    "impressions": impressions,
                    "position": position,
                }
            )
            day_total = site_by_day.setdefault(str(day), [0, 0])
            day_total[0] += clicks
            day_total[1] += impressions
    write_csv(
        snapshot_dir / "gsc_daily_page.csv",
        daily_page_rows,
        ["date", "page", "clicks", "impressions", "position"],
    )
    site_rows, country_rows = [], []
    baseline = [
        sum(v[0] for v in site_by_day.values()) / WINDOW_DAYS,
        sum(v[1] for v in site_by_day.values()) / WINDOW_DAYS,
    ]
    for day in daterange(previous[0], current[1]):
        clicks, impressions = site_by_day.get(
            str(day),
            [
                round(baseline[0] * rng.uniform(0.9, 1.1)),
                round(baseline[1] * rng.uniform(0.9, 1.1)),
            ],
        )
        site_rows.append(
            {
                "date": str(day),
                "clicks": clicks,
                "impressions": impressions,
                "position": clean_position(rng.uniform(6.5, 7.5)),
            }
        )
        if day >= current[0]:
            for country, share in COUNTRIES:
                country_rows.append(
                    {
                        "date": str(day),
                        "country": country,
                        "clicks": round(clicks * share * rng.uniform(0.9, 1.1)),
                        "impressions": round(impressions * share * rng.uniform(0.9, 1.1)),
                        "position": clean_position(rng.uniform(5.0, 9.0)),
                    }
                )
    write_csv(
        snapshot_dir / "gsc_daily.csv", site_rows, ["date", "clicks", "impressions", "position"]
    )
    write_csv(
        snapshot_dir / "gsc_daily_country.csv",
        country_rows,
        ["date", "country", "clicks", "impressions", "position"],
    )


def write_weekly_files(snapshot_dir: Path, rng: random.Random, pages: list[dict]) -> None:
    current, previous = periods(CURRENT_SNAPSHOT, 7)
    query_rows = []
    for query, impressions, position, _factor, _pages in QUERIES:
        week_impr = int(impressions / 13 * rng.uniform(0.7, 1.3))
        clicks = round(week_impr * expected_ctr(position) * rng.uniform(0.5, 1.5))
        prev_clicks = round(week_impr * expected_ctr(position) * rng.uniform(0.5, 1.5))
        query_rows.append(
            {
                "query": query,
                **metric_row(
                    clicks,
                    week_impr,
                    clean_position(position + rng.uniform(-0.5, 0.5)),
                    prev_clicks,
                    int(week_impr * rng.uniform(0.8, 1.2)),
                    clean_position(position + rng.uniform(-0.5, 0.5)),
                ),
            }
        )
    page_rows = []
    for row in pages:
        if not row["impressions"]:
            continue
        week_impr = int(row["impressions"] / 13 * rng.uniform(0.7, 1.3))
        base_ctr = row["clicks"] / row["impressions"]
        page_rows.append(
            {
                "page": row["page"],
                **metric_row(
                    round(week_impr * base_ctr * rng.uniform(0.5, 1.5)),
                    week_impr,
                    row["position"],
                    round(week_impr * base_ctr * rng.uniform(0.5, 1.5)),
                    int(week_impr * rng.uniform(0.8, 1.2)),
                    clean_position(row["position"] + rng.uniform(-0.8, 0.8)),
                ),
            }
        )
    query_rows.sort(key=lambda r: -r["impressions"])
    page_rows.sort(key=lambda r: -r["impressions"])
    write_csv(snapshot_dir / "gsc_d7_query.csv", query_rows, ["query", *METRIC_FIELDS])
    write_csv(snapshot_dir / "gsc_d7_page.csv", page_rows, ["page", *METRIC_FIELDS])
    write_json(
        snapshot_dir / "gsc_d7_meta.json",
        {
            "site": "example",
            "property": f"sc-domain:{DOMAIN}",
            "days": 7,
            "current": [str(current[0]), str(current[1])],
            "previous": [str(previous[0]), str(previous[1])],
            "current_totals": totals(page_rows),
            "previous_totals": totals(page_rows, "prev_"),
        },
    )


def write_inspect(snapshot_dir: Path) -> None:
    def item(path, **fields):
        base = {
            "url": BASE + path,
            "http_status": 200,
            "redirects": [],
            "final_url": BASE + path,
            "verdict": "PASS",
            "coverageState": "Submitted and indexed",
            "robotsTxtState": "ALLOWED",
            "indexingState": "INDEXING_ALLOWED",
            "pageFetchState": "SUCCESSFUL",
            "lastCrawlTime": "2026-12-10T08:00:00Z",
            "googleCanonical": BASE + path,
            "userCanonical": BASE + path,
        }
        base.update(fields)
        return base

    write_json(
        snapshot_dir / "gsc_inspect.json",
        [
            item(
                "/en/blog/old-post/",
                redirects=[301],
                final_url=BASE + "/en/blog/trail-food/",
                coverageState="Page with redirect",
            ),
            item("/en/blog/removed-post/", http_status=404, coverageState="Not found (404)"),
            item(
                "/en/blog/canonical-dup/",
                googleCanonical=BASE + "/en/blog/gear-list-2026/",
                coverageState="Duplicate, Google chose different canonical than user",
            ),
            item(
                "/de/blog/alt-seite/",
                indexingState="BLOCKED_BY_META_TAG",
                coverageState="Excluded by 'noindex' tag",
            ),
            item("/en/guides/lost-page/", coverageState="Crawled - currently not indexed"),
        ],
    )


# ---- crawl ---------------------------------------------------------------------------------

SYLLABLES = ["ka", "lo", "mi", "ne", "ra", "su", "ti", "va", "do", "pe", "an", "or", "el", "us"]


def make_vocabulary(rng: random.Random, size: int = 600) -> list[str]:
    words = set()
    while len(words) < size:
        words.add("".join(rng.choice(SYLLABLES) for _ in range(rng.randint(2, 4))))
    return sorted(words)


def body_words(rng: random.Random, vocab: list[str], count: int) -> list[str]:
    return [rng.choice(vocab) for _ in range(count)]


def mutate(rng: random.Random, vocab: list[str], words: list[str], share: float) -> list[str]:
    return [rng.choice(vocab) if rng.random() < share else w for w in words]


def page_record(path: str, words: list[str], **fields) -> dict:
    url = BASE + path
    title = fields.pop("title", f"{path.strip('/').split('/')[-1] or 'Home'} | NordTrail")
    description = fields.pop("description", f"Practical notes on {path.strip('/') or 'hiking'}.")
    record = {
        "url": url,
        "status": 200,
        "final_url": url,
        "ms": 180,
        "redirects": [],
        "bytes": 24000 + len(words) * 7,
        "x_robots": fields.pop("x_robots", ""),
        "title": title,
        "title_len": len(title),
        "description": description,
        "desc_len": len(description) if description is not None else None,
        "robots": fields.pop("robots", ""),
        "canonical": fields.pop("canonical", url),
        "h1": fields.pop("h1", [title.split(" | ")[0]]),
        "hreflang": fields.pop("hreflang", []),
        "jsonld": fields.pop("jsonld", ["WebPage"]),
        "words_body": len(words),
        "sig": shingle_signature(words),
        "article": fields.pop("article", None),
        "faq_hidden": fields.pop("faq_hidden", []),
        "nosnippet_tags": fields.pop("nosnippet_tags", 0),
        "links": [],
    }
    record.update(fields)
    return record


def article(
    author, visible=True, published="2026-03-02", modified="2026-11-02", page_modified=None
):
    return {
        "author": author,
        "author_ref": json.dumps(
            [{"@id": "#nobody"}] if not author else [{"name": a} for a in author]
        ),
        "author_visible": visible,
        "published": published,
        "modified": modified,
        "page_modified": page_modified or modified,
    }


def build_crawl(rng: random.Random) -> tuple[list[dict], list[str]]:
    vocab = make_vocabulary(rng)
    gear_words = body_words(rng, vocab, 820)
    rain_words = body_words(rng, vocab, 640)
    nav = ["/", "/about/", "/en/guides/tent-pitching/", "/en/blog/gear-list-2026/"]
    long_title = "The complete hiking gear list for 2026: every item, weight and price compared"
    records = [
        page_record(
            "/",
            body_words(rng, vocab, 420),
            title="NordTrail | hiking guides",
            jsonld=["WebSite", "Organization"],
        ),
        page_record("/about/", body_words(rng, vocab, 120), h1=[], title="About | NordTrail"),
        page_record(
            "/contact/", body_words(rng, vocab, 60), jsonld=[], title="Contact | NordTrail"
        ),
        page_record(
            "/en/guides/tent-pitching/",
            body_words(rng, vocab, 1100),
            hreflang=[
                ["en", BASE + "/en/guides/tent-pitching/"],
                ["de", BASE + "/de/guides/zelt-aufbauen/"],
            ],
            jsonld=["Article", "FAQPage"],
            faq_hidden=["Can you pitch a tent in the rain?"],
            article=article(["Mara Field"]),
        ),
        page_record(
            "/en/guides/layering/",
            body_words(rng, vocab, 900),
            description="A long description of layering for hiking. " * 5,
            hreflang=[
                ["en", BASE + "/en/guides/layering/"],
                ["de", BASE + "/de/guides/schichten/"],
            ],
            nosnippet_tags=2,
        ),
        page_record(
            "/en/guides/water-filter/", body_words(rng, vocab, 760), robots="max-snippet:50"
        ),
        page_record(
            "/en/guides/map-reading/",
            body_words(rng, vocab, 680),
            title="Hiking guides | NordTrail",
        ),
        page_record(
            "/en/guides/knots/",
            body_words(rng, vocab, 540),
            title="Hiking guides | NordTrail",
            description=None,
        ),
        page_record("/en/guides/first-aid-kit/", body_words(rng, vocab, 610)),
        page_record(
            "/en/blog/winter-hike/",
            body_words(rng, vocab, 980),
            jsonld=["BlogPosting"],
            article=article([]),
        ),
        page_record(
            "/en/blog/trail-food/",
            body_words(rng, vocab, 720),
            jsonld=["INVALID"],
            x_robots="nosnippet",
            article=article(["Mara Field"], visible=False),
        ),
        page_record(
            "/en/blog/gear-list-2026/",
            gear_words,
            title=long_title,
            article=article(["Jon Brook"], page_modified="2026-12-01"),
        ),
        page_record(
            "/en/blog/canonical-dup/",
            mutate(rng, vocab, gear_words, 0.03),
            canonical=BASE + "/en/blog/gear-list-2026/",
        ),
        page_record(
            "/en/blog/rain-gear/",
            rain_words,
            h1=["Rain gear", "Ponchos"],
            article=article(["Jon Brook"], published=None, modified=None),
        ),
        page_record("/en/blog/rain-gear-2025/", mutate(rng, vocab, rain_words, 0.2)),
        page_record(
            "/en/tools/pace-calculator/",
            body_words(rng, vocab, 300),
            description="Hiking tools by NordTrail.",
        ),
        page_record(
            "/en/tools/packing-list/",
            mutate(rng, vocab, gear_words, 0.04),
            description="Hiking tools by NordTrail.",
        ),
        page_record(
            "/de/guides/zelt-aufbauen/",
            body_words(rng, vocab, 870),
            hreflang=[
                ["de", BASE + "/de/guides/zelt-aufbauen/"],
                ["en", BASE + "/en/guides/tent-pitching/"],
            ],
        ),
        page_record(
            "/de/guides/schichten/",
            body_words(rng, vocab, 650),
            hreflang=[["de", BASE + "/de/guides/schichten/"]],
        ),
        page_record("/de/blog/winterwanderung/", body_words(rng, vocab, 700)),
        page_record("/de/blog/alt-seite/", body_words(rng, vocab, 400), robots="noindex,follow"),
    ]
    by_path = {r["url"].removeprefix(BASE): r for r in records}
    topical = {
        "/en/guides/tent-pitching/": [
            "/en/guides/layering/",
            "/en/guides/knots/",
            "/de/guides/zelt-aufbauen/",
        ],
        "/en/guides/layering/": ["/en/blog/winter-hike/", "/en/guides/first-aid-kit/"],
        "/en/blog/winter-hike/": [
            "/en/blog/removed-post/",
            "/en/blog/rain-gear/",
            "/en/guides/water-filter/",
        ],
        "/en/blog/gear-list-2026/": [
            "/en/blog/old-post/",
            "/en/blog/old-gear/",
            "/en/tools/pace-calculator/",
        ],
        "/en/blog/trail-food/": [
            "/en/guides/map-reading/",
            "/en/guides/broken/",
            "https://other.example.net/",
        ],
        "/de/guides/zelt-aufbauen/": [
            "/de/guides/schichten/",
            "/de/blog/winterwanderung/",
            "/de/blog/alt-seite/",
        ],
        "/en/blog/rain-gear/": ["/en/blog/rain-gear-2025/", "/en/blog/canonical-dup/"],
    }
    for path, record in by_path.items():
        targets = [t for t in nav if t != path] + topical.get(path, [])
        for target in targets:
            if target.startswith("http"):
                continue  # off-site links are dropped by the crawler
            record["links"].append(
                {"to": BASE + target, "anchor": target.strip("/") or "home", "nofollow": False}
            )
    by_path["/en/guides/knots/"]["links"].append(
        {"to": BASE + "/en/guides/first-aid-kit/", "anchor": "first aid", "nofollow": True}
    )
    records += [
        {
            "url": BASE + "/en/blog/old-post/",
            "status": 200,
            "final_url": BASE + "/en/blog/trail-food/",
            "ms": 240,
            "redirects": [301],
            "bytes": 29000,
            "x_robots": "",
            **{
                k: v
                for k, v in by_path["/en/blog/trail-food/"].items()
                if k not in ("url", "status", "final_url", "ms", "redirects", "bytes", "x_robots")
            },
        },
        {
            "url": BASE + "/en/blog/old-gear/",
            "status": 200,
            "final_url": BASE + "/en/blog/gear-list-2026/",
            "ms": 410,
            "redirects": [301, 301],
            "bytes": 31000,
            "x_robots": "",
            **{
                k: v
                for k, v in by_path["/en/blog/gear-list-2026/"].items()
                if k not in ("url", "status", "final_url", "ms", "redirects", "bytes", "x_robots")
            },
        },
        {
            "url": BASE + "/en/blog/removed-post/",
            "status": 404,
            "final_url": BASE + "/en/blog/removed-post/",
            "ms": 90,
            "redirects": [],
            "bytes": 3100,
            "x_robots": "",
        },
        {
            "url": BASE + "/en/guides/broken/",
            "status": "ERR",
            "error": "Read timed out. (read timeout=30)",
        },
    ]
    sitemap_paths = [
        "/",
        "/about/",
        "/contact/",
        "/en/guides/tent-pitching/",
        "/en/guides/layering/",
        "/en/guides/water-filter/",
        "/en/guides/map-reading/",
        "/en/guides/knots/",
        "/en/guides/first-aid-kit/",
        "/en/guides/archive-2019/",
        "/en/blog/winter-hike/",
        "/en/blog/trail-food/",
        "/en/blog/gear-list-2026/",
        "/en/blog/canonical-dup/",
        "/en/blog/rain-gear/",
        "/en/blog/old-post/",
        "/en/blog/removed-post/",
        "/en/tools/pace-calculator/",
        "/en/tools/packing-list/",
        "/de/guides/zelt-aufbauen/",
        "/de/guides/schichten/",
        "/de/blog/winterwanderung/",
        "/de/blog/alt-seite/",
    ]
    sitemap = [BASE + p for p in sitemap_paths]
    in_sitemap = set(sitemap)
    for record in records:
        record["in_sitemap"] = record["url"] in in_sitemap
    return records, sitemap


ROBOTS = """User-agent: *
Disallow: /search/

User-agent: GPTBot
Disallow: /

User-agent: CCBot
Disallow: /

Sitemap: https://example.com/sitemap.xml
"""

PSI = [
    {
        "url": BASE + "/",
        "lab_score": 91,
        "field_scope": "origin",
        "lcp_ms": 2100,
        "inp_ms": 140,
        "cls_x100": 3,
        "field_verdict": "FAST",
    },
    {"url": BASE + "/en/guides/tent-pitching/", "lab_score": 78, "field_scope": None},
]


def write_sample(out: Path) -> Path:
    rng = random.Random(SEED)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "sites.json", SITES)
    site_dir = out / "data" / "example"

    previous_dir = site_dir / str(PREVIOUS_SNAPSHOT)
    previous_dir.mkdir(parents=True, exist_ok=True)
    write_gsc_period_files(previous_dir, random.Random(SEED + 1), "previous")

    current_dir = site_dir / str(CURRENT_SNAPSHOT)
    current_dir.mkdir(parents=True, exist_ok=True)
    pages = write_gsc_period_files(current_dir, rng, "current")
    write_daily_files(current_dir, rng, pages)
    write_weekly_files(current_dir, rng, pages)
    write_inspect(current_dir)
    records, sitemap = build_crawl(rng)
    with open(current_dir / "crawl.jsonl", "w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    (current_dir / "sitemap.txt").write_text("\n".join(sitemap), encoding="utf-8")
    (current_dir / "robots.txt").write_text(ROBOTS, encoding="utf-8")
    write_json(current_dir / "psi.json", PSI)
    return current_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("sample"), help="output folder")
    args = parser.parse_args()
    current = write_sample(args.out)
    print(f"wrote {args.out / 'sites.json'} and snapshots under {current.parent}")


if __name__ == "__main__":
    main()
