# -*- coding: utf-8 -*-
"""구조 개편 비교의 공통 계산 (docs/REFACTOR_ACCEPTANCE.md).

골든 만들기(make_golden.py)와 비교 테스트(test_*.py)가 **같은 함수**로 결과를 계산한다.
그래서 이 파일은 구조 개편 중에 고치지 않는다(검수 조건 §0). 고쳐야 하면 멈추고 보고한다.

여기서 부르는 이름이 곧 "지켜야 할 겉모습"이다.
- 모듈 경로: stages.stageNN_*.* (구조가 바뀌어도 옛 경로로 불러올 수 있어야 함, DESIGN §9.9)
- run_once 모듈 속 이름: subprocess, load_config, load_accounts, ROOT
결과는 JSON으로 저장할 수 있는 값만 돌려준다. 임시 폴더·프로젝트 경로·파이썬 경로는 <TMP>·<ROOT>·<PY>로 바꾼다.
"""
from __future__ import annotations

import copy
import dataclasses
import hashlib
import importlib.util
import json
import os
import random
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FIX = ROOT / "tests" / "fixtures" / "refactor"
INPUT = FIX / "input"
GOLDEN = FIX / "golden"
D = "2026-12-30"
PREV = "2026-12-29"
VOLATILE = {"started_at", "finished_at", "elapsed_sec", "elapsed", "sec", "seconds", "total_seconds",
            "duration_ms", "generated_at", "ended", "started"}


# ───────────────────────── 공통 도구 ─────────────────────────

def read_json(p: Path) -> Any:
    return json.loads(Path(p).read_text(encoding="utf-8"))


def read_jsonl(p: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines() if x.strip()]


def jsonable(v: Any) -> Any:
    """JSON 왕복 (튜플→리스트, Path→문자열)."""
    return json.loads(json.dumps(v, ensure_ascii=False, default=str))


def norm(v: Any, tmp: Path | None = None) -> Any:
    """경로를 기호로: 임시 폴더 <TMP>, 프로젝트 <ROOT>, 파이썬 <PY>. 역슬래시는 /로."""
    reps = []
    if tmp is not None:
        reps += [str(tmp), tmp.as_posix()]
    roots = [str(ROOT), ROOT.as_posix()]

    def fix(s: str) -> str:
        s = s.replace(sys.executable, "<PY>").replace(Path(sys.executable).as_posix(), "<PY>")
        for r in reps:
            s = s.replace(r, "<TMP>")
        for r in roots:
            s = s.replace(r, "<ROOT>")
        if "<TMP>" in s or "<ROOT>" in s:
            s = s.replace("\\", "/")
        return s

    def walk(x: Any) -> Any:
        if isinstance(x, str):
            return fix(x)
        if isinstance(x, list):
            return [walk(y) for y in x]
        if isinstance(x, dict):
            return {fix(k): walk(y) for k, y in x.items()}
        return x

    return walk(jsonable(v))


def mask(v: Any) -> Any:
    """시각·걸린 시간 값은 <T>로 (실행마다 달라짐)."""
    if isinstance(v, list):
        return [mask(x) for x in v]
    if isinstance(v, dict):
        return {k: ("<T>" if k in VOLATILE else mask(x)) for k, x in v.items()}
    return v


def load_script(rel: str, name: str) -> Any:
    """stages/…/run.py 같은 스크립트를 모듈로 불러온다 (이름이 겹치지 않게)."""
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def files_under(base: Path) -> list[str]:
    return sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file())


def img_hash(path: Path) -> dict[str, Any]:
    from PIL import Image
    with Image.open(path) as im:
        return {"size": list(im.size), "mode": im.mode, "sha256": hashlib.sha256(im.convert("RGB").tobytes()).hexdigest()}


def make_image(path: Path, w: int, h: int, seed: int = 0) -> Path:
    """고정 그림: 위치마다 색이 다른 그러데이션 (자른 위치가 바뀌면 해시가 바뀜)."""
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (w, h))
    px = im.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = ((x * 7 + seed) % 256, (y * 5 + seed * 3) % 256, ((x + y) * 3) % 256)
    im.save(path, "PNG")
    return path


class FakeLlm:
    """저장된 응답을 돌려주는 가짜 LLM 호출. 받은 인자를 기록한다."""

    def __init__(self, data_fn):
        self.data_fn = data_fn
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kw: Any) -> Any:
        from common.llm import LlmResult
        self.calls.append({k: v for k, v in kw.items() if k in ("system", "user", "schema", "model", "effort")})
        data = self.data_fn(kw)
        return LlmResult(ok=data is not None, data=data, model=kw.get("model") or "", cost_usd=0.0, duration_ms=0,
                         error=None if data is not None else "가짜 호출: 응답 없음")


# ───────────────────────── C1 수집 ─────────────────────────

S1_FIX = ROOT / "stages" / "stage01_collect" / "tests" / "fixtures"
S1_NOW = (2026, 12, 23, 23, 16, 57)
S1_DATE = "2026-12-23"


def run_collect(tmp: Path) -> dict[str, Any]:
    """기존 수집 테스트의 가짜 응답으로 Stage 1 실행 (랭킹 3종·트렌드·뉴스스탠드·기사 본문·블로그)."""
    import urllib.parse

    import httpx
    import yaml

    from common.config import KST
    from common.http_client import HttpClient

    def text(name: str) -> str:
        return (S1_FIX / name).read_text(encoding="utf-8")

    def post(log_no: str, title: str, add_date: str) -> dict[str, Any]:
        return {"logNo": log_no, "title": urllib.parse.quote_plus(title), "addDate": add_date, "categoryNo": "1",
                "isPostNotOpen": 0}

    lst = json.dumps({"postList": [post("224528345418", "오늘 글 하나", "3시간 전"), post("224528375546", "오늘 글 둘", "5시간 전"),
                                   post("224500000001", "어제 글", "2026. 12. 22.")], "totalCount": 3, "countPerPage": 30},
                     ensure_ascii=False)
    rss = ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>t</title>'
           '<item><title>오늘 글 하나</title><guid>https://blog.naver.com/bang_talk/224528345418</guid>'
           '<pubDate>Wed, 23 Dec 2026 19:41:03 +0900</pubDate></item>'
           '<item><title>오늘 글 둘</title><guid>https://blog.naver.com/bang_talk/224528375546</guid>'
           '<pubDate>Wed, 23 Dec 2026 17:00:00 +0900</pubDate></item></channel></rss>')
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        requests.append(f"{request.method} {host}{path}?{request.url.query.decode() if isinstance(request.url.query, bytes) else request.url.query}")
        ranking = {"/ranking/most-viewed": "ranking_most_viewed.json", "/ranking/five-minutes": "ranking_five_minutes.json",
                   "/ranking/sympathy": "ranking_sympathy.json", "/ranking/trend-keyword": "trend_keyword.json"}
        if host == "api-gw.entertain.naver.com" and path in ranking:
            return httpx.Response(200, text=text(ranking[path]))
        if host == "blog.naver.com" and path == "/PostTitleListAsync.naver":
            return httpx.Response(200, text=lst)
        if host == "rss.blog.naver.com":
            return httpx.Response(200, text=rss)
        if host == "m.blog.naver.com":
            return httpx.Response(200, text=text("blog_post_bang_talk_224528345418.html"))
        if host == "n.news.naver.com" and "/article/003/" in path:
            return httpx.Response(200, text=text("article_003_0014402794.html"))
        if host == "n.news.naver.com":
            return httpx.Response(200, text=text("article_312_0000790144.html"))
        return httpx.Response(404)

    tmp.mkdir(parents=True, exist_ok=True)
    sources = tmp / "sources.yaml"
    sources.write_text(yaml.safe_dump({
        "blogs": [{"id": "bang_talk", "name": "연예 INSIDE", "enabled": True, "categories": [], "exclude_title": []},
                  {"id": "off_blog", "name": "꺼진 블로그", "enabled": False}],
        "settings": {"body_excerpt_chars": 300,
                     "news": {"ranking_sources": ["most_viewed", "five_minutes", "sympathy"], "trend_keywords": True,
                              "newsstand_ct6": True, "fetch_article_body": True, "body_top_n": 3}},
    }, allow_unicode=True), encoding="utf-8")
    ns = tmp / "cache" / "news" / S1_DATE
    ns.mkdir(parents=True, exist_ok=True)
    (ns / "newsstand_ct6.json").write_text(json.dumps({
        "collected_at": "2026-12-23T23:16:57+09:00", "date": S1_DATE, "rounds": 2,
        "items": [{"title": "외부 기사", "press": "OSEN", "url": "http://www.osen.co.kr/article/G1112926413"}]},
        ensure_ascii=False), encoding="utf-8")

    run = load_script("stages/stage01_collect/run.py", "_rf_stage01_run")
    now = datetime(*S1_NOW, tzinfo=KST)
    client = HttpClient(transport=httpx.MockTransport(handler), jitter=0.0, host_min_interval={}, sleep=lambda s: None)
    try:
        rc = run.main(["--date", S1_DATE, "--sources", str(sources), "--out-dir", str(tmp / "out"),
                       "--cache-dir", str(tmp / "cache")], client=client, now=now)
    finally:
        client.close()
    out = tmp / "out" / S1_DATE
    log = (out / "run.log").read_text(encoding="utf-8")
    return norm({
        "rc": rc,
        "news": read_jsonl(out / "news.jsonl"),
        "posts": read_jsonl(out / "posts.jsonl"),
        "trend": read_json(out / "trend_keywords.json"),
        "report": mask(read_json(out / "collect_report.json")),
        "requests": requests,
        "cache_files": files_under(tmp / "cache"),
        "out_files": files_under(tmp / "out"),
        "log_markers": re.findall(r"^\S+ (\[[a-z]+\])", log, flags=re.M),
    }, tmp)


# ───────────────────────── C2·C3 묶기·병합 ─────────────────────────

def _day(tmp: Path) -> Path:
    d = tmp / "out" / D
    d.mkdir(parents=True, exist_ok=True)
    return d


def run_cluster(tmp: Path) -> dict[str, Any]:
    day = _day(tmp)
    (day / "extracted.jsonl").write_bytes((INPUT / "out" / D / "extracted.jsonl").read_bytes())
    run = load_script("stages/stage03_cluster/run.py", "_rf_stage03_run")
    rc = run.main(["--date", D, "--out-dir", str(tmp / "out")])
    return norm({"rc": rc, "clusters": read_json(day / "clusters.json"),
                 "report": mask(read_json(day / "cluster_report.json")),
                 "files": files_under(tmp / "out")}, tmp)


def merge_response(kw: dict[str, Any]) -> Any:
    return read_json(INPUT / "merge_llm.json")["response"]


def run_merge(tmp: Path) -> dict[str, Any]:
    """저장된 병합 응답으로 Stage 4 실행 (run_once처럼 --posts 2)."""
    day = _day(tmp)
    for name in ("clusters.json", "trend_keywords.json", "collect_report.json"):
        (day / name).write_bytes((INPUT / "out" / D / name).read_bytes())
    prev = tmp / "out" / PREV
    prev.mkdir(parents=True, exist_ok=True)
    (prev / "issues.json").write_bytes((INPUT / "out" / PREV / "issues.json").read_bytes())
    fake = FakeLlm(merge_response)
    run = load_script("stages/stage04_merge/run.py", "_rf_stage04_run")
    model = read_json(INPUT / "merge_llm.json")["model"]
    rc = run.main(["--date", D, "--out-dir", str(tmp / "out"), "--posts", "2", "--model", model], call_fn=fake)
    # --model을 주면 파일 이름에 모델이 붙으므로, 기본 이름 실행도 한 번 더 (run_once가 쓰는 모양)
    rc2 = run.main(["--date", D, "--out-dir", str(tmp / "out"), "--posts", "2"], call_fn=fake)
    return norm({"rc": [rc, rc2], "issues": read_json(day / "issues.json"),
                 "report": mask(read_json(day / "merge_report.json")),
                 "llm_calls": fake.calls, "files": files_under(tmp / "out")}, tmp)


PICK_FIELDS = ("id", "selected", "post_order", "in_pool", "rank", "role", "flags", "heat", "opportunity", "pick_score")


def pick_fields(issues_doc: dict[str, Any]) -> list[dict[str, Any]]:
    return [{k: i.get(k) for k in PICK_FIELDS} for i in issues_doc["issues"]]


# ───────────────────────── C4 감점·제외 규칙 ─────────────────────────

EPISODE_TITLES = ["태풍상사 3회 줄거리", "3회 연속 1위 차지한 임영웅", "최종회 결말 공개", "드라마 12화 예고",
                  "시청률 10% 돌파한 8회", "5년 만에 컴백", "2회차 공연 매진", "1회 우승", "연예대상 수상"]


def pick_rules(issues_doc: dict[str, Any]) -> dict[str, Any]:
    from stages.stage04_merge import score as sc
    from common.config import KST
    now = datetime(2026, 12, 30, 12, 0, tzinfo=KST)
    issues = issues_doc["issues"]
    cfg = copy.deepcopy(sc.DEFAULT_SCORING)
    weights = cfg["pick_weights"]
    base = {"title": "", "event_types": {"수상": 3}, "statuses": {"보도": 3}, "item_count": 3, "heat": 50, "opportunity": 50}
    synth = []
    for ev in ("논란", "사건사고", "법적분쟁", "수상", "결혼", "시청률"):
        synth.append(dict(base, event_types={ev: 3}))
    episodes = []
    for t in EPISODE_TITLES:
        for ev in ("작품공개", "시청률"):
            episodes.append({"title": t, "event": ev, "recap": sc.is_episode_recap(dict(base, title=t, event_types={ev: 2}))})
    return jsonable({
        "default_scoring": sc.DEFAULT_SCORING,
        "flags_now": [sc.common_flags(i, now) for i in issues],
        "flags_none": [sc.common_flags(i, None) for i in issues],
        "flags_old6": [sc.common_flags(i, now, old_onset_hours=6) for i in issues],
        "pick_score_real": [sc.pick_score(i, weights, cfg) for i in issues],
        "pick_score_synth": [sc.pick_score(i, weights, cfg) for i in synth],
        "pick_score_nocfg": [sc.pick_score(i, weights) for i in synth],
        "main_event": [sc.main_event(i) for i in issues],
        "episode": episodes,
        "selection": issues_doc["selection"],
    })


# ───────────────────────── C5 최근 쓴 이슈 거르기 ─────────────────────────

SAME_ISSUE_CASES = [
    ({"label": "A 편", "tags": ["가"]}, {"label": "A 편", "tags": ["나"]}),
    ({"label": "A", "tags": ["전현무", "기안84"]}, {"label": "B", "tags": ["전현무"]}),
    ({"label": "A", "tags": ["김연경", "MBC방송연예대상"]}, {"label": "B", "tags": ["전현무", "MBC방송연예대상"]}),
    ({"label": None, "tags": []}, {"label": None, "tags": []}),
    ({"tags": ["x"]}, {"label": "y", "tags": ["x", "z"]}),
    ({}, {"label": "", "tags": None}),
]


def dedup(issues_doc: dict[str, Any]) -> dict[str, Any]:
    from stages.stage07_publish import run_once as ro
    from stages.stage07_publish.run import load_log, pick_pairs, same_issue
    out_root = INPUT / "out"
    posted = ro.recent_posted(out_root, D, 3)
    posted1 = ro.recent_posted(out_root, D, 1)
    res = {"recent3": posted, "recent1": posted1, "drop": [], "pairs": []}
    for need, src in ((2, posted), (2, posted1), (3, posted), (2, [])):
        issues = copy.deepcopy(issues_doc["issues"])
        info = ro.drop_posted(issues, src, need)
        keys = ("id", "selected", "post_order", "in_pool", "posted_dup", "rank")
        res["drop"].append({"info": info, "issues": [{k: i.get(k) for k in keys} for i in issues],
                            "others_same": [{k: v for k, v in i.items() if k not in keys}
                                            == {k: v for k, v in o.items() if k not in keys}
                                            for i, o in zip(issues, issues_doc["issues"])]})
    pool = [i for i in issues_doc["issues"] if i.get("in_pool") or i.get("selected")]
    drafts = [{"id": i["id"], "tags": ro.issue_as_post(i)["tags"], "label": i.get("label") or i.get("title")} for i in pool]
    logs = {name: load_log(out_root / D / "publish" / f"{name}.json") for name in ("acc_a", "acc_b")}
    accounts = [{"name": "acc_a", "posts_per_day": 9}, {"name": "acc_b", "posts_per_day": 9}]
    for seed in (1, 7, 42):
        for extra in (False, True):
            for hist in (None, posted):
                res["pairs"].append(pick_pairs(drafts, accounts, logs, 2, extra=extra, rng=random.Random(seed), history=hist))
    tight = [{"name": "acc_a", "posts_per_day": 1}, {"name": "acc_b", "posts_per_day": 20}]
    res["pairs_tight"] = pick_pairs(drafts, tight, logs, 2, extra=True, rng=random.Random(3), history=posted)
    res["same_issue"] = [same_issue(a, b) for a, b in SAME_ISSUE_CASES]
    from stages.stage07_publish.run import find_draft, same_draft
    res["same_draft"] = [same_draft(a, b) for a, b in SAME_ISSUE_CASES + [({"title": "제목"}, {"title": "제목", "label": "x"}),
                                                                         ({"title": "제목"}, {"title": "다른 제목"}),
                                                                         ({"title": ""}, {"title": ""})]]
    res["find_draft"] = [(p.name if p else None) for p in (find_draft(INPUT / "drafts", i) for i in ("i06", "i08", "i01"))]
    return norm(res)


# ───────────────────────── C6 추출·병합 프롬프트 ─────────────────────────

def prompts_extract() -> dict[str, Any]:
    from stages.stage02_extract import extract as ex
    items, dropped = ex.build_items(read_jsonl(INPUT / "news_head.jsonl"), read_jsonl(INPUT / "posts_head.jsonl"), 2500)
    return jsonable({
        "system": ex.SYSTEM_PROMPT,
        "schema": ex.BATCH_SCHEMA,
        "version": ex.PROMPT_VERSION,
        "event_types": ex.EVENT_TYPES,
        "statuses": ex.STATUSES,
        "items": items,
        "dropped": dropped,
        "user": ex.build_user_message(items[:8]),
        "cache_keys": [ex.cache_key("claude-haiku-5-5", it) for it in items],
        "empty": ex.empty_extract() if hasattr(ex, "empty_extract") else None,
    })


def prompts_merge(merge_result: dict[str, Any]) -> dict[str, Any]:
    from stages.stage04_merge import merge as mg
    return jsonable({"system": mg.SYSTEM_PROMPT, "version": mg.PROMPT_VERSION, "schema": mg.MERGE_SCHEMA,
                     "calls": merge_result["llm_calls"]})


# ───────────────────────── C7~C9 글 작성 ─────────────────────────

RENDER_IDS = ("i02", "i05", "i08")


def render_inputs() -> dict[str, dict[str, Any]]:
    return {iid: read_json(INPUT / "render" / f"{iid}.json") for iid in RENDER_IDS}


def writer_prompts() -> dict[str, Any]:
    from stages.stage05_render import writer as w
    users = {}
    for k, (iid, rec) in enumerate(render_inputs().items()):
        users[iid] = [w.build_user_message(rec["material"], D, rng=random.Random(seed)) for seed in (k, 100 + k)]
    plans = {tone: [w.emoji_plan(tone, random.Random(s)) for s in range(12)] for tone in ("normal", "light", "heavy", None)}
    return jsonable({"system": w.build_system_prompt(), "users": users, "emoji_plans": plans,
                     "version": w.PROMPT_VERSION, "schema": w.WRITER_SCHEMA})


def drafts_assembled() -> dict[str, Any]:
    from stages.stage05_render import writer as w
    out = {}
    for iid, rec in render_inputs().items():
        draft = w.assemble_draft(copy.deepcopy(rec["response"]), copy.deepcopy(rec["material"]), date=D, model="claude-opus-5-5")
        draft["stats"] = w.body_stats(draft)
        out[iid] = {"draft": draft, "markdown": w.render_markdown(draft, None)}
    return norm(out)


def review_and_checks(assembled: dict[str, Any]) -> dict[str, Any]:
    from stages.stage05_render import checks as ck
    from stages.stage05_render import distance as ds
    from stages.stage05_render import fix as fx
    from stages.stage05_render import qa
    res: dict[str, Any] = {
        "prompts": {"fix": fx.FIX_SYSTEM, "title": fx.TITLE_SYSTEM, "qa": qa.SYSTEM, "rewrite": ds.REWRITE_SYSTEM,
                    "fix_version": fx.PROMPT_VERSION, "qa_version": qa.PROMPT_VERSION, "distance_version": ds.PROMPT_VERSION},
        "checks": {},
    }
    for iid, rec in render_inputs().items():
        draft = copy.deepcopy(assembled[iid]["draft"])
        mat = rec["material"]
        body = ck.body_check(copy.deepcopy(draft), mat)
        titles = [ck.title_check(c, mat, draft) for c in draft.get("title_candidates") or []]
        dist = ds.distance_check(copy.deepcopy(draft), mat)
        picked = copy.deepcopy(draft)
        ck.pick_title(picked, mat)
        res["checks"][iid] = {"body": body, "titles": titles, "distance": dist,
                              "picked": {k: picked.get(k) for k in ("title", "title_status", "title_candidates")}}
    return norm(res)


# ───────────────────────── C10 사진 ─────────────────────────

PHOTO_COUNTS_CASES = [
    {},                              # 모두 0장 → 예비까지 다 빠짐
    "selected_ok",                   # 선별 이슈 모두 통과
    "first_short",                   # 1위 선별 이슈만 부족 → 예비 1개
    "all_short_spare_ok",            # 선별 모두 부족, 예비 통과
]


def _counts(case: Any, issues: list[dict[str, Any]]) -> dict[str, int]:
    chosen = sorted((i for i in issues if i.get("selected")), key=lambda i: i.get("post_order") or 0)
    spare = [i for i in issues if not i.get("selected") and i.get("in_pool")]
    if case == "selected_ok":
        return {i["id"]: 5 for i in chosen}
    if case == "first_short":
        c = {i["id"]: 5 for i in chosen + spare}
        if chosen:
            c[chosen[0]["id"]] = 1
        return c
    if case == "all_short_spare_ok":
        c = {i["id"]: 1 for i in chosen}
        c.update({i["id"]: 3 for i in spare[1:]})
        return c
    return dict(case)


def images(tmp: Path, issues_doc: dict[str, Any]) -> dict[str, Any]:
    from stages.stage06_images import extract as ex6
    from stages.stage06_images import pick_main as pm
    from stages.stage07_publish import run as pub
    tmp.mkdir(parents=True, exist_ok=True)
    res: dict[str, Any] = {"fill": [], "crops": {}, "square_main": [], "ensure": {}}
    for case in PHOTO_COUNTS_CASES:
        counts = _counts(case, issues_doc["issues"])
        res["fill"].append(ex6.fill_posts(copy.deepcopy(issues_doc["issues"]), lambda i: counts.get(i["id"], 0)))
    res["fill_limits"] = ex6.fill_posts(copy.deepcopy(issues_doc["issues"]), lambda i: 0, max_spare=2, min_ok=3)
    shapes = {"wide": (1600, 900), "tall": (900, 1600), "near": (1000, 1030), "small_wide": (500, 300)}
    src = {k: make_image(tmp / "src" / f"{k}.png", w, h, seed=len(k)) for k, (w, h) in shapes.items()}
    for k, p in src.items():
        res["crops"][k] = [img_hash(c) | {"name": c.name} for c in pm.square_crops(str(p), tmp / "crops", k)]
    cands = [{"n": n, "file": str(src[k])} for n, k in enumerate(("wide", "tall", "near", "small_wide"), start=1)]
    cands.append({"n": 9, "file": str(tmp / "없는파일.jpg")})
    picks = [lambda kw: {"best": 2, "reason": "가운데"}, lambda kw: None,
             lambda kw: {"best": 5, "reason": "범위 밖"}, lambda kw: {"best": 1, "reason": "앞"}]
    for k, fn in enumerate(picks):
        for main in ({"n": 1, "alternatives": [2, 3], "shown": [4, 9]}, {"n": 9, "alternatives": [3]}, {"n": 7}):
            work = tmp / f"sq{k}_{main['n']}"
            fake = FakeLlm(fn)
            r = pm.square_main(main, cands, fake, "m", work, "iX")
            if r.get("file") and Path(r["file"]).is_file():
                r["file_img"] = img_hash(Path(r["file"]))
            r["tried"] = [dict(t, reason=t["reason"].split(":")[0]) for t in r["tried"]]  # 예외 문구는 OS마다 다름
            res["square_main"].append({"case": [k, main], "result": r, "calls": [c["user"] for c in fake.calls]})
    for k, p in src.items():
        acts = [{"op": "title", "text": "t"}, {"op": "image", "file": str(p), "caption": ""}]
        r = pub.ensure_square_main(acts, tmp / "ensure", k)
        res["ensure"][k] = {"result": r, "img": img_hash(Path(acts[1]["file"])), "acts": acts}
    res["ensure"]["none"] = pub.ensure_square_main([{"op": "title", "text": "t"}], tmp / "ensure", "none")
    return norm(res, tmp)


# ───────────────────────── C11 발행 입력 ─────────────────────────

def _with_images(draft: dict[str, Any], tmp: Path) -> dict[str, Any]:
    """초안의 사진 경로를 임시 폴더의 고정 그림으로 (build_actions는 파일이 있는 사진만 넣음). 순서대로 번호."""
    d = copy.deepcopy(draft)
    seen: dict[str, Path] = {}
    for b in d.get("blocks") or []:
        if b.get("type") == "image_slot" and b.get("file"):
            if "missing" in str(b["file"]):
                continue
            if b["file"] not in seen:
                seen[b["file"]] = make_image(tmp / "pubimg" / f"{len(seen) + 1:02d}.jpg", 40, 30, seed=len(seen))
            b["file"] = str(seen[b["file"]])
    return d


def publish_actions(tmp: Path, assembled: dict[str, Any]) -> dict[str, Any]:
    from stages.stage07_publish import run as pub
    out = {}
    for iid, rec in assembled.items():
        out[f"assembled_{iid}"] = pub.build_actions(_with_images(rec["draft"], tmp / iid))
    for name in ("01_i06.json", "02_i08.json"):
        out[name] = pub.build_actions(_with_images(read_json(INPUT / "drafts" / name), tmp / name))
    d = read_json(INPUT / "drafts" / "02_i08.json")  # 사진 파일이 없으면 사진 없이
    out["no_files"] = pub.build_actions(d)
    return norm(out, tmp)


# ───────────────────────── C12 설정 ─────────────────────────

def config_now() -> dict[str, Any]:
    from common.config import load_config
    cfg = load_config()
    return norm({"settings": cfg.settings, "blogs": cfg.blogs, "enabled_blogs": cfg.enabled_blogs,
                 "root": str(cfg.root)})


# ───────────────────────── C13 run_once 명령 ─────────────────────────

def run_once_calls(tmp: Path, argv: list[str], monkeypatch: Any, issues_doc: dict[str, Any],
                   assembled: dict[str, Any]) -> dict[str, Any]:
    """run_once.main(argv)를 자식 프로세스 없이 돌려 부른 명령을 기록한다.
    monkeypatch: pytest의 MonkeyPatch (골든 만들 때는 MonkeyPatch.context())."""
    from stages.stage07_publish import run_once as ro
    real_load = ro.load_config

    def load_config(*a: Any, **k: Any) -> Any:
        return dataclasses.replace(real_load(*a, **k), root=tmp)

    calls: list[dict[str, Any]] = []
    envs: list[Any] = []
    lock_seen: list[bool] = []
    out_dir = tmp / "out"
    day = out_dir / D

    def fake_run(cmd: list[str], cwd: Any = None, capture_output: bool = False, timeout: Any = None, env: Any = None,
                 **kw: Any) -> Any:
        rel = [str(x) for x in cmd]
        calls.append({"cmd": rel, "cwd": str(cwd)})
        envs.append((env or {}).get("ISSUE_TOPIC") if env is not None else os.environ.get("ISSUE_TOPIC"))
        lock_seen.append((tmp / "data" / "run_once.lock").is_file())
        script = next((x for x in rel if x.endswith(".py")), "")
        if script.endswith("stage04_merge/run.py"):
            day.mkdir(parents=True, exist_ok=True)
            (day / "issues.json").write_text(json.dumps(issues_doc, ensure_ascii=False), encoding="utf-8")
        if script.endswith("stage05_render/run.py"):
            (day / "drafts").mkdir(parents=True, exist_ok=True)
            doc = json.loads((day / "issues.json").read_text(encoding="utf-8"))
            chosen = sorted((i for i in doc["issues"] if i.get("selected")), key=lambda i: i["post_order"])
            drafts = list(assembled.values())
            for k, i in enumerate(chosen, 1):
                d = dict(drafts[(k - 1) % len(drafts)]["draft"], issue_id=i["id"], title=f"제목 {i['id']}",
                         label=i.get("title"), tags=ro.issue_as_post(i)["tags"])
                (day / "drafts" / f"{k:02d}_{i['id']}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout=b"ok\n", stderr=b"")

    accounts = [{"name": "acc_a", "blog_id": "blog-a", "ego_profile": "P1", "posts_per_day": 9},
                {"name": "acc_b", "blog_id": "blog-b", "ego_profile": "P2", "posts_per_day": 9}]
    monkeypatch.setattr(ro, "ROOT", tmp)
    monkeypatch.setattr(ro, "load_config", load_config)
    monkeypatch.setattr(ro, "load_accounts", lambda *a, **k: copy.deepcopy(accounts))
    monkeypatch.setattr(ro.subprocess, "run", fake_run)
    (day / "drafts").mkdir(parents=True, exist_ok=True)
    if "--from" not in argv:  # 앞 회차 초안 (drafts_old로 옮겨지는지). --from publish엔 두지 않음(남은 글은 무작위 계정에 배정됨)
        (day / "drafts" / "01_i99.json").write_text("{}", encoding="utf-8")
        (day / "drafts" / "01_i99.md").write_text("", encoding="utf-8")
    else:  # 앞 단계 결과가 있다고 보고 issues.json·초안을 미리 둔다
        (day / "issues.json").write_text(json.dumps(issues_doc, ensure_ascii=False), encoding="utf-8")
        fake_run(["x", "stages/stage05_render/run.py"])
        calls.clear(); envs.clear(); lock_seen.clear()
    rc = ro.main(argv + ["--date", D, "--out-dir", str(out_dir)])
    runs = sorted((day / "runs").glob("*.json"))
    run_doc = read_json(runs[-1]) if runs else None
    files = [re.sub(r"\d{6}", "HHMMSS", f) for f in files_under(tmp)]
    # 발행은 계정끼리 동시에 돌아 순서가 매번 다를 수 있음 → 발행 호출·발행 단계 이름만 정렬
    is_pub = lambda c: any(str(x).endswith("stage07_publish/run.py") for x in c["cmd"])  # noqa: E731
    calls = [c for c in calls if not is_pub(c)] + sorted((c for c in calls if is_pub(c)), key=json.dumps)
    steps = [s["step"] for s in (run_doc or {}).get("steps", [])]
    steps = [s for s in steps if not s.startswith("publish ")] + sorted(s for s in steps if s.startswith("publish "))
    return {"result": norm({"rc": rc, "calls": calls,
                            "steps": steps,
                            "pairs": sorted((run_doc or {}).get("pairs") or []), "mode": (run_doc or {}).get("mode"),
                            "posts": (run_doc or {}).get("posts"),
                            "lock_during_calls": lock_seen, "lock_after": (tmp / "data" / "run_once.lock").exists(),
                            "files": sorted(set(files))}, tmp),
            "topic_env": envs}


RUN_ONCE_VARIANTS = {"default": [], "save": ["--mode", "save"], "until_pick": ["--until", "pick"],
                     "from_publish": ["--from", "publish"], "until_merge": ["--until", "merge"]}


# ───────────────────────── C14 --help ─────────────────────────

HELP_SCRIPTS = [
    "stages/stage01_collect/run.py", "stages/stage02_extract/run.py", "stages/stage03_cluster/run.py",
    "stages/stage04_merge/run.py", "stages/stage05_render/run.py", "stages/stage06_images/run.py",
    "stages/stage06_images/extract.py", "stages/stage06_images/pick_main.py", "stages/stage07_publish/run.py",
    "stages/stage07_publish/schedule.py",
]


def help_text(script: str) -> dict[str, Any]:
    env = dict(os.environ, COLUMNS="200", PYTHONIOENCODING="utf-8")
    env.pop("ISSUE_TOPIC", None)
    p = subprocess.run([sys.executable, "-X", "utf8", script, "--help"], cwd=ROOT, capture_output=True, env=env, timeout=120)
    return {"rc": p.returncode, "out": p.stdout.decode("utf-8", "replace").replace("\r\n", "\n")}


# ───────────────────────── C16 단계 출력 파일 ─────────────────────────

def render_files(tmp: Path, issues_doc: dict[str, Any]) -> dict[str, Any]:
    """Stage 5를 검수 없이(가짜 작성 응답) 돌려 만든 파일 이름."""
    day = _day(tmp)
    (day / "issues.json").write_text(json.dumps(issues_doc, ensure_ascii=False), encoding="utf-8")
    resp = render_inputs()["i08"]["response"]
    fake = FakeLlm(lambda kw: copy.deepcopy(resp))
    run = load_script("stages/stage05_render/run.py", "_rf_stage05_run")
    rc = run.main(["--date", D, "--out-dir", str(tmp / "out"), "--no-review", "--no-backfill", "--no-photos"], call_fn=fake)
    titles = {p.name: read_json(p).get("title") for p in sorted((day / "drafts").glob("*.json"))}
    return norm({"rc": rc, "files": files_under(tmp / "out"), "titles": titles}, tmp)


# ───────────────────────── 골든 묶음 ─────────────────────────

GOLDEN_FILES = {
    "collect": "c01_collect.json", "cluster": "c02_cluster.json", "merge": "c03_merge.json", "pick_rules": "c04_pick_rules.json",
    "dedup": "c05_dedup.json", "prompts_extract": "c06_prompts_extract.json", "prompts_merge": "c06_prompts_merge.json",
    "writer_prompts": "c07_writer_prompts.json", "assembled": "c08_assembled.json", "review": "c09_review_checks.json",
    "images": "c10_images.json", "actions": "c11_build_actions.json", "config": "c12_config.json",
    "run_once": "c13_run_once.json", "help": "c14_help.json", "render_files": "c16_render_files.json",
}


def golden(name: str) -> Any:
    return read_json(GOLDEN / GOLDEN_FILES[name])
