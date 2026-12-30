"""Stage 7 실행 시각·발행 시각 정하기.

2026-12-29 사용자 결정 (운영 방식 변경):
- 이슈 글이라 하루 여러 번, 그때그때 좋은 주제를 골라 쓴다. 한 번 돌 때 글 `posts_per_run`편(계정마다 1편, 서로 다른 주제)
- 실행 시각: `runs` 구간마다 `count`번 무작위. 같은 구간 안에서 시(hour)는 겹치지 않음 (새벽 4·오전 2·오후 2, 2026-12-29 사용자 / 밤 1 추가, 2026-12-30 사용자)
- 발행 방식은 `mode` 한 줄로 바꾼다: now(즉시 발행) | schedule(예약 발행) | save(임시저장만, 시험용)
  schedule이면 입력을 마친 시각 + `lead_minutes` 뒤의 첫 `minute_step` 분(네이버 예약 화면 단위)으로 예약

2026-12-31 사용자 결정 (안 A): 무인 계획 회차가 예약 시각 바꾸기 승인에서 매일 막혀서, 예약은 고정한다.
- 실행 루틴 N은 매일 같은 시각(`fire_times`, 그 회차가 가장 이를 수 있는 시각보다 조금 앞)에 깨어난다
- 그날 시각은 날짜로 정해지는 무작위(`day_rng`)라, 어느 회차가 계산해도 같다. 회차는 자기 시각까지 기다렸다 돈다
  (`run_once.py --slot N`, `wait_for_slot`). 시각 규칙(구간·횟수·시 안 겹침)은 그대로

실행 시각 보기: python stages/stage07_publish/schedule.py --date 2026-12-30
"""
from __future__ import annotations

import argparse
import random
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

MODES = ("now", "schedule", "save")
DEFAULT: dict[str, Any] = {
    "mode": "schedule",
    "lead_minutes": 20,
    "minute_step": 10,
    "posts_per_run": 2,
    "runs": [
        {"name": "새벽", "start": "01:00", "end": "06:00", "count": 4},
        {"name": "오전", "start": "09:00", "end": "12:00", "count": 2},
        {"name": "오후", "start": "13:00", "end": "18:00", "count": 2},
        {"name": "밤", "start": "20:00", "end": "23:00", "count": 1},
    ],
}


class ScheduleError(ValueError):
    pass


def settings(cfg: dict[str, Any] | None) -> dict[str, Any]:
    """settings.publish에 기본값을 채우고 mode를 확인."""
    out = {**DEFAULT, **(cfg or {})}
    if out["mode"] not in MODES:
        raise ScheduleError(f"settings.publish.mode는 {'/'.join(MODES)} 중 하나: {out['mode']}")
    return out


def _hm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def day_rng(day: date) -> random.Random:
    """날짜로 정해지는 무작위. 같은 날이면 어느 회차가 계산해도 같은 시각이 나온다."""
    return random.Random(f"issue_blog:{day.isoformat()}")


def _window_hours(day: date, win: dict[str, Any], step: int, used: set[int]) -> tuple[datetime, datetime, list[int]]:
    start, end = datetime.combine(day, _hm(win["start"])), datetime.combine(day, _hm(win["end"]))
    hours = sorted({(start + timedelta(minutes=m)).hour for m in range(0, int((end - start).total_seconds() // 60), step)} - used)
    return start, end, hours


def plan_runs(day: date, cfg: dict[str, Any] | None = None, rng: random.Random | None = None) -> list[dict[str, Any]]:
    """그날 실행 시각. 반환: [{at, window}] 시각 순. 구간 안에서는 시가 겹치지 않음.
    rng를 안 주면 날짜로 정해지는 무작위(day_rng)."""
    cfg = settings(cfg)
    rng = rng or day_rng(day)
    step = int(cfg["minute_step"])
    picks: list[dict[str, Any]] = []
    used: set[int] = set()
    for win in cfg["runs"]:
        start, end, hours = _window_hours(day, win, step, used)
        count = int(win.get("count") or 1)
        if count > len(hours):
            raise ScheduleError(f"{win['name']}: {count}번인데 겹치지 않는 시가 {len(hours)}개뿐")
        for h in rng.sample(hours, count):
            slots = [t for t in (datetime.combine(day, time(h, m)) for m in range(0, 60, step)) if start <= t < end]
            picks.append({"at": rng.choice(slots), "window": win["name"]})
            used.add(h)
    return sorted(picks, key=lambda x: x["at"])


def fire_times(cfg: dict[str, Any] | None = None, early_minutes: int = 15) -> list[dict[str, Any]]:
    """실행 루틴 N이 매일 깨어날 시각: 그 회차가 가장 이를 수 있는 시각 - early_minutes.
    구간 안 j번째 회차는 겹치지 않는 시 중 j번째 시보다 이를 수 없다. 반복 예약은 최대 15분쯤 늦게 깨므로 그만큼 앞당긴다.
    반환: [{slot, window, at: "HH:MM", latest: "HH:MM"}] (latest = 그 회차가 가장 늦을 수 있는 시각)"""
    cfg = settings(cfg)
    step = int(cfg["minute_step"])
    day = date(2000, 1, 3)  # 시각만 쓰므로 아무 날이나
    out: list[dict[str, Any]] = []
    used: set[int] = set()
    for win in cfg["runs"]:
        start, end, hours = _window_hours(day, win, step, used)
        count = int(win.get("count") or 1)
        if count > len(hours):
            raise ScheduleError(f"{win['name']}: {count}번인데 겹치지 않는 시가 {len(hours)}개뿐")
        for j in range(count):
            first = max(start, datetime.combine(day, time(hours[j], 0)))
            last_h = hours[len(hours) - count + j]
            last = max(t for t in (datetime.combine(day, time(last_h, m)) for m in range(0, 60, step)) if start <= t < end)
            fire = max(first - timedelta(minutes=early_minutes), datetime.combine(day, time(0, 0)))
            out.append({"slot": len(out) + 1, "window": win["name"], "at": f"{fire:%H:%M}", "latest": f"{last:%H:%M}"})
        used.update(hours)
    return out


def slot_at(day: date, slot: int, cfg: dict[str, Any] | None = None) -> datetime:
    """그날 slot번째(1부터) 회차 시각."""
    runs = plan_runs(day, cfg)
    if not 1 <= slot <= len(runs):
        raise ScheduleError(f"slot은 1~{len(runs)}: {slot}")
    return runs[slot - 1]["at"]


def wait_for_slot(day: date, slot: int, cfg: dict[str, Any] | None = None, now=datetime.now, sleep=None,
                  max_wait_hours: float = 8) -> dict[str, Any]:
    """slot 시각까지 기다린다. 이미 지났으면(늦게 깼으면) 바로 돈다. 반환: {at, waited_seconds}"""
    import time as _time
    sleep = sleep or _time.sleep
    at = slot_at(day, slot, cfg)
    left = (at - now()).total_seconds()
    if left > max_wait_hours * 3600:
        raise ScheduleError(f"slot {slot} 시각 {at:%H:%M}까지 {left / 3600:.1f}시간: 너무 이르게 깼음 (예약 시각 확인)")
    waited = 0.0
    while left > 0:
        chunk = min(left, 300.0)  # 5분씩 (컴퓨터가 잠들었다 깨도 시각을 다시 본다)
        sleep(chunk)
        waited += chunk
        left = (at - now()).total_seconds()
    return {"at": at, "waited_seconds": round(waited)}


def publish_at(done: datetime, cfg: dict[str, Any] | None = None) -> datetime:
    """예약 발행 시각: 입력을 마친 시각 + lead_minutes 뒤의 첫 minute_step 분."""
    cfg = settings(cfg)
    step = int(cfg["minute_step"])
    want = done + timedelta(minutes=int(cfg["lead_minutes"]))
    t = want.replace(minute=0, second=0, microsecond=0)
    while t < want:  # 정시부터 step분씩 올려 want 이후 첫 칸
        t += timedelta(minutes=step)
    return t


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[2]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from common.config import load_config, resolve_date

    p = argparse.ArgumentParser(prog="stage07_schedule", description="그날 실행 시각 보기")
    p.add_argument("--date", default="today")
    p.add_argument("--json", action="store_true", help="계획 작업용: [{slot, window, at(+09:00)}] 시각 순, 이미 지난 시각은 past=true")
    args = p.parse_args(argv)
    cfg = settings(load_config().settings.get("publish"))
    day = date.fromisoformat(resolve_date(args.date).iso_date)
    runs = plan_runs(day, cfg)
    if args.json:
        import json
        now = datetime.now()
        print(json.dumps([{"slot": k, "window": r["window"], "at": r["at"].strftime("%Y-%m-%dT%H:%M:00+09:00"),
                           "past": r["at"] <= now} for k, r in enumerate(runs, 1)], ensure_ascii=False))
        return 0
    print(f"발행 방식: {cfg['mode']} · 한 번에 {cfg['posts_per_run']}편")
    for r in runs:
        print(f"  {r['window']} {r['at']:%H:%M}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
