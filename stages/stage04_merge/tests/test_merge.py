# -*- coding: utf-8 -*-
"""Stage 04 Step 1 테스트: LLM 병합 입력·검증·폴백·이슈 조립."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.llm import LlmResult  # noqa: E402
from stages.stage04_merge import merge as mg  # noqa: E402


def item(i, st="news", source="S", rank=None, channels=(), t="2026-12-29T09:00:00+09:00", key_facts=("a",)):
    return {"id": i, "source_type": st, "title": f"제목 {i}", "url": f"u{i}", "source": source, "published_at": t,
            "rank": rank, "channels": list(channels), "event_type": "논란", "status": "보도", "importance": 3,
            "summary": f"요약 {i}", "key_facts": list(key_facts)}


def cluster(cid, items, people=("A",), statuses=None, event_types=None, max_importance=3):
    return {"id": cid, "size": len(items), "event_types": event_types or {"논란": len(items)},
            "statuses": statuses or {"보도": len(items)}, "subjects": list(people), "people": list(people),
            "groups": [], "works": [], "max_importance": max_importance, "items": items}


CLUSTERS = [
    cluster("c01", [item("n1", source="OSEN", rank=3, channels=["most_viewed"]), item("b1", "blog", "블로그A")], people=["옥순", "영호"]),
    cluster("c02", [item("n2", source="OSEN", rank=7, channels=["most_viewed", "five_minutes"])], people=["영호"],
            event_types={"열애": 1}, statuses={"공식입장": 1}),
    cluster("c03", [item("n3", source="스타뉴스", rank=1, channels=["sympathy"])], people=["임영웅"], event_types={"사망": 1}),
]


def ok(data):
    return LlmResult(ok=True, data=data, text="", model="m", usage={"input_tokens": 10}, cost_usd=0.01, duration_ms=1200,
                     error=None, raw={})


def issue(ids, **over):
    d = {"cluster_ids": ids, "title": "제목", "summary": "요약", "key_points": ["p"], "status": "복합",
         "headline_people": ["옥순"], "importance": 4}
    d.update(over)
    return d


def test_build_merge_input_has_no_body_and_caps_titles():
    c = cluster("c09", [item(f"x{i}") for i in range(5)])
    (row,) = mg.build_merge_input([c])
    assert row["cluster_id"] == "c09" and len(row["titles"]) == 3 and len(row["summaries"]) == 2
    assert "body_text" not in str(row) and "url" not in row
    assert '"c09"' in mg.build_user_message([c])


def test_validate_normal_merge():
    issues, notes = mg.validate_issues({"issues": [issue(["c01", "c02"]), issue(["c03"], status="보도")]}, CLUSTERS)
    assert [i["cluster_ids"] for i in issues] == [["c01", "c02"], ["c03"]]
    assert notes["missing_added"] == [] and issues[0]["merged_by"] == "llm"


def test_validate_unknown_duplicate_missing_and_cuts():
    data = {"issues": [
        issue(["c01", "c99"], title="가" * 80, summary="나" * 400, status="이상함", importance=9),
        issue(["c01"]),            # 중복 → 빈 이슈 → 제거
    ]}
    issues, notes = mg.validate_issues(data, CLUSTERS)
    assert notes["unknown_ids"] == ["c99"] and notes["duplicate_ids"] == ["c01"] and notes["empty_dropped"] == 1
    assert notes["missing_added"] == ["c02", "c03"] and notes["status_fixed"] == 1
    first = issues[0]
    assert len(first["title"]) == mg.TITLE_MAX and first["title"].endswith("…")
    assert len(first["summary"]) == mg.SUMMARY_MAX and first["importance"] == 5 and first["status"] == "보도"
    assert [i["cluster_ids"] for i in issues] == [["c01"], ["c02"], ["c03"]]
    assert issues[1]["merged_by"] == "rule" and issues[1]["status"] == "공식입장"


def test_validate_garbage_response_keeps_all_clusters():
    issues, notes = mg.validate_issues({"nope": 1}, CLUSTERS)
    assert [i["cluster_ids"] for i in issues] == [["c01"], ["c02"], ["c03"]]


def test_assemble_counts_and_sources():
    by_id = {c["id"]: c for c in CLUSTERS}
    out = mg.assemble_issue(issue(["c01", "c02"]), by_id)
    assert out["item_count"] == 3 and out["news_count"] == 1 and out["blog_count"] == 1  # OSEN 2건 → 언론사 1곳
    assert out["max_news_rank"] == 3 and out["channel_best_rank"] == {"most_viewed": 3, "five_minutes": 7}
    assert out["people"] == ["옥순", "영호"] and out["event_types"] == {"논란": 2, "열애": 1}
    assert {s["type"] for s in out["sources"]} == {"news", "blog"} and out["tone"] == "normal"
    assert mg.assemble_issue(issue(["c03"]), by_id)["tone"] == "heavy"


def test_merge_clusters_llm_and_fallback():
    calls = []

    def fake(**kw):
        calls.append(kw)
        return ok({"issues": [issue(["c01", "c02"]), issue(["c03"])]})

    issues, info = mg.merge_clusters(CLUSTERS, fake, "claude-haiku-5-5")
    assert len(calls) == 1 and calls[0]["schema"] is mg.MERGE_SCHEMA and calls[0]["model"] == "claude-haiku-5-5"
    assert info["llm_ok"] and info["merged_groups"] == [["c01", "c02"]] and info["cost_usd"] == 0.01
    assert len(issues) == 2

    def bad(**kw):
        return LlmResult(ok=False, data=None, text="", model="m", usage={}, cost_usd=0.0, duration_ms=0, error="boom", raw={})

    issues, info = mg.merge_clusters(CLUSTERS, bad, "m")
    assert info["fallback"] and info["error"] == "boom" and len(issues) == 3

    issues, info = mg.merge_clusters(CLUSTERS, None, None)
    assert not info["llm_used"] and len(issues) == 3 and issues[0]["merged_by"] == "rule"
