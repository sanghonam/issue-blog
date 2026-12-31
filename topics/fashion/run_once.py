# -*- coding: utf-8 -*-
"""스타 패션 한 회차: 글감 고르기 → 사진 → 글쓰기·사실 검수 → 발행 초안 → 계정마다 1편 발행.

    python -X utf8 topics/fashion/run_once.py                 # 설정 mode대로 (settings.publish.mode)
    python -X utf8 topics/fashion/run_once.py --mode save     # 이번만 임시저장
    python -X utf8 topics/fashion/run_once.py --until write   # 글까지만 (발행 안 함)

- 계정: publish_accounts.yaml에서 topic: fashion인 계정 (계정 하나 = ego lite 프로필 하나). 한 회차에 계정마다 다른 글 1편.
- 연예 run_once.py(stages/stage07_publish)는 연예 단계가 코드에 박혀 있어 쓰지 않는다. 발행은 Stage 7 run.py를 그대로 부른다.
- 결과: out/fashion/{date}/run_{HHMMSS}/ (select·photos·write), 초안은 out/fashion/{date}/drafts/, 발행 기록은 out/fashion/{date}/publish/.
- 최근 dedup_days일에 어느 패션 계정이든 쓴 인물은 다시 쓰지 않는다 (Stage 7 same_issue: 첫 태그 = 인물).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.config import KST  # noqa: E402
from common.topic import ENV_NAME  # noqa: E402

TOPIC = "fashion"
PY = [sys.executable, "-X", "utf8"]
SPARE = 2  # 사진·글에서 빠질 때를 위해 계정 수보다 더 볼 글감 수
WRITE_SPARE = 1  # 계정 수보다 더 쓸 글 수 (2026-12-30 시험: 탑 글이 사실 검수로 빠져 룩찾 몫이 없었음)
PUBLISH_PARALLEL = 3  # 같이 발행할 계정 수 (2026-12-30 사용자 "동시에 처리 가능한 것들을 묶어서 시간 단축하자")
PUBLISH_STAGGER_SEC = 20


def order_picks(picks: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """정보형·장면형을 번갈아 점수순으로 (한 회차에 한쪽만 몰리지 않게)."""
    a, b = list(picks.get("정보형") or []), list(picks.get("장면형") or [])
    out = []
    while a or b:
        for lst in (a, b):
            if lst:
                out.append(lst.pop(0))
    return out


def _norm(s: str) -> str:
    return str(s).replace(" ", "").lower()


USED = {"scheduled", "published"}  # 임시저장(saved)은 쓴 것으로 세지 않는다 (2026-12-31 사용자: 시험으로 임시저장한 5개가 다음 회차 글감에서 빠졌다)


def used_posts(logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """발행 기록들에서 실제로 나간(발행·예약) 글만."""
    return [e for lg in logs for e in (lg.get("posts") or {}).values() if e.get("status") in USED]


def posted_persons(posted: list[dict[str, Any]]) -> set[str]:
    """발행 기록에서 인물 이름(첫 태그·label 앞부분)."""
    seen = {_norm((e.get("tags") or [""])[0]) for e in posted} | {_norm((e.get("label") or "").split(" ")[0]) for e in posted}
    seen.discard("")
    return seen


def drop_recent(cands: list[dict[str, Any]], posted: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """최근에 쓴 인물(발행 기록의 첫 태그·label 앞부분)과 같은 인물의 글감은 뺀다."""
    seen = posted_persons(posted)
    keep, dropped = [], []
    for c in cands:
        names = {_norm(c["person"])} | {_norm(t) for t in re.split(r"[\s,·]+", str(c["person"])) if len(t) >= 2}  # '트와이스 나연' = '나연'
        if names & seen:
            dropped.append(f"{c['id']} {c['person']}")
        else:
            keep.append(c)
    return keep, dropped


LOCK_STALE_SEC = 7200       # 2시간 넘은 잠금은 죽은 것으로 본다 (연예 run_once와 같음)
OTHER_WAIT_SEC = 45 * 60    # 연예 회차가 도는 중이면 이만큼까지 기다린다 (같은 PC에서 브라우저·구글 검색을 같이 써서)


def related_urls(feed: list[dict[str, Any]], logs: list[dict[str, Any]], title: str, tags: list[str]) -> list[str]:
    """글 끝 '같이 보면 좋은 글' 2개의 주소. 그 블로그에 공개된 글(RSS)에서 같은 인물 → 겹치는 태그 → 최근 순.
    Stage 7의 pick_related는 '스타·연예' 카테고리 글만 고르는데 패션 블로그 글은 기본 카테고리('게시판')라 하나도 안 붙었다
    (2026-12-31, 글이 2개 넘는 블로그에도 안 붙음). 그래서 카테고리를 가리지 않고 여기서 골라 --related-url로 넘긴다."""
    from stages.stage07_publish.related import CATEGORY, pick_related
    return [r["url"] for r in pick_related([{**f, "category": CATEGORY} for f in feed], logs, title=title, tags=tags, mood=None)]


def wait_other_topic(lock: Path, now: Any = time.time, sleep: Any = time.sleep, log: Any = print) -> int:
    """연예 회차 잠금이 살아 있으면 끝날 때까지 기다린다 (최대 OTHER_WAIT_SEC). 반환: 기다린 초."""
    waited = 0
    while lock.is_file() and now() - lock.stat().st_mtime < LOCK_STALE_SEC and waited < OTHER_WAIT_SEC:
        if waited == 0:
            log(f"[fashion] 연예 회차가 도는 중이라 기다림 ({lock})")
        sleep(30)
        waited += 30
    return waited


def step(name: str, cmd: list[str], log: list[dict[str, Any]]) -> int:
    t0 = time.time()
    print(f"[fashion] {name} 시작: {' '.join(cmd)}", flush=True)
    proc = subprocess.run(PY + cmd, cwd=ROOT, env={**os.environ, ENV_NAME: TOPIC}, capture_output=True)
    out = proc.stdout.decode("utf-8", "replace") + proc.stderr.decode("utf-8", "replace")
    tail = out.strip().splitlines()[-6:]
    log.append({"step": name, "rc": proc.returncode, "seconds": round(time.time() - t0, 1), "tail": tail})
    print("\n".join("   " + x for x in tail), flush=True)
    return proc.returncode


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default="today")
    ap.add_argument("--mode", default=None, choices=["now", "schedule", "save"])
    ap.add_argument("--until", default=None, choices=["select", "photos", "write", "drafts"])
    ap.add_argument("--select-dir", default=None, help="시험용: 이미 돌린 select 폴더를 다시 씀 (고르기 건너뜀)")
    ap.add_argument("--slot", type=int, default=None, help="오늘 N번째 회차 시각(topic.yaml publish_runs)까지 기다렸다가 돈다 (실행 루틴용)")
    ap.add_argument("--show-times", action="store_true", help="루틴이 매일 깰 시각과 오늘 회차 시각만 보여 주고 끝")
    a = ap.parse_args(argv)
    os.environ[ENV_NAME] = TOPIC
    from common.config import load_config, resolve_date
    from stages.stage07_publish.accounts import accounts_for_topic, load_accounts
    from stages.stage07_publish.run import load_log
    from stages.stage07_publish.schedule import settings as publish_settings
    from topics.fashion.publish.draft import to_draft

    config = load_config()
    pub = publish_settings(config.settings.get("publish"))
    mode = a.mode or pub["mode"]
    date_iso = resolve_date(a.date).iso_date
    accounts = accounts_for_topic(load_accounts(None, pub), TOPIC)
    if not accounts:
        print("[fashion] topic: fashion 계정이 없음 (publish_accounts.yaml)", file=sys.stderr)
        return 2
    day = config.out_root / date_iso
    # 그날 시각: 연예와 같은 방식(루틴은 매일 고정 시각에 깨고, 회차가 그날 무작위 시각까지 기다림). 구간만 패션 것
    from datetime import date as _date
    from stages.stage07_publish.schedule import ScheduleError, fire_times, plan_runs, wait_for_slot
    sched = {**pub, "runs": config.settings.get("publish_runs") or pub["runs"]}
    today = _date.fromisoformat(date_iso)
    if a.show_times:
        for f, r in zip(fire_times(sched), plan_runs(today, sched)):
            print(f"slot {f['slot']} ({f['window']}): 루틴 {f['at']} · 가장 늦으면 {f['latest']} · 오늘 {r['at']:%H:%M}")
        return 0
    if a.slot is not None:
        try:
            print(f"[fashion] slot {a.slot}: 오늘 시각 {plan_runs(today, sched)[a.slot - 1]['at']:%H:%M}까지 기다림", flush=True)
            w = wait_for_slot(today, a.slot, sched)
        except (ScheduleError, IndexError) as e:
            print(f"[fashion] slot 오류: {e}", file=sys.stderr)
            return 2
        print(f"[fashion] slot {a.slot}: {w['at']:%H:%M} 시작 ({w['waited_seconds']}초 기다림)", flush=True)
    wait_other_topic(ROOT / "data" / "run_once.lock")
    lock = ROOT / "data" / "run_once_fashion.lock"
    if a.slot is not None:   # 아침 두 회차는 10분 차이로 잡힐 수 있다: 앞 패션 회차가 돌면 건너뛰지 않고 기다린다
        wait_other_topic(lock)
    if lock.is_file() and time.time() - lock.stat().st_mtime < LOCK_STALE_SEC:
        print(f"[fashion] 앞 회차가 아직 도는 중이라 건너뜀 ({lock.read_text(encoding='utf-8').strip()})")
        return 3
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(datetime.now(KST).isoformat(), encoding="utf-8")
    stamp = datetime.now(KST).strftime("%H%M%S")
    work = day / f"run_{stamp}"
    run: dict[str, Any] = {"started": datetime.now(KST).isoformat(timespec="seconds"), "mode": mode,
                           "accounts": [x["name"] for x in accounts], "steps": []}
    log = run["steps"]

    def finish(code: int) -> int:
        run["ended"] = datetime.now(KST).isoformat(timespec="seconds")
        (day / "runs").mkdir(parents=True, exist_ok=True)
        p = day / "runs" / f"{stamp}.json"
        p.write_text(json.dumps(run, ensure_ascii=False, indent=1), encoding="utf-8")
        lock.unlink(missing_ok=True)
        print(f"[fashion] 끝 rc={code} → {p}")
        return code

    try:
        sel = Path(a.select_dir) if a.select_dir else work / "select"
        # 최근에 발행한 인물: 후보를 뽑기 전에 먼저 뺀다 (2026-12-31: 전에는 사실 확인을 다 한 뒤에 뺐다)
        days = int(pub.get("dedup_days") or 1)
        from datetime import date, timedelta
        posted = []
        for k in range(max(1, days)):
            for f in sorted((config.out_root / (date.fromisoformat(date_iso) - timedelta(days=k)).isoformat() / "publish").glob("*.json")):
                posted += used_posts([load_log(f)])
        persons = sorted(posted_persons(posted))
        if not a.select_dir and step("select", ["topics/fashion/select/run.py", "--date", date_iso, "--out", str(sel),
                                                "--skip-persons", ",".join(persons)], log):
            return finish(2)
        if a.until == "select":
            return finish(0)
        # 계정 수 + 여유분 (발행한 인물은 여기서 한 번 더 거른다)
        picks = order_picks(json.loads((sel / "picks.json").read_text(encoding="utf-8")))
        picks, dropped = drop_recent(picks, posted)
        want = [c["id"] for c in picks[:len(accounts) + SPARE]]
        run["picks"] = {"chosen": want, "dropped_recent": dropped}
        print(f"[fashion] 글감: {want} (최근에 쓴 인물 뺌: {dropped or '없음'})")
        if not want:
            return finish(0)
        if step("photos", ["topics/fashion/photos/run.py", "--date", date_iso, "--candidates", str(sel / "candidates.json"),
                           "--ids", ",".join(want), "--out", str(work / "photos")], log):
            return finish(2)
        ph = {r["id"]: r for r in json.loads((work / "photos" / "photos.json").read_text(encoding="utf-8"))["items"]}
        # 글은 계정 수 + WRITE_SPARE편 쓴다: 사실 검수에서 한 편 빠져도 계정이 비지 않게 (같이 쓰니 시간은 그대로)
        ok = [i for i in want if (ph.get(i) or {}).get("decision") == "사용"][:len(accounts) + WRITE_SPARE]
        # 사진에서 떨어진 장면은 새 글이 올라올 때까지 후보에서 뺀다 (같은 장면을 회차마다 다시 모으지 않게)
        from common.topic import cache_root
        from topics.fashion.select import skip as SK
        by_id = {c["id"]: c for c in json.loads((sel / "candidates.json").read_text(encoding="utf-8"))}
        SK.remember(cache_root(TOPIC) / "select" / "rejected.json", date.fromisoformat(date_iso),
                    [(by_id[i], (ph.get(i) or {}).get("decision") or "사진 없음") for i in want
                     if i in by_id and (ph.get(i) or {}).get("decision") != "사용"])
        run["photos_ok"] = ok
        print(f"[fashion] 사진 통과: {ok}")
        if a.until == "photos" or not ok:
            return finish(0)
        if step("write", ["topics/fashion/write/run.py", "--date", date_iso, "--candidates", str(sel / "candidates.json"),
                          "--photos", str(work / "photos" / "photos.json"), "--ids", ",".join(ok), "--out", str(work / "write"),
                          "--parallel", str(len(ok))], log):
            return finish(2)
        if a.until == "write":
            return finish(0)
        drafts = day / "drafts"
        if drafts.exists():  # 앞 회차 초안은 옮겨 둔다
            old = day / "drafts_old" / stamp
            old.mkdir(parents=True, exist_ok=True)
            for f in drafts.glob("*.json"):
                f.rename(old / f.name)
        drafts.mkdir(parents=True, exist_ok=True)
        made = []
        for k, i in enumerate(ok, 1):
            f = work / "write" / f"{i}.json"
            if not f.exists():
                continue
            d = json.loads(f.read_text(encoding="utf-8"))
            dr = to_draft(d["material"], d["write"])
            (drafts / f"{k:02d}_{i}.json").write_text(json.dumps(dr, ensure_ascii=False, indent=1), encoding="utf-8")
            made.append(i)
        run["drafts"] = made
        if a.until == "drafts" or not made:
            return finish(0)
        # 계정마다 1편 (글 순서 = 정보형·장면형 번갈아 점수순)
        from stages.stage07_publish.run import blocked_reason
        pairs, k = [], 0
        rel: dict[str, list[str]] = {}
        for acc in accounts:
            while k < len(made):
                i = made[k]
                k += 1
                dr = json.loads(next(drafts.glob(f"*_{i}.json")).read_text(encoding="utf-8"))
                if why := blocked_reason(dr):
                    print(f"[fashion] {i} 발행 안 함 (사실 검수 남음): {why}")
                    run.setdefault("blocked", []).append({"id": i, "why": why})
                    continue
                pairs.append((acc["name"], i))
                try:
                    from stages.stage07_publish.related import fetch_rss, log_posts
                    rel[i] = related_urls(fetch_rss(acc["blog_id"]), log_posts(ROOT / "out" / TOPIC, acc["name"]),
                                          dr.get("title") or "", dr.get("tags") or []) if acc.get("blog_id") else []
                except Exception as e:  # noqa: BLE001 — RSS를 못 읽으면 넣지 않고 발행은 계속
                    print(f"[fashion] {i} 같이 보면 좋은 글 건너뜀: {e}")
                break
        run["pairs"] = pairs
        def publish(k_pair: tuple[int, tuple[str, str]]) -> int:
            k, (acc_name, i) = k_pair
            time.sleep(k * PUBLISH_STAGGER_SEC)  # 브라우저 프로필을 한꺼번에 띄우지 않게 조금씩 늦춰 시작
            return step(f"publish {acc_name} {i}", ["stages/stage07_publish/run.py", "--date", date_iso, "--only", i,
                                                      "--account", acc_name, "--mode", mode, "--drafts-dir", str(drafts),
                                                      *[x for u in rel.get(i) or [] for x in ("--related-url", u)]], log)

        # 계정마다 브라우저 프로필과 발행 기록 파일이 따로라 같이 돌린다 (PUBLISH_PARALLEL=1이면 차례로)
        t_pub = time.time()
        with ThreadPoolExecutor(max_workers=max(1, min(PUBLISH_PARALLEL, len(pairs) or 1))) as ex:
            list(ex.map(publish, enumerate(pairs)))
        run["publish_seconds"] = round(time.time() - t_pub, 1)
        rcs = [s["rc"] for s in log]   # 1 = 네이버 로그인 필요 (stage07 run.py와 같은 뜻으로 돌려준다)
        return finish(0 if all(r == 0 for r in rcs) else 1 if 1 in rcs else 2)
    except Exception as e:  # noqa: BLE001
        run["error"] = repr(e)
        return finish(2)


if __name__ == "__main__":
    raise SystemExit(main())
