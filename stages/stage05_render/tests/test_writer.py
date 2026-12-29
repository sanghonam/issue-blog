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

    code = run_mod.main(["--date", DATE, "--out-dir", str(tmp_path / "out")], call_fn=fake, fetch_fn=fetch)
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
