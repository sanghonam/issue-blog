"""Stage 05 — 원문과의 거리 검사 (REVIEW_RULES B-17) + 걸린 문단만 다시 쓰기.

검사 방법 (2026-12-29 사용자 결정: 원문 문장을 그대로 옮긴 구절을 잡는다)
- 문단에서 큰따옴표 발언은 뺀다 (발언은 원문 그대로 써야 하므로 겹쳐도 정상).
- 공백·문장부호를 지운 글자열로, 원문(Writer가 본 발췌 전체)과 연속 N(12)글자 이상 같은 구간을 찾는다.
- 그 구간에서 고유명사(인물·프로그램·작품·매체 이름, 원문의 '작은따옴표 제목')를 지우고도 MIN_COPY(10)글자 이상 남으면
  '원문 표현을 그대로 가져온 구절'로 본다. (날짜·이름만 겹치는 건 바꿀 수 없으니 제외)
- 그런 구절이 있는 문단 = 다시 쓸 문단. Writer 모델에 그 문단들만 보내 1회 다시 쓴다.
"""

from __future__ import annotations

import re
from typing import Any, Callable

from stages.stage05_render.material import source_text

N = 12          # 연속 같은 글자 수 (공백·부호 제외)
MIN_COPY = 10   # 고유명사를 지우고 남아야 하는 글자 수
PROMPT_VERSION = "distance-rewrite-v1"

_QUOTED = re.compile(r'["“”][^"“”]*["“”]')
_TITLE = re.compile(r"['‘’「『<〈《]([^'‘’」』>〉》]{2,30})['‘’」』>〉》]")


def norm(text: str) -> str:
    return re.sub(r"[^가-힣A-Za-z0-9]", "", text or "")


def _names(material: dict[str, Any], src: str) -> list[str]:
    out: list[str] = []
    for key in ("headline_people", "people", "groups", "works"):
        v = material.get(key) or []
        out += list(v.keys()) if isinstance(v, dict) else [x if isinstance(x, str) else (x or {}).get("name", "") for x in v]
    out += [r.get("source") or "" for refs in (material.get("references") or {}).values() for r in refs]
    out += _TITLE.findall(src)
    names = {norm(n) for n in out if n and len(norm(n)) >= 2}
    return sorted(names, key=len, reverse=True)


def copied_runs(text: str, src_norm: str, names: list[str]) -> list[str]:
    """문단 1개 → 원문과 연속으로 같고, 고유명사를 빼도 MIN_COPY자 이상 남는 구간(정규화 글자열)."""
    t = norm(_QUOTED.sub(" ", text))
    runs, i = [], 0
    while i <= len(t) - N:
        if t[i:i + N] in src_norm:
            j = i
            while j <= len(t) - N and t[j:j + N] in src_norm:
                j += 1
            runs.append(t[i:j + N - 1])
            i = j
        else:
            i += 1
    out = []
    for r in runs:
        rest = r
        for n in names:
            rest = rest.replace(n, "")
        if len(rest) >= MIN_COPY:
            out.append(r)
    return out


def distance_check(draft: dict[str, Any], material: dict[str, Any]) -> dict[str, Any]:
    """초안 → {flagged: [{block, role, lines, runs}], grade, copied_chars, narrative_chars}."""
    src = source_text(material)
    src_norm, names = norm(src), _names(material, src)
    flagged, copied, total = [], 0, 0
    for k, b in enumerate(draft.get("blocks") or []):
        if b.get("type") != "paragraph":
            continue
        text = "".join(b.get("lines") or [])
        total += len(norm(_QUOTED.sub(" ", text)))
        runs = copied_runs(text, src_norm, names)
        if runs:
            copied += sum(len(r) for r in runs)
            flagged.append({"block": k, "role": b.get("role"), "lines": list(b.get("lines") or []), "runs": runs})
    # W: 걸린 문단이 있음(다시 쓰기 대상). F: 서술의 30% 이상이 원문 그대로 (재료 부족 → 재료 보강, REVIEW_RULES §6-2)
    ratio = copied / total if total else 0.0
    grade = "F" if ratio >= 0.3 else ("W" if flagged else "P")
    return {"grade": grade, "flagged": flagged, "copied_chars": copied, "narrative_chars": total, "ratio": round(ratio, 3)}


REWRITE_SYSTEM = """너는 연예 블로그 글을 다듬는 편집자다. 문단 몇 개가 원문 기사 문장을 그대로 옮겨 왔다.
각 문단을 같은 사실·같은 순서·같은 말투(~습니다/~네요)로, 원문과 다른 표현으로 다시 쓴다.
- '원문 그대로인 구절'에 적힌 표현은 쓰지 않는다. 단어 순서만 바꾸지 말고 문장 구조를 바꾼다
- 큰따옴표 안 발언은 한 글자도 바꾸지 않고 그대로 둔다
- 사실을 더하거나 빼지 않는다. 인물·프로그램 이름, 날짜는 그대로 둔다
- 읽기 쉽게: 짧은 문장, 쉬운 말, 같은 어미를 연달아 쓰지 않는다
- 한 줄 12~20자, 문단 줄 수는 원래와 비슷하게
- block 번호는 받은 그대로 돌려준다"""
REWRITE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"paragraphs": {"type": "array", "items": {
        "type": "object",
        "properties": {"block": {"type": "integer"}, "lines": {"type": "array", "items": {"type": "string"}}},
        "required": ["block", "lines"], "additionalProperties": False}}},
    "required": ["paragraphs"],
    "additionalProperties": False,
}


def _quotes_of(lines: list[str]) -> list[str]:
    return [m.group(0)[1:-1] for m in _QUOTED.finditer(" ".join(lines))]


def rewrite_flagged(draft: dict[str, Any], material: dict[str, Any], call_fn: Callable[..., Any], *,
                    model: str, effort: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    """걸린 문단만 1회 다시 쓴다. 발언이 바뀐 문단은 원래대로 둔다. → (초안, {before, after, cost_usd, ...})"""
    before = distance_check(draft, material)
    info: dict[str, Any] = {"before": before, "after": before, "rewritten": [], "kept": [], "cost_usd": 0.0,
                            "prompt_version": PROMPT_VERSION, "error": None}
    if not before["flagged"]:
        return draft, info
    user = "\n\n".join(
        f"[block {f['block']}]\n" + "\n".join(f["lines"]) + "\n원문 그대로인 구절: " + " / ".join(f["runs"])
        for f in before["flagged"])
    res = call_fn(system=REWRITE_SYSTEM, user=user, schema=REWRITE_SCHEMA, model=model, effort=effort)
    info["cost_usd"] = res.cost_usd or 0.0
    if not res.ok or not isinstance(res.data, dict):
        info["error"] = res.error
        return draft, info
    blocks = draft["blocks"]
    targets = {f["block"] for f in before["flagged"]}
    for p in res.data.get("paragraphs") or []:
        k, lines = p.get("block"), [ln.strip() for ln in p.get("lines") or [] if isinstance(ln, str) and ln.strip()]
        if k not in targets or not lines:
            continue
        old = blocks[k]["lines"]
        if [norm(q) for q in _quotes_of(old)] != [norm(q) for q in _quotes_of(lines)]:
            info["kept"].append({"block": k, "reason": "발언이 바뀜 → 원래 문단 유지"})
            continue
        blocks[k] = dict(blocks[k], lines=lines, rewritten=True)
        info["rewritten"].append(k)
    info["after"] = distance_check(draft, material)
    return draft, info
