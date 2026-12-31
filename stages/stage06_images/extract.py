# -*- coding: utf-8 -*-
"""Stage 06 Step 3c — 이미지 먼저: 이슈 재료로 사진 추출 → 검수 → 통과 10장이 될 때까지 추가 검색.

설계: docs/DESIGN.md Stage 6 (2026-12-29 변경: 이미지 추출 → 대표 사진 → 글 작성), docs/REVIEW_RULES.md §4·§6-3

회차:
  1회차: 원문 기사 사진 + `{주인공} {프로그램}` + 핵심 포인트 검색어
  2회차: 함께 나온 인물·요약 문장 키워드 (출처 페이지 수 늘림)
  3회차: `{주인공} {프로그램} 방송 장면` 등 넓게
회차마다 새 후보를 더하고 전체를 다시 검수(기준 사진 누적). 통과가 목표 장수가 되면 멈춘다. 모자라면 있는 만큼.

사용법:
    python stages/stage06_images/extract.py --date 2026-12-29 --only i04
출력: out/{date}/images/{issue_id}_photos.json (후보 전부 + 검수 결과 + 회차 기록), {issue_id}_sheet.jpg
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.config import resolve_date  # noqa: E402
from common.jsonl import write_json  # noqa: E402
from stages.stage06_images import article_list as al  # noqa: E402
from stages.stage06_images import page_check  # noqa: E402
from stages.stage06_images import query_plan as qp  # noqa: E402
from stages.stage06_images import search as se  # noqa: E402
from stages.stage06_images.review import review_candidates  # noqa: E402
from stages.stage06_images.store import ImageStore, load_accounts, norm_name  # noqa: E402
from common.topic import cache_rel, current_topic, out_rel  # noqa: E402,F401  주제별 위치 (DESIGN §9.7)

TABS = 3     # 구글 검색 동시 탭 수 (2026-12-29 속도 개선)
WORKERS = 3  # 이슈 몇 개의 사진을 동시에 모을지 (2026-12-29 사용자: 동시에 처리 가능한 건 동시에)
TARGET = 10  # 사용자 결정 2026-12-29: 기본 10장, 안 되면 있는 만큼
MIN_OK = 5   # 통과 사진이 이보다 적으면 그 이슈는 쓰지 않고 다음 이슈로 (2026-12-29 사용자: "그정도면 그냥 다른 주제 쓰자".
             # 2026-12-30 2 → 5: 사진 2~3장 글은 사진 사이가 20줄 넘게 벌어짐. 사용자: "2장은 오바", "5장은 있어야")
FILL_MAX = 30  # 모자랄 때 주인공 단독 사진으로 채우려고 다시 보는 후보 수 상한
MAX_SPARE = 5
FEW_PHOTOS = 5  # 이번 장면 사진이 이보다 적으면 자료 사진(설명 글로 인물 확인, 장면은 다름)도 쓴다
                # (2026-12-29 사용자: "사진 많이 없으면 문맥상 괜찮으면 써도 되는 거 같은데")  # 빠진 자리를 채우려고 더 볼 후보 이슈 수
PER_QUERY = 8  # 기사 페이지를 열지 않아 결과당 몇 초 → 1회차부터 넉넉히
# 검색어 단계(search.issue_queries 1~3)를 묶어 도는 회차. 단계 1·2는 결과와 상관없이 정해지는 검색어라 한 번에 돈다
# (2026-12-29 속도 개선: 5편 중 4편이 2단계까지 갔다 → 회차마다 브라우저·검수를 다시 도는 시간을 줄임)
ROUND_GROUPS: list[tuple[int, ...]] = [(1, 2), (3,)]

ScriptFn = Callable[[Path], tuple[int, str]]
ArticleFn = Callable[[dict[str, Any], Path], list[dict[str, Any]]]


def run_round(iid: str, issue: dict[str, Any], round_no: int, used: set[str], work: Path, date_iso: str,
              script_fn: ScriptFn, stages: tuple[int, ...] | None = None,
              plan: dict[str, Any] | None = None,
              relevance: tuple[Callable[..., Any], str] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    queries, seen = [], set(used)
    for st in stages or (round_no,):
        for q in (qp.stage_queries(plan, st) if plan else se.issue_queries(issue, st)):
            if norm_name(q["q"]) not in seen:
                seen.add(norm_name(q["q"]))
                queries.append(q)
    if not queries:
        return [], {"queries": []}
    scratch = work / f"{iid}_work" / f"r{round_no}"
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    plan = {"space": f"issue-blog 이미지 추출 {date_iso} {iid} {round_no}회차", "out_dir": str(scratch).replace("\\", "/"),
            "results": str(work / f"{iid}_raw_r{round_no}.json").replace("\\", "/"), "delay_ms": 300, "tabs": TABS,
            "per_query": PER_QUERY, "per_page": se.PAGE_CANDIDATES, "queries": queries}
    plan_path = work / f"{iid}_plan_r{round_no}.json"
    write_json(plan_path, plan)
    Path(plan["results"]).unlink(missing_ok=True)  # 앞 회차(같은 번호 다른 이슈) 결과를 읽지 않게
    print(f"{iid} {round_no}회차: 검색어 {len(queries)}개 — " + " / ".join(q["q"] for q in queries))
    timing: dict[str, Any] = {}
    t = time.perf_counter()
    rc, log = script_fn(plan_path)
    timing["search_s"] = round(time.perf_counter() - t, 1)
    try:
        raw = json.loads(Path(plan["results"]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print(f"{iid} {round_no}회차: 검색 결과 없음 (종료 코드 {rc})\n{log.strip()[-600:]}", file=sys.stderr)
        raw = {"queries": []}
    if relevance is not None:  # 출처 페이지가 이번 이슈인지 (글자만, 사진 검수 전)
        t = time.perf_counter()
        before = raw.get("queries") or []
        raw["queries"], c, info_pages = al.filter_pages(issue, before, *relevance)
        kept = {id(p) for q in raw["queries"] for p in q.get("pages") or []}
        # 이번 이슈 페이지가 아니라서 뺀 것 — 사진이 모자라면 주인공 단독 사진을 여기서 채운다 (fill_person)
        dropped = [dict(q, pages=[p for p in q.get("pages") or [] if id(p) not in kept]) for q in before]
        timing.update(page_filter_s=round(time.perf_counter() - t, 1), page_filter_cost=c, **info_pages)
        print(f"{iid} {round_no}회차: 출처 페이지 {info_pages['pages']}개 중 이번 이슈 {info_pages['related']}개")
    note = {q["q"]: q.get("note") for q in queries}
    for q in raw.get("queries") or []:
        q.setdefault("note", note.get(q.get("q")))
    for q in queries:
        used.add(norm_name(q["q"]))
    return raw.get("queries") or [], {"queries": [q["q"] for q in queries], "rc": rc, "timing": timing,
                                      "_dropped": [q for q in (dropped if relevance is not None else []) if q["pages"]]}


def load_plan(path: Path, issue: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """같은 날 다시 돌릴 때 검색어가 바뀌지 않게 저장한 계획을 다시 쓴다 (프롬프트가 바뀌면 새로).
    **같은 이슈일 때만**: 이슈 번호는 회차마다 새로 매겨져서, 번호만 보고 다시 쓰면 앞 회차 다른 이슈의 검색어로 찾는다
    (2026-12-30 발견: SBS 연예대상 i01이 앞 회차 i01 김민경 검색어로 찾아 구글 결과가 전부 '이번 이슈 아님'으로 빠졌다.
    그날 여러 회차에서 구글 회차가 사진을 하나도 못 더해 사진 4장짜리 긴 글이 나왔다)."""
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not (isinstance(plan, dict) and plan.get("version") == qp.PROMPT_VERSION):
        return None
    if issue is not None and plan.get("issue_title") != issue.get("title"):
        return None
    return plan


def extract_issue(iid: str, issue: dict[str, Any], out_dir: Path, store: ImageStore, accounts: Any,
                  call_fn: Callable[..., Any], model: str, script_fn: ScriptFn, article_fn: ArticleFn,
                  target: int = TARGET, page_fn: Any = None, text_model: str | None = None) -> dict[str, Any]:
    """page_fn: 기사 페이지 HTML을 받는 함수(page_check). 주면 구글 사진 중 페이지 안 다른 기사 사진을 거른다.
    model은 사진을 보는 검수용, text_model은 글만 읽는 일(검색어·출처 페이지 거르기)용. 안 주면 model과 같다."""
    text_model = text_model or model
    date_iso = out_dir.name
    work = out_dir / "images"
    work.mkdir(parents=True, exist_ok=True)
    keep = store.dir / "files" / date_iso
    t_all = time.perf_counter()
    timing: dict[str, Any] = {}
    rounds, reviewed, cost = [], [], 0.0
    t = time.perf_counter()
    plan = load_plan(work / f"{iid}_query_plan.json", issue)
    if plan is None:
        plan, c = qp.plan_queries(issue, call_fn, text_model)
        cost += c
        if plan is not None:
            plan = dict(plan, issue_title=issue.get("title"))
            write_json(work / f"{iid}_query_plan.json", plan)
    timing["plan_s"] = round(time.perf_counter() - t, 1)
    print(f"{iid}: 사진 계획 — " + (f"{plan['kind']}, 장면 " + " / ".join(x['desc'] for x in plan['scenes'])
                                  if plan else "모델 실패, 기존 검색어 방식"))
    # 0회차: 이슈 기사 사진 (기사 목록 → 관련 없는 기사 제외 → 점수 상위 기사) — 2026-12-29 사용자 결정
    art_dir = work / f"{iid}_work" / "article"
    if art_dir.exists():
        shutil.rmtree(art_dir)
    art_dir.mkdir(parents=True)
    photo_queries = [q["q"] for q in (plan or {}).get("scene_queries") or [] if not q["q"].startswith("site:")][:4]
    t = time.perf_counter()
    got = article_fn(dict(issue, _photo_queries=photo_queries or [issue.get("title") or ""]), art_dir)
    art, art_info = got if isinstance(got, tuple) else (got, {})
    timing["articles_s"] = round(time.perf_counter() - t, 1)
    if art_info:
        timing["articles"] = art_info.get("timing")
        cost += art_info.get("cost_usd") or 0.0
        print(f"{iid}: 기사 {art_info['counts']['listed']}개 → 날짜 안 {art_info['counts']['in_date']}개 → 이번 이슈 "
              f"{art_info['counts']['related']}개 → 사진 받은 기사 {len(art)}개")
    print(f"{iid}: 기사 사진 {sum(len(p['images']) for p in art)}장 ({timing['articles_s']}초)")
    all_queries: list[dict[str, Any]] = [{"slot": "article", "q": "원문 기사", "note": "이번 이슈 기사에 실린 사진",
                                          "pages": art, "error": None}]
    used: set[str] = set()
    cache: dict[str, Any] = {}  # 회차마다 전체 재검수하되, 이미 판정한 사진은 모델을 다시 부르지 않음
    page_done: dict[str, Any] = {}  # 다른 기사 사진 판정 (사진별, 회차마다 다시 안 봄)
    dropped_q: list[dict[str, Any]] = []  # 이번 이슈가 아니라서 뺀 구글 페이지
    for r, stages in enumerate([(), *ROUND_GROUPS]):
        info: dict[str, Any] = {"queries": ["이슈 기사"], "timing": {}}
        if r > 0:
            new_q, info = run_round(iid, issue, r, used, work, date_iso, script_fn, stages, plan, relevance=(call_fn, text_model))
            all_queries += new_q
            dropped_q += info.pop("_dropped", [])
        cands = se.register({"queries": all_queries}, issue, store, keep)
        t = time.perf_counter()
        n_other = page_check.mark(cands, page_fn, page_done)
        if n_other:
            print(f"{iid} {r}회차: 페이지 안 다른 기사 사진 {n_other}장 제외 ({time.perf_counter() - t:.1f}초)")
        reviewed, c = review_candidates(cands, {}, issue, accounts, call_fn, model, cache=cache)
        info["timing"]["review_s"] = round(time.perf_counter() - t, 1)
        cost += c
        passed = sum(x["review"]["grade"] == "P" for x in reviewed)
        rounds.append(dict(info, round=r, candidates=len(reviewed), passed=passed, cost_usd=round(c, 6)))
        print(f"{iid} {r}회차: 후보 {len(reviewed)}장, 통과 {passed}장 (${c:.4f}) 시간 {info['timing']}")
        if passed >= target:
            break
    reviewed, cost, fb = with_fallback(reviewed, cost, lambda: review_candidates(
        cands, {}, issue, accounts, call_fn, model, cache=cache, person_photos=True), False)
    if fb:
        print(f"{iid}: 이번 장면 사진이 {FEW_PHOTOS}장 미만 → 자료 사진 허용, 통과 {sum(x['review']['grade'] == 'P' for x in reviewed)}장")
    n_pass = sum(x["review"]["grade"] == "P" for x in reviewed)
    if n_pass < MIN_OK and dropped_q:
        t = time.perf_counter()
        reviewed, c, added = fill_person(cands, dropped_q, all_queries, issue, store, keep, accounts, call_fn, model, cache,
                                         page_fn, page_done, MIN_OK - n_pass)
        cost += c
        fb = fb or bool(added)
        timing["fill_s"] = round(time.perf_counter() - t, 1)
        print(f"{iid}: 통과 {n_pass}장 < 최소 {MIN_OK}장 → 주인공 단독 사진 {added}장으로 채움 ({timing['fill_s']}초)")
    timing["total_s"] = round(time.perf_counter() - t_all, 1)
    for x in reviewed:
        if x["review"]["grade"] == "F" and x["sha256"] in store.images:
            store.set_status(x["sha256"], "rejected")
    passed = [x for x in reviewed if x["review"]["grade"] == "P"]
    warn = None if len(passed) >= MIN_OK else f"사진 부족: 통과 {len(passed)}장 (최소 {MIN_OK})"
    doc = {"date": date_iso, "issue_id": iid, "target": target, "passed": len(passed), "warning": warn, "person_photos": fb,
           "query_plan": plan, "timing": timing, "articles": art_info.get("articles"), "rounds": rounds, "review": {"model": model, "cost_usd": round(cost, 6)}, "candidates": reviewed}
    write_json(work / f"{iid}_photos.json", doc)
    se.contact_sheet(reviewed, work / f"{iid}_sheet.jpg")
    se.contact_sheet(passed, work / f"{iid}_passed.jpg")
    print(f"{iid}: 통과 {len(passed)}/{target}장" + (f" — {warn}" if warn else ""))
    return doc


def fill_person(cands: list[dict[str, Any]], dropped_q: list[dict[str, Any]], all_queries: list[dict[str, Any]],
                issue: dict[str, Any], store: ImageStore, keep: Path, accounts: Any, call_fn: Callable[..., Any], model: str,
                cache: dict[str, Any], page_fn: Any, page_done: dict[str, Any], need: int) -> tuple[list[dict[str, Any]], float, int]:
    """이슈 사진이 최소에 못 미치면 주인공 단독 사진(작품 스틸·행사·셀카)으로 **최소까지만** 채운다.
    (2026-12-30 사용자: "없으면 작품스틸 행사사진 셀카등 조보아 단독사진들로 최소만 채우면되지")
    재료: 구글이 찾았지만 '이번 이슈 페이지 아님'으로 뺀 페이지의 사진 중, 페이지 제목에 주인공 이름이 있는 것.
    검수는 자료 사진 기준(review.is_person_photo: 글 주인공이 주인공, 혼자 나온 사진, 워터마크·카드뉴스 등은 그대로 탈락).
    반환: (전체 검수 결과, 비용, 채운 장수)."""
    from stages.stage06_images.review import person_check

    main = (issue.get("headline_people") or issue.get("people") or [""])[0]
    old = {c["sha256"] for c in cands}
    every = se.register({"queries": all_queries + dropped_q}, issue, store, keep)
    new = [c for c in every if c["sha256"] not in old and person_check(c, main, accounts)[0] == "caption"][:FILL_MAX]
    if not new:
        return review_candidates(cands, {}, issue, accounts, call_fn, model, cache=cache, person_photos=True) + (0,)
    for k, c in enumerate(new, start=len(cands) + 1):
        c.update(n=k, fill=True)
    page_check.mark(new, page_fn, page_done)
    reviewed, cost = review_candidates(cands + new, {}, issue, accounts, call_fn, model, cache=cache, person_photos=True)
    added = 0
    for c in reviewed:
        rv = c["review"]
        if not (c.get("fill") and rv["grade"] == "P"):
            continue
        if rv.get("people") == 1 and added < need:
            added += 1
            rv["use"] = "인물"
            rv["reasons"].append("이슈 사진이 모자라 주인공 단독 자료 사진으로 채움")
        else:
            rv.update(grade="W", **{"pass": False})
            rv["reasons"].append("자료 사진은 최소 장수까지만, 혼자 나온 사진만 씀")
    return reviewed, cost, added


SKIP_FLAGS = ("expired", "episode")  # Stage 4가 후보에서 뺀 이슈 (처음 터진 지 오래됨, 회차 줄거리)


def can_spare(issue: dict[str, Any]) -> bool:
    """예비로 쓸 수 있는 이슈: 선별 밖, 최근에 쓴 이슈 아님, Stage 4 제외 아님."""
    return (not issue.get("selected") and not issue.get("posted_dup")
            and not any(f in (issue.get("flags") or []) for f in SKIP_FLAGS))


def post_order_candidates(issues: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(선별 이슈 post_order 순, 예비 이슈 = 후보 풀 rank 순 → 그다음 풀 밖 rank 순).
    풀 밖까지 보는 이유: 2026-12-30 21:20 회차에 풀 8개 중 4개가 오늘 쓴 이슈라 예비가 2개뿐이어서 2편 중 1편만 발행됨
    (사용자: "없으면 후보풀 밖이라도 쳐다봐야지")."""
    chosen = sorted((i for i in issues if i.get("selected")), key=lambda i: i.get("post_order") or 0)
    rank = lambda i: i.get("rank") or 999  # noqa: E731
    ok = [i for i in issues if can_spare(i)]
    spare = sorted((i for i in ok if i.get("in_pool")), key=rank) + sorted((i for i in ok if not i.get("in_pool")), key=rank)
    return chosen, spare


def fill_posts(issues: list[dict[str, Any]], photos_fn: Callable[[dict[str, Any]], int],
               max_spare: int = MAX_SPARE, min_ok: int = MIN_OK, workers: int = 1) -> dict[str, Any]:
    """선별 이슈마다 사진을 모으고, 통과 사진이 min_ok보다 적은 이슈는 빼고 예비 이슈로 자리를 채운다.
    photos_fn(issue) → 통과 사진 수. 반환: {posts: [id 순서], skipped: [{id, passed}], tried_spare}."""
    chosen, spare = post_order_candidates(issues)
    need = len(chosen)
    posts: list[str] = []
    skipped: list[dict[str, Any]] = []

    def judge(issue: dict[str, Any], n: int) -> None:
        if n >= min_ok:
            posts.append(issue["id"])
        else:
            skipped.append({"id": issue["id"], "title": issue.get("title"), "passed": n,
                            "reason": f"사진 부족: 통과 {n}장 (최소 {min_ok})"})

    # 고른 이슈는 동시에 (2026-12-29 사용자: 동시에 처리 가능한 건 동시에), 예비 이슈는 모자랄 때만 하나씩
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(chosen) or 1))) as ex:
        for issue, n in zip(chosen, ex.map(photos_fn, chosen)):
            judge(issue, n)
    for issue in spare[:max_spare]:
        if len(posts) >= need:
            break
        judge(issue, photos_fn(issue))
    return {"need": need, "posts": posts, "skipped": skipped,
            "tried_spare": max(0, len(posts) + len(skipped) - len(chosen))}


def with_fallback(reviewed: list[dict[str, Any]], cost: float, rerun: Callable[[], tuple[list[dict[str, Any]], float]],
                  person_photos: bool) -> tuple[list[dict[str, Any]], float, bool]:
    """통과가 FEW_PHOTOS보다 적으면 자료 사진을 허용해 다시 판정(캐시라 모델 호출은 거의 없음). (결과, 비용, 자료 사진 허용 여부)."""
    if person_photos or sum(x["review"]["grade"] == "P" for x in reviewed) >= FEW_PHOTOS:
        return reviewed, cost, person_photos
    again, c2 = rerun()
    return again, cost + c2, True


def se_image_size(path: str) -> tuple[int, int]:
    from stages.stage06_images.run import image_size

    w, h = image_size(path)
    return w or 0, h or 0


def rereview(iid: str, issue: dict[str, Any], out_dir: Path, accounts: Any, call_fn: Callable[..., Any],
             model: str, person_photos: bool = False) -> dict[str, Any]:
    work = out_dir / "images"
    path = work / f"{iid}_photos.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    cands = [{k: v for k, v in c.items() if k != "review"} for c in doc["candidates"]]
    for c in cands:  # 지난 검수에서 잘라 낸 사본이 아니라 원본부터 다시 본다 (2026-12-29)
        if c.get("orig_file"):
            c["file"] = c.pop("orig_file")
            c["width"], c["height"] = se_image_size(c["file"])
    cache: dict[str, Any] = {}
    reviewed, cost = review_candidates(cands, {}, issue, accounts, call_fn, model, cache=cache, person_photos=person_photos)
    reviewed, cost, fb = with_fallback(reviewed, cost, lambda: review_candidates(
        [{k: v for k, v in c.items() if k != "review"} for c in cands], {}, issue, accounts, call_fn, model,
        cache=cache, person_photos=True), person_photos)
    passed = [x for x in reviewed if x["review"]["grade"] == "P"]
    doc.update(candidates=reviewed, passed=len(passed), person_photos=fb, review={"model": model, "cost_usd": round(cost, 6)})
    doc.pop("main", None)
    write_json(path, doc)
    se.contact_sheet(reviewed, work / f"{iid}_sheet.jpg")
    se.contact_sheet(passed, work / f"{iid}_passed.jpg")
    print(f"{iid}: 다시 검수 — 통과 {len(passed)}/{len(reviewed)}장 (${cost:.4f})")
    return doc


def main(argv: list[str] | None = None, *, script_fn: ScriptFn | None = None, article_fn: ArticleFn | None = None,
         call_fn: Callable[..., Any] | None = None) -> int:
    from common.config import load_config
    from common.llm import call_claude

    ap = argparse.ArgumentParser(prog="stage06_extract", description="이미지 먼저: 사진 추출·검수 (목표 10장)")
    ap.add_argument("--date", default="today")
    ap.add_argument("--only", action="append", help="이 이슈만. 없으면 선별 이슈 전부 + 사진 부족 이슈는 예비 이슈로 바꿈")
    ap.add_argument("--target", type=int, default=TARGET)
    ap.add_argument("--model", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--images-dir", default=None)
    ap.add_argument("--accounts", default=None)
    ap.add_argument("--review-only", action="store_true", help="다시 수집하지 않고 기존 후보만 다시 검수")
    ap.add_argument("--person-photos", action="store_true", help="장면이 달라도 주인공 1명 인물 사진은 통과 (I-3b)")
    args = ap.parse_args(argv)
    date_iso = resolve_date(args.date).iso_date
    out_dir = (Path(args.out_dir) if args.out_dir else ROOT / out_rel(current_topic())) / date_iso
    try:
        issues = {i["id"]: i for i in json.loads((out_dir / "issues.json").read_text(encoding="utf-8"))["issues"]}
    except (OSError, ValueError, KeyError):
        print(f"입력 없음: {out_dir / 'issues.json'}", file=sys.stderr)
        return 2
    try:
        llm_cfg = load_config().settings.get("llm") or {}
        model = args.model or llm_cfg.get("image_model") or llm_cfg.get("qa_model") or "claude-haiku-5-5"
        text_model = args.model or llm_cfg.get("qa_model") or "claude-haiku-5-5"  # 글만 읽는 일은 싼 모델 그대로
    except Exception:  # noqa: BLE001
        model = text_model = args.model or "claude-haiku-5-5"
    if article_fn is None:
        from stages.stage06_images import article_photos as ap_

        text_fn = al.default_text_fn()

        def article_fn(issue: dict[str, Any], wd: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
            info = al.pick_articles(issue, issue.get("_photo_queries") or [], date_iso, call_fn or call_claude, text_model,
                                    text_fn, ROOT / cache_rel(current_topic()) / "news" / date_iso)
            t = time.perf_counter()
            pages = al.to_pages(info["picked"], wd, ap_.default_download)
            info["timing"]["download_s"] = round(time.perf_counter() - t, 1)
            info["articles"] = [{k: a.get(k) for k in ("press", "published_at", "title", "url", "status", "score")}
                                | {"photos": len(a.get("photos") or [])} for a in info["articles"]]
            return pages, info
    page_fn = page_check.default_page_fn() if script_fn is None else None  # 시험(가짜 검색)에서는 페이지를 받지 않음
    store = ImageStore(args.images_dir) if args.images_dir else ImageStore()
    accounts = load_accounts(args.accounts)
    code = 0
    if not args.only:  # 선별 이슈 전부, 사진 부족 이슈는 다음 이슈로 바꿔 images/selection.json에 기록
        def photos_fn(issue: dict[str, Any]) -> int:
            path = out_dir / "images" / f"{issue['id']}_photos.json"
            if args.review_only:
                if not path.is_file():
                    return 0
                doc = rereview(issue["id"], issue, out_dir, accounts, call_fn or call_claude, model,
                               person_photos=args.person_photos)
            else:
                doc = extract_issue(issue["id"], issue, out_dir, store, accounts, call_fn or call_claude, model,
                                    script_fn or se.run_script, article_fn, target=args.target, page_fn=page_fn, text_model=text_model)
            return int(doc.get("passed") or 0)
        sel = fill_posts(list(issues.values()), photos_fn, workers=WORKERS)
        write_json(out_dir / "images" / "selection.json", {"date": date_iso, "min_ok": MIN_OK, **sel})
        for x in sel["skipped"]:
            print(f"{x['id']}: 빠짐 — {x['reason']}")
        print(f"글 쓸 이슈: {', '.join(sel['posts'])} ({len(sel['posts'])}/{sel['need']}편)")
        return 0 if sel["posts"] else 2
    for iid in args.only:
        if iid not in issues:
            print(f"{iid}: 이슈 없음", file=sys.stderr)
            code = 2
            continue
        if args.review_only:
            rereview(iid, issues[iid], out_dir, accounts, call_fn or call_claude, model, person_photos=args.person_photos)
            continue
        extract_issue(iid, issues[iid], out_dir, store, accounts, call_fn or call_claude, model,
                      script_fn or se.run_script, article_fn, target=args.target, page_fn=page_fn, text_model=text_model)
    return code


if __name__ == "__main__":
    sys.exit(main())
