"""PageSpeed Insights (mobile) for a few template pages: CrUX field data and the lab score.

Field data is what Google ranks on; the lab score is a diagnostic only. The optional
environment variable SEO_PSI_KEY raises the shared anonymous quota.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Sequence

import requests

from .errors import WorkbenchError

API = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
KEY_ENV = "SEO_PSI_KEY"
FIELD_METRICS = {
    "LARGEST_CONTENTFUL_PAINT_MS": "lcp_ms",
    "INTERACTION_TO_NEXT_PAINT": "inp_ms",
    "CUMULATIVE_LAYOUT_SHIFT_SCORE": "cls_x100",
}
PAUSE_SECONDS = 1.0
TOP_PAGES = 4


def summarise(url: str, payload: dict) -> dict:
    """Lab score plus field metrics, page-level if CrUX has them, else origin-level."""
    score = payload["lighthouseResult"]["categories"]["performance"]["score"]
    out = {"url": url, "lab_score": round(score * 100)}
    for scope, label in (("loadingExperience", "page"), ("originLoadingExperience", "origin")):
        metrics = payload.get(scope, {}).get("metrics", {})
        if metrics:
            out["field_scope"] = label
            out.update(
                {
                    name: metrics[k]["percentile"]
                    for k, name in FIELD_METRICS.items()
                    if k in metrics
                }
            )
            out["field_verdict"] = payload[scope].get("overall_category")
            return out
    out["field_scope"] = None  # not measured: no CrUX data for page or origin
    return out


def run_psi(url: str, http=requests, api_key: str | None = None) -> dict:
    params = {"url": url, "strategy": "mobile", "category": "performance"}
    # A header, not a query parameter: requests puts the URL into its error messages, and those
    # are saved to psi.json.
    headers = {"X-Goog-Api-Key": api_key} if api_key else {}
    try:
        response = http.get(API, params=params, headers=headers, timeout=180)
    except requests.RequestException as exc:
        return {"url": url, "error": f"request failed: {exc}"[:200]}
    if response.status_code != 200:
        return {"url": url, "error": f"{response.status_code} {response.text[:200]}"}
    return summarise(url, response.json())


def default_urls(home_url: str, page_rows: Sequence[dict]) -> list[str]:
    """The home page and the pages with the most GSC clicks."""
    top = sorted(page_rows, key=lambda row: -row["clicks"])[:TOP_PAGES]
    return list(dict.fromkeys([home_url] + [row["page"] for row in top]))


def collect(
    urls: Sequence[str], http=requests, sleep: Callable[[float], None] = time.sleep
) -> list[dict]:
    """PSI for each URL. Stops with an error when the quota is exhausted (HTTP 429)."""
    api_key = os.environ.get(KEY_ENV)
    results = []
    for url in urls:
        result = run_psi(url, http, api_key)
        if result.get("error", "").startswith("429"):
            raise WorkbenchError(
                f"PSI quota exhausted (the anonymous quota is shared): set {KEY_ENV} to a Google "
                "API key. psi.json not written."
            )
        results.append(result)
        sleep(PAUSE_SECONDS)
    return results
