# -*- coding: utf-8 -*-
"""Stage 05 Step 2 테스트: Writer 프롬프트·조립·미리보기·run (가짜 LLM)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.jsonl import write_json, write_jsonl  # noqa: E402
from common.llm import LlmResult  # noqa: E402
from stages.stage05_render import run as run_mod  # noqa: E402
from stages.stage05_render import writer as wr  # noqa: E402

DATE = "2026-12-29"

MATERIAL = {
    "issue_id": "i04", "post_order": 4, "title": "이효리 손톱 사고 고백", "summary": "s", "key_points": [], "status": "보도",
    "tone": "normal", "event_type": "방송발언", "headline_people": ["이효리"], "people": ["이효리"], "groups": [],
    "works": ["저스트 메이크업"], "time_range": [], "key_facts": [],
    "excerpts": [{"n": 1, "type": "news", "source": "텐아시아", "title": "t", "published_at": "p", "text": "본문", "url": "u1"}],
    "quotes": [{"text": "지금도 손톱 없어", "excerpt": 1}],
    "references": {"news": [{"source": "텐아시아", "title": "t", "url": "u1"}], "blogs": [{"source": "트렌드 리플레이", "title": "b", "url": "u2"}]},
}

LLM_OUT = {
    "title_candidates": [{"text": "손톱이 없다고?.. 이효리, 강아지 싸움 말리다 생긴 사고 고백", "type": "T1", "hidden_answer": ""},
                         {"text": "이효리 손톱 사라진 이유?", "type": "T2", "hidden_answer": "강아지 싸움"}],
    "label": "저스트 메이크업2 : 이효리 편",
    "main_image_note": "이효리 정사각형",
    "intro_lines": ["28일 공개된", "'저스트 메이크업2'에서는"],
    "sections": [{"image_note": "손 장면", "lines": ["이효리는", "\"지금도 손톱 없어\"", "라고 밝혔습니다"]},
                 {"image_note": "반응", "lines": ["  출연진은  놀랐습니다 "]}],
    "outro_lines": ["앞으로가 기대되네요"],
    "tags": ["#이효리", "저스트 메이크업"],
}


def ok(data):
    return LlmResult(ok=True, data=data, model="m", cost_usd=0.05, duration_ms=3000)


def test_system_prompt_includes_rule_docs():
    sp = wr.build_system_prompt()
    assert "<제목 규칙>" in sp and "<본문 규칙>" in sp and "후킹 타입" in sp and "머리 인용구" in sp
    user = wr.build_user_message(MATERIAL, DATE)
    assert "지금도 손톱 없어" in user and "텐아시아" in user and DATE in user


def test_assemble_block_order_sources_tags():
    d = wr.assemble_draft(LLM_OUT, MATERIAL, date=DATE, model="claude-opus-5-5")
    assert [b["type"] for b in d["blocks"]] == ["image_slot", "quote", "paragraph", "image_slot", "paragraph",
                                                "image_slot", "paragraph", "paragraph", "sources"]
    assert d["blocks"][0]["main"] and d["blocks"][2]["role"] == "intro" and d["blocks"][7]["role"] == "outro"
    assert d["blocks"][6]["lines"] == ["출연진은 놀랐습니다"]  # 공백 정리
    assert [i["text"] for i in d["blocks"][-1]["items"]] == ["텐아시아 기사", "트렌드 리플레이 글"]
    assert d["tags"] == ["이효리", "저스트메이크업"]
    assert d["title"] == LLM_OUT["title_candidates"][0]["text"] and d["title_status"] == "unchecked"
    st = wr.body_stats(d)
    assert st["image_slots"] == 3 and st["sections"] == 2 and st["lines"] == 7 and st["quote_line_ratio"] == 0.14


def test_render_markdown():
    d = wr.assemble_draft(LLM_OUT, MATERIAL, date=DATE, model="m")
    md = wr.render_markdown(d)
    assert md.startswith("# 손톱이 없다고?")
    assert "[이미지: 이효리 정사각형] ← 대표" in md and "> 저스트 메이크업2 : 이효리 편" in md
    assert "2. [T2] 이효리 손톱 사라진 이유?" in md and "숨긴 답: 강아지 싸움" in md
    assert "참고: [텐아시아 기사](u1)" in md and md.rstrip().endswith("#이효리 #저스트메이크업")


def test_write_post_failure_returns_none():
    def bad(**kw):
        return LlmResult(ok=False, error="timeout")
    draft, info = wr.write_post(MATERIAL, bad, model="m", effort="low", date=DATE, system_prompt="s")
    assert draft is None and info["error"] == "timeout"


def _setup(tmp_path):
    out = tmp_path / "out" / DATE
    issue = {"id": "i04", "post_order": 1, "selected": True, "title": "이효리", "event_types": {"방송발언": 1},
             "sources": [{"type": "news", "press": "텐아시아", "rank": 2, "title": "t", "url": "u1", "published_at": "p"}]}
    write_json(out / "issues.json", {"issues": [issue, {"id": "i09", "selected": False, "sources": []}]})
    write_jsonl(out / "news.jsonl", [{"url": "u1", "office_id": "1", "article_id": "a", "body_text": "", "summary": "요약"}])
    return out


def test_run_writes_drafts_with_backfill(tmp_path):
    out = _setup(tmp_path)
    calls, fetched = [], []

    def fake(**kw):
        calls.append(kw)
        return ok(LLM_OUT)

    def fetch(o, a):
        fetched.append((o, a))
        return {"body_text": '이효리는 "지금도 손톱 없어"라고 했다'}, None

    code = run_mod.main(["--date", DATE, "--out-dir", str(tmp_path / "out"), "--no-review"], call_fn=fake, fetch_fn=fetch)
    assert code == 0 and len(calls) == 1 and fetched == [("1", "a")]
    assert "지금도 손톱 없어" in calls[0]["user"]  # 보강된 본문이 Writer 입력에 들어감
    draft = json.loads((out / "drafts" / "01_i04.json").read_text(encoding="utf-8"))
    assert draft["issue_id"] == "i04" and (out / "drafts" / "01_i04.md").is_file()
    rep = json.loads((out / "render_report.json").read_text(encoding="utf-8"))
    assert rep["ok"] == 1 and rep["backfill"]["filled"] == 1 and rep["cost_usd"] == 0.05


def test_run_only_and_failure(tmp_path):
    _setup(tmp_path)
    assert run_mod.main(["--date", DATE, "--out-dir", str(tmp_path / "out"), "--only", "i99", "--no-backfill"],
                        call_fn=lambda **kw: ok(LLM_OUT)) == 2
    assert run_mod.main(["--date", DATE, "--out-dir", str(tmp_path / "out"), "--no-backfill"],
                        call_fn=lambda **kw: LlmResult(ok=False, error="boom")) == 2


def test_image_note_wrapper_is_stripped():
    out = dict(LLM_OUT, main_image_note="[이미지: [이미지: 대표 — 이효리]]",
               sections=[{"image_note": "[이미지:손 장면]", "lines": ["a"]}])
    d = wr.assemble_draft(out, MATERIAL, date=DATE, model="m")
    assert d["blocks"][0]["note"] == "대표 — 이효리" and d["blocks"][3]["note"] == "손 장면"


def test_photos_placed_by_number():
    from stages.stage05_render.writer import assemble_draft, photos_from_extract, render_markdown

    doc = {"main": {"n": 5}, "candidates": [
        {"n": 2, "sha256": "a", "file": "C:/img/a.jpg", "site": "x.com", "review": {"grade": "P", "kind": "방송화면", "desc": "울먹임"}},
        {"n": 3, "sha256": "b", "file": "C:/img/b.jpg", "credit": "사진=쿠팡플레이", "review": {"grade": "F"}},
        {"n": 5, "sha256": "c", "file": "C:/img/c.jpg", "site": "mk.co.kr", "review": {"grade": "P", "desc": "눈물"}},
        {"n": 7, "sha256": "d", "file": "C:/img/d.jpg", "site": "y.com", "review": {"grade": "P", "desc": "손톱"}}]}
    photos = photos_from_extract(doc)
    assert [(p["no"], p["n"]) for p in photos] == [(1, 5), (2, 2), (3, 7)]  # 1번 = 대표, 탈락 제외
    data = {"title_candidates": [{"text": "제목", "type": "T8", "hidden_answer": ""}], "label": "L",
            "main_image_note": "대표", "intro_lines": ["도입"], "outro_lines": ["끝"], "tags": ["이효리"],
            "sections": [{"photo_no": 3, "image_note": "손톱", "lines": ["가"]},
                         {"photo_no": 3, "image_note": "중복", "lines": ["나"]},   # 중복 → 사진 없이 글만
                         {"photo_no": 1, "image_note": "대표 재사용", "lines": ["다"]},
                         {"photo_no": 0, "image_note": "", "lines": ["라"]}]}
    d = assemble_draft(data, {"photos": photos, "references": {}}, date="2026-12-29", model="m")
    slots = [b for b in d["blocks"] if b["type"] == "image_slot"]
    assert [s.get("photo_no") for s in slots] == [1, 3] and slots[0]["main"] and slots[0]["credit"] == "사진=mk.co.kr"
    assert d["photos"]["used"] == [1, 3] and d["photos"]["unused"] == [2] and len(d["photos"]["issues"]) == 2
    assert sum(b["type"] == "paragraph" for b in d["blocks"]) == 6  # 글은 모두 남음
    md = render_markdown(d, "C:/img/drafts")
    assert "![대표](../c.jpg)" in md and "사진 2/3장 사용" in md


def test_emoji_plan_random_per_post():
    import random
    plans = [wr.emoji_plan("normal", random.Random(s)) for s in range(30)]
    assert all(p["개수"] in (1, 2) and len(p["자리"]) == p["개수"] for p in plans)
    assert all(set(p["후보(앞쪽 우선)"]) <= set(wr.EMOJI_POOL) for p in plans)
    assert len({tuple(p["자리"]) for p in plans}) > 3            # 자리가 글마다 달라짐
    assert len({p["후보(앞쪽 우선)"][0] for p in plans}) > 3      # 첫 후보도 달라짐
    assert wr.emoji_plan("heavy") is None
    assert "이번 글 이모지" in wr.build_user_message(MATERIAL, DATE, random.Random(1))


def test_tags_deduped_and_capped_at_10():
    out = dict(LLM_OUT, tags=["#이효리", "이효리", "저스트 메이크업"] + [f"태그{i}" for i in range(12)])
    d = wr.assemble_draft(out, MATERIAL, date=DATE, model="m")
    assert d["tags"][:2] == ["이효리", "저스트메이크업"] and len(d["tags"]) == 10


def test_bolds_and_highlights_limits():
    lines = [ln for s in LLM_OUT["sections"] for ln in s.get("lines") or []] + list(LLM_OUT.get("intro_lines") or [])
    words = [w for ln in lines for w in ln.split() if len(w) >= 2 and not w.endswith(("니다", "했다", "였다"))][:8]
    out = dict(LLM_OUT, highlights=words[:3], bolds=words[:1] + words[3:8] + ["본문에 없는 구절"])
    d = wr.assemble_draft(out, MATERIAL, date=DATE, model="m")
    assert d["highlights"] == words[:2]                          # 형광펜 최대 2
    assert words[0] not in d["bolds"] and len(d["bolds"]) == 4   # 형광펜과 겹치면 빼고 최대 4, 본문에 없는 것 빼기
    assert "**" in wr.render_markdown(d)


def test_bold_with_ending_dropped():
    line = next(ln for s in LLM_OUT["sections"] for ln in s.get("lines") or [] if ln.endswith("니다"))
    out = dict(LLM_OUT, highlights=[], bolds=[line.split()[-1]])
    assert wr.assemble_draft(out, MATERIAL, date=DATE, model="m")["bolds"] == []


def test_markdown_marks_stripped_from_lines():
    assert wr._clean_lines(["강호동 이후 **18년 만**이라네요", "**"]) == ["강호동 이후 18년 만이라네요"]


def test_highlight_across_lines_keeps_longer_part():
    blocks = [{"type": "paragraph", "lines": ["와. 이제 함께", "축하해 줄 2명이 있다\""]}]
    assert wr._highlights(["와. 이제 함께 축하해 줄 2명이 있다"], blocks) == ["와. 이제 함께", "축하해 줄 2명이 있다"]
    blocks = [{"type": "paragraph", "lines": ["와. 이제 함께 축하해 줄", "2명이 있다\"고 웃었습니다"]}]
    assert wr._highlights(["이제 함께 축하해 줄 2명이 있다"], blocks) == ["이제 함께 축하해 줄", "2명이 있다"]


def test_recheck_marks_never_paints_quote_fragment():
    """고치기로 형광펜 구절이 사라져도 따옴표 발언 조각은 칠하지 않는다 (2026-12-30 사용자: 반쪽 발언이 칠해짐)."""
    d = {"highlights": ["여성 운동선수 출신 최초"], "bolds": ["18년 만", "없어진 구절"],
         "blocks": [{"type": "paragraph", "lines": ["강호동 이후 18년 만이네요",
                                                    "\"말이 안 되는 순간이", "온 것 같다\"며 웃었습니다"]}]}
    wr.recheck_marks(d)
    assert d["bolds"] == ["18년 만"] and d["highlights"] == []


def test_recheck_marks_moves_to_rewritten_lines():
    """실제 글(2026-12-30 고소영 글): 고치기가 바꾼 문장 두 줄로 형광펜이 옮겨 간다."""
    d = {"highlights": ["장동건은 못 견디고 먼저 귀가했지만"], "bolds": ["텐미닛"],
         "blocks": [{"type": "paragraph", "lines": [
             "재밌는 건 먼저 지친 사람이", "장동건은 버티지 못하고", "먼저 집에 갔는데요",
             "고소영은 \"난 기본적으로", "술은 세다\"고 했습니다", "장동건은 술버릇이 얌전해",
             "별명이 '텐미닛'이었답니다"]}]}
    wr.recheck_marks(d)
    assert d["highlights"] == ["장동건은 버티지 못하고", "먼저 집에 갔는데요"]
    assert d["bolds"] == ["텐미닛"]


def test_recheck_marks_no_close_line_no_highlight():
    d = {"highlights": ["완전히 다른 이야기 구절"], "bolds": [],
         "blocks": [{"type": "paragraph", "lines": ["오늘 날씨가 맑았습니다", "모두 즐거웠대요"]}]}
    wr.recheck_marks(d)
    assert d["highlights"] == []


def test_bold_past_ending_dropped():
    blocks = [{"type": "paragraph", "lines": ["혼인신고도 마쳤다고 합니다", "6세 연상 남편"]}]
    out = dict(LLM_OUT, highlights=[], bolds=["혼인신고도 마쳤다", "6세 연상"])
    d = wr.assemble_draft(out, MATERIAL, date=DATE, model="m")
    assert "혼인신고도 마쳤다" not in d["bolds"]


def test_highlight_extends_to_sentence_end():
    """형광펜이 문장 첫 줄에서 끊기면 문장 끝 줄까지 늘린다 (2026-12-30 김민 글)."""
    from stages.stage05_render.writer import _complete_sentences
    bl = [{"type": "paragraph", "lines": ["궁금증은 김민이 시상자로", "다시 무대에 오르며 풀렸습니다",
                                          "평소 좋아하는 최민수를", "따라 해 본 것이라고 밝혔는데요"]}]
    assert _complete_sentences(["평소 좋아하는 최민수를"], bl) == ["평소 좋아하는 최민수를", "따라 해 본 것이라고 밝혔는데요"]
    assert _complete_sentences(["풀렸습니다"], bl) == ["풀렸습니다"]  # 이미 문장 끝이면 그대로
    q = [{"type": "paragraph", "lines": ["그는 웃으며", "\"말이 안 돼\"라고 했습니다"]}]
    assert _complete_sentences(["그는 웃으며"], q) == ["그는 웃으며"]  # 따옴표 줄로는 늘리지 않음
