from seo_workbench.analysis.weekly import click_movers, wins_diff


def test_movers_do_not_repeat_rows_when_there_are_few():
    rows = [
        {"page": f"/p{d}", "clicks": 10 + d, "prev_clicks": 10} for d in (-3, -2, -1, 0, 1, 2, 3)
    ]
    movers = click_movers(rows, count=5)
    # Losses are the five lowest deltas, gains the five highest not already listed; zero is
    # dropped. The original listed +1 a second time and -1 among the gains.
    assert [row["delta"] for row in movers] == [-3, -2, -1, 1, 3, 2]


def test_movers_treat_missing_previous_clicks_as_zero():
    movers = click_movers([{"page": "/new", "clicks": 4, "prev_clicks": None}])
    assert movers[0]["delta"] == 4


def test_wins_diff_keeps_list_order():
    def item(kind, obj):
        return {"kind": kind, "object": obj}

    previous = [item("decay", "/b"), item("decay", "/a"), item("striking", "q1")]
    current = [item("striking", "q2"), item("striking", "q1"), item("dropped", "/c")]
    assert wins_diff(previous, current) == {
        "new": [("striking", "q2"), ("dropped", "/c")],
        "gone": [("decay", "/b"), ("decay", "/a")],
    }
