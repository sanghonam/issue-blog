from datetime import datetime, timedelta

from topics.fashion.select import freshness as F
from topics.fashion.select.run import KST

T0 = datetime(2026, 12, 28, 9, 0, tzinfo=KST)


def test_pct_and_dist():
    assert F.pct([1, 2, 3, 4], 0.5) == 2.5
    assert F.pct([], 0.5) is None
    d = F.dist([0, 1, 1, 2, 10])
    assert d["median"] == 1 and d["max"] == 10 and d["n"] == 5


def test_spread_counts_operators():
    times = [("a", T0), ("b", T0 + timedelta(hours=5)), ("c", T0 + timedelta(hours=20)), ("d", T0 + timedelta(hours=30))]
    assert F.spread(times, {"c": "g", "d": "g"}) == {6: 2, 12: 2, 24: 3, 48: 3}


def test_groups_in_window():
    end = T0 + timedelta(hours=48)
    posts = [{"blog_id": "a", "title": "장원영 코트", "added_at": (end - timedelta(hours=10)).isoformat()},
             {"blog_id": "b", "title": "장원영 코트", "added_at": (end - timedelta(hours=30)).isoformat()}]
    labels = [{"i": 0, "person": "장원영", "item": "코트", "scene": ""}, {"i": 1, "person": "장원영", "item": "코트", "scene": ""}]
    assert [g["n_ops"] for g in F.groups_in_window(posts, labels, end, 24, {})] == [1]
    assert [g["n_ops"] for g in F.groups_in_window(posts, labels, end, 36, {})] == [2]
