from __future__ import annotations

import random
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from stages.stage07_publish import schedule as sc  # noqa: E402


def test_runs_four_dawn_two_morning_two_afternoon_one_night_distinct_hours():
    for seed in range(30):
        got = sc.plan_runs(date(2026, 12, 30), rng=random.Random(seed))
        assert [x["window"] for x in got] == ["새벽"] * 4 + ["오전"] * 2 + ["오후"] * 2 + ["밤"]
        hours = [x["at"].hour for x in got]
        assert len(set(hours)) == 9
        assert all(1 <= h < 6 for h in hours[:4]) and all(9 <= h < 12 for h in hours[4:6]) and all(13 <= h < 18 for h in hours[6:8])
        assert 20 <= hours[8] < 23
        assert all(x["at"].minute % 10 == 0 for x in got)


def test_too_many_runs_for_window():
    cfg = {"runs": [{"name": "오전", "start": "09:00", "end": "11:00", "count": 3}]}
    with pytest.raises(sc.ScheduleError):
        sc.plan_runs(date(2026, 12, 30), cfg)


def test_mode_switch_and_publish_at():
    assert sc.settings({"mode": "now"})["mode"] == "now"
    with pytest.raises(sc.ScheduleError):
        sc.settings({"mode": "later"})
    assert sc.publish_at(datetime(2026, 12, 30, 2, 33, 10)) == datetime(2026, 12, 30, 3, 0)
    assert sc.publish_at(datetime(2026, 12, 30, 2, 40)) == datetime(2026, 12, 30, 3, 0)
    assert sc.publish_at(datetime(2026, 12, 30, 2, 41)) == datetime(2026, 12, 30, 3, 10)
