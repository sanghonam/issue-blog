"""본문 모델 검사 테스트 (가짜 모델, 오프라인)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.llm import LlmResult  # noqa: E402
from stages.stage05_render import qa  # noqa: E402

MATERIAL = {"excerpts": [{"n": 1, "title": "t", "text": "이효리가 손톱 사고를 고백했다."}]}
DRAFT = {"blocks": [{"type": "image_slot"}, {"type": "paragraph", "lines": ["이효리가 손톱 사고를", "고백했습니다"]},
                    {"type": "paragraph", "lines": ["이효리의 눈물도", "그런 마음이었나 봅니다"]}]}


def fake(issues, ok=True):
    seen = {}

    def fn(system, user, schema, model, effort, **kw):
        seen["user"] = user
        return LlmResult(ok=ok, data={"issues": issues} if ok else None, text="", model=model, usage={}, cost_usd=0.002,
                         duration_ms=1, error=None if ok else "timeout", raw={})
    return fn, seen


def test_issues_mapped_to_grades_and_blocks():
    fn, seen = fake([{"id": "B-16", "block": 2, "sentence": "그런 마음이었나 봅니다", "reason": "속마음 짐작"},
                     {"id": "B-6c", "block": 99, "sentence": "x", "reason": "어려움"}])
    r = qa.body_qa(DRAFT, MATERIAL, fn, model="m")
    assert r["grade"] == "F" and [(i["id"], i["grade"], i["block"]) for i in r["items"]] == [("B-16", "F", 2), ("B-6c", "W", None)]
    assert "[block 1]" in seen["user"] and "원문 발췌" in seen["user"] and r["cost_usd"] == 0.002


def test_no_issues_pass_and_failure_is_warning():
    fn, _ = fake([])
    assert qa.body_qa(DRAFT, MATERIAL, fn, model="m")["grade"] == "P"
    fn, _ = fake([], ok=False)
    r = qa.body_qa(DRAFT, MATERIAL, fn, model="m")
    assert r["grade"] == "W" and "실패" in r["items"][0]["reason"]
