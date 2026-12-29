"""Stage 7 예약 시각 정하기.

설정 `settings.publish.windows`의 구간(예: 새벽 3편·오전 1편·오후 1편)마다 무작위 시각을 고른다.
- 지금부터 `lead_minutes` 뒤의 시각만, 분은 `minute_step` 단위(네이버 예약 화면)
- 같은 구간 안 글끼리는 `min_gap_minutes` 이상 띄운다
- 이미 예약된 시각(taken)과 겹치지 않게, 구간이 오늘 다 지났으면 다음 날 같은 구간
(2026-12-29 사용자 결정: 3편은 새벽 무작위, 1편은 오전, 1편은 오후. 실시간 이슈라 한 번에 5편을 예약하지는 않을 것)
"""
from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta
from typing import Any

DEFAULT = {
    "lead_minutes": 20,
    "minute_step": 10,
    "min_gap_minutes": 30,
    "windows": [
        {"name": "새벽", "start": "01:00", "end": "06:00", "count": 3},
        {"name": "오전", "start": "09:00", "end": "12:00", "count": 1},
        {"name": "오후", "start": "13:00", "end": "18:00", "count": 1},
    ],
}


def _hm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def _slots(day: date, win: dict[str, Any], step: int) -> list[datetime]:
    start, end = datetime.combine(day, _hm(win["start"])), datetime.combine(day, _hm(win["end"]))
    out, t = [], start
    while t < end:
        out.append(t)
        t += timedelta(minutes=step)
    return out


def plan_times(n: int, now: datetime, cfg: dict[str, Any] | None = None, taken: list[datetime] | None = None,
               rng: random.Random | None = None, max_days: int = 3) -> list[dict[str, Any]]:
    """n편의 예약 시각. 반환: [{at: datetime, window: 이름}] 시각 순. 자리가 모자라면 있는 만큼."""
    cfg = {**DEFAULT, **(cfg or {})}
    rng = rng or random.Random()
    step, gap = int(cfg["minute_step"]), timedelta(minutes=int(cfg["min_gap_minutes"]))
    earliest = now + timedelta(minutes=int(cfg["lead_minutes"]))
    busy = list(taken or [])
    picks: list[dict[str, Any]] = []
    for offset in range(max_days):
        day = now.date() + timedelta(days=offset)
        for win in cfg["windows"]:
            for _ in range(int(win.get("count") or 1)):
                if len(picks) >= n:
                    return sorted(picks, key=lambda x: x["at"])
                free = [t for t in _slots(day, win, step)
                        if t >= earliest and all(abs(t - b) >= gap for b in busy)]
                if not free:
                    break
                t = rng.choice(free)
                busy.append(t)
                picks.append({"at": t, "window": win["name"]})
    return sorted(picks, key=lambda x: x["at"])
