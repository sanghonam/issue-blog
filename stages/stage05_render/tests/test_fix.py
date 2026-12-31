"""검수 실패 시 고치기 흐름 테스트 (가짜 모델, 오프라인)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.llm import LlmResult  # noqa: E402
from stages.stage05_render import fix  # noqa: E402

SRC = '이효리는 "지금도 가운데 손가락 손톱이 없다"고 밝혔다. 그레이스 안이 손톱 장식을 준비했다.'
MATERIAL = {"headline_people": ["이효리"], "works": ["저스트 메이크업"], "event_type": "방송발언", "status": "보도",
            "title": "이효리, 손톱 사고 고백", "summary": "s", "excerpts": [{"n": 1, "title": "t", "text": SRC}],
            "references": {"news": [{"source": "텐아시아"}], "blogs": []}}


def make_draft(title="손톱 잃은 이효리, 저스트 메이크업2 결승서 눈물 흘린 이유?"):
    return {"blocks": [{"type": "image_slot", "main": True}, {"type": "quote", "text": "저스트 메이크업 : 이효리 편"},
                       {"type": "paragraph", "role": "body", "lines": ["이효리는", "\"손톱이 아파서 울었다\"", "라고 말했습니다"]},
                       {"type": "paragraph", "role": "body", "lines": ["그레이스 안이 준비한", "손톱 장식이 화제였네요.."]}],
            "tags": ["이효리", "저스트메이크업"], "title": title, "title_status": "unchecked",
            "title_candidates": [{"text": title, "type": "T2", "hidden_answer": "그레이스 안의 손톱 장식"}], "photos": None}


def fake_factory(fix_lines, qa_issues_by_call=None, titles=None):
    calls = []

    def fn(system, user, schema, model, effort, **kw):
        props = schema["properties"]
        calls.append(next(iter(props)))
        if "issues" in props:
            k = sum(1 for c in calls if c == "issues") - 1
            data = {"issues": (qa_issues_by_call or [[]])[min(k, len((qa_issues_by_call or [[]])) - 1)]}
        elif "paragraphs" in props and "사유:" in user:
            data = {"paragraphs": [{"block": 2, "lines": fix_lines}]}
        elif "paragraphs" in props:
            data = {"paragraphs": []}
        else:
            data = {"title_candidates": titles or []}
        return LlmResult(ok=True, data=data, text="", model=model, usage={}, cost_usd=0.01, duration_ms=1, error=None, raw={})
    return fn, calls


def test_invented_quote_fixed_then_passes():
    fn, calls = fake_factory(["이효리는 손톱이", "아팠다고 털어놨습니다"])
    d, info = fix.review_post(make_draft(), MATERIAL, fn, writer_model="w", qa_model="q", effort=None)
    assert d["blocks"][2]["lines"][0] == "이효리는 손톱이" and d["blocks"][2].get("fixed")
    assert not any(i["id"] == "B-1" for i in d["review"]["items"])
    assert any(s["step"] == "본문 고치기 1" for s in info["log"]) and calls.count("paragraphs") == 1


def test_fix_with_new_invented_quote_is_kept_original():
    fn, _ = fake_factory(["이효리는", "\"또 지어낸 말이다\"", "라고 했습니다"])
    d, _ = fix.review_post(make_draft(), MATERIAL, fn, writer_model="w", qa_model="q", effort=None)
    assert "\"손톱이 아파서 울었다\"" in d["blocks"][2]["lines"] and d["review"]["grade"] == "F"


def test_qa_failure_triggers_fix_and_second_round_only_for_f():
    qa_issues = [[{"id": "B-16", "block": 3, "sentence": "s", "reason": "짐작"}], [], []]
    fn, calls = fake_factory(["이효리는 손톱이", "아팠다고 털어놨습니다"], qa_issues)
    d, info = fix.review_post(make_draft(), MATERIAL, fn, writer_model="w", qa_model="q", effort=None)
    assert calls.count("issues") >= 2 and not any(i["id"] == "B-16" for i in d["review"]["items"])


def test_title_rewrite_when_all_rejected():
    good = {"text": "손톱 잃은 이효리, 저스트 메이크업2 결승서 눈물 흘린 이유?", "type": "T2", "hidden_answer": "그레이스 안이 준비한 손톱 장식"}
    fn, calls = fake_factory(["이효리는 손톱이", "아팠다고 털어놨습니다"], titles=[good])
    d, info = fix.review_post(make_draft(title="짧은 제목"), MATERIAL, fn, writer_model="w", qa_model="q", effort=None)
    assert "title_candidates" in calls and d["title"] == good["text"] and d["title_status"] == "checked"


def test_mismatched_photo_is_dropped_not_rewritten():
    """B-18: 분위기가 반대인 사진은 글을 고치지 않고 사진만 뺀다. 대표 사진은 그대로."""
    d = make_draft()
    d["blocks"].insert(2, {"type": "image_slot", "file": "x.jpg", "desc": "활짝 웃는 화보", "credit": "사진=a (자료 사진)"})
    d["blocks"] += [{"type": "image_slot", "file": f"e{k}.jpg"} for k in range(5)]  # 빼도 최소 5장이 남는 글
    qa_issues = [[{"id": "B-18", "block": 3, "sentence": "s", "reason": "눈물 문단 옆 웃는 화보"}], [], []]
    fn, calls = fake_factory(["이효리는 손톱이", "아팠다고 털어놨습니다"], qa_issues)
    d, info = fix.review_post(d, MATERIAL, fn, writer_model="w", qa_model="q", effort=None)
    assert d["blocks"][2]["file"] is None and d["blocks"][2]["dropped"].startswith("B-18")
    assert d["blocks"][0].get("main") and any(s["step"].startswith("맥락 안 맞는 사진") for s in info["log"])


def test_mismatched_photo_stays_when_drop_goes_below_minimum():
    """빼면 사진이 최소 장수 밑으로 내려가면 분위기가 안 맞아도 그대로 둔다 (2026-12-31 사용자 결정)."""
    d = make_draft()
    d["blocks"].insert(2, {"type": "image_slot", "file": "x.jpg", "desc": "활짝 웃는 화보"})
    d["blocks"] += [{"type": "image_slot", "file": f"e{k}.jpg"} for k in range(3)]  # 전부 5장
    assert fix.drop_mismatched_photos(d, [{"id": "B-18", "block": 3, "reason": "눈물 문단 옆 웃는 화보"}]) == []
    assert d["blocks"][2]["file"] == "x.jpg" and "dropped" not in d["blocks"][2]


def test_leftover_fact_sentence_is_cut_not_blocked():
    """고치기를 다 해도 남은 사실 F(B-14)는 그 문장만 빼고 W로 내린다 (2026-12-31 사용자 결정: 한 단어로 글 전체를 막지 않음)."""
    d = make_draft()
    d["blocks"][3]["lines"] = ["수찬 군은 최근 재수 끝에", "대학 입시를 끝냈다고 하네요", "그레이스 안이 준비한", "손톱 장식이 화제였습니다"]
    bad = {"id": "B-14", "block": 3, "sentence": "수찬 군은 최근 재수 끝에 대학 입시를 끝냈다고 하네요", "reason": "원문에 '대학' 없음"}
    fn, _ = fake_factory(["이효리는 손톱이", "아팠다고 털어놨습니다"], [[bad]])  # 검사할 때마다 같은 지적이 남음
    d, info = fix.review_post(d, MATERIAL, fn, writer_model="w", qa_model="q", effort=None)
    assert d["blocks"][3]["lines"] == ["그레이스 안이 준비한", "손톱 장식이 화제였습니다"]
    item = next(i for i in d["review"]["items"] if i["id"] == "B-14")
    assert item["grade"] == "W" and item["reason"].startswith("문장 뺌")
    steps = [s["step"] for s in info["log"]]
    assert steps.index("남은 사실 F 고치기") < steps.index("남은 F 문장 뺌")  # 먼저 한 번 더 고치고, 그래도 남으면 뺀다


def test_leftover_fact_sentence_stays_when_not_found_or_paragraph_too_short():
    d = make_draft()
    miss = {"id": "B-14", "grade": "F", "block": 3, "sentence": "초안에 없는 전혀 다른 문장입니다", "reason": "r"}
    short = {"id": "B-16", "grade": "F", "block": 3, "sentence": "그레이스 안이 준비한 손톱 장식이 화제였네요", "reason": "r"}
    assert fix.drop_flagged_sentences(d, [miss, short]) == []  # 못 찾음 / 빼면 문단이 빔
    assert miss["grade"] == short["grade"] == "F" and len(d["blocks"][3]["lines"]) == 2


def _cut_draft():
    d = make_draft()
    d["blocks"][3]["lines"] = ["수찬 군은 최근 재수 끝에", "대학 입시를 끝냈다고 하네요", "그래서 그레이스 안이 준비한", "손톱 장식이 화제였습니다"]
    cut = fix.drop_flagged_sentences(d, [{"id": "B-14", "grade": "F", "block": 3, "reason": "r",
                                          "sentence": "수찬 군은 최근 재수 끝에 대학 입시를 끝냈다고 하네요"}])
    return d, cut


def _smooth_fn(lines, qa_issues=()):
    def fn(system, user, schema, model, effort, **kw):
        data = {"issues": list(qa_issues)} if "issues" in schema["properties"] else {"paragraphs": [{"block": 3, "lines": lines}]}
        return LlmResult(ok=True, data=data, text="", model=model, usage={}, cost_usd=0.01, duration_ms=1, error=None, raw={})
    return fn


def test_paragraph_is_smoothed_after_sentence_cut():
    """문장을 뺀 문단은 앞뒤가 이어지게 한 번 다듬는다 (2026-12-31 사용자 결정)."""
    d, cut = _cut_draft()
    out, _ = fix.smooth_after_cut(d, MATERIAL, cut, _smooth_fn(["그레이스 안이 준비한", "손톱 장식이 화제였습니다"]), writer_model="w", qa_model="q", effort=None)
    assert out["smoothed"] == [3] and d["blocks"][3]["lines"][0] == "그레이스 안이 준비한"


def test_smoothing_is_reverted_when_it_brings_back_the_cut_or_fails_check():
    for lines, issues in [
        (["수찬 군은 최근 재수 끝에", "대학 입시를 끝냈다고 하네요", "손톱 장식이 화제였습니다"], []),          # 지운 문장이 되살아남
        (["그레이스 안이 준비한", "손톱 장식이 화제였습니다"], [{"id": "B-16", "block": 3, "sentence": "s", "reason": "짐작"}]),  # 다시 걸림
        (["그레이스 안이 준비한 손톱 장식은 결승 무대에서 가장 큰 박수를 받았고", "심사위원 전원이 만점을 줬다고 합니다"], []),  # 눈에 띄게 길어짐
    ]:
        d, cut = _cut_draft()
        out, _ = fix.smooth_after_cut(d, MATERIAL, cut, _smooth_fn(lines, issues), writer_model="w", qa_model="q", effort=None)
        assert out["reverted"] == [3] and d["blocks"][3]["lines"] == ["그래서 그레이스 안이 준비한", "손톱 장식이 화제였습니다"]
