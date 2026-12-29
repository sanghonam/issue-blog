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

PROMPT_VERSION = "body-qa-v1"
IDS = ["B-14", "B-15", "B-16", "B-6b", "B-6c"]
GRADE = {"B-14": "F", "B-15": "F", "B-16": "F", "B-6b": "W", "B-6c": "W"}

SYSTEM = """너는 연예 블로그 글 검수자다. 원문 발췌와 블로그 초안(문단마다 [block 번호])을 받는다.
아래 다섯 가지 문제만 찾는다. 문제가 없으면 빈 목록을 낸다. 사소한 말투·취향은 지적하지 않는다.
- B-14 없는 사실: 초안의 사실(날짜·숫자·방송사·누가 무엇을 했는지)이 원문 발췌에 없거나 다르다. 감상·공감 문장은 사실이 아니므로 제외
- B-15 한쪽 주장: 한쪽의 주장을 '~라고 주장했습니다/밝혔습니다' 없이 사실처럼 썼다
- B-16 판단·추측: 인물을 비난하거나, 원문에 없는 추측을 하거나, 인물의 속마음을 단정·짐작했다(예: "그런 마음이었나 봅니다", "속상했을 겁니다")
- B-6b 공감 문단 문제: 글쓴이가 실제로 겪은 것처럼 지어낸 구체적 경험("저도 작년에~"), 원문에 없는 지난 시즌·다른 작품 이야기, 독자에게 묻는 문장
  (누구나 겪을 법한 일반적인 공감 "강아지 키우는 집이라면 ~ 있을 텐데요"는 문제 아님)
- B-6c 가독성: 한 문단에 서로 다른 내용이 여러 개 섞였거나, 어려운 기사체·한자어가 많아 읽기 어렵다
각 문제마다 id, block 번호, 문제 문장(초안 그대로 짧게), reason(한 줄)을 쓴다."""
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
    body = "\n\n".join(f"[block {k}]\n" + "\n".join(b.get("lines") or []) for k, b in paragraphs(draft))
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
        items.append({"id": it["id"], "grade": GRADE[it["id"]], "block": block,
                      "reason": f"{it.get('reason', '')} — \"{str(it.get('sentence', ''))[:60]}\""})
    return {"grade": _worst(items), "items": items, "cost_usd": cost, "model": model, "prompt_version": PROMPT_VERSION}
