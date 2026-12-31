# -*- coding: utf-8 -*-
"""패션 글 사실 검수 — 사진과 재료에 없는 말 찾기 (모델 1회, 사진을 같이 본다).

연예 Stage 5 qa.py는 원문 글만 본다. 패션 글의 사실은 대부분 사진에 있어서(색·소재·아이템·신발·머리·배경),
쓴 사진을 같이 보여 주고 본문 문장을 대조한다. 2026-12-30 시험에서 사진에 안 보이는 '신발도 블랙으로 맞춰서'(f04),
사진은 맑은데 '흐린 바다 앞에서'(f01)가 들어갔다.

- 없는 사실 (F): 사진·재료(장면·정보 줄·블로그 발췌)에 없는 구체 사실. 고쳐 쓰게 한다.
- 사진과 다름 (F): 그 문단 바로 위 사진과 맞지 않는 묘사.
- 일반 스타일 팁('~하면 좋아요'), 느낌('깔끔해 보여요')은 사실이 아니라 보지 않는다.
"""
from __future__ import annotations

from typing import Any, Callable

PROMPT_VERSION = "fashion-qa-v3"  # v3: 재료에 있는 사실은 위 사진에 안 보여도 고르지 않음 (f04 발끝까지 오탐)  # v2: 사진마다 찍힌 범위를 먼저 적게 함 (f04 신발을 v1이 놓침)
QA_MODEL = "claude-haiku-5-5"  # 2026-12-30 f01·f04 비교: Haiku가 Sonnet보다 덜 놓치고 비용 약 1/10
KINDS = ["없는 사실", "사진과 다름"]

SYSTEM = """너는 스타 패션 블로그 글의 사실 검수자다. 글은 사진과 재료만 보고 쓴 것이어야 한다.
먼저 photos에 사진마다 실제로 보이는 것을 적는다: 어디까지 찍혔는지(얼굴만/상반신/허리 위/무릎 위/전신),
보이는 옷·신발·가방·액세서리·머리·배경·날씨. 찍히지 않은 부분은 '안 보임'이라고 적는다.
그다음 본문을 문단(block)별로 읽고, 아래에 해당하는 문장만 issues에 골라라. 없으면 빈 목록을 낸다.

1. 없는 사실: 사진에도, 재료(장면·착장·정보 줄·블로그 발췌)에도 없는 구체적인 사실.
   예: 사진에 찍히지 않은 부분(허리 위 사진뿐인데 신발·치마 길이·밑단)을 본 것처럼 쓴 문장, 사진에 안 보이는 가방·액세서리의 색이나 모양, 재료에 없는 날짜·장소·행사 이름·함께 있던 사람·날씨,
   보이지 않는 소재·디테일을 단정함, 재료에 없는 브랜드·가격.
2. 사진과 다름: 그 문단 바로 위 [사진 n]과 맞지 않는 묘사 (색이 다름, 앞모습인데 뒷모습이라고 씀, 맑은데 흐리다고 씀 등).
   [사진 없음] 문단은 사진 전체와 재료를 기준으로 본다.

보지 않는 것 (고르지 마라):
- 따라 입는 팁·제안('~하면 좋아요', '~맞춰 보세요'), 글쓴이의 느낌·평가('깔끔해 보여요', '시선이 가요')
- 사진 여러 장을 보면 알 수 있는 것, 재료에 있는 것. 재료(블로그 발췌 포함)에 있는 사실이면 바로 위 사진에 안 보여도 고르지 않는다
- '사진과 다름'은 사진에 보이는 것과 반대될 때만 고른다 (사진에 안 찍힌 것은 '사진과 다름'이 아니다)
- 확실하지 않으면 고르지 않는다. 사진에서 분명히 보이는 것만 '보인다'고 판단한다.

각 항목: block(문단 번호), sentence(문제 문장 그대로), kind, reason(사진·재료에서 무엇이 다른지 짧게), fix(사실만 남긴 고친 문장, 줄이 짧게)."""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"photos": {"type": "array", "items": {"type": "object", "properties": {
        "no": {"type": "integer"}, "framing": {"type": "string"}, "visible": {"type": "string"}},
        "required": ["no", "framing", "visible"], "additionalProperties": False}},
                   "issues": {"type": "array", "items": {
        "type": "object",
        "properties": {"block": {"type": "integer"}, "sentence": {"type": "string"},
                       "kind": {"type": "string", "enum": KINDS}, "reason": {"type": "string"}, "fix": {"type": "string"}},
        "required": ["block", "sentence", "kind", "reason", "fix"], "additionalProperties": False}}},
    "required": ["photos", "issues"],
    "additionalProperties": False,
}


def build_user(blocks: list[dict[str, Any]], mat: dict[str, Any]) -> tuple[str, list[str]]:
    """본문을 문단 번호와 위 사진 번호로 풀어 쓴 글, 보낼 사진 파일 목록."""
    files = [p["file"] for p in mat["photos"]]
    body, k, last_photo, info = [], 0, None, []
    for b in blocks:
        if b["kind"] == "photo":
            last_photo = b["no"]
        elif b["kind"] in ("text", "info"):
            k += 1
            if b["kind"] == "info":  # 코드가 재료 값으로 만든 줄: 검수하지 않고 재료로 보여 준다 (Haiku가 기준일 문구를 '없는 사실'로 집음)
                info = b["lines"]
                k -= 1
                continue
            tag = f"[사진 {last_photo}]" if last_photo else "[사진 없음]"
            body.append(f"[block {k}] {tag}\n" + "\n".join(ln for ln in b["lines"] if ln.strip()))
            last_photo = None
    ex = "\n\n".join(f"- {e.get('블로그', '')}: {e.get('본문', '')}" for e in mat.get("excerpts") or [])
    photos = "\n".join(f"사진 {p['no']} ({p['use']}{' — 이번 착장이 아니라 다른 자리: ' + str(p.get('event')) if p['use'] == '보탬 사진' else ''}): 첨부 이미지 {p['no']}번째" for p in mat["photos"])
    user = (f"<재료>\n인물: {mat['person']}\n착장: {mat['item']}\n장면: {mat.get('scene') or ''} {mat.get('scene_date') or ''}\n"
            f"정보 줄(확인된 값): {' / '.join(info) or '없음'}\n{photos}\n\n블로그 발췌:\n{ex or '(없음)'}\n</재료>\n\n"
            f"<본문>\n" + "\n\n".join(body) + "\n</본문>")
    return user, files


def fact_qa(blocks: list[dict[str, Any]], mat: dict[str, Any], llm: Callable[..., Any], model: str = QA_MODEL) -> dict[str, Any]:
    user, files = build_user(blocks, mat)
    res = llm(system=SYSTEM, user=user, schema=SCHEMA, model=model, effort="low", timeout=600, images=files)
    cost = getattr(res, "cost_usd", 0.0) or 0.0
    if not res.ok or not isinstance(res.data, dict):
        return {"ok": False, "issues": [], "error": getattr(res, "error", ""), "cost_usd": cost, "model": model,
                "prompt_version": PROMPT_VERSION}
    issues = [i for i in res.data.get("issues") or [] if i.get("kind") in KINDS and i.get("sentence")]
    return {"ok": True, "issues": issues, "photos": res.data.get("photos") or [], "cost_usd": cost, "model": model, "prompt_version": PROMPT_VERSION}


def as_errors(qa: dict[str, Any]) -> list[str]:
    """글쓰기 다시 쓰기에 넣을 오류 문장."""
    return [f"{i['kind']}: '{i['sentence']}' ({i['reason']}) → 예: '{i['fix']}'" for i in qa.get("issues") or []]
