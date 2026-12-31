# -*- coding: utf-8 -*-
"""글 쓸 근거 분석 테스트 — 유입 묶기, 발행 기록 붙이기, 홈판·검색 묶음."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze  # noqa: E402

ACC = [{"name": "issuekok", "label": "이슈콕", "blog_id": "happy-style", "topic": "entertain", "topic_label": "연예"}]


def test_channel_groups_naver_referers():
    assert analyze.channel("네이버 메인_모바일_홈판") == "홈판"
    assert analyze.channel("네이버 메인_모바일_패션뷰티판") == "홈판"
    assert analyze.channel("네이버 메인_PC") == "홈판"
    assert analyze.channel("네이버 통합검색_모바일") == "통합검색"
    assert analyze.channel("네이버 블로그검색_PC") == "블로그검색"
    assert analyze.channel("네이버 블로그_모바일") == "블로그 안"
    assert analyze.channel("Google") == "다른 곳"


def test_title_shape():
    s = analyze.title_shape("역시 클래스.. 김연경, 2026 MBC 대상 받은 이유?")
    assert s["reaction"] and s["question"] and s["number"]
    assert not analyze.title_shape("서인영 재혼식 공개")["reaction"]


def test_query_match_marks_words_in_title_and_tags():
    m = analyze.query_match("서인영 재혼식 현장 공개", "경건 그 자체.. 서인영, 최지훈 대표와 십자가 앞 재혼식 공개", ["서인영", "최지훈"])
    assert [(w["word"], w["title"], w["tags"]) for w in m["words"]] == [
        ("서인영", True, True), ("재혼식", True, False), ("현장", False, False), ("공개", True, False)]
    assert m["n"] == 4 and not m["all_in_title"]


def _day(d, refs, titles):
    return {"date": d, "posts_cv": [{"title": t, "url": f"http://blog.naver.com/x/{no}", "cv": 1} for no, t in titles.items()],
            "post_refs": refs}


def test_analyze_splits_home_and_search_and_drops_untitled():
    days = {"happy-style": [
        _day("2026-12-30", {
            "1": {"referers": [{"name": "네이버 메인_모바일_홈판", "cv": 6}, {"name": "네이버 블로그_모바일", "cv": 1}], "queries": []},
            "2": {"referers": [{"name": "네이버 통합검색_모바일", "cv": 10}],
                  "queries": [{"query": "서인영 재혼식 현장", "cv": 9}, {"query": "", "cv": 1}]},
            "3": {"referers": [{"name": "네이버 메인_모바일_홈판", "cv": 50}], "queries": []},  # 제목 없음 → 뺌
        }, {"1": "강원래 아내 김송, 재수술 결심한 이유?", "2": "서인영, 재혼식 공개", "3": ""}),
    ]}
    meta = {"2": {"tags": ["서인영"], "hook": "T6", "chars": 900, "images": 5, "headings": 2, "hour": 10, "mood": "감동"}}
    a = analyze.analyze(ACC, days, "2026-12-30", "2026-12-30", meta)
    assert a["channels"]["홈판"] == 6 and a["channels"]["통합검색"] == 10
    assert a["dropped"]["홈판"] == 50  # 지운 글로 들어온 홈판 조회는 따로
    assert [p["no"] for p in a["home"]["posts"]] == ["1"]
    assert a["home"]["home"]["count"] == 1 and a["home"]["rest"]["count"] == 1
    s = a["search"]
    assert [p["no"] for p in s["posts"]] == ["2"] and s["total"] == 10
    assert s["missing_words"] == [("현장", 9)]
    assert s["kinds"]["queries"] == 1 and s["kinds"]["word_in_title"] == 66.7
    assert s["profile"]["hooks"] == [("T6", 1)]
    o = a["ours"]  # 발행 기록 있는 글(2)만
    assert o["home"]["posts"] == [] and [p["no"] for p in o["search"]["posts"]] == ["2"]


def test_load_publish_meta_reads_hook_from_draft(tmp_path: Path):
    day = tmp_path / "out" / "entertain" / "2026-12-30"
    (day / "drafts_old" / "093230").mkdir(parents=True)
    (day / "publish").mkdir(parents=True)
    title = "딸 서이 울음에 진땀.. 이민정, 기내 승객들에 사과한 이유?"
    (day / "drafts_old" / "093230" / "01_i01.json").write_text(json.dumps(
        {"title": title, "title_candidates": [{"text": "다른 제목", "type": "T1"}, {"text": title, "type": "T2"}]}, ensure_ascii=False), encoding="utf-8")
    (day / "publish" / "issuekok.json").write_text(json.dumps({"posts": {"i01": {
        "status": "published", "title": title, "draft": "01_i01.json", "draft_dir": str(day / "drafts"),
        "post_url": "https://blog.naver.com/happy-style/224536339143", "tags": ["이민정"], "chars": 1000, "images": 6,
        "check": {"headings": [{"text": "a"}, {"text": "b"}]}, "at": "2026-12-30T10:04:00+09:00", "mood": "웃음"}}}, ensure_ascii=False),
        encoding="utf-8")
    m = analyze.load_publish_meta(tmp_path)["224536339143"]
    assert (m["hook"], m["hour"], m["headings"], m["account"], m["topic_dir"]) == ("T2", 10, 2, "issuekok", "entertain")


def test_published_posts_lists_every_published_post_with_period_stats():
    days = {"happy-style": [
        {"date": "2026-12-30", "posts_cv": [{"title": "글2", "url": "http://blog.naver.com/x/2", "cv": 10}],
         "posts_like": [{"title": "글2", "url": "http://blog.naver.com/x/2", "like": 3}],
         "post_refs": {"2": {"referers": [{"name": "네이버 통합검색_모바일", "cv": 8}, {"name": "네이버 메인_모바일_홈판", "cv": 2}]}}},
        {"date": "2026-12-01", "posts_cv": [{"title": "글2", "url": "http://blog.naver.com/x/2", "cv": 99}]},  # 기간 밖
    ]}
    meta = {"2": {"account": "issuekok", "title": "글2", "url": "https://blog.naver.com/happy-style/2", "at": "2026-12-30T10:00:00+09:00"},
            "nourl:issuekok:2026-12-31:i01": {"account": "issuekok", "title": "글9", "url": None, "at": "2026-12-31T01:00:00+09:00"},
            "7": {"account": "다른계정", "title": "남의 글", "at": "2026-12-30T00:00:00+09:00"}}
    out = analyze.published_posts(ACC, days, "2026-12-24", "2026-12-30", meta)
    # 글9는 기간 끝(12-30) 뒤인 12-31에 발행 → 빠진다
    assert [(x["title"], x["cv"], x["like"], x["home"], x["search"], x["blog"]) for x in out] == [("글2", 10, 3, 2, 8, "이슈콕")]
    out = analyze.published_posts(ACC, days, "2026-12-25", "2026-12-31", meta)
    assert [x["title"] for x in out] == ["글9", "글2"]
