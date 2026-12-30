# -*- coding: utf-8 -*-
"""Stage 06 Step 3c 테스트: 이슈 재료 검색어, 통과 목표까지 회차 반복 — 가짜 브라우저·LLM."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.jsonl import write_json  # noqa: E402
from common.llm import LlmResult  # noqa: E402
from stages.stage06_images import extract as ex  # noqa: E402
from stages.stage06_images import search as se  # noqa: E402

ISSUE = {"id": "i04", "title": "이효리, '저스트 메이크업2'서 손톱 사고 고백에 눈물",
         "summary": "이효리가 반려견 싸움을 말리다 손톱을 잃은 사고를 고백했다. 결승에서 그레이스 안이 손톱 장식을 준비했다.",
         "key_points": ["이효리가 과거 손가락 사고 고백", "방송에서 눈물을 보임"],
         "headline_people": ["이효리", "그레이스안"], "works": ["저스트 메이크업"],
         "sources": [{"type": "news", "url": "https://n.news.naver.com/article/312/1", "source": "텐아시아"}]}


def test_issue_queries_by_round():
    assert se.program_label(ISSUE) == "저스트 메이크업2"
    r1 = se.issue_queries(ISSUE, 1)
    assert [q["q"] for q in r1] == ["이효리 저스트 메이크업2", "site:youtube.com 이효리 저스트 메이크업2",
                                    "site:instagram.com 이효리 저스트 메이크업2", "이효리 저스트 메이크업2 과거 손가락",
                                    "이효리 저스트 메이크업2 방송 눈물"]
    assert r1[4]["note"] == "방송에서 눈물을 보임"
    r2 = [q["q"] for q in se.issue_queries(ISSUE, 2)]
    assert r2[0] == "이효리 저스트 메이크업2 그레이스안" and len(r2) >= 2
    assert "이효리 저스트 메이크업2 방송 장면" in [q["q"] for q in se.issue_queries(ISSUE, 3)]


def _jpg(path: Path, shade: int, size=(900, 600)):
    from PIL import Image, ImageDraw

    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    for x in range(size[0]):  # 사진마다 다른 무늬 → dHash가 달라 중복으로 안 걸림
        d.line([(x, 0), (x, size[1])], fill=(((x * shade) // 7) % 256,) * 3)
    im.save(path)
    return str(path).replace("\\", "/")


def test_rounds_until_target(tmp_path):
    out = tmp_path / "out" / "2026-12-29"
    write_json(out / "issues.json", {"issues": [ISSUE]})
    calls = []

    def fake_script(plan_path):
        plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
        r = len(calls) + 1
        calls.append(plan["per_query"])
        qs = []
        for k, q in enumerate(plan["queries"]):
            f = _jpg(Path(plan["out_dir"]) / f"c{k}.jpg", 3 + r * 10 + k)
            qs.append({"slot": q["slot"], "q": q["q"], "error": None, "pages": [
                {"page_url": f"https://x/{r}/{k}", "site": "x.com", "title": "t", "direct": True,
                 "images": [{"file": f, "src": "s", "caption": "이효리가 울었다"}]}]})
        Path(plan["results"]).write_text(json.dumps({"queries": qs}, ensure_ascii=False), encoding="utf-8")
        return 0, "ok"

    def fake_llm(**kw):
        if "same_scene" in kw["schema"]["properties"]:
            return LlmResult(ok=True, data={"same_scene": "같음", "target": 1, "reason": "r"}, cost_usd=0.0)
        return LlmResult(ok=True, data={"kind": "방송화면", "people": 1, "scene_match": "맞음", "visible_text": "",
                                        "desc": "d"}, cost_usd=0.0)

    code = ex.main(["--date", "2026-12-29", "--only", "i04", "--target", "5", "--out-dir", str(tmp_path / "out"),
                    "--images-dir", str(tmp_path / "img")],
                   script_fn=fake_script, article_fn=lambda issue, wd: [], call_fn=fake_llm)
    assert code == 0
    doc = json.loads((out / "images" / "i04_photos.json").read_text(encoding="utf-8"))
    # 1회차 = 검색어 1·2단계를 한 번에 → 목표 5장을 채우면 3단계(2회차) 없이 멈춤 (2026-12-29 속도 개선)
    # 0회차 = 이슈 기사 사진만 검수, 모자라서 1회차(검색어 1·2단계 한 번에) → 목표 5장을 채우면 멈춤
    assert [r["round"] for r in doc["rounds"]] == [0, 1] and calls == [8]
    assert len(doc["rounds"][1]["queries"]) == len(ex.se.issue_queries(ISSUE, 1)) + len(ex.se.issue_queries(ISSUE, 2))
    assert doc["passed"] >= 5 and doc["warning"] is None
    assert next(c["note"] for c in doc["candidates"] if "방송 눈물" in c["query"]) == "방송에서 눈물을 보임"
    assert (out / "images" / "i04_passed.jpg").is_file()


def test_query_plan_used_and_cached(tmp_path):
    """Haiku 사진 계획이 있으면 그 검색어로 찾고, 계획은 저장해 다시 돌릴 때 그대로 쓴다."""
    out = tmp_path / "out" / "2026-12-29"
    write_json(out / "issues.json", {"issues": [ISSUE]})
    searched, plans = [], []

    def fake_script(plan_path):
        plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
        searched.append([q["q"] for q in plan["queries"]])
        Path(plan["results"]).write_text(json.dumps({"queries": []}), encoding="utf-8")
        return 0, "ok"

    def fake_llm(**kw):
        if "scenes" in kw["schema"]["properties"]:
            plans.append(1)
            return LlmResult(ok=True, data={"kind": "방송발언", "broad": ["이효리 손톱"], "scenes": [
                {"desc": "결승에서 우는 이효리", "source": "방송캡처", "queries": ["이효리 저스트메이크업2 결승",
                                                                          "site:youtube.com 저스트메이크업2 이효리",
                                                                          "site:instagram.com 이효리 저스트메이크업2"]}]},
                             cost_usd=0.0)
        return LlmResult(ok=True, data={"kind": "방송화면", "people": 1, "scene_match": "맞음", "visible_text": "",
                                        "desc": "d"}, cost_usd=0.0)

    args = ["--date", "2026-12-29", "--only", "i04", "--out-dir", str(tmp_path / "out"), "--images-dir", str(tmp_path / "img")]
    assert ex.main(args, script_fn=fake_script, article_fn=lambda issue, wd: [], call_fn=fake_llm) == 0
    assert searched[0][0] == "이효리 저스트메이크업2 결승" and searched[1] == ["이효리 손톱"]  # 1회차 장면, 2회차 넓은 검색어
    doc = json.loads((out / "images" / "i04_photos.json").read_text(encoding="utf-8"))
    assert doc["query_plan"]["kind"] == "방송발언"
    searched.clear()
    ex.main(args, script_fn=fake_script, article_fn=lambda issue, wd: [], call_fn=fake_llm)
    assert plans == [1] and searched[0][0] == "이효리 저스트메이크업2 결승"  # 저장한 계획을 다시 씀


def test_clean_text_drops_half_emoji():
    assert se.clean_text("송혜교 응원 \ud83d") == "송혜교 응원 " and se.clean_text(None) == ""
    json.dumps({"c": se.clean_text("a\ud83d")}, ensure_ascii=False).encode("utf-8")  # 저장 가능


def test_article_pick_filters_date_and_relevance(tmp_path):
    """기사 목록 → 날짜 밖·관련 없는 기사 제외 → 사진·설명 점수 상위만."""
    from stages.stage06_images import article_list as al

    def art(aid, day, cap, n):
        imgs = "".join(f'<img src="https://imgnews.pstatic.net/image/108/2026/12/{day}/{aid}_00{k}_x.jpg?type=w647">'
                       f'<em class="img_desc">{cap}</em>' for k in range(n))
        return (f'<meta property="og:title" content="t{aid}"><div id="comp_news_article">본문 {aid}{imgs}</div>'
                f'<span class="media_end_head_info_datestamp_time" data-date-time="2026-12-{day} 09:00:00"></span>')
    pages = {"0000000001": art("0000000001", "29", "이효리 눈물", 2), "0000000002": art("0000000002", "29", "", 4),
             "0000000004": art("0000000004", "28", "이효리 손톱", 1)}
    search = " ".join(f"https://n.news.naver.com/mnews/article/108/{a}" for a in pages)

    def text_fn(url, cache):
        return search if "search.naver" in url else pages.get(url.rsplit("/", 1)[1])

    def call(**kw):  # 2번 기사는 관련 없음
        return LlmResult(ok=True, data={"related": [k for k in range(1, 9) if k != 2]}, cost_usd=0.0)
    r = al.pick_articles({"title": "t", "summary": "s", "headline_people": ["이효리"]}, ["q"], "2026-12-29", call, "m", text_fn,
                         None, top_n=1)
    status = {a["aid"][-1]: a["status"] for a in r["articles"]}
    assert r["counts"]["listed"] == 3 and len(r["articles"][0]["photos"]) == 2
    assert not al.in_date_range("2026-12-01T09:00:00+09:00", "2026-12-29") and al.in_date_range("2026-12-28T09:00:00+09:00", "2026-12-29")
    assert status["2"] == "관련 없음" and status["1"] == "선택" and status["4"] == "관련·사진 있음(점수 밖)"


def test_filter_pages_keeps_related_only():
    from stages.stage06_images import article_list as al
    qs = [{"q": "a", "pages": [{"site": "x", "title": "이번 이슈"}, {"site": "y", "title": "검은 수녀들 후기"}]}]
    out, _, info = al.filter_pages({"title": "t"}, qs, lambda **kw: LlmResult(ok=True, data={"related": [1]}, cost_usd=0.0), "m")
    assert [p["title"] for p in out[0]["pages"]] == ["이번 이슈"] and info == {"pages": 2, "related": 1}
    out, _, _ = al.filter_pages({"title": "t"}, qs, lambda **kw: LlmResult(ok=True, data={"kind": "x"}, cost_usd=0.0), "m")
    assert len(out[0]["pages"]) == 2  # 모델 답이 이상하면 그대로


def test_fill_posts_replaces_photo_poor_issue():
    """통과 사진이 최소보다 적은 이슈는 빼고, 선별 밖 후보 풀에서 rank 순으로 채운다."""
    issues = [
        {"id": "i01", "selected": True, "post_order": 1, "in_pool": True, "rank": 1},
        {"id": "i02", "selected": True, "post_order": 2, "in_pool": True, "rank": 2},
        {"id": "i03", "selected": False, "in_pool": False, "rank": 3},
        {"id": "i04", "selected": False, "in_pool": True, "rank": 5},
        {"id": "i05", "selected": False, "in_pool": True, "rank": 4},
    ]
    passed = {"i01": 5, "i02": 1, "i05": 0, "i04": 3}
    seen = []

    def fn(i):
        seen.append(i["id"])
        return passed[i["id"]]
    sel = ex.fill_posts(issues, fn, min_ok=2)
    assert sel["posts"] == ["i01", "i04"] and [x["id"] for x in sel["skipped"]] == ["i02", "i05"]
    assert seen == ["i01", "i02", "i05", "i04"]  # 풀 안 예비 먼저, 다 채우면 멈춤(풀 밖 i03은 안 봄)
    sel = ex.fill_posts(issues, lambda i: 9)
    assert sel["posts"] == ["i01", "i02"] and sel["tried_spare"] == 0


def test_fill_posts_goes_outside_pool_when_spare_runs_out():
    """풀 안 예비가 바닥나면 풀 밖 이슈를 rank 순으로 (2026-12-30 21:20 회차: 예비 2개뿐이라 1편만 발행).
    최근에 쓴 이슈(posted_dup)·Stage 4 제외(expired·episode)는 건너뛴다."""
    issues = [
        {"id": "i01", "selected": True, "post_order": 1, "in_pool": True, "rank": 1},
        {"id": "i02", "selected": True, "post_order": 2, "in_pool": True, "rank": 2},
        {"id": "i03", "selected": False, "in_pool": True, "rank": 3},
        {"id": "i04", "selected": False, "in_pool": False, "rank": 4, "posted_dup": True},
        {"id": "i05", "selected": False, "in_pool": False, "rank": 5, "flags": ["episode"]},
        {"id": "i06", "selected": False, "in_pool": False, "rank": 7},
        {"id": "i07", "selected": False, "in_pool": False, "rank": 6, "flags": ["expired"]},
        {"id": "i08", "selected": False, "in_pool": False, "rank": 8},
        {"id": "i09", "selected": False, "in_pool": False, "rank": 9},
    ]
    seen = []

    def fn(i):
        seen.append(i["id"])
        return {"i01": 5, "i08": 4}.get(i["id"], 0)
    sel = ex.fill_posts(issues, fn, min_ok=2)
    assert sel["posts"] == ["i01", "i08"]
    assert seen == ["i01", "i02", "i03", "i06", "i08"]
    sel = ex.fill_posts(issues, lambda i: 0, max_spare=2)
    assert sel["tried_spare"] == 2  # 시도 상한은 그대로


def test_fallback_only_when_few():
    few = [{"review": {"grade": "P"}}]
    many = [{"review": {"grade": "P"}}] * ex.FEW_PHOTOS
    calls = []

    def rerun():
        calls.append(1)
        return few + few, 0.5
    assert ex.with_fallback(many, 0.1, rerun, False) == (many, 0.1, False) and not calls
    out, cost, fb = ex.with_fallback(few, 0.1, rerun, False)
    assert len(out) == 2 and fb and abs(cost - 0.6) < 1e-9


def test_load_plan_only_for_same_issue(tmp_path):
    """같은 번호라도 다른 이슈의 검색 계획은 다시 쓰지 않는다 (2026-12-30: SBS 연예대상이 앞 회차 김민경 검색어로 찾음)."""
    import json as _json
    from stages.stage06_images import query_plan as qp
    p = tmp_path / "i01_query_plan.json"
    p.write_text(_json.dumps({"version": qp.PROMPT_VERSION, "issue_title": "김민경 근황", "scene_queries": []}), encoding="utf-8")
    assert ex.load_plan(p, {"title": "김민경 근황"}) is not None
    assert ex.load_plan(p, {"title": "2026 SBS 연예대상"}) is None
    p.write_text(_json.dumps({"version": qp.PROMPT_VERSION, "scene_queries": []}), encoding="utf-8")
    assert ex.load_plan(p, {"title": "김민경 근황"}) is None  # 이슈 표시가 없는 옛 계획도 다시 만든다


def test_fill_person_tops_up_to_minimum_only(tmp_path, monkeypatch):
    """이슈 사진이 모자라면 뺀 페이지의 주인공 단독 사진으로 최소까지만 채운다 (2026-12-30 사용자 결정)."""
    issue = {"title": "조보아 아들 공개", "headline_people": ["조보아"], "people": ["조보아"]}
    cands = [{"n": 1, "sha256": "a", "caption": "조보아 아들 공개", "origin": "article"}]
    extra = [{"n": k, "sha256": f"x{k}", "caption": cap, "origin": "google"} for k, cap in
             enumerate(["조보아 인터뷰", "조보아 제작발표회", "조보아 화보", "다른 배우 인터뷰"], start=2)]
    monkeypatch.setattr(ex.se, "register", lambda *a, **k: [dict(c) for c in cands + extra])

    def fake_review(cs, *a, **k):
        out = []
        for c in cs:
            people = 2 if c["caption"] == "조보아 제작발표회" else 1
            out.append(dict(c, review={"grade": "P", "pass": True, "people": people, "reasons": []}))
        return out, 0.1
    monkeypatch.setattr(ex, "review_candidates", fake_review)
    reviewed, cost, added = ex.fill_person(cands, [{"q": "q", "pages": [1]}], [], issue, None, tmp_path, ex.load_accounts(None) if False else __import__("stages.stage06_images.store", fromlist=["Accounts"]).Accounts([]),
                                           None, "m", {}, None, {}, need=1)
    by = {c["caption"]: c["review"]["grade"] for c in reviewed}
    assert added == 1 and by["조보아 인터뷰"] == "P"
    assert by["조보아 제작발표회"] == "W" and by["조보아 화보"] == "W"  # 여럿 나온 사진·최소를 넘는 사진은 안 씀
    assert "다른 배우 인터뷰" not in by  # 제목에 주인공 이름이 없는 페이지 사진은 보지도 않음
