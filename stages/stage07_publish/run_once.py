# -*- coding: utf-8 -*-
"""한 번 돌기 — 스케줄러가 부르는 명령 하나: 이슈를 가져온다 → 작성한다 → 발행한다.

    python stages/stage07_publish/run_once.py                 # 지금 시각 이슈로 계정마다 1편씩, settings.publish.mode대로
    python stages/stage07_publish/run_once.py --mode save     # 이번만 임시저장(시험)
    python stages/stage07_publish/run_once.py --until pick    # 발행 전까지만(이슈 고르기까지)
    python stages/stage07_publish/run_once.py --topic entertain   # 주제 (기본 entertain, DESIGN §9.7)
    python stages/stage07_publish/run_once.py --slot 3        # 실행 루틴용: 오늘 3번째 회차 시각까지 기다렸다가 돈다

2026-12-31 사용자 결정 (안 A): 실행 루틴은 매일 고정 시각에 깨고, `--slot N`으로 그날 무작위 시각까지 기다린다
(schedule.wait_for_slot). 계획 루틴이 예약 시각을 매일 바꾸던 방식은 무인 실행에서 승인에 막혀 그만둠.

2026-12-29 사용자 결정 (docs/DESIGN.md "Stage 7 운영 방식"):
- 실행할 때마다 이슈를 새로 조사한다(Stage 1 --refresh). 글은 그 시각에 떠 있는 이슈여야 한다
- 한 번에 posts_per_run편, 계정마다 서로 다른 이슈. 오늘 이미 쓴 이슈는 고르는 단계에서 뺀다
- 발행 방식은 settings.publish.mode (now 즉시 / schedule 예약 / save 임시저장)

순서:
  1 가져오기  stage01 --refresh → stage02 → stage03 → stage04(--posts posts_per_run) → 오늘 이미 쓴 이슈 빼고 다음 이슈로 채움
  2 작성      stage06 extract(사진 부족 이슈는 예비 이슈로) → pick_main(대표 사진) → stage05(글)
  3 발행      계정마다 다른 이슈 배정(run.py --pick 규칙) → 계정별 프로필이 달라 동시에 입력·발행
기록: out/{date}/runs/{HHMMSS}.json (단계별 시간·결과)
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.config import KST, load_config, resolve_date  # noqa: E402
from common.topic import DEFAULT_TOPIC, ENV_NAME, check_name, lock_name, topic_dir  # noqa: E402
from stages.stage07_publish.accounts import AccountError, accounts_for_topic, load_accounts  # noqa: E402
from stages.stage07_publish.run import DONE, load_drafts, load_log, pick_pairs, same_issue  # noqa: E402
from stages.stage07_publish.schedule import MODES, ScheduleError, settings as publish_settings  # noqa: E402

PY = [sys.executable, "-X", "utf8"]
STEPS = ["collect", "extract", "cluster", "merge", "pick", "images", "main_photo", "write", "publish"]


def issue_as_post(issue: dict[str, Any]) -> dict[str, Any]:
    """이슈를 발행 기록과 비교할 모양으로: 태그 자리에 주요 인물·작품."""
    tags = list(issue.get("headline_people") or issue.get("people") or []) + list(issue.get("works") or [])
    return {"tags": tags, "label": issue.get("label")}


def drop_posted(issues: list[dict[str, Any]], posted: list[dict[str, Any]], need: int) -> dict[str, Any]:
    """오늘 이미 쓴 이슈를 선별에서 빼고, 후보 풀(in_pool)에서 → 모자라면 풀 밖에서 화제성(rank) 순으로 채운다. issues를 고쳐 쓴다.
    같은 이슈 판단은 run.same_issue (태그 2개 이상 겹침). Stage 4 제외 이슈(expired·episode)는 채우지 않는다."""
    from stages.stage06_images.extract import SKIP_FLAGS
    dup = lambda i: any(same_issue(issue_as_post(i), p) for p in posted)  # noqa: E731
    dups = {i["id"] for i in issues if dup(i)}
    dropped = [i["id"] for i in issues if i.get("selected") and i["id"] in dups]
    keep = sorted((i for i in issues if i.get("selected") and i["id"] not in dups), key=lambda i: i.get("post_order") or 0)
    rank = lambda i: i.get("rank") or 999  # noqa: E731
    ok = [i for i in issues if not i.get("selected") and i["id"] not in dups
          and not any(f in (i.get("flags") or []) for f in SKIP_FLAGS)]
    spare = sorted((i for i in ok if i.get("in_pool")), key=rank) + sorted((i for i in ok if not i.get("in_pool")), key=rank)
    chosen = (keep + spare)[:need]
    ids = {i["id"] for i in chosen}
    for i in issues:
        i["selected"] = i["id"] in ids
        i["post_order"] = None
        if i["id"] in dups:
            i["in_pool"] = False  # 사진 단계가 예비로 끌어오지 않게 (12-30 09:20 회차: 오늘 쓴 전현무가 예비로 들어와 작성됨)
            i["posted_dup"] = True  # 풀 밖 이슈도 표시 — 사진 단계가 풀 밖까지 예비를 찾으므로 (12-30 21:20 회차)
    for k, i in enumerate(chosen, 1):
        i["post_order"] = k
    return {"dropped": dropped, "chosen": [i["id"] for i in chosen]}


def recent_posted(out_root: Path, day: str, days: int) -> list[dict[str, Any]]:
    """오늘 포함 최근 days일 동안 어느 계정이든 저장·예약·발행한 글 (2026-12-30 사용자: 이전에 쓴 이슈도 거르기).
    이슈 글이라 며칠 지난 같은 주제를 또 쓰면 중복·뒷북이 된다."""
    from datetime import date, timedelta
    d0 = date.fromisoformat(day)
    out: list[dict[str, Any]] = []
    for k in range(max(1, days)):
        for f in sorted((out_root / (d0 - timedelta(days=k)).isoformat() / "publish").glob("*.json")):
            out += [e for e in load_log(f).get("posts", {}).values() if e.get("status") in DONE]
    return out


def archive_drafts(drafts_dir: Path, dest: Path) -> int:
    """앞 회차 초안을 옮겨 둔다. 이슈 번호는 회차마다 새로 매겨져서, 남겨 두면 이번 회차 초안과
    섞여 엉뚱한 글이 배정·발행될 수 있음 (2026-12-30 02:50 회차의 02_i01이 04:47 회차에 남아 있던 일)."""
    files = [f for f in drafts_dir.glob("*_*.*") if f.suffix in (".json", ".md")] if drafts_dir.is_dir() else []
    if not files:
        return 0
    dest.mkdir(parents=True, exist_ok=True)
    for f in files:
        f.replace(dest / f.name)
    return len(files)


def child_env(topic: str) -> dict[str, str]:
    """자식 단계에 주제를 넘긴다 (단계 명령·인자는 그대로, DESIGN §9.7)."""
    return {**os.environ, ENV_NAME: topic}


STAGE_TRIES = 3    # 단계가 실패하면 그 단계만 다시 (처음 1번 + 다시 2번). 2026-12-31 사용자 결정: 실패하고 끝내지 않는다
STAGE_WAIT = 20.0  # 다시 하기 전에 쉬는 초 (두 번째는 2배)


def stage(cmd: list[str], log: list[dict[str, Any]], name: str, topic: str = DEFAULT_TOPIC, *,
          tries: int = STAGE_TRIES, wait: float = STAGE_WAIT) -> int:
    """단계 하나를 돌린다. 실패(rc≠0)하면 잠깐 쉬고 같은 단계를 다시 돌린다. 시도마다 기록을 남긴다(다시 한 것은 try 2·3)."""
    rc = 0
    for n in range(1, max(1, tries) + 1):
        t = time.perf_counter()
        proc = subprocess.run(PY + cmd, cwd=ROOT, capture_output=True, env=child_env(topic))
        out = (proc.stdout + proc.stderr).decode("utf-8", "replace")
        tail = "\n".join(out.strip().splitlines()[-8:])
        rc = proc.returncode
        log.append({"step": name, "rc": rc, "seconds": round(time.perf_counter() - t, 1), "tail": tail,
                    **({"try": n} if n > 1 else {})})
        print(f"[run_once] {name}: rc={rc} {log[-1]['seconds']}s{f' ({n}번째 시도)' if n > 1 else ''}\n{tail}\n", flush=True)
        if rc == 0 or n >= tries:
            break
        print(f"[run_once] {name} 실패 → {wait * n:.0f}초 쉬고 다시 ({n + 1}/{tries})", flush=True)
        time.sleep(wait * n)
    return rc


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="run_once", description="한 번 돌기: 이슈 가져오기 → 작성 → 발행")
    p.add_argument("--date", default="today")
    p.add_argument("--mode", default=None, choices=list(MODES), help="이번만 발행 방식 바꾸기")
    p.add_argument("--out-dir", default=None, help="Stage 1~7 결과 폴더 (기본: out/<주제>/, 연예 out/entertain/). 발행 기록은 늘 out/<주제>/{date}/publish")
    p.add_argument("--until", default=None, choices=STEPS, help="이 단계까지만")
    p.add_argument("--from", dest="start", default=None, choices=["images", "publish"], help="이 단계부터 (앞 단계 결과가 있을 때)")
    p.add_argument("--topic", default=DEFAULT_TOPIC, help=f"주제 (topics/<주제>, 기본 {DEFAULT_TOPIC})")
    p.add_argument("--slot", type=int, default=None, help="오늘 N번째 회차 시각(schedule.plan_runs)까지 기다렸다가 돈다 (실행 루틴용)")
    args = p.parse_args(argv)
    try:
        check_name(args.topic)
        if not topic_dir(args.topic).is_dir():
            raise ValueError(f"주제가 없습니다: {args.topic}")
    except ValueError as e:
        print(f"[run_once] {e}", file=sys.stderr)
        return 2

    if args.slot is not None:
        from datetime import date
        from stages.stage07_publish.schedule import slot_at, wait_for_slot
        try:
            day = date.fromisoformat(resolve_date(args.date).iso_date)
            cfg = publish_settings(load_config().settings.get("publish"))
            print(f"[run_once] slot {args.slot}: 오늘 시각 {slot_at(day, args.slot, cfg):%H:%M}까지 기다림", flush=True)
            w = wait_for_slot(day, args.slot, cfg)
        except ScheduleError as e:
            print(f"[run_once] {e}", file=sys.stderr)
            return 2
        print(f"[run_once] slot {args.slot}: {w['at']:%H:%M} 시작 ({w['waited_seconds']}초 기다림)", flush=True)

    # 겹침 방지: 앞 회차가 아직 돌면 이번 회차는 건너뜀 (2시간 넘은 잠금은 죽은 것으로 보고 무시)
    # 잠금은 주제마다 따로 (연예는 지금처럼 data/run_once.lock)
    lock = ROOT / "data" / lock_name(args.topic)
    lock.parent.mkdir(parents=True, exist_ok=True)
    if lock.is_file() and time.time() - lock.stat().st_mtime < 7200:
        print(f"[run_once] 앞 회차가 아직 도는 중이라 건너뜀 ({lock.read_text(encoding='utf-8').strip()})")
        return 3
    lock.write_text(datetime.now(KST).isoformat(timespec="seconds"), encoding="utf-8")
    prev_topic = os.environ.get(ENV_NAME)
    os.environ[ENV_NAME] = args.topic  # 이 프로세스의 설정 읽기도 같은 주제로 (끝나면 되돌림)
    try:
        return _main(args)
    finally:
        if prev_topic is None:
            os.environ.pop(ENV_NAME, None)
        else:
            os.environ[ENV_NAME] = prev_topic
        lock.unlink(missing_ok=True)


def _main(args: argparse.Namespace) -> int:
    config = load_config()
    try:
        pub = publish_settings(config.settings.get("publish"))
        accounts = accounts_for_topic(load_accounts(None, pub), args.topic)
        if not accounts:
            raise AccountError(f"주제 {args.topic}를 쓰는 계정이 없음 (publish_accounts.yaml의 topic)")
    except (ScheduleError, AccountError) as e:
        print(f"[run_once] {e}", file=sys.stderr)
        return 2
    mode = args.mode or pub["mode"]
    date_iso = resolve_date(args.date).iso_date
    out_root = Path(args.out_dir) if args.out_dir else config.out_root  # out/<주제>/ (DESIGN §9.7)
    day_dir = out_root / date_iso
    # 발행 기록은 --out-dir와 상관없이 늘 out/<주제>/{date}/publish (옛 코드와 같음. 발행 단계가 늘 거기 쓰므로
    # 읽는 곳도 같아야 이미 쓴 이슈·하루 글 수를 맞게 센다. 2026-12-30 합친 뒤 시험에서 발견)
    pub_dir = config.out_root / date_iso / "publish"
    n = min(int(pub["posts_per_run"]), len(accounts))
    od = ["--out-dir", str(out_root)]
    run = {"started": datetime.now(KST).isoformat(timespec="seconds"), "mode": mode, "posts": n, "steps": []}
    log = run["steps"]

    def finish(code: int) -> int:
        run["ended"] = datetime.now(KST).isoformat(timespec="seconds")
        run["total_seconds"] = round(sum(s.get("seconds") or 0 for s in log), 1)
        (day_dir / "runs").mkdir(parents=True, exist_ok=True)
        path = day_dir / "runs" / f"{datetime.now(KST):%H%M%S}.json"
        path.write_text(json.dumps(run, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[run_once] 끝 rc={code}, {run['total_seconds']}초 → {path}")
        return code

    plan = [
        ("collect", ["stages/stage01_collect/run.py", "--date", date_iso, "--refresh"]),  # 매번 새로 (사용자 결정)
        ("extract", ["stages/stage02_extract/run.py", "--date", date_iso]),
        ("cluster", ["stages/stage03_cluster/run.py", "--date", date_iso]),
        ("merge", ["stages/stage04_merge/run.py", "--date", date_iso, "--posts", str(n)]),
    ]
    for name, cmd in ([] if args.start else plan):
        if stage(cmd + od, log, name, args.topic) != 0:
            return finish(2)
        if args.until == name:
            return finish(0)

    # 오늘 이미 쓴 이슈 빼기 (모든 계정 기록)
    days = int(pub.get("dedup_days") or 1)
    posted = [] if args.start else recent_posted(pub_dir.parent.parent, date_iso, days)
    issues_path = day_dir / "issues.json"
    doc = json.loads(issues_path.read_text(encoding="utf-8"))
    res = drop_posted(doc["issues"], posted, n)
    issues_path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    log.append({"step": "pick", "rc": 0, "seconds": 0, **res})
    print(f"[run_once] pick: 이미 쓴 이슈 뺌 {res['dropped'] or '없음'} → 고른 이슈 {res['chosen']}")
    if not res["chosen"] and not args.start:
        return finish(0)
    if args.until == "pick":
        return finish(0)

    for name, cmd in [
        ("images", ["stages/stage06_images/extract.py", "--date", date_iso]),       # 사진 부족 이슈는 예비 이슈로
        ("main_photo", ["stages/stage06_images/pick_main.py", "--date", date_iso]),
        ("write", ["stages/stage05_render/run.py", "--date", date_iso]),
    ] if args.start != "publish" else []:
        if name == "write":
            moved = archive_drafts(day_dir / "drafts", day_dir / "drafts_old" / datetime.now(KST).strftime("%H%M%S"))
            if moved:
                print(f"[run_once] 앞 회차 초안 {moved}개를 drafts_old로 옮김")
        if stage(cmd + od, log, name, args.topic) != 0:
            return finish(2)
        if args.until == name:
            return finish(0)

    # 발행: 계정마다 다른 이슈, 동시에
    drafts_dir = day_dir / "drafts"
    skipped: list[dict[str, str]] = []
    drafts = load_drafts(drafts_dir, skipped)  # 사실·발언 F가 남은 초안은 발행하지 않음 (run.BLOCK_F)
    run["blocked"] = skipped
    logs = {a["name"]: load_log(pub_dir / f"{a['name']}.json") for a in accounts}
    history = recent_posted(pub_dir.parent.parent, date_iso, int(pub.get("dedup_days") or 1))
    pairs = pick_pairs(drafts, accounts, logs, n, extra=True, history=history)  # 이미 쓴 글이 남으면 무작위 계정에 더
    run["pairs"] = pairs
    print(f"[run_once] 발행 배정({mode}): {', '.join(f'{a}←{i}' for a, i in pairs) or '없음'}")
    t = time.perf_counter()
    by_acc: dict[str, list[str]] = {}
    for a, i in pairs:
        by_acc.setdefault(a, []).append(i)

    def publish_account(a: str, ids: list[str]) -> list[int]:
        out_codes = []
        for i in ids:  # 같은 계정(같은 브라우저 프로필)은 차례로
            pr = subprocess.run(PY + ["stages/stage07_publish/run.py", "--date", date_iso, "--only", i, "--account", a,
                                      "--mode", mode, "--drafts-dir", str(drafts_dir)], cwd=ROOT, capture_output=True, timeout=1800,
                                env=child_env(args.topic))
            tail = "\n".join((pr.stdout + pr.stderr).decode("utf-8", "replace").strip().splitlines()[-3:])
            print(f"[run_once] 발행 {a}←{i}: rc={pr.returncode}\n{tail}", flush=True)
            log.append({"step": f"publish {a}<-{i}", "rc": pr.returncode, "seconds": None, "tail": tail})
            out_codes.append(pr.returncode)
        return out_codes

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=max(1, len(by_acc))) as ex:  # 계정끼리는 동시에
        codes = [c for cs in ex.map(lambda kv: publish_account(*kv), by_acc.items()) for c in cs]
    log.append({"step": "publish", "rc": max(codes or [0]), "seconds": round(time.perf_counter() - t, 1)})
    return finish(1 if 1 in codes else max(codes or [0]))


if __name__ == "__main__":
    raise SystemExit(main())
