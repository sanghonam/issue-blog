"""원문 거리(B-17) 검사·다시 쓰기 테스트 (오프라인)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.llm import LlmResult  # noqa: E402
from stages.stage05_render import distance as ds  # noqa: E402

SRC = ("메이크업을 마친 뒤 소감을 전하던 이효리는 돌연 눈물을 보이며 \"예전에 좀 큰 사고로 가운데 손톱을 잃어버렸다\"고 털어놨다. "
       "갑작스러운 눈물에 곁에 있던 임윤아는 서둘러 티슈를 건넸다.")
MATERIAL = {"headline_people": ["이효리"], "people": ["이효리"], "works": ["저스트 메이크업"], "references": {},
            "excerpts": [{"n": 1, "title": "t", "text": SRC}]}


def draft_of(*paras):
    return {"blocks": [{"type": "image_slot"}] + [{"type": "paragraph", "role": "body", "lines": list(p)} for p in paras]}


def test_quotes_are_not_counted():
    """큰따옴표 발언은 원문 그대로여도 걸리지 않는다."""
    d = draft_of(["이효리는 이렇게 고백했습니다", "\"예전에 좀 큰 사고로", "가운데 손톱을 잃어버렸다\""])
    assert ds.distance_check(d, MATERIAL)["flagged"] == []


def test_copied_narrative_flagged():
    d = draft_of(["소감을 전하던 이효리는", "돌연 눈물을 보이며", "고백을 이어갔습니다"], ["시청자들도 놀랐다네요"])
    r = ds.distance_check(d, MATERIAL)
    assert [f["block"] for f in r["flagged"]] == [1] and "소감을전하던이효리는돌연눈물을보이며" in r["flagged"][0]["runs"][0]


def test_names_only_overlap_not_flagged():
    """이름만 겹치는 짧은 구간은 표현 복사가 아니다."""
    d = draft_of(["저스트 메이크업 이효리 편이", "화제가 됐습니다"])
    assert ds.distance_check(d, MATERIAL)["grade"] == "P"


def _fake(lines_by_block):
    def fn(system, user, schema, model, effort, **kw):
        data = {"paragraphs": [{"block": k, "lines": v} for k, v in lines_by_block.items()]}
        return LlmResult(ok=True, data=data, text="", model=model, usage={}, cost_usd=0.01, duration_ms=1, error=None, raw={})
    return fn


def test_rewrite_flagged_only_and_keeps_quotes():
    d = draft_of(["소감을 전하던 이효리는", "돌연 눈물을 보이며", "\"예전에 좀 큰 사고로 가운데 손톱을 잃어버렸다\""],
                 ["갑작스러운 눈물에 곁에 있던", "임윤아는 서둘러 티슈를 건넸다"])
    fn = _fake({1: ["소감을 말하다 울컥한 이효리", "\"예전에 좀 큰 사고로 가운데 손톱을 잃어버렸다\""],
                2: ["임윤아가 휴지를 챙겨 줬다는데요", "\"지어낸 말\""]})  # 2번은 발언이 새로 생김 → 원래대로
    out, info = ds.rewrite_flagged(d, MATERIAL, fn, model="m", effort=None)
    assert info["rewritten"] == [1] and info["kept"][0]["block"] == 2
    assert out["blocks"][1]["lines"][0] == "소감을 말하다 울컥한 이효리"
    assert [f["block"] for f in info["after"]["flagged"]] == [2] and info["cost_usd"] == 0.01


def test_no_flag_no_call():
    calls = []
    d = draft_of(["시청자들도 놀랐다네요"])
    out, info = ds.rewrite_flagged(d, MATERIAL, lambda **kw: calls.append(1), model="m", effort=None)
    assert calls == [] and info["rewritten"] == []
