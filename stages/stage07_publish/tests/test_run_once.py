from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from stages.stage07_publish import run_once as ro  # noqa: E402


def test_drop_posted_replaces_with_pool_issue():
    issues = [
        {"id": "i01", "selected": True, "post_order": 1, "in_pool": True, "rank": 1, "headline_people": ["송혜교", "수지"], "works": []},
        {"id": "i02", "selected": True, "post_order": 2, "in_pool": True, "rank": 2, "headline_people": ["이효리"], "works": ["저스트 메이크업"]},
        {"id": "i03", "selected": False, "in_pool": True, "rank": 3, "headline_people": ["최준희"], "works": []},
        {"id": "i04", "selected": False, "in_pool": False, "rank": 4, "headline_people": ["유재석"], "works": []},
    ]
    posted = [{"tags": ["이효리", "그레이스안", "저스트메이크업", "쿠팡플레이"]}]
    res = ro.drop_posted(issues, posted, 2)
    assert res == {"dropped": ["i02"], "chosen": ["i01", "i03"]}
    assert [(i["id"], i["selected"], i["post_order"]) for i in issues] == [
        ("i01", True, 1), ("i02", False, None), ("i03", True, 2), ("i04", False, None)]
    assert [i["id"] for i in issues if i.get("in_pool")] == ["i01", "i03"]  # 쓴 이슈는 예비에서도 빠짐
    assert issues[1].get("posted_dup") is True


def test_drop_posted_fills_from_outside_pool():
    """풀 안 예비가 모자라면 풀 밖에서 rank 순으로 채운다. 쓴 이슈·Stage 4 제외 이슈는 빼고,
    풀 밖의 쓴 이슈도 posted_dup으로 표시한다 (2026-12-30 21:20 회차)."""
    issues = [
        {"id": "i01", "selected": True, "post_order": 1, "in_pool": True, "rank": 1, "headline_people": ["이효리"], "works": ["저스트 메이크업"]},
        {"id": "i02", "selected": True, "post_order": 2, "in_pool": True, "rank": 2, "headline_people": ["송혜교", "수지"], "works": []},
        {"id": "i03", "selected": False, "in_pool": False, "rank": 3, "headline_people": ["이효리"], "works": ["저스트 메이크업"]},
        {"id": "i04", "selected": False, "in_pool": False, "rank": 4, "headline_people": ["나연"], "works": [], "flags": ["episode"]},
        {"id": "i05", "selected": False, "in_pool": False, "rank": 5, "headline_people": ["유재석"], "works": []},
    ]
    posted = [{"tags": ["이효리", "저스트메이크업", "저스트 메이크업"]}]
    res = ro.drop_posted(issues, posted, 2)
    assert res == {"dropped": ["i01"], "chosen": ["i02", "i05"]}
    assert issues[2].get("posted_dup") is True and issues[0].get("posted_dup") is True


def test_archive_drafts_moves_previous_run(tmp_path):
    d = tmp_path / "drafts"
    d.mkdir()
    for n in ["01_i01.json", "01_i01.md", "02_i03.json", "render_note.txt"]:
        (d / n).write_text("x", encoding="utf-8")
    dest = tmp_path / "drafts_old" / "044000"
    assert ro.archive_drafts(d, dest) == 3
    assert sorted(p.name for p in d.iterdir()) == ["render_note.txt"]
    assert sorted(p.name for p in dest.iterdir()) == ["01_i01.json", "01_i01.md", "02_i03.json"]
    assert ro.archive_drafts(tmp_path / "없음", dest) == 0


def test_recent_posted_reads_previous_days(tmp_path):
    import json
    def put(day, acc, posts):
        d = tmp_path / day / "publish"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{acc}.json").write_text(json.dumps({"posts": posts}, ensure_ascii=False), encoding="utf-8")
    put("2026-12-30", "a", {"i01": {"status": "published", "tags": ["김민경"]}, "i02": {"status": "error", "tags": ["김연경"]}})
    put("2026-12-29", "b", {"i04": {"status": "scheduled", "tags": ["이효리"]}})
    put("2026-12-27", "b", {"i01": {"status": "published", "tags": ["옛날"]}})
    got = ro.recent_posted(tmp_path, "2026-12-30", 3)
    assert sorted(e["tags"][0] for e in got) == ["김민경", "이효리"]  # 실패 글·3일 넘은 글은 빼고
    assert [e["tags"][0] for e in ro.recent_posted(tmp_path, "2026-12-30", 1)] == ["김민경"]


def test_pick_pairs_skips_history():
    from stages.stage07_publish import run
    accs = [{"name": "a", "posts_per_day": 7}, {"name": "b", "posts_per_day": 7}]
    drafts = [{"id": "i01", "tags": ["이효리", "저스트메이크업2"], "label": None}, {"id": "i02", "tags": ["이민정"], "label": None}]
    assert run.pick_pairs(drafts, accs, {}, 2, history=[{"tags": ["이효리"]}]) == [("a", "i02")]


def test_slot_out_of_range_stops_before_lock(monkeypatch):
    from stages.stage07_publish import schedule as sc
    waited = []
    monkeypatch.setattr(sc, "wait_for_slot", lambda *a, **k: waited.append(a) or {})
    assert ro.main(["--slot", "10"]) == 2
    assert waited == []


class _Proc:
    def __init__(self, rc: int, text: str = "ok"):
        self.returncode, self.stdout, self.stderr = rc, text.encode("utf-8"), b""


def test_stage_retries_failed_step_then_succeeds(monkeypatch):
    """단계가 실패하면 쉬고 같은 단계를 다시 돌린다. 시도마다 기록이 남는다."""
    codes, naps = [1, 1, 0], []
    monkeypatch.setattr(ro.subprocess, "run", lambda *a, **k: _Proc(codes.pop(0)))
    monkeypatch.setattr(ro.time, "sleep", naps.append)
    log: list = []
    assert ro.stage(["x.py"], log, "images") == 0
    assert [(s["rc"], s.get("try")) for s in log] == [(1, None), (1, 2), (0, 3)]
    assert naps == [ro.STAGE_WAIT, ro.STAGE_WAIT * 2]


def test_stage_gives_up_after_all_tries(monkeypatch):
    """끝까지 실패하면 마지막 결과를 돌려준다 (회차는 거기서 멈춤)."""
    calls = []
    monkeypatch.setattr(ro.subprocess, "run", lambda *a, **k: calls.append(1) or _Proc(2, "오류"))
    monkeypatch.setattr(ro.time, "sleep", lambda s: None)
    log: list = []
    assert ro.stage(["x.py"], log, "write") == 2
    assert len(calls) == ro.STAGE_TRIES == len(log)


def test_stage_runs_once_when_it_succeeds(monkeypatch):
    """성공하면 한 번만 돌고, 기록 모양은 전과 같다 (try 칸 없음)."""
    calls = []
    monkeypatch.setattr(ro.subprocess, "run", lambda *a, **k: calls.append(1) or _Proc(0))
    log: list = []
    assert ro.stage(["x.py"], log, "collect") == 0
    assert len(calls) == 1 and set(log[0]) == {"step", "rc", "seconds", "tail"}
