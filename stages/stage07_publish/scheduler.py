# -*- coding: utf-8 -*-
"""Windows 작업 스케줄러에 자동 발행을 등록한다.

    python stages/stage07_publish/scheduler.py install     # 매일 00:20 '그날 계획' 작업 등록 + 오늘 남은 시각 등록
    python stages/stage07_publish/scheduler.py plan        # 오늘 실행 시각을 무작위로 정해 한 번짜리 작업으로 등록 (매일 00:20 자동)
    python stages/stage07_publish/scheduler.py status      # 등록된 작업 보기
    python stages/stage07_publish/scheduler.py uninstall   # 모두 지우기

2026-12-29 사용자 결정: 새벽 4번·오전 2번·오후 2번 자동 발행 (settings.publish.runs, 구간 안에서 시는 겹치지 않음).
- 작업 폴더: 작업 스케줄러 \\issue_blog\\  (planner = 매일 계획, run_HHMM = 그날 한 번 돌기)
- 실행 시각마다 stages/stage07_publish/run_once.py (이슈 새로 수집 → 작성 → 발행)
- 절전 중이면 깨워서 실행(WakeToRun), 시각을 놓쳤으면 켜지는 대로(StartWhenAvailable). 사용자가 로그인해 있어야 함(브라우저 사용)
- 실행 로그: data/logs/run_once_YYYYMMDD.log, 단계별 기록: out/{date}/runs/*.json
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.config import KST, load_config  # noqa: E402
from stages.stage07_publish.schedule import plan_runs, settings as publish_settings  # noqa: E402

FOLDER = "\\issue_blog\\"
PLANNER_AT = "00:20"
WRAP_DIR = ROOT / "data" / "scheduler"


def ps(script: str) -> subprocess.CompletedProcess:
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True)


def _q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def write_wrappers() -> tuple[Path, Path]:
    """작업이 부를 .cmd (절대 경로·로그 리다이렉트). data/라 커밋 안 됨."""
    WRAP_DIR.mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "logs").mkdir(parents=True, exist_ok=True)
    py = sys.executable
    run = WRAP_DIR / "run_once.cmd"
    run.write_text(
        "@echo off\r\nchcp 65001 >nul\r\n"
        f'cd /d "{ROOT}"\r\n'
        "for /f %%d in ('powershell -NoProfile -Command \"Get-Date -Format yyyyMMdd\"') do set D=%%d\r\n"
        f'"{py}" -X utf8 stages\\stage07_publish\\run_once.py >> "data\\logs\\run_once_%D%.log" 2>&1\r\n',
        encoding="utf-8")
    plan = WRAP_DIR / "plan.cmd"
    plan.write_text(
        "@echo off\r\nchcp 65001 >nul\r\n"
        f'cd /d "{ROOT}"\r\n'
        f'"{py}" -X utf8 stages\\stage07_publish\\scheduler.py plan >> "data\\logs\\scheduler.log" 2>&1\r\n',
        encoding="utf-8")
    return run, plan


def register(name: str, cmd: Path, trigger: str) -> bool:
    script = (
        f"$a = New-ScheduledTaskAction -Execute {_q(str(cmd))};"
        f"$t = {trigger};"
        "$s = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
        "-ExecutionTimeLimit (New-TimeSpan -Hours 2) -MultipleInstances IgnoreNew;"
        f"Register-ScheduledTask -TaskPath {_q(FOLDER)} -TaskName {_q(name)} -Action $a -Trigger $t -Settings $s -Force | Out-Null"
    )
    r = ps(script)
    if r.returncode != 0:
        print(f"[scheduler] 등록 실패 {name}: {r.stderr.decode('utf-8', 'replace')[-300:]}", file=sys.stderr)
    return r.returncode == 0


def remove_runs() -> None:
    ps(f"Get-ScheduledTask -TaskPath {_q(FOLDER)} -ErrorAction SilentlyContinue | Where-Object TaskName -like 'run_*' "
       "| Unregister-ScheduledTask -Confirm:$false")


def plan(day: date, now: datetime) -> list[datetime]:
    run_cmd, _ = write_wrappers()
    cfg = publish_settings(load_config().settings.get("publish"))
    runs = [r["at"] for r in plan_runs(day, cfg, random.Random())]
    remove_runs()
    done = []
    for at in runs:
        if at <= now + timedelta(minutes=2):
            continue  # 이미 지난 시각은 건너뜀
        trig = f"New-ScheduledTaskTrigger -Once -At {_q(at.strftime('%Y-%m-%d %H:%M'))}"
        if register(f"run_{at:%Y%m%d_%H%M}", run_cmd, trig):
            done.append(at)
    out = ROOT / "out" / day.isoformat() / "runs"
    out.mkdir(parents=True, exist_ok=True)
    (out / "plan.json").write_text(json.dumps({"planned_at": now.isoformat(timespec="seconds"),
                                                "all": [t.strftime("%H:%M") for t in runs],
                                                "registered": [t.strftime("%H:%M") for t in done]}, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
    print(f"[scheduler] {day} 실행 시각: {', '.join(t.strftime('%H:%M') for t in runs)} → 등록 {len(done)}개")
    return done


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="scheduler", description="자동 발행 스케줄 등록")
    p.add_argument("action", choices=["install", "plan", "status", "uninstall"])
    args = p.parse_args(argv)
    now = datetime.now(KST).replace(tzinfo=None)
    if args.action == "install":
        _, plan_cmd = write_wrappers()
        ok = register("planner", plan_cmd, f"New-ScheduledTaskTrigger -Daily -At {_q(PLANNER_AT)}")
        print(f"[scheduler] 매일 {PLANNER_AT} 계획 작업 등록: {'됨' if ok else '실패'}")
        plan(now.date(), now)
        return 0 if ok else 2
    if args.action == "plan":
        plan(now.date(), now)
        return 0
    if args.action == "uninstall":
        ps(f"Get-ScheduledTask -TaskPath {_q(FOLDER)} -ErrorAction SilentlyContinue | Unregister-ScheduledTask -Confirm:$false")
        print("[scheduler] 모두 지움")
        return 0
    r = ps(f"Get-ScheduledTask -TaskPath {_q(FOLDER)} -ErrorAction SilentlyContinue | ForEach-Object {{ $i = $_ | Get-ScheduledTaskInfo; "
           "'{0}  다음 실행 {1}  마지막 {2} 결과 {3}' -f $_.TaskName, $i.NextRunTime, $i.LastRunTime, $i.LastTaskResult }")
    print(r.stdout.decode("utf-8", "replace").strip() or "(등록된 작업 없음)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
