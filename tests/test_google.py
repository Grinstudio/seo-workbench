"""GSC client, snapshot writing, auth and PSI with fake transports: no network, no key."""

import datetime as dt
import json

import pytest
import requests

from seo_workbench import google_auth
from seo_workbench.config import Site
from seo_workbench.errors import WorkbenchError
from seo_workbench.gsc import GscClient, merge_periods, take_snapshot, windows
from seo_workbench.psi import run_psi, summarise


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text or json.dumps(self._payload)

    def json(self):
        return self._payload


class FakeHttp:
    """Answers searchAnalytics with ``total_rows`` rows, served in pages of the request size."""

    def __init__(self, total_rows=7, status_code=200):
        self.total_rows = total_rows
        self.status_code = status_code
        self.bodies = []

    def request(self, method, url, headers, timeout, json):
        self.bodies.append(json)
        if self.status_code != 200:
            return FakeResponse(self.status_code, text="forbidden")
        start, limit = json["startRow"], json["rowLimit"]
        rows = [
            {
                "keys": [f"k{i}"] * len(json["dimensions"]),
                "clicks": 1,
                "impressions": 10,
                "ctr": 0.1,
                "position": 3.0,
            }
            for i in range(start, min(start + limit, self.total_rows))
        ]
        return FakeResponse(payload={"rows": rows})


def test_search_analytics_follows_start_row_until_short_page():
    http = FakeHttp(total_rows=7)
    client = GscClient("token", http=http)
    rows = client.search_analytics(
        "sc-domain:example.com", dt.date(2026, 1, 1), dt.date(2026, 1, 31), ["query"], row_limit=3
    )
    assert len(rows) == 7
    assert [body["startRow"] for body in http.bodies] == [0, 3, 6]


def test_exact_multiple_needs_one_empty_page():
    http = FakeHttp(total_rows=6)
    GscClient("token", http=http).search_analytics(
        "p", dt.date(2026, 1, 1), dt.date(2026, 1, 2), ["query"], row_limit=3
    )
    assert [body["startRow"] for body in http.bodies] == [0, 3, 6]


def test_api_error_raises_workbench_error():
    client = GscClient("token", http=FakeHttp(status_code=403))
    with pytest.raises(WorkbenchError, match="403"):
        client.list_sites()


def row(key, clicks, impressions, ctr, position):
    return {
        "keys": key,
        "clicks": clicks,
        "impressions": impressions,
        "ctr": ctr,
        "position": position,
    }


def test_merge_periods():
    current = [
        row(["tent", "/a"], 5, 100, 0.05, 4.123),
        row(["stove", "/b"], 1, 300, 0.0033333, 9.0),
    ]
    previous = [row(["tent", "/a"], 8, 120, 0.0666666, 3.5), row(["map", "/c"], 2, 50, 0.04, 7.0)]
    merged = merge_periods(current, previous, ["query", "page"])
    assert [r["query"] for r in merged] == ["stove", "tent", "map"]  # by impressions
    tent = merged[1]
    assert tent == {
        "query": "tent",
        "page": "/a",
        "clicks": 5,
        "impressions": 100,
        "ctr": 0.05,
        "position": 4.12,
        "prev_clicks": 8,
        "prev_impressions": 120,
        "prev_ctr": 0.06667,
        "prev_position": 3.5,
    }
    # Present in one period only: zero counts and an empty position for the other.
    assert (merged[0]["prev_clicks"], merged[0]["prev_position"]) == (0, "")
    assert (merged[2]["impressions"], merged[2]["position"]) == (0, "")


def test_windows_end_three_days_ago():
    current, previous = windows(dt.date(2026, 12, 22), 7)
    assert current == (dt.date(2026, 12, 13), dt.date(2026, 12, 19))
    assert previous == (dt.date(2026, 12, 6), dt.date(2026, 12, 12))


def test_short_snapshot_uses_its_own_prefix(tmp_path):
    site = Site("example", "example.com", "sc-domain:example.com", ("nordtrail",))
    meta = take_snapshot(
        GscClient("t", http=FakeHttp(total_rows=2)),
        site,
        tmp_path,
        days=7,
        today=dt.date(2026, 12, 22),
    )
    names = sorted(p.name for p in tmp_path.iterdir())
    assert "gsc_d7_meta.json" in names and "gsc_d7_query.csv" in names
    assert not [n for n in names if n.startswith("gsc_daily") or n == "gsc_meta.json"]
    assert meta["current"] == ["2026-12-13", "2026-12-19"]


def test_auth_fails_closed_without_env(monkeypatch):
    monkeypatch.delenv(google_auth.KEY_ENV, raising=False)
    with pytest.raises(WorkbenchError, match="SEO_GSC_KEY"):
        google_auth.access_token()


def test_auth_fails_closed_on_missing_or_bad_file(monkeypatch, tmp_path):
    missing = tmp_path / "nope.json"
    monkeypatch.setenv(google_auth.KEY_ENV, str(missing))
    with pytest.raises(WorkbenchError) as error:
        google_auth.load_service_account()
    assert str(missing) not in str(error.value)  # the path is not echoed

    incomplete = tmp_path / "key.json"
    incomplete.write_text('{"client_email": "x"}')
    monkeypatch.setenv(google_auth.KEY_ENV, str(incomplete))
    with pytest.raises(WorkbenchError, match="private_key"):
        google_auth.load_service_account()


def test_psi_key_never_reaches_the_url_or_the_error():
    class Offline:
        def get(self, url, params, headers, timeout):
            self.params, self.headers = params, headers
            prepared = requests.Request("GET", url, params=params).prepare()
            raise requests.ConnectionError(f"cannot reach {prepared.url}")

    http = Offline()
    result = run_psi("https://example.com/", http, api_key="test-key")
    assert http.headers == {"X-Goog-Api-Key": "test-key"}
    assert "test-key" not in str(http.params)
    assert "request failed" in result["error"]
    assert "test-key" not in result["error"]


def test_psi_summary_prefers_page_field_data():
    payload = {
        "lighthouseResult": {"categories": {"performance": {"score": 0.874}}},
        "loadingExperience": {
            "overall_category": "AVERAGE",
            "metrics": {"LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 2600}},
        },
        "originLoadingExperience": {"metrics": {"LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 1}}},
    }
    assert summarise("u", payload) == {
        "url": "u",
        "lab_score": 87,
        "field_scope": "page",
        "lcp_ms": 2600,
        "field_verdict": "AVERAGE",
    }
    del payload["loadingExperience"], payload["originLoadingExperience"]
    assert summarise("u", payload)["field_scope"] is None
