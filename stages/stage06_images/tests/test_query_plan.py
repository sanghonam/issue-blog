# -*- coding: utf-8 -*-
from common.llm import LlmResult
from stages.stage06_images import query_plan as qp

ISSUE = {"id": "i02", "title": "송혜교, 수지 영화 VIP 시사회 찾아 응원", "summary": "s", "key_points": ["k"],
         "headline_people": ["송혜교", "수지"], "people": ["수지", "송혜교"], "works": ["실연당한 사람들을 위한 일곱 시 조찬 모임"]}


def res(data, ok=True):
    return LlmResult(ok=ok, data=data, text="", model="m", usage={}, cost_usd=0.001, duration_ms=1, error=None, raw={})


def test_plan_normalizes_and_fills_sites():
    data = {"kind": "행사", "broad": ["송혜교 시사회", "송혜교 시사회"],
            "scenes": [{"desc": "VIP 시사회장에 온 송혜교", "source": "행사현장",
                        "queries": ["송혜교 VIP 시사회", "'송혜교' 시사회 포토월", "송혜교 VIP 시사회"]},
                       {"desc": "무대 인사하는 수지", "source": "행사현장",
                        "queries": ["수지 일곱 시 조찬 모임 VIP 시사회 무대인사 현장 사진 모음 영상", "site:youtube.com 수지 VIP 시사회"]}]}
    plan, cost = qp.plan_queries(ISSUE, lambda **kw: res(data), "m")
    qs = [q["q"] for q in plan["scene_queries"]]
    assert cost == 0.001 and plan["kind"] == "행사"
    assert qs.count("송혜교 VIP 시사회") == 1 and "송혜교 시사회 포토월" in qs  # 중복·따옴표 정리
    assert all(len(q) <= qp.MAX_LEN for q in qs)  # 긴 검색어는 단어 단위로 자름
    assert any(q.startswith("site:youtube.com") for q in qs)
    assert "site:instagram.com 송혜교 VIP 시사회" in qs  # 빠진 인스타 검색을 첫 장면 검색어로 채움
    assert qs[:2] == ["송혜교 VIP 시사회", qs[1]] and plan["scene_queries"][1]["slot"] == "s2"  # 장면을 번갈아
    assert next(q for q in plan["scene_queries"] if q["q"] == "송혜교 VIP 시사회")["note"] == "VIP 시사회장에 온 송혜교"
    assert [q["q"] for q in plan["broad_queries"]] == ["송혜교 시사회"]
    assert qp.stage_queries(plan, 2) == [] and qp.stage_queries(plan, 3)[0]["q"] == "송혜교 시사회"


def test_plan_failure_returns_none():
    assert qp.plan_queries(ISSUE, lambda **kw: res(None, ok=False), "m")[0] is None
    assert qp.plan_queries(ISSUE, lambda **kw: res({"kind": "행사", "scenes": [], "broad": []}), "m")[0] is None
