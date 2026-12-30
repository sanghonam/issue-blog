# -*- coding: utf-8 -*-
"""패션 글 → Stage 7 초안 변환과 회차 고르기 (LLM·브라우저 없음)."""
from topics.fashion import run_once as R
from topics.fashion.publish.draft import to_draft
from stages.stage07_publish.run import blocked_reason, build_actions

MAT = {"id": "f01", "type": "정보형", "person": "차정원", "item": "패딩",
       "photos": [{"no": 1, "file": "a.jpg", "main_file": "a_1x1.jpg"}, {"no": 2, "file": "b.jpg"}]}


def w(errors=()):
    return {"title": "차정원 실버 패딩.. 그 패딩 얼마야?", "data": {"tags": ["차정원", "패딩"], "highlights": [], "bolds": []},
            "check": {"errors": list(errors)}, "qa": {"model": "m"},
            "blocks": [{"kind": "photo", "no": 1}, {"kind": "text", "lines": ["첫 줄이에요", "둘째 줄이에요", "", "다음 문단이에요"]},
                       {"kind": "heading", "text": "정보"}, {"kind": "info", "lines": ["● 브랜드 : 휠라"]}, {"kind": "photo", "no": 2}]}


def test_to_draft_blocks_and_actions():
    d = to_draft(MAT, w())
    assert [b["type"] for b in d["blocks"]] == ["image_slot", "paragraph", "paragraph", "heading", "paragraph", "image_slot"]
    assert d["blocks"][0]["file"] == "a_1x1.jpg" and d["label"] == "차정원 패딩" and not blocked_reason(d)
    acts = build_actions(d)
    assert acts[0] == {"op": "title", "text": "차정원 실버 패딩.. 그 패딩 얼마야?"} and not any(a["op"] == "divider" for a in acts)


def test_fact_error_blocks_publish():
    d = to_draft(MAT, w(["없는 사실: '밤에' (재료에 없음)", "본문 400자로 짧음"]))
    assert "B-14" in blocked_reason(d)
    assert not blocked_reason(to_draft(MAT, w(["본문 400자로 짧음"])))


def test_order_and_drop_recent():
    picks = {"정보형": [{"id": "a", "person": "윤아"}, {"id": "b", "person": "차정원"}], "장면형": [{"id": "c", "person": "전소연"}]}
    order = R.order_picks(picks)
    assert [c["id"] for c in order] == ["a", "c", "b"]
    keep, dropped = R.drop_recent(order, [{"tags": ["윤아", "벨트"], "label": "윤아 벨트"}])
    assert [c["id"] for c in keep] == ["c", "b"] and dropped == ["a 윤아"]


def test_saved_posts_do_not_count_as_used():
    logs = [{"posts": {"f01": {"status": "saved", "label": "차정원 패딩"}, "f03": {"status": "published", "label": "나연 드레스"}}},
            {"posts": {"f05": {"status": "scheduled", "label": "전소연 드레스"}, "f09": {"status": "failed", "label": "로제 드레스"}}}]
    assert [e["label"] for e in R.used_posts(logs)] == ["나연 드레스", "전소연 드레스"]


def test_drop_recent_matches_name_with_group():
    keep, dropped = R.drop_recent([{"id": "f03", "person": "트와이스 나연"}, {"id": "f08", "person": "송지효"}], [{"tags": ["나연"], "label": "나연 드레스"}])
    assert [c["id"] for c in keep] == ["f08"] and dropped == ["f03 트와이스 나연"]


def test_fashion_slots_avoid_entertain_windows_and_wait_for_other_topic(tmp_path):
    from datetime import date, datetime
    import yaml
    from stages.stage07_publish.schedule import DEFAULT, fire_times, plan_runs
    runs = yaml.safe_load((R.ROOT / "topics" / "fashion" / "topic.yaml").read_text(encoding="utf-8"))["settings"]["publish_runs"]
    cfg = {**DEFAULT, "runs": runs}
    ent = [(datetime.strptime(w["start"], "%H:%M").time(), datetime.strptime(w["end"], "%H:%M").time()) for w in DEFAULT["runs"]]
    for d in range(1, 15):
        plan = plan_runs(date(2027, 1, d), cfg)
        assert len(plan) == 5 and all(not (s <= r["at"].time() < e) for r in plan for s, e in ent)
    assert [f["at"] for f in fire_times(cfg)] == ["06:25", "06:45", "11:55", "18:15", "23:05"]
    lock, t = tmp_path / "run_once.lock", [0.0]
    assert R.wait_other_topic(lock) == 0                       # 잠금 없음
    lock.write_text("x", encoding="utf-8")
    base = lock.stat().st_mtime

    def sleep(sec):
        t[0] += sec
        if t[0] >= 90:
            lock.unlink()
    assert R.wait_other_topic(lock, now=lambda: base + t[0], sleep=sleep, log=lambda m: None) == 90
