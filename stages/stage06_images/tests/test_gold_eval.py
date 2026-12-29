from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from stages.stage06_images import gold_eval as ge  # noqa: E402


def test_compare_counts():
    gold = [{"sha256": s, "use": u, "why": "w"} for s, u in [("a", True), ("b", False), ("c", True), ("d", True)]]
    cands = [{"n": 1, "sha256": "a", "review": {"grade": "P", "reasons": []}},
             {"n": 2, "sha256": "b", "review": {"grade": "P", "reasons": ["x"]}},
             {"n": 3, "sha256": "c", "review": {"grade": "F", "reasons": ["1번과 같은 원본 사진(자르기만 다름)이라 하나만 씀"]}},
             {"n": 4, "sha256": "d", "review": {"grade": "F", "reasons": ["콜라주"]}}]
    r = ge.compare(gold, cands)
    assert r["passed_ok"] == 1 and len(r["wrong_pass"]) == 1 and len(r["missed"]) == 1 and r["dup_dropped"] == 1
    assert r["precision"] == 0.5 and r["recall"] == 0.5
    r = ge.compare(gold + [{"sha256": "e", "use": "자료", "why": "w"}], cands + [{"n": 5, "sha256": "e", "review": {"grade": "P"}}])
    assert r["passed_ok"] == 1 and len(r["wrong_pass"]) == 1  # 자료 사진은 안 셈
