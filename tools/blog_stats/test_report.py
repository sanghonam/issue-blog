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
    day = report.parse_day("2026-12-31", {"daily": daily, "like": like}, uv=30)
    assert (day["uv"], day["cv"], day["like"], day["comment"], day["neighbor"]) == (30, 38, 13, 1, 2)
    assert day["posts_cv"] == [{"title": "글1", "url": "u1", "cv": 11, "created": "2026.12.30. 10:31"}]
    assert day["posts_like"][0]["like"] == 9
    assert day["referers"] == [{"name": "네이버 통합검색_모바일", "cv": 12, "search": True},
                               {"name": "네이버 메인_모바일_홈판", "cv": 2, "search": False}]
    assert day["queries"] == [{"query": "서인영", "cv": 10}]


def test_dates_to_fetch_skips_only_final_cached_days(tmp_path: Path):
    today = date(2026, 12, 31)
    (tmp_path / "2026-12-29.json").write_text(json.dumps({"final": True}), encoding="utf-8")   # 굳은 날 → 건너뜀
    (tmp_path / "2026-12-28.json").write_text(json.dumps({"final": False}), encoding="utf-8")  # 굳기 전에 받은 날 → 다시
    (tmp_path / "2026-12-30.json").write_text(json.dumps({"final": True}), encoding="utf-8")   # 어제 → 늘 다시
    # 오늘(12-31)은 받지 않는다: 어제부터 4일
    assert report.dates_to_fetch(tmp_path, 4, today) == ["2026-12-30", "2026-12-28", "2026-12-27"]


def test_uv_starts_cover_range_in_15_day_steps():
    assert report.uv_starts([]) == []
    assert report.uv_starts(["2026-12-31", "2026-12-25"]) == ["2026-12-31"]
    days = [f"2026-12-{d:02d}" for d in range(2, 32)]  # 30일
    assert report.uv_starts(days) == ["2026-12-31", "2026-12-16"]
