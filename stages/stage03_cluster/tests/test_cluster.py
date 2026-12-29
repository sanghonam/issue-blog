# -*- coding: utf-8 -*-
"""Stage 03 Step 1 테스트: 엣지 규칙·Union-Find·클러스터 요약."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stages.stage03_cluster import cluster as cl  # noqa: E402

T = "2026-12-29T09:00:00+09:00"


def rec(i, event="논란", people=(), groups=(), works=(), source_type="news", rank=None, t=T, **over):
    r = {"id": i, "source_type": source_type, "title": f"제목 {i}", "url": f"u{i}", "source": f"S{i}", "published_at": t,
         "rank": rank, "channels": ["most_viewed"] if source_type == "news" else [], "people": list(people),
         "groups": list(groups), "works": list(works), "event_type": event, "status": "보도", "summary": "s",
         "key_facts": [], "importance": 3, "extract_error": False}
    r.update(over)
    return r


def test_norm_token():
    assert cl.norm_token(" IVE  장 원영 ") == "ive장원영"
    assert cl.norm_tokens(["IVE", "ive", " ", None]) == {"ive"}


def test_rule_same_event_person():
    assert cl.edge_rule(rec("a", people=["수지"]), rec("b", people=["수 지"])) == ("same_event_person", ["수지"])


def test_rule_same_event_group_only_for_group_events():
    a, b = rec("a", "컴백", groups=["IVE"]), rec("b", "컴백", groups=["ive"])
    assert cl.edge_rule(a, b) == ("same_event_group", ["ive"])
    assert cl.edge_rule(rec("a", "논란", groups=["IVE"]), rec("b", "논란", groups=["IVE"])) is None


def test_rule_people_2plus_ignores_event_type():
    # 12-29 옥순·영호: 논란 vs 열애
    a = rec("a", "논란", people=["옥순", "영호"])
    b = rec("b", "열애", people=["영호", "옥순"])
    assert cl.edge_rule(a, b) == ("people_2plus", ["영호", "옥순"])


def test_rule_person_work_ignores_event_type():
    # 12-29 이찬원: 예능 vs 작품출연, 같은 작품
    a = rec("a", "예능", people=["이찬원"], works=["전국노래자랑", "불후의 명곡"])
    b = rec("b", "작품출연", people=["이찬원"], works=["전국 노래자랑"])
    assert cl.edge_rule(a, b) == ("person_work", ["이찬원", "전국노래자랑"])


def test_same_person_different_event_and_work_stays_apart():
    # 12-29 임영웅: 차트기록 vs 기부선행 → 다른 이슈
    a = rec("a", "차트기록", people=["임영웅"], works=["또또"])
    b = rec("b", "기부선행", people=["임영웅"], works=[])
    assert cl.edge_rule(a, b) is None


def test_rule_etc_entities():
    a = rec("a", "기타", people=["이서진"], works=["SBS연예대상"])
    b = rec("b", "수상", people=["이서진"], works=["SBS 연예대상"])
    # 인물+작품 규칙이 먼저 맞음
    assert cl.edge_rule(a, b)[0] == "person_work"
    c = rec("c", "기타", people=["이서진"], groups=["X"])
    d = rec("d", "수상", people=["유재석"], groups=["X"], works=[])
    assert cl.edge_rule(c, d) is None  # 공유 엔티티 1개
    e = rec("e", "기타", groups=["X"], works=["W"])
    f = rec("f", "행사", groups=["X"], works=["W"])
    assert cl.edge_rule(e, f) == ("etc_entities", ["w", "x"])


def test_work_only_does_not_link():
    assert cl.edge_rule(rec("a", "예능", works=["런닝맨"]), rec("b", "방송발언", works=["런닝맨"])) is None


def test_time_window():
    a = rec("a", people=["수지"], t="2026-12-25T09:00:00+09:00")
    b = rec("b", people=["수지"], t="2026-12-29T09:00:00+09:00")
    assert cl.edge_rule(a, b, window_hours=72) is None
    assert cl.edge_rule(a, b, window_hours=100) is not None
    assert cl.edge_rule(rec("c", people=["수지"], t=None), b, window_hours=1) is not None


def test_build_clusters_transitive_sorted_and_ids():
    records = [
        rec("n1", "논란", people=["옥순", "영호"], rank=5),
        rec("b1", "열애", people=["옥순", "영호"], source_type="blog", source="블로그A"),
        rec("n2", "논란", people=["영호"], rank=3),            # n1과 same_event_person → 전이로 b1과도 한 묶음
        rec("n3", "차트기록", people=["임영웅"], rank=1),
        rec("n4", "차트기록", people=["임영웅"], rank=2),
        rec("n5", "기부선행", people=["임영웅"], rank=9),
        rec("x", "기타", extract_error=True),
    ]
    clusters, stats = cl.build_clusters(records)
    assert [c["item_ids"] for c in clusters] == [["n1", "b1", "n2"], ["n3", "n4"], ["n5"]]
    assert [c["id"] for c in clusters] == ["c01", "c02", "c03"]
    c1 = clusters[0]
    assert c1["size"] == 3 and c1["news_count"] == 2 and c1["blog_count"] == 1
    assert c1["event_types"] == {"논란": 2, "열애": 1}
    assert c1["subjects"] == ["영호", "옥순"] and c1["best_rank"] == 3
    assert {e["rule"] for e in c1["evidence"]} == {"people_2plus", "same_event_person"}
    assert c1["sources"] == ["Sn1", "블로그A", "Sn2"]
    assert stats == {"input": 7, "excluded_errors": 1, "nodes": 6, "clusters": 3, "singletons": 1,
                     "size_distribution": {1: 1, 2: 1, 3: 1},
                     "edges_by_rule": {"same_event_person": 2, "people_2plus": 1}}


def test_cluster_summary_fields():
    records = [
        rec("a", "행사", people=["수지", "송혜교"], works=["현혹"], t="2026-12-29T10:00:00+09:00", importance=4),
        rec("b", "행사", people=["수지"], groups=[], source_type="blog", t="2026-12-29T08:00:00+09:00", rank=None),
    ]
    (c,), _ = cl.build_clusters(records)
    assert c["people"] == ["수지", "송혜교"] and c["works"] == ["현혹"]
    assert c["time_range"] == ["2026-12-29T08:00:00+09:00", "2026-12-29T10:00:00+09:00"]
    assert c["max_importance"] == 4 and c["channels"] == ["most_viewed"] and c["best_rank"] is None
    assert c["items"][0]["title"] == "제목 a" and set(c["items"][0]) == set(cl.SUMMARY_FIELDS)


def test_subjects_fall_back_to_groups_and_empty_input():
    (c,), _ = cl.build_clusters([rec("a", "컴백", groups=["IVE"])])
    assert c["subjects"] == ["IVE"]
    assert cl.build_clusters([]) == ([], {"input": 0, "excluded_errors": 0, "nodes": 0, "clusters": 0, "singletons": 0,
                                          "size_distribution": {}, "edges_by_rule": {}})
