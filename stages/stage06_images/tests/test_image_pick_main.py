# -*- coding: utf-8 -*-
"""Stage 06 Step 3d 테스트: 대표 사진 선정(코드 점수 → 모델 순위) — 가짜 LLM."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.llm import LlmResult  # noqa: E402
from stages.stage06_images import pick_main as pm  # noqa: E402


def c(n, grade="P", person="pass", people=1, kind="방송화면", w=1200, h=900, origin="google"):
    return {"n": n, "sha256": f"s{n}", "file": f"{n}.jpg", "width": w, "height": h, "origin": origin,
            "review": {"grade": grade, "person": person, "people": people, "kind": kind, "desc": f"d{n}"}}


ISSUE = {"title": "t", "summary": "s", "headline_people": ["이효리"]}


def test_score_prefers_clear_single_subject():
    good, _ = pm.score(c(1))
    strip, _ = pm.score(c(2, people=3, w=600, h=2000, kind="화보"))
    used, why = pm.score(c(3), use_count=1)
    assert good > used > strip and "사용 1회 −3" in why


def test_pick_main_uses_model_ranking_and_skips_failed():
    cands = [c(1), c(2), c(3, grade="F"), c(4, people=2), c(5, w=500, h=400), c(6, person="unknown", grade="W")]
    seen = {}

    def fn(**kw):
        seen.update(kw)
        return LlmResult(ok=True, data={"ranking": [2, 1, 3], "reason": "눈물 장면"}, cost_usd=0.001)

    out = pm.pick_main(cands, ISSUE, fn, "m")
    assert len(seen["images"]) == pm.MAX_SHOWN and "3.jpg" not in seen["images"] and "6.jpg" not in seen["images"]
    assert out["n"] == 2 and out["alternatives"] == [1, 4] and out["reason"] == "눈물 장면"


def test_pick_main_falls_back_to_score():
    out = pm.pick_main([c(1, people=2), c(2)], ISSUE, lambda **kw: LlmResult(ok=False, error="x"), "m")
    assert out["n"] == 2 and "코드 점수" in out["reason"]
    assert pm.pick_main([c(1, grade="F")], ISSUE, lambda **kw: None, "m")["n"] is None
