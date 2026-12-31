"""Stage 05 — 본문 모델 검사 (REVIEW_RULES §3-2, Haiku 1회).

코드로 볼 수 없는 것만 모델에 묻는다:
- B-14 없는 사실: 본문의 사실(날짜·숫자·누가 무엇을 했는지)이 원문 발췌에 없다 → F
- B-15 한쪽 주장을 사실처럼 → F
- B-16 판단·추측: 인물 비난, 확인 안 된 추측, 인물 속마음 단정·짐작("~한 마음이었나 봅니다") → F
- B-6b 공감 문단: 지어낸 구체적 경험, 재료에 없는 지난 시즌·다른 작품 이야기, 독자에게 묻기 → W
- B-6c 가독성(모델 부분): 한 문단에 내용이 여러 개, 어려운 기사체 → W
결과는 checks.body_check와 같은 모양: {"grade", "items": [{id, grade, reason, block}], "cost_usd"}
"""

from __future__ import annotations

from typing import Any, Callable

from stages.stage05_render.checks import _worst, paragraphs
from stages.stage05_render.material import source_text

PROMPT_VERSION = "body-qa-v3"  # v2: B-18 사진-문단 맥락, v3: B-14 상식 수준 보충은 통과
IDS = ["B-14", "B-15", "B-16", "B-6b", "B-6c", "B-18"]
GRADE = {"B-14": "F", "B-15": "F", "B-16": "F", "B-6b": "W", "B-6c": "W", "B-18": "W"}

from topics.entertain.write.review_prompts import QA_SYSTEM as SYSTEM  # noqa: E402  주제 몫 (DESIGN §9.3)
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"issues": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "string", "enum": IDS}, "block": {"type": "integer"},
                       "sentence": {"type": "string"}, "reason": {"type": "string"}},
        "required": ["id", "block", "sentence", "reason"], "additionalProperties": False}}},
    "required": ["issues"],
    "additionalProperties": False,
}


def build_user(draft: dict[str, Any], material: dict[str, Any]) -> str:
    blocks = draft.get("blocks") or []

    def photo(k: int) -> str:  # 문단 바로 위 이미지 자리 (사진이 있으면 설명)
        b = blocks[k - 1] if k > 0 else {}
        if b.get("type") != "image_slot" or not b.get("file"):
            return ""
        tag = " (자료 사진: 이번 장면 아님)" if "자료 사진" in (b.get("credit") or "") else ""
        return f"[사진{tag}] {b.get('desc') or b.get('note') or ''}\n"
    body = "\n\n".join(f"[block {k}]\n" + photo(k) + "\n".join(b.get("lines") or []) for k, b in paragraphs(draft))
    return f"<원문 발췌>\n{source_text(material)}\n</원문 발췌>\n\n<초안>\n{body}\n</초안>"


def body_qa(draft: dict[str, Any], material: dict[str, Any], call_fn: Callable[..., Any], *, model: str,
            effort: str | None = "low") -> dict[str, Any]:
    res = call_fn(system=SYSTEM, user=build_user(draft, material), schema=SCHEMA, model=model, effort=effort)
    cost = res.cost_usd or 0.0
    if not res.ok or not isinstance(res.data, dict):
        item = {"id": "QA", "grade": "W", "reason": f"모델 검사 실패: {res.error}", "block": None}
        return {"grade": "W", "items": [item], "cost_usd": cost, "model": model, "prompt_version": PROMPT_VERSION}
    valid = {k for k, _ in paragraphs(draft)}
    items = []
    for it in res.data.get("issues") or []:
        if it.get("id") not in GRADE:
            continue
        block = it.get("block") if it.get("block") in valid else None
        items.append({"id": it["id"], "grade": GRADE[it["id"]], "block": block, "sentence": str(it.get("sentence", "")),
                      "reason": f"{it.get('reason', '')} — \"{str(it.get('sentence', ''))[:60]}\""})
    return {"grade": _worst(items), "items": items, "cost_usd": cost, "model": model, "prompt_version": PROMPT_VERSION}
