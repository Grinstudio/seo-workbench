"""Did a Google update hit the site? Before/after windows per segment, with a normal-week control.

For each segment (site, language, folder, country, page) the impressions of the seven days
before the release are compared with the seven days after the rollout completed. The verdict
"hit" needs all three:

1. a big drop: after / before <= 1 - update_drop;
2. a step at the update: the three days after completion against the three days before the
   release fall by the same margin, so a slow slide is not blamed on the update;
3. worse than any normal week: the drop is larger than the worst week-over-week change in
   the weeks before the release.

"hit" is only given to the site, languages and folders. Single pages and countries that fall
that much are reported as "drop": some always do, so one of them is a lead, not a verdict.
Page rows include brand traffic. When another rollout overlaps the windows it is named, and the
cause cannot be separated by dates. This is a correlation in time, not proof.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from importlib import resources
from itertools import pairwise
from pathlib import Path

from ..config import DEFAULT_THRESHOLDS, Thresholds
from ..errors import WorkbenchError

INSUFFICIENT = "insufficient data"
HIT = "hit"
NO_SIGNS = "no signs"
DROP = "drop"
NOTE_NO_STEP = "fell without a step at the update"
NOTE_SEEN_BEFORE = "such weeks happened before"

KIND_ORDER = {"site": 0, "language": 1, "folder": 2, "country": 3, "page": 4}
LANGUAGE_SEGMENT = re.compile(r"[a-z]{2}(-[a-z]{2,4})?", re.I)

Window = tuple[dt.date, dt.date]
Series = dict[str, list[float]]  # ISO date -> [clicks, impressions]


def load_registry(path: Path | None = None) -> dict[str, dict]:
    """Known Google updates by name; the bundled list unless a path is given."""
    if path is None:
        text = (
            resources.files("seo_workbench")
            .joinpath("data/google_updates.json")
            .read_text(encoding="utf-8")
        )
    else:
        text = Path(path).read_text(encoding="utf-8")
    return {update["name"]: update for update in json.loads(text)["updates"]}


def url_group(url: str) -> tuple[str, str]:
    """(language, folder) from the path: '/de/tools/x' -> ('de', '/tools/').

    Without a language prefix the language is 'root'. A page directly under the language (or
    the root) is '(top level)'. Any two-letter first segment counts as a language.
    """
    path = re.sub(r"^https?://[^/]+", "", url).split("?")[0]
    segments = [s for s in path.split("/") if s]
    language = "root"
    if segments and LANGUAGE_SEGMENT.fullmatch(segments[0]):
        language = segments.pop(0).lower()
    folder = f"/{segments[0]}/" if len(segments) > 1 else "(top level)"
    return language, folder


def _day(base: dt.date, offset: int) -> dt.date:
    return base + dt.timedelta(days=offset)


def _date(value: str | None) -> dt.date | None:
    return dt.date.fromisoformat(value) if value else None


@dataclass(frozen=True)
class UpdateWindows:
    release: dt.date
    completed: dt.date | None
    before: Window
    after: Window | None
    clean: Window | None  # most recent full week before the release with no other rollout
    ready: bool  # the after window is fully inside the data
    overlaps: list[str]
    first_day: dt.date
    last_day: dt.date


def update_windows(
    name: str,
    registry: dict[str, dict],
    first_day: dt.date,
    last_day: dt.date,
    thresholds: Thresholds = DEFAULT_THRESHOLDS,
) -> UpdateWindows:
    if name not in registry:
        raise WorkbenchError(f"unknown update '{name}'. Known: {', '.join(registry)}")
    update = registry[name]
    if not update["released"]:
        raise WorkbenchError(f"{name} is only pre-announced: nothing to compare")
    days = thresholds.update_days
    release, completed = _date(update["released"]), _date(update["completed"])
    if _day(release, -days) < first_day:
        raise WorkbenchError(
            f"daily data starts {first_day}: too late for {name}; use an older snapshot (--date)"
        )
    before = (_day(release, -days), _day(release, -1))
    after = (_day(completed, 1), _day(completed, days)) if completed else None
    other_rollouts = [
        (other["name"], _date(other["released"]), _date(other["completed"]) or last_day)
        for other in registry.values()
        if other["released"] and other["name"] != name
    ]

    def rollouts_within(start: dt.date, end: dt.date) -> list[str]:
        return [n for n, began, ended in other_rollouts if began <= end and ended >= start]

    overlaps = sorted(set(rollouts_within(before[0], after[1] if after else last_day)))
    clean = None
    for offset in range(1, (release - first_day).days - days + 2):
        window = (_day(release, -offset - days + 1), _day(release, -offset))
        if not rollouts_within(*window):
            clean = window
            break
    return UpdateWindows(
        release=release,
        completed=completed,
        before=before,
        after=after,
        clean=clean,
        ready=bool(after) and after[1] <= last_day,
        overlaps=overlaps,
        first_day=first_day,
        last_day=last_day,
    )


def build_segments(
    daily_pages: Sequence[dict],
    daily_site: Sequence[dict],
    daily_countries: Sequence[dict],
    domain: str,
    first_day: dt.date,
) -> dict[tuple[str, str], Series]:
    """Daily clicks and impressions per segment. Language, folder and page sums come from the
    page rows; the site and country series are GSC's own totals."""
    segments: dict[tuple[str, str], Series] = {}
    for row in daily_pages:
        language, folder = url_group(row["page"])
        for key in (("language", language), ("folder", folder), ("page", row["page"])):
            day = segments.setdefault(key, {}).setdefault(row["date"], [0, 0])
            day[0] += row["clicks"]
            day[1] += row["impressions"]
    for row in daily_site:
        if dt.date.fromisoformat(row["date"]) >= first_day:
            segments.setdefault(("site", domain), {})[row["date"]] = [
                row["clicks"],
                row["impressions"],
            ]
    for row in daily_countries:
        segments.setdefault(("country", row["country"]), {})[row["date"]] = [
            row["clicks"],
            row["impressions"],
        ]
    return segments


def window_total(series: Series, window: Window, metric: int) -> int:
    """Sum of one metric (0 clicks, 1 impressions) over the days of a window that have data."""
    start, end = window
    dates = (str(_day(start, i)) for i in range((end - start).days + 1))
    return int(sum(series[d][metric] for d in dates if d in series))


def worst_normal_week(series: Series, windows: UpdateWindows, t: Thresholds) -> float | None:
    """Smallest week-over-week impressions ratio before the release (weeks with enough data)."""
    days, release = t.update_days, windows.release
    weeks = [
        window_total(series, (_day(release, -days * (i + 1)), _day(release, -days * i - 1)), 1)
        for i in range((release - windows.first_day).days // days)
    ]
    ratios = [later / earlier for later, earlier in pairwise(weeks) if earlier >= t.update_min_impr]
    return round(min(ratios), 2) if ratios else None


def judge_segment(
    kind: str, obj: str, series: Series, windows: UpdateWindows, t: Thresholds
) -> dict | None:
    """Before/after numbers and the verdict for one segment; None if it is too small to show."""
    before = [window_total(series, windows.before, m) for m in (0, 1)]
    if before[1] < t.update_min_impr and kind != "site":
        return None
    clean = [window_total(series, windows.clean, m) for m in (0, 1)] if windows.clean else None
    segment = {
        "kind": kind,
        "object": obj,
        "before": before,
        "after": None,
        "clean": clean,
        "worst_normal_week": worst_normal_week(series, windows, t),
    }
    if windows.ready:
        segment["after"] = [window_total(series, windows.after, m) for m in (0, 1)]
        segment["ratio"] = round(segment["after"][1] / before[1], 2) if before[1] else None
        step_days = t.update_step_days
        just_before = window_total(
            series, (_day(windows.release, -step_days), _day(windows.release, -1)), 1
        )
        just_after = window_total(
            series, (_day(windows.completed, 1), _day(windows.completed, step_days)), 1
        )
        segment["step"] = round(just_after / just_before, 2) if just_before else None
    if not windows.ready or before[1] < t.update_min_impr:
        segment["verdict"] = INSUFFICIENT
        return segment
    limit = 1 - t.update_drop
    big_drop = segment["ratio"] <= limit
    step = segment["step"] is not None and segment["step"] <= limit
    worst = segment["worst_normal_week"]
    beyond_normal = worst is None or segment["ratio"] < worst
    verdict = HIT if big_drop and step and beyond_normal else NO_SIGNS
    if kind in ("page", "country") and verdict == HIT:
        verdict = DROP
    segment["verdict"] = verdict
    if big_drop and verdict == NO_SIGNS:
        segment["note"] = NOTE_NO_STEP if not step else NOTE_SEEN_BEFORE
    return segment


def _format_window(window: Window | None) -> str:
    return f"{window[0]}..{window[1]}" if window else "—"


def compute_update(
    *,
    name: str,
    registry: dict[str, dict],
    site_key: str,
    domain: str,
    snapshot_name: str,
    daily_pages: Sequence[dict],
    daily_site: Sequence[dict],
    daily_countries: Sequence[dict] = (),
    thresholds: Thresholds = DEFAULT_THRESHOLDS,
) -> dict:
    if not daily_pages:
        raise WorkbenchError("no daily page rows: nothing to compare")
    first_day = dt.date.fromisoformat(min(row["date"] for row in daily_pages))
    last_day = dt.date.fromisoformat(max(row["date"] for row in daily_pages))
    windows = update_windows(name, registry, first_day, last_day, thresholds)
    segments = build_segments(daily_pages, daily_site, daily_countries, domain, first_day)
    judged = [
        judge_segment(kind, obj, series, windows, thresholds)
        for (kind, obj), series in segments.items()
    ]
    results = [segment for segment in judged if segment is not None]
    results.sort(key=lambda s: (KIND_ORDER[s["kind"]], -s["before"][1]))
    return {
        "site": site_key,
        "snapshot": snapshot_name,
        "update": registry[name],
        "before": _format_window(windows.before),
        "after": _format_window(windows.after),
        "clean": _format_window(windows.clean),
        "last_day": str(last_day),
        "after_ready": windows.ready,
        "overlaps": windows.overlaps,
        "segments": results,
    }


SECTION_LIMITS = (("site", 1), ("language", 15), ("folder", 15), ("country", 8))
PAGE_LOSERS, PAGE_GAINERS = 12, 5


def _pair(values: list | None) -> str:
    return f"{values[0]} / {values[1]}" if values else "—"


def _page_section(segments: list[dict]) -> list[dict]:
    """Only the pages that moved most: biggest impression losses, then biggest gains."""
    moved = sorted(
        (s for s in segments if s["after"]), key=lambda s: s["after"][1] - s["before"][1]
    )
    losers = moved[:PAGE_LOSERS]
    return losers + [s for s in moved[-PAGE_GAINERS:][::-1] if s not in losers]


def _status_line(result: dict) -> str:
    if not result["after_ready"]:
        return "The after window is not closed yet: no conclusion, run again later."
    if result["overlaps"]:
        return (
            f"Other updates rolled out inside these windows: {', '.join(result['overlaps'])}. "
            "Their effects cannot be separated by dates."
        )
    return "No other updates rolled out inside these windows."


def render_update_markdown(result: dict, thresholds: Thresholds = DEFAULT_THRESHOLDS) -> str:
    update = result["update"]
    lines = [
        f"# {update['name']}: {result['site']} (snapshot {result['snapshot']})",
        "",
        f"Rollout {update['released']}..{update['completed'] or 'ongoing'}. "
        f"Before {result['before']}, after {result['after']}, clean week {result['clean']}; "
        f"GSC data until {result['last_day']}.",
        _status_line(result),
        "",
        "Clicks / impressions. 'step' = impressions of the 3 days after the rollout against the "
        "3 days before the release; 'worst week' = the largest normal week-over-week fall "
        "before the update.",
        "",
    ]
    segments = result["segments"]
    sections = [
        (kind, [s for s in segments if s["kind"] == kind][:cap]) for kind, cap in SECTION_LIMITS
    ]
    sections.append(("page", _page_section([s for s in segments if s["kind"] == "page"])))
    for kind, part in sections:
        if not part:
            continue
        lines += [
            f"## {kind}",
            "",
            "| segment | clean week | before | after | impressions x | step x | worst week x "
            "| verdict |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for s in part:
            note = f" ({s['note']})" if s.get("note") else ""
            worst = "—" if s["worst_normal_week"] is None else s["worst_normal_week"]
            lines.append(
                f"| {s['object']} | {_pair(s['clean'])} | {_pair(s['before'])} | "
                f"{_pair(s['after'])} | {s.get('ratio', '—')} | {s.get('step', '—')} | "
                f"{worst} | {s['verdict']}{note} |"
            )
        lines.append("")
    verdicts = sorted(Counter((s["kind"], s["verdict"]) for s in segments).items())
    lines += [
        "Verdicts: "
        + ", ".join(f"{kind}: {verdict}={count}" for (kind, verdict), count in verdicts),
        f"Segments under {thresholds.update_min_impr} impressions before the update are left out. "
        "Page rows include brand traffic.",
    ]
    return "\n".join(lines)
