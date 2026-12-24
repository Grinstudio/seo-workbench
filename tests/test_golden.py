"""The refactored reports equal the pre-refactor tool's output on the synthetic sample.

tests/golden/ was produced once by running the original analyze.py (wins, audit, weekly,
update, sum) on the output of examples/make_sample.py. Only the fields listed in the
normalisation functions below differ, each for a stated reason.
"""

import json

import pytest

from conftest import GOLDEN
from seo_workbench.cli import main

CURRENT, PREVIOUS = "2026-12-22", "2026-12-15"
UPDATES = ("core-2026-11", "core-2026-12", "spam-2026-12")

# Removed together with the multi-site "compare" report.
REMOVED_THRESHOLDS = ("compare_noise", "compare_min_move")
# The hint names the new command instead of the old script.
OLD_HINT, NEW_HINT = "python tools/gsc.py inspect", "seo-workbench inspect"
# Verdicts and notes of the update report were Russian; same meaning, now English.
TRANSLATED = {
    "мало данных": "insufficient data",
    "признаки удара": "hit",
    "признаков нет": "no signs",
    "просадка": "drop",
    "упало без ступени в день апдейта": "fell without a step at the update",
    "такие недели бывали и раньше": "such weeks happened before",
}


@pytest.fixture(scope="module")
def reports(sample_root):
    base = ["--sites", str(sample_root / "sites.json"), "--data-dir", str(sample_root / "data")]
    assert main([*base, "wins", "example", "--date", PREVIOUS]) == 0
    for command in (["wins"], ["audit"], ["weekly"]):
        assert main([*base, *command, "example"]) == 0
    for name in UPDATES:
        assert main([*base, "update", "example", name]) == 0
    return sample_root / "data" / "example"


def golden_json(name):
    return json.loads((GOLDEN / name).read_text(encoding="utf-8"))


def golden_text(name):
    return (GOLDEN / name).read_text(encoding="utf-8").splitlines()


def new_json(folder, name):
    return json.loads((folder / name).read_text(encoding="utf-8"))


def normalise_wins(data):
    data = json.loads(json.dumps(data).replace(OLD_HINT, NEW_HINT))
    for key in REMOVED_THRESHOLDS:
        data["thresholds"].pop(key, None)
    return data


def normalise_update(data):
    for segment in data["segments"]:
        segment["verdict"] = TRANSLATED.get(segment["verdict"], segment["verdict"])
        if "note" in segment:
            segment["note"] = TRANSLATED[segment["note"]]
    return data


def sort_gone_lines(lines):
    gone = sorted(line for line in lines if line.startswith("- gone "))
    rest = [line for line in lines if not line.startswith("- gone ")]
    return rest, gone


def test_wins_previous_snapshot(reports):
    expected = normalise_wins(golden_json("wins_previous.json"))
    assert new_json(reports / PREVIOUS, "wins.json") == expected


def test_wins_json(reports):
    expected = normalise_wins(golden_json("wins.json"))
    assert new_json(reports / CURRENT, "wins.json") == expected


def test_wins_markdown(reports):
    expected = [line.replace(OLD_HINT, NEW_HINT) for line in golden_text("wins.md")]
    assert (reports / CURRENT / "wins.md").read_text(encoding="utf-8").splitlines() == expected


def test_audit_json(reports):
    assert new_json(reports / CURRENT, "audit.json") == golden_json("audit.json")


def test_audit_markdown(reports):
    actual = (reports / CURRENT / "audit.md").read_text(encoding="utf-8").splitlines()
    assert actual == golden_text("audit.md")


def test_weekly_markdown(reports):
    actual = (reports / CURRENT / "weekly.md").read_text(encoding="utf-8").splitlines()
    assert sort_gone_lines(actual) == sort_gone_lines(golden_text("weekly.md"))


@pytest.mark.parametrize("name", UPDATES)
def test_update_json(reports, name):
    expected = normalise_update(golden_json(f"update-{name}.json"))
    assert new_json(reports / CURRENT, f"update-{name}.json") == expected


def test_sum_output(sample_root, capsys):
    base = ["--sites", str(sample_root / "sites.json"), "--data-dir", str(sample_root / "data")]
    assert main([*base, "sum", "example", "tent|zelt"]) == 0
    assert capsys.readouterr().out.splitlines() == golden_text("sum.txt")
