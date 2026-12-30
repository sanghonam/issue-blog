"""Stage 05 — 검수 실패 시 고치기 (REVIEW_RULES §6-1·§6-2) + 검수 전체 흐름.

review_post(초안) 순서
1. 원문 거리(B-17): 원문 표현을 그대로 옮긴 문단만 다시 쓰기 (distance.py)
2. 본문 검사: 코드(checks.body_check) + Haiku(qa.body_qa)
3. 걸린 문단만 Writer에 다시 요청 (최대 2회). 1회차는 F + 가독성 경고(B-3·B-6c·B-6b), 2회차는 F만.
   다시 쓴 문단의 큰따옴표 발언이 원문에 없으면 그 문단은 원래대로 둔다.
4. 제목: 후보 검사·고르기. 전부 탈락이면 탈락 사유를 붙여 제목만 다시 요청(최대 2회), 그래도 안 되면 폴백(W)
5. 결과를 draft["review"]에 남긴다 (미리보기 맨 위 + render_report의 review_log)
"""

from __future__ import annotations

import re

from typing import Any, Callable

from stages.stage05_render import checks as ck
from stages.stage05_render.distance import rewrite_flagged
from stages.stage05_render.material import norm_quote, source_text
from stages.stage05_render.qa import body_qa
from stages.stage05_render.writer import WRITER_SCHEMA, body_stats, recheck_marks

PROMPT_VERSION = "fix-v1"
BODY_ROUNDS = 2
TITLE_ROUNDS = 2
SOFT_FIX = {"B-3", "B-6c", "B-6b", "B-7b", "B-7c", "B-9b", "B-9c", "B-18"}   # 1회차에만 고치는 경고 (가독성은 항상 챙긴다, 2026-12-29)

FIX_SYSTEM = """너는 연예 블로그 글을 다듬는 편집자다. 검수에서 걸린 문단을 사유에 맞게 고친다.
- 사유에 적힌 문제만 고친다. 나머지 내용·순서·말투(~습니다, 가끔 ~네요)는 유지한다
- 큰따옴표 발언은 원문 발췌에 있는 문장 그대로만 쓴다. 원문에 없는 발언은 따옴표 없는 서술로 바꾼다
- 원문 발췌에 없는 사실은 지운다. 인물의 속마음을 짐작하거나 판단하는 문장은 글쓴이의 가벼운 반응("뭉클하네요")으로 바꾸거나 지운다
- 대명사(그, 그녀) 대신 이름을 쓰고, 줄 끝에 마침표를 찍지 않는다
- 읽기 쉽게: 한 문장 2~3줄, 한 줄 12~20자, ~고/~며로 세 번 이상 잇지 않기, 같은 끝맺음 연달아 쓰지 않기
- block 번호는 받은 그대로 돌려준다"""
FIX_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"paragraphs": {"type": "array", "items": {
        "type": "object",
        "properties": {"block": {"type": "integer"}, "lines": {"type": "array", "items": {"type": "string"}}},
        "required": ["block", "lines"], "additionalProperties": False}}},
    "required": ["paragraphs"],
    "additionalProperties": False,
}

TITLE_SYSTEM = """너는 연예 블로그 제목 작가다. 아래 후보들이 검사에서 모두 떨어졌다. 탈락 사유를 피해서 새 후보 4개를 쓴다.
- 공백 포함 25~40자, 주인공 이름과 프로그램·작품 이름을 넣는다(줄임말 지어내지 않기)
- 특수문자 [ ] | / … 이모지 !! ?? 금지, 말줄임은 .. 만, ?는 끝에 한 번만, ~할까?로 끝내지 않기
- T2(…이유?)면 hidden_answer에 본문에 있는 답을 적는다. 원문에 없는 숫자·사실을 넣지 않는다"""
TITLE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"title_candidates": WRITER_SCHEMA["properties"]["title_candidates"]},
    "required": ["title_candidates"],
    "additionalProperties": False,
}


def _quotes_ok(lines: list[str], src_norm: str) -> bool:
    return all(len(norm_quote(q)) < 4 or norm_quote(q) in src_norm
               for m in ck._QUOTE_SPAN.finditer(" ".join(lines)) for q in [m.group(1) or m.group(2) or ""])


def drop_mismatched_photos(draft: dict[str, Any], items: list[dict[str, Any]]) -> list[int]:
    """B-18: 문단과 맥락이 안 맞는 사진은 글을 고치지 않고 사진을 뺀다(이미지 자리는 메모만 남김). 대표 사진은 건드리지 않는다."""
    out = []
    for it in items:
        k = it.get("block")
        b = draft["blocks"][k - 1] if k else None
        if b and b.get("type") == "image_slot" and b.get("file") and not b.get("main"):
            draft["blocks"][k - 1] = dict(b, file=None, dropped=f"B-18 {it['reason'][:80]}")
            out.append(k - 1)
    return out


def check_body(draft: dict[str, Any], material: dict[str, Any], call_fn: Callable[..., Any], *, qa_model: str) -> dict[str, Any]:
    code = ck.body_check(draft, material)
    model = body_qa(draft, material, call_fn, model=qa_model)
    items = code["items"] + model["items"]
    return {"grade": ck._worst(items), "items": items, "cost_usd": model["cost_usd"]}


def fix_blocks(draft: dict[str, Any], material: dict[str, Any], items: list[dict[str, Any]], call_fn: Callable[..., Any], *,
               model: str, effort: str | None) -> dict[str, Any]:
    """걸린 항목이 있는 문단만 다시 요청. → {fixed: [block], kept: [...], cost_usd}"""
    by_block: dict[int, list[str]] = {}
    for it in items:
        if it.get("block") is not None and draft["blocks"][it["block"]].get("type") == "paragraph":
            by_block.setdefault(it["block"], []).append(f"{it['id']} {it['reason']}")
    out = {"fixed": [], "kept": [], "cost_usd": 0.0, "error": None}
    if not by_block:
        return out
    keep = [h for h in (draft.get("highlights") or []) + (draft.get("bolds") or []) if h]
    keep_note = ("<꼭 남길 구절>\n" + " / ".join(keep) + "\n(이 구절이 문단에 있으면 글자 그대로 남긴다. 형광펜·굵게 자리다)\n</꼭 남길 구절>\n\n") if keep else ""
    user = keep_note + f"<원문 발췌>\n{source_text(material)}\n</원문 발췌>\n\n" + "\n\n".join(
        f"[block {k}]\n" + "\n".join(draft["blocks"][k]["lines"]) + "\n사유: " + " / ".join(rs) for k, rs in by_block.items())
    res = call_fn(system=FIX_SYSTEM, user=user, schema=FIX_SCHEMA, model=model, effort=effort)
    out["cost_usd"] = res.cost_usd or 0.0
    if not res.ok or not isinstance(res.data, dict):
        out["error"] = res.error
        return out
    src_norm = norm_quote(source_text(material))
    for p in res.data.get("paragraphs") or []:
        k = p.get("block")
        lines = [" ".join(re.sub(r"\*\*|==|__", "", ln).split()) for ln in p.get("lines") or [] if isinstance(ln, str) and ln.strip()]
        if k not in by_block or not lines:
            continue
        if not _quotes_ok(lines, src_norm):
            out["kept"].append({"block": k, "reason": "다시 쓴 문단에 원문에 없는 발언 → 원래 문단 유지"})
            continue
        draft["blocks"][k] = dict(draft["blocks"][k], lines=lines, fixed=True)
        out["fixed"].append(k)
    return out


def review_post(draft: dict[str, Any], material: dict[str, Any], call_fn: Callable[..., Any], *, writer_model: str,
                qa_model: str, effort: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    """초안 → (고친 초안, {cost_usd, log}). draft["review"]에 최종 검수 결과."""
    log: list[dict[str, Any]] = []
    cost = 0.0

    periods = ck.strip_line_periods(draft)  # 형식 문제는 코드가 먼저 고친다
    if periods:
        log.append({"step": "줄 끝 마침표 지움", "lines": periods})
    draft, dist = rewrite_flagged(draft, material, call_fn, model=writer_model, effort=effort)
    cost += dist["cost_usd"]
    draft.setdefault("checks", {})["source_distance"] = {k: dist[k] for k in ("before", "after", "rewritten", "kept", "error")}
    log.append({"step": "B-17 원문 거리", "rewritten": dist["rewritten"], "after": dist["after"]["grade"]})

    body = check_body(draft, material, call_fn, qa_model=qa_model)
    cost += body["cost_usd"]
    log.append({"step": "본문 검사 0", "grade": body["grade"], "items": len(body["items"])})
    for rnd in range(1, BODY_ROUNDS + 1):
        targets = [i for i in body["items"] if i["grade"] == "F" or (rnd == 1 and i["id"] in SOFT_FIX)]
        targets = [i for i in targets if i.get("block") is not None]
        dropped = drop_mismatched_photos(draft, [i for i in targets if i["id"] == "B-18"])
        if dropped:
            log.append({"step": f"맥락 안 맞는 사진 뺌 {rnd}", "blocks": dropped})
        targets = [i for i in targets if i["id"] != "B-18"]
        if not targets and dropped:
            body = check_body(draft, material, call_fn, qa_model=qa_model)
            cost += body["cost_usd"]
            continue
        if not targets:
            break
        fx = fix_blocks(draft, material, targets, call_fn, model=writer_model, effort=effort)
        cost += fx["cost_usd"]
        body = check_body(draft, material, call_fn, qa_model=qa_model)
        cost += body["cost_usd"]
        log.append({"step": f"본문 고치기 {rnd}", "fixed": fx["fixed"], "kept": fx["kept"], "error": fx["error"],
                    "grade": body["grade"], "items": len(body["items"])})

    title = ck.pick_title(draft, material)
    for rnd in range(1, TITLE_ROUNDS + 1):
        if not title["fallback"]:
            break
        reasons = "\n".join(f"- {c['text']}: {'; '.join(c.get('rejected') or [])}" for c in draft["title_candidates"])
        user = (f"이슈: {material.get('title')}\n요약: {material.get('summary')}\n주인공: {(material.get('headline_people') or [''])[0]}\n"
                f"프로그램·작품: {', '.join(material.get('works') or [])}\n본문:\n" +
                "\n".join(ln for _, b in ck.paragraphs(draft) for ln in b["lines"]) + f"\n\n떨어진 후보와 사유:\n{reasons}")
        res = call_fn(system=TITLE_SYSTEM, user=user, schema=TITLE_SCHEMA, model=writer_model, effort=effort)
        cost += res.cost_usd or 0.0
        if res.ok and isinstance(res.data, dict) and res.data.get("title_candidates"):
            draft["title_candidates"] = [{"text": " ".join(str(c.get("text", "")).split()), "type": c.get("type"),
                                          "hidden_answer": c.get("hidden_answer") or ""} for c in res.data["title_candidates"]]
            title = ck.pick_title(draft, material)
        log.append({"step": f"제목 다시 쓰기 {rnd}", "ok": bool(res.ok), "fallback": title["fallback"]})

    items = list(body["items"])
    if title["fallback"]:
        items.append({"id": "T", "grade": "W", "reason": "후보가 모두 탈락해 폴백 제목", "block": None})
    for c in draft["title_candidates"]:
        if c.get("text") == draft["title"] and c.get("warnings"):
            items += [{"id": "T-13", "grade": "W", "reason": w, "block": None} for w in c["warnings"]]
    recheck_marks(draft)  # 고치기로 바뀐 문장에 맞춰 형광펜·굵게 다시 확인 (2026-12-30)
    draft["stats"] = body_stats(draft)
    draft["review"] = {"grade": ck._worst(items), "items": items, "log": log, "prompt_version": PROMPT_VERSION}
    return draft, {"cost_usd": cost, "log": log}
