# -*- coding: utf-8 -*-
"""블로그 통계 도구 테스트 — 네이버 응답 풀기, 받을 날짜 고르기."""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import report  # noqa: E402


def stat(data_id, cols, table):
    return {"dataId": data_id, "data": {"columnInfo": cols, "rows": table}}


def test_rows_turns_columns_into_records():
    s = stat("uv", ["date", "total"], {"date": ["2026-12-31", "2026-12-30"], "total": [3, 5]})
    assert report.rows(s) == [{"date": "2026-12-31", "total": 3}, {"date": "2026-12-30", "total": 5}]
    assert report.rows(None) == []
    assert report.rows({"data": {}}) == []


def test_uv_by_date_merges_responses():
    a = [stat("uv", ["date", "total"], {"date": ["2026-12-31", "2026-12-30"], "total": [3, 5]})]
    b = [stat("uv", ["date", "total"], {"date": ["2026-12-16"], "total": [7]})]
    assert report.uv_by_date([a, b]) == {"2026-12-31": 3, "2026-12-30": 5, "2026-12-16": 7}


def test_parse_day_reads_dashboard_ranks_and_referers():
    daily = [
        {"dataId": "dashboard", "data": {"value": {"dailyCv": 38, "dailyLike": 13, "dailyComment": 1, "dailyRelationDelta": 2}}},
        stat("rankCv", ["uri", "cv", "title", "createDate"], {"uri": ["u1"], "cv": [11], "title": ["글1"], "createDate": ["2026.12.30. 10:31"]}),
        stat("refererTotal", ["referrerDomain", "referrerSearchEngine", "cv"],
             {"referrerDomain": ["네이버 통합검색_모바일", "네이버 메인_모바일_홈판"], "referrerSearchEngine": ["1", "0"], "cv": [12, 2]}),
        stat("refererDetail", ["searchQuery", "cv"], {"searchQuery": ["서인영"], "cv": [10]}),
    ]
    like = [stat("rankLike", ["uri", "event", "title", "createDate"], {"uri": ["u1"], "event": [9], "title": ["글1"], "createDate": ["x"]})]
    posts = {"224536378450": [
        stat("refererTotal", ["referrerDomain", "referrerSearchEngine", "cv"], {"referrerDomain": ["네이버 통합검색_모바일", ""], "referrerSearchEngine": ["1", ""], "cv": [1413, 0]}),
        stat("refererDetail", ["searchQuery", "cv"], {"searchQuery": ["서인영 재혼식 현장 공개"], "cv": [1360]})]}
    day = report.parse_day("2026-12-31", {"daily": daily, "like": like, "posts": posts}, uv=30)
    assert day["v"] == report.DAY_VERSION
    assert day["post_refs"] == {"224536378450": {"referers": [{"name": "네이버 통합검색_모바일", "cv": 1413, "search": True}],
                                                 "queries": [{"query": "서인영 재혼식 현장 공개", "cv": 1360}]}}
    assert (day["uv"], day["cv"], day["like"], day["comment"], day["neighbor"]) == (30, 38, 13, 1, 2)
    assert day["posts_cv"] == [{"title": "글1", "url": "u1", "cv": 11, "created": "2026.12.30. 10:31"}]
    assert day["posts_like"][0]["like"] == 9
    assert day["referers"] == [{"name": "네이버 통합검색_모바일", "cv": 12, "search": True},
                               {"name": "네이버 메인_모바일_홈판", "cv": 2, "search": False}]
    assert day["queries"] == [{"query": "서인영", "cv": 10}]


def test_dates_to_fetch_skips_only_final_cached_days(tmp_path: Path):
    today = date(2026, 12, 31)
    v = report.DAY_VERSION
    (tmp_path / "2026-12-29.json").write_text(json.dumps({"final": True, "v": v}), encoding="utf-8")   # 굳은 날 → 건너뜀
    (tmp_path / "2026-12-28.json").write_text(json.dumps({"final": False, "v": v}), encoding="utf-8")  # 굳기 전에 받은 날 → 다시
    (tmp_path / "2026-12-30.json").write_text(json.dumps({"final": True, "v": v}), encoding="utf-8")   # 어제 → 늘 다시
    (tmp_path / "2026-12-27.json").write_text(json.dumps({"final": True}), encoding="utf-8")           # 옛 모양(글별 유입 없음) → 다시
    # 오늘(12-31)은 받지 않는다: 어제부터 4일
    assert report.dates_to_fetch(tmp_path, 4, today) == ["2026-12-30", "2026-12-28", "2026-12-27"]


def test_uv_starts_cover_range_in_15_day_steps():
    assert report.uv_starts([]) == []
    assert report.uv_starts(["2026-12-31", "2026-12-25"]) == ["2026-12-31"]
    days = [f"2026-12-{d:02d}" for d in range(2, 32)]  # 30일
    assert report.uv_starts(days) == ["2026-12-31", "2026-12-16"]


ACCS = [{"name": "a", "label": "a", "blog_id": "ba", "topic": "entertain", "topic_label": "연예"},
        {"name": "b", "label": "b", "blog_id": "bb", "topic": "fashion", "topic_label": "패션"}]


def day(d, uv, cv, like, posts_cv=(), posts_like=(), referers=(), queries=()):
    return {"date": d, "uv": uv, "cv": cv, "like": like, "comment": 0, "neighbor": 0, "nb_add": 0, "nb_friend": 0, "nb_delete": 0,
            "posts_cv": [{"title": t, "url": u, "cv": c} for t, u, c in posts_cv],
            "posts_like": [{"title": t, "url": u, "like": c} for t, u, c in posts_like],
            "referers": [{"name": n, "cv": c, "search": False} for n, c in referers],
            "queries": [{"query": q, "cv": c} for q, c in queries]}


def test_aggregate_sums_period_and_ranks_across_blogs():
    days = {
        "ba": [day("2026-12-29", 10, 12, 1, [("글1", "u1", 5)], [("글1", "u1", 1)], [("홈판", 6)], [("서인영", 3)]),
               day("2026-12-30", 30, 40, 4, [("글1", "u1", 20), ("글2", "u2", 8)], [("글2", "u2", 4)], [("홈판", 30), ("검색", 10)]),
               day("2026-12-20", 999, 999, 99)],  # 기간 밖
        "bb": [day("2026-12-30", 20, 25, 9, [("글3", "u3", 25)], [("글3", "u3", 9)], [("검색", 20)], [("서인영", 2)])],
    }
    agg = report.aggregate(ACCS, days, "2026-12-29", "2026-12-30")
    assert agg["total"]["uv"] == 60 and agg["total"]["like"] == 14
    assert [(b["name"], b["uv"], b["uv_share"]) for b in agg["blogs"]] == [("a", 40, 66.7), ("b", 20, 33.3)]
    assert [(t["topic"], t["uv"]) for t in agg["topics"]] == [("연예", 40), ("패션", 20)]
    assert [(p["title"], p["cv"], p["blog"]) for p in agg["posts_cv"]] == [("글3", 25, "b"), ("글1", 25, "a"), ("글2", 8, "a")]  # 같으면 공감 많은 쪽
    assert [(p["title"], p["like"]) for p in agg["posts_like"]] == [("글3", 9), ("글2", 4), ("글1", 1)]
    assert agg["referers"][0] == {"name": "홈판", "cv": 36, "share": 54.5}
    assert agg["queries"][0] == {"query": "서인영", "cv": 5, "blogs": ["a", "b"]}


def test_aggregate_fills_title_from_other_day_and_drops_deleted_posts():
    # u1은 다른 날 제목이 있어 살리고, u9는 끝까지 제목이 없어(지운 글) 순위에서 뺀다
    days = {"ba": [day("2026-12-29", 1, 1, 0, [("", "u1", 3), ("", "u9", 1)], [("", "u9", 4)]),
                   day("2026-12-30", 1, 1, 0, [("글1", "u1", 2)])]}
    agg = report.aggregate(ACCS[:1], days, "2026-12-29", "2026-12-30")
    assert [(p["title"], p["cv"]) for p in agg["posts_cv"]] == [("글1", 5)]
    assert agg["posts_like"] == []
    assert agg["total"]["cv"] == 2  # 합계는 그대로


def test_build_ends_yesterday_and_summary_mentions_blogs():
    days = {"ba": [day("2026-12-30", 30, 40, 4)], "bb": [day("2026-12-31", 7, 7, 7)]}  # 오늘(12-31)은 빠져야 함
    data = report.build(ACCS, days, date(2026, 12, 31))
    y = data["periods"]["yesterday"]
    assert (y["start"], y["end"], y["total"]["uv"]) == ("2026-12-30", "2026-12-30", 30)
    assert data["periods"]["d7"]["start"] == "2026-12-24"
    assert data["dates"][-1] == "2026-12-30" and len(data["dates"]) == 30
    text = report.summary_text(data)
    assert "방문자 30명" in text and "a(연예) 30명 100.0%" in text
    html = report.render_html(data)
    assert "/*__DATA__*/" not in html and '"end": "2026-12-30"' in html


def test_parse_rss_title_reads_blog_name():
    xml = '<?xml version="1.0"?><rss><channel>\n  <title><![CDATA[이슈콕]]></title><item><title><![CDATA[글]]></title></item></channel></rss>'
    assert report.parse_rss_title(xml) == "이슈콕"
    assert report.parse_rss_title("<rss><channel><title>핏덕</title></channel></rss>") == "핏덕"
    assert report.parse_rss_title("<rss></rss>") is None


def test_report_uses_blog_name_not_account_alias():
    accs = [{**ACCS[0], "label": "이슈콕"}]
    days = {"ba": [day("2026-12-30", 5, 5, 1, [("글1", "u1", 5)])]}
    agg = report.aggregate(accs, days, "2026-12-30", "2026-12-30")
    assert agg["blogs"][0]["name"] == "이슈콕" and agg["blogs"][0]["account"] == "a"
    assert agg["posts_cv"][0]["blog"] == "이슈콕"


def test_relation_by_date_splits_add_friend_delete():
    resp = [stat("relationDelta", ["date", "add", "delete", "friend"],
                 {"date": ["2026-12-30", "2026-12-29"], "add": [0, 1], "delete": [6, 0], "friend": [2, 0]})]
    assert report.relation_by_date([resp]) == {"2026-12-30": {"nb_add": 0, "nb_friend": 2, "nb_delete": 6},
                                                "2026-12-29": {"nb_add": 1, "nb_friend": 0, "nb_delete": 0}}


def test_build_today_uses_today_only_and_marks_no_visitors(tmp_path: Path):
    acc = {**ACCS[0], "blog_id": "ba"}
    (tmp_path / "ba").mkdir()
    today_day = {**day("2026-12-31", None, 38, 13, [("장도연 글", "http://blog.naver.com/x/7", 6)]), "fetched_at": "2026-12-31T12:40:00+09:00"}
    (tmp_path / "ba" / report.TODAY_FILE).write_text(json.dumps(today_day, ensure_ascii=False), encoding="utf-8")
    td = report.load_today([acc], date(2026, 12, 31), stats_dir=tmp_path)
    assert report.load_today([acc], date(2027, 1, 1), stats_dir=tmp_path) == {"ba": []}  # 다른 날 것은 버림
    meta = {"7": {"account": "a", "title": "장도연 글", "url": "u/7", "at": "2026-12-31T07:40:00+09:00"}}
    data = report.build_today([acc], {"ba": [day("2026-12-30", 30, 40, 4)]}, td, date(2026, 12, 31), meta)
    p = data["periods"]["today"]
    assert data["mode"] == "today" and list(data["periods"]) == ["today"]
    assert p["no_uv"] and p["label"] == "오늘 12:40 기준" and p["total"]["cv"] == 38
    assert [(x["title"], x["cv"]) for x in p["published"]] == [("장도연 글", 6)]
    assert data["dates"][-1] == "2026-12-30"  # 30일 흐름은 어제까지
    assert "방문자수는 내일 나옴" in report.summary_text(data, ("today",))
