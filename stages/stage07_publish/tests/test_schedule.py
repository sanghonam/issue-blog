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


def test_same_day_same_plan_other_day_differs():
    a = sc.plan_runs(date(2026, 12, 31))
    assert a == sc.plan_runs(date(2026, 12, 31))
    assert a != sc.plan_runs(date(2027, 1, 1))


def test_fire_times_never_after_any_slot():
    fires = sc.fire_times()
    assert [f["at"] for f in fires] == ["00:45", "01:45", "02:45", "03:45", "08:45", "09:45", "12:45", "13:45", "19:45"]
    for k in range(200):
        day = date(2027, 1, 1).fromordinal(date(2027, 1, 1).toordinal() + k)
        for f, r in zip(fires, sc.plan_runs(day)):
            assert f["at"] <= f"{r['at']:%H:%M}" <= f["latest"]


def test_wait_for_slot_sleeps_until_slot_and_runs_late_slot_now():
    day = date(2026, 12, 31)
    at = sc.slot_at(day, 1)
    clock = [at.replace(minute=0) - __import__("datetime").timedelta(minutes=15)]
    slept = []

    def sleep(s):
        slept.append(s)
        clock[0] += __import__("datetime").timedelta(seconds=s)

    w = sc.wait_for_slot(day, 1, now=lambda: clock[0], sleep=sleep)
    assert clock[0] >= at and w["at"] == at and all(s <= 300 for s in slept)
    late = []
    sc.wait_for_slot(day, 1, now=lambda: at.replace(hour=at.hour + 1), sleep=late.append)
    assert late == []
    with pytest.raises(sc.ScheduleError):
        sc.slot_at(day, 10)
