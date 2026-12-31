"""Stage 05 — 검수 실패 시 고치기 (REVIEW_RULES §6-1·§6-2) + 검수 전체 흐름.

review_post(초안) 순서
1. 원문 거리(B-17): 원문 표현을 그대로 옮긴 문단만 다시 쓰기 (distance.py)
2. 본문 검사: 코드(checks.body_check) + Haiku(qa.body_qa)
3. 걸린 문단만 Writer에 다시 요청 (최대 2회). 1회차는 F + 가독성 경고(B-3·B-6c·B-6b), 2회차는 F만.
   다시 쓴 문단의 큰따옴표 발언이 원문에 없으면 그 문단은 원래대로 둔다.
   그래도 남은 사실·주장·추측 F(B-14~16)는 한 번 더 고치고, 또 남으면 걸린 문장만 빼고 W로 내린 뒤 그 문단을 이어지게 다듬는다 (글 전체를 막지 않음, 2026-12-31)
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

PROMPT_VERSION = "fix-v3"  # v2: 남은 사실 F는 문장만 뺌 / v3: 뺀 문단 다듬기
BODY_ROUNDS = 2
TITLE_ROUNDS = 2
SOFT_FIX = {"B-3", "B-6c", "B-6b", "B-7b", "B-7c", "B-9b", "B-9c", "B-18"}   # 1회차에만 고치는 경고 (가독성은 항상 챙긴다, 2026-12-29)

HARD_F = {"B-14", "B-15", "B-16"}  # 모델 검사의 사실·주장·추측. 고치기 뒤에도 남으면 그 문장만 뺀다
_SQUASH = re.compile(r"[\s\"'“”‘’.,!?~]")

from topics.entertain.write.review_prompts import FIX_SYSTEM  # noqa: E402,F401  주제 몫 (DESIGN §9.3)
FIX_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"paragraphs": {"type": "array", "items": {
        "type": "object",
        "properties": {"block": {"type": "integer"}, "lines": {"type": "array", "items": {"type": "string"}}},
        "required": ["block", "lines"], "additionalProperties": False}}},
    "required": ["paragraphs"],
    "additionalProperties": False,
}

from topics.entertain.write.review_prompts import TITLE_SYSTEM  # noqa: E402,F401  주제 몫 (DESIGN §9.3)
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
    """B-18: 문단과 맥락이 안 맞는 사진은 글을 고치지 않고 사진을 뺀다(이미지 자리는 메모만 남김). 대표 사진은 건드리지 않는다.
    빼면 사진이 최소 장수(Stage 6 MIN_OK) 밑으로 내려가면 빼지 않는다 (2026-12-31 사용자 결정: 가인 글이 4장 → 3장,
    사진 사이 29줄. 최소 장수 확인은 사진 단계에서 끝나는데 이 검수는 그 뒤에 돌아 최소가 깨졌음)."""
    from stages.stage06_images.extract import MIN_OK

    left = sum(1 for b in draft["blocks"] if b.get("type") == "image_slot" and b.get("file"))
    out = []
    for it in items:
        k = it.get("block")
        b = draft["blocks"][k - 1] if k else None
        if b and b.get("type") == "image_slot" and b.get("file") and not b.get("main") and left > MIN_OK:
            left -= 1
            draft["blocks"][k - 1] = dict(b, file=None, dropped=f"B-18 {it['reason'][:80]}")
            out.append(k - 1)
    return out


def drop_flagged_sentences(draft: dict[str, Any], items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """고치기 횟수를 다 쓰고도 남은 사실·주장·추측 F(B-14~16): 글 전체를 막지 않고 걸린 문장만 뺀다.
    (2026-12-31 사용자 결정: 차태현 글이 '입시' → '대학 입시' 한 단어로 통째로 발행이 막힘. 마지막 검사에서 처음
    걸린 문장은 고칠 기회가 없었음.) 뺀 항목은 W로 내리고 사유 앞에 '문장 뺌'을 붙인다.
    문장을 못 찾거나, 빼면 문단이 2줄 밑으로 줄면 그대로 둔다 (그 글은 지금처럼 발행하지 않음)."""
    out = []
    for it in items:
        k, want = it.get("block"), _SQUASH.sub("", it.get("sentence") or "")
        if it.get("grade") != "F" or it.get("id") not in HARD_F or k is None or len(want) < 6:
            continue
        b = draft["blocks"][k]
        if b.get("type") != "paragraph":
            continue
        sents = ck.sentences(b["lines"])
        hit = [n for n, s in enumerate(sents) if (t := _SQUASH.sub("", "".join(s))) and (want in t or t in want)]
        rest = [ln for n, s in enumerate(sents) if n not in hit for ln in s]
        if len(hit) != 1 or len(rest) < 2:
            continue
        gone = " ".join(sents[hit[0]])
        draft["blocks"][k] = dict(b, lines=rest, fixed=True)
        it.update(grade="W", reason=f"문장 뺌({it['id']}): {it.get('reason') or ''}")
        out.append({"block": k, "id": it["id"], "sentence": gone})
    return out


SMOOTH_REASON = ("방금 이 문단에서 원문에 없는 내용이라 문장 하나를 지웠다(지운 문장: {gone}). 지운 내용은 되살리지 않는다. "
                 "남은 문장이 자연스럽게 이어지도록 연결하는 말과 어미만 다듬는다. 새 사실·새 발언을 더하지 않고, 어색하지 않으면 그대로 둔다")


def smooth_after_cut(draft: dict[str, Any], material: dict[str, Any], cut: list[dict[str, Any]], call_fn: Callable[..., Any], *,
                     writer_model: str, qa_model: str, effort: str | None) -> tuple[dict[str, Any], float]:
    """문장을 뺀 문단을 앞뒤가 이어지게 한 번 다듬는다 (2026-12-31 사용자 결정: 문맥 상관없이 빼기만 하면 흐름이 끊김).
    다듬은 문단은 다시 검사해서, 지운 문장이 되살아났거나 · 문단이 뺀 것보다 눈에 띄게 길어졌거나 · 사실·주장·추측 F가
    또 걸리면 문장만 뺀 상태로 되돌린다. → ({smoothed: [block], reverted: [block], error}, 비용)"""
    before = {c["block"]: list(draft["blocks"][c["block"]]["lines"]) for c in cut}
    gone = {c["block"]: _SQUASH.sub("", c["sentence"]) for c in cut}
    items = [{"id": c["id"], "block": c["block"], "reason": SMOOTH_REASON.format(gone=c["sentence"])} for c in cut]
    fx = fix_blocks(draft, material, items, call_fn, model=writer_model, effort=effort)
    cost = fx["cost_usd"]
    out: dict[str, Any] = {"smoothed": [], "reverted": [], "error": fx["error"]}
    if not fx["fixed"]:
        return out, cost
    again = check_body(draft, material, call_fn, qa_model=qa_model)
    cost += again["cost_usd"]
    flagged = {i.get("block") for i in again["items"] if i["grade"] == "F" and i["id"] in HARD_F | {"B-1"}}
    for k in fx["fixed"]:
        now = _SQUASH.sub("", "".join(draft["blocks"][k]["lines"]))
        old = _SQUASH.sub("", "".join(before[k]))
        if k in flagged or gone[k] in now or len(now) > len(old) * 1.2 + 10:
            draft["blocks"][k] = dict(draft["blocks"][k], lines=before[k])
            out["reverted"].append(k)
        else:
            out["smoothed"].append(k)
    return out, cost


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

    # 마지막 검사에서 처음 걸린 사실·주장·추측 F는 고칠 기회가 없었으므로 한 번 더 고친다. 그래도 남으면 그 문장만 뺀다
    left = [i for i in body["items"] if i["grade"] == "F" and i["id"] in HARD_F and i.get("block") is not None]
    if left:
        fx = fix_blocks(draft, material, left, call_fn, model=writer_model, effort=effort)
        cost += fx["cost_usd"]
        body = check_body(draft, material, call_fn, qa_model=qa_model)
        cost += body["cost_usd"]
        log.append({"step": "남은 사실 F 고치기", "fixed": fx["fixed"], "kept": fx["kept"], "error": fx["error"],
                    "grade": body["grade"], "items": len(body["items"])})
    cut = drop_flagged_sentences(draft, body["items"])
    if cut:
        log.append({"step": "남은 F 문장 뺌", "cut": cut})
        smooth, c = smooth_after_cut(draft, material, cut, call_fn, writer_model=writer_model, qa_model=qa_model, effort=effort)
        cost += c
        log.append(dict(smooth, step="문장 뺀 문단 다듬기"))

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
