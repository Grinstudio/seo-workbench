"""Google Search Console, read-only: Search Analytics snapshots and URL Inspection.

A snapshot compares the current window with the window right before it, per dimension. One
property's failure never falls back to another property.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import quote

import requests

from .config import DEFAULT_THRESHOLDS, Site, Thresholds
from .crawler import DEFAULT_USER_AGENT
from .errors import WorkbenchError
from .storage import read_json, write_csv, write_json

log = logging.getLogger(__name__)

API = "https://www.googleapis.com/webmasters/v3"
INSPECT_API = "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"
ROW_LIMIT = 25000  # the API maximum per request
# GSC data of the last days is incomplete, so windows end this many days before today.
DATA_LAG_DAYS = 3
DEFAULT_DAYS = 90
METRICS = ("clicks", "impressions", "ctr", "position")
DIMENSIONS = {  # file name -> GSC dimensions
    "query": ["query"],
    "page": ["page"],
    "query_page": ["query", "page"],
    "country": ["country"],
    "device": ["device"],
    "appearance": ["searchAppearance"],
}
INSPECTION_FIELDS = (
    "verdict",
    "coverageState",
    "robotsTxtState",
    "indexingState",
    "pageFetchState",
    "lastCrawlTime",
    "googleCanonical",
    "userCanonical",
)

Window = tuple[dt.date, dt.date]


class GscClient:
    """Thin wrapper over the REST API. ``http`` is anything with ``requests.request``'s shape."""

    def __init__(self, token: str, http=requests, timeout: int = 120):
        self._headers = {"Authorization": f"Bearer {token}"}
        self._http = http
        self._timeout = timeout

    def call(self, method: str, url: str, body: dict | None = None) -> dict:
        try:
            response = self._http.request(
                method, url, headers=self._headers, timeout=self._timeout, json=body
            )
        except requests.RequestException as exc:
            raise WorkbenchError(f"GSC request failed on {url.split('?')[0]}: {exc}") from None
        if response.status_code != 200:
            raise WorkbenchError(
                f"GSC {response.status_code} on {url.split('?')[0]}: {response.text[:300]}"
            )
        return response.json()

    def list_sites(self) -> list[dict]:
        return self.call("GET", f"{API}/sites").get("siteEntry", [])

    def search_analytics(
        self,
        prop: str,
        start: dt.date,
        end: dt.date,
        dimensions: Sequence[str],
        row_limit: int = ROW_LIMIT,
    ) -> list[dict]:
        """All rows for a window, following startRow until a page comes back short."""
        url = f"{API}/sites/{quote(prop, safe='')}/searchAnalytics/query"
        rows: list[dict] = []
        start_row = 0
        while True:
            body = {
                "startDate": str(start),
                "endDate": str(end),
                "dimensions": list(dimensions),
                "type": "web",
                "rowLimit": row_limit,
                "startRow": start_row,
            }
            page = self.call("POST", url, body).get("rows", [])
            rows += page
            if len(page) < row_limit:
                return rows
            start_row += row_limit

    def inspect(self, prop: str, url: str) -> dict:
        result = self.call("POST", INSPECT_API, {"inspectionUrl": url, "siteUrl": prop})
        return result["inspectionResult"]["indexStatusResult"]


def windows(today: dt.date, days: int) -> tuple[Window, Window]:
    """(current, previous): two adjacent windows of ``days`` days ending DATA_LAG_DAYS ago."""
    end = today - dt.timedelta(days=DATA_LAG_DAYS)
    current = (end - dt.timedelta(days=days - 1), end)
    previous = (current[0] - dt.timedelta(days=days), current[0] - dt.timedelta(days=1))
    return current, previous


def merge_periods(
    current: Sequence[dict], previous: Sequence[dict], dimensions: Sequence[str]
) -> list[dict]:
    """One row per key with current metrics and ``prev_`` metrics, by impressions descending.

    A key present in one period only gets 0 for the other period's counts and an empty
    position (no impressions, no position).
    """
    merged: dict[tuple, dict] = {}
    for prefix, rows in (("", current), ("prev_", previous)):
        for row in rows:
            key = tuple(row["keys"])
            out = merged.setdefault(key, dict(zip(dimensions, key, strict=True)))
            out[prefix + "clicks"] = row["clicks"]
            out[prefix + "impressions"] = row["impressions"]
            out[prefix + "ctr"] = round(row["ctr"], 5)
            out[prefix + "position"] = round(row["position"], 2)
    for out in merged.values():
        for metric in METRICS:
            empty = "" if metric == "position" else 0
            out.setdefault(metric, empty)
            out.setdefault("prev_" + metric, empty)
    return sorted(merged.values(), key=lambda r: -r["impressions"])


def _totals(rows: list[dict]) -> dict:
    if not rows:
        return {"clicks": 0, "impressions": 0, "ctr": 0, "position": None}
    return {metric: round(rows[0][metric], 5) for metric in METRICS}


def take_snapshot(
    client: GscClient,
    site: Site,
    out_dir: Path,
    days: int = DEFAULT_DAYS,
    today: dt.date | None = None,
) -> dict:
    """Write gsc_*.csv and gsc_meta.json (or gsc_d<days>_* for other windows) and return meta.

    The 90-day pull also writes daily series: totals hide a collapse on new sites, and the
    day x page / day x country rows allow before/after comparisons around any Google update.
    """
    current, previous = windows(today or dt.date.today(), days)
    prefix = "gsc_" if days == DEFAULT_DAYS else f"gsc_d{days}_"  # never overwrite 90-day files
    prop = site.gsc_property
    meta = {
        "site": site.key,
        "property": prop,
        "days": days,
        "current": [str(d) for d in current],
        "previous": [str(d) for d in previous],
    }
    for tag, window in (("current", current), ("previous", previous)):
        meta[tag + "_totals"] = _totals(client.search_analytics(prop, *window, []))
    for name, dimensions in DIMENSIONS.items():
        rows = merge_periods(
            client.search_analytics(prop, *current, dimensions),
            client.search_analytics(prop, *previous, dimensions),
            dimensions,
        )
        fields = [*dimensions, *METRICS, *(f"prev_{metric}" for metric in METRICS)]
        write_csv(out_dir / f"{prefix}{name}.csv", rows, fields)
        meta[f"rows_{name}"] = len(rows)
        if name == "query":  # anonymised queries never appear as query rows
            totals = meta["current_totals"]
            meta["query_coverage"] = {
                m: round(sum(r[m] for r in rows) / totals[m], 3) if totals[m] else None
                for m in ("clicks", "impressions")
            }
    if days == DEFAULT_DAYS:
        _write_daily(client, prop, out_dir, current, previous, meta)
    write_json(out_dir / f"{prefix}meta.json", meta)
    return meta


def _daily_row(row: dict, dimension: str | None = None) -> dict:
    out = {"date": row["keys"][0]}
    if dimension:
        out[dimension] = row["keys"][1]
    out.update(
        clicks=row["clicks"], impressions=row["impressions"], position=round(row["position"], 2)
    )
    return out


def _write_daily(
    client: GscClient, prop: str, out_dir: Path, current: Window, previous: Window, meta: dict
) -> None:
    daily = [
        _daily_row(r) for r in client.search_analytics(prop, previous[0], current[1], ["date"])
    ]
    write_csv(out_dir / "gsc_daily.csv", daily, ["date", "clicks", "impressions", "position"])
    meta["rows_daily"] = len(daily)
    for name in ("page", "country"):
        rows = [
            _daily_row(r, name) for r in client.search_analytics(prop, *current, ["date", name])
        ]
        write_csv(
            out_dir / f"gsc_daily_{name}.csv",
            rows,
            ["date", name, "clicks", "impressions", "position"],
        )
        meta[f"rows_daily_{name}"] = len(rows)


def dropped_pages(
    page_rows: Sequence[dict], thresholds: Thresholds = DEFAULT_THRESHOLDS
) -> list[str]:
    """Pages that had real impressions before and about none now: candidates for inspection."""
    return [
        row["page"]
        for row in page_rows
        if (row["prev_impressions"] or 0) >= thresholds.dropped_prev_impr
        and row["impressions"] <= thresholds.dropped_now_impr
    ]


def live_status(url: str, http=requests, user_agent: str = DEFAULT_USER_AGENT) -> dict:
    """What the URL answers today: status, redirect codes, final URL."""
    try:
        response = http.get(url, timeout=30, headers={"User-Agent": user_agent})
    except requests.RequestException as exc:
        return {"http_status": "ERR", "error": str(exc)[:200]}
    return {
        "http_status": response.status_code,
        "redirects": [step.status_code for step in response.history],
        "final_url": response.url,
    }


def inspect_urls(
    client: GscClient, site: Site, urls: Sequence[str], out_file: Path, http=requests
) -> list[dict]:
    """URL Inspection plus a live check per URL, merged into ``out_file`` by URL.

    The API quota is about 2000 inspections per day and property.
    """
    results = []
    for url in urls:
        index_status = client.inspect(site.gsc_property, url)
        results.append(
            {
                "url": url,
                **live_status(url, http),
                **{field: index_status.get(field) for field in INSPECTION_FIELDS},
            }
        )
        log.info("%s", results[-1])
    # A second run on the same day adds to the first.
    existing = {item["url"]: item for item in read_json(out_file)} if out_file.exists() else {}
    existing.update({item["url"]: item for item in results})
    write_json(out_file, list(existing.values()))
    return results
