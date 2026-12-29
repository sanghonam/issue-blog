from __future__ import annotations

import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from stages.stage07_publish import schedule as sc  # noqa: E402


def test_three_dawn_one_morning_one_afternoon():
    now = datetime(2026, 12, 29, 0, 10)
    got = sc.plan_times(5, now, rng=random.Random(1))
    assert [x["window"] for x in got] == ["새벽", "새벽", "새벽", "오전", "오후"]
    assert all(x["at"].minute % 10 == 0 and x["at"].date() == now.date() for x in got)
    dawn = [x["at"] for x in got[:3]]
    assert all(b - a >= timedelta(minutes=30) for a, b in zip(dawn, dawn[1:]))
    assert all(1 <= t.hour < 6 for t in dawn) and 9 <= got[3]["at"].hour < 12 and 13 <= got[4]["at"].hour < 18


def test_past_windows_move_to_next_day_and_skip_taken():
    now = datetime(2026, 12, 29, 10, 0)  # 오늘 새벽은 지났고 오전은 남음
    taken = [datetime(2026, 12, 29, 10, 30)]
    got = sc.plan_times(2, now, taken=taken, rng=random.Random(2))
    assert got[0]["window"] == "오전" and got[0]["at"] >= now + timedelta(minutes=20)
    assert abs(got[0]["at"] - taken[0]) >= timedelta(minutes=30)
    assert got[1]["window"] == "오후" and got[1]["at"].date() == now.date()
    later = sc.plan_times(1, datetime(2026, 12, 29, 19, 0), rng=random.Random(3))
    assert later[0]["window"] == "새벽" and later[0]["at"].date() == datetime(2026, 12, 30).date()
