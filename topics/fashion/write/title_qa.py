# -*- coding: utf-8 -*-
"""패션 제목 읽어 보기 — 한국말로 자연스러운지, 누르고 싶은지 (모델 1회, 후보 3개를 한 번에).

코드 점수(checks.title_score)는 규칙 칸만 센다. 2027-01-01 사용자가 발행·시험 제목에서 짚은 것:
`기은세 버건디 로퍼 겨울 데일리룩에 신은 그 신발 얼마야?`(같은 것을 다시 가리킴, 누구한테 묻는지 모를 반말),
`가인, 조권 아우터.. 가인 재킷`(두 사람 나열), `조권♡재혼여행 간 가족같은브아걸 가인 옷 정보`(꾸밈말을 줄줄이 이음).
사용자: "사람들이 누르고 싶게 만들었는지, 한국말로 자연스러운지 꼭 체크해야 함".
- 자연스럽지 않으면 그 후보는 탈락 (모두 탈락하면 글쓰기가 이유를 받아 다시 쓴다)
- 누르고 싶은 정도 1~5 → 점수에 -4~+4로 더한다 (점수가 같으면 누르고 싶은 쪽)
"""
from __future__ import annotations

from typing import Any, Callable

PROMPT_VERSION = "fashion-title-qa-v9"  # v9: 잘 모르는 브랜드 이름을 훅·답으로 내세우면 click 2 (사용자: 아이반 영이 무슨 뜻이야)
# v8  # v8: 훅이 혼자 뜻을 못 갖거나, 한 번 더 생각해야 알거나, 모르는 물건의 할인을 앞세우면 탈락·감점 (사용자 2027-01-01)
# v7  # v7: `~인 줄 알았는데.. ~가 반전인`처럼 억지 반전은 false (사용자: 후킹은 되는데 어색)
# v6  # v6: 정보형 `{인물}이 {장면}에서 입은 {아이템} 가격은?`은 click 3 (사용자: 너무 정직해서 글 읽는 느낌)
# v5  # v5: 제목만 처음 보는 사람이 앞 훅을 못 알아들으면 탈락 (사용자: `부산에선 한복이었는데..`, `검은 깃털 입고 1년 뒤..` 뭔 말인지)
# v4  # v4: 홈판 기본 꼴(긴 꾸밈말+인물+아이템)은 통과. v3는 홈판 뜬 제목 55개 중 26개를 떨어뜨림
# v3  # v3: 반말 감탄(~네, ~었네)도 탈락 (사용자: 친구한테 얘기하냐)
# v2  # v2: 일반론·교훈 마무리는 2점 이하 (2027-01-01 사용자: 임수향 '검정일 필요는 없네요' 어색, 안 누르고 싶음)
TITLE_QA_MODEL = "claude-opus-5-6"  # 제목은 글 반응에 결정적이라 글쓰기와 같은 모델 (메모리: 결정적이면 Opus)

SYSTEM = """너는 네이버 블로그 홈판에서 연예인 패션 글 제목을 고르는 편집자다. 후보마다 두 가지를 본다.

1. natural: 소리 내 읽었을 때 한국 사람이 실제로 쓰는 자연스러운 한 문장(또는 두 토막)인가.
   false인 예:
   - 같은 것을 다시 가리킴: `기은세 버건디 로퍼 … 신은 그 신발 얼마야?`
   - 반말: 묻는 `~얼마야?`·`~어디 거야?`, 감탄 `~하네`·`~없었네`·`~스며들었네`·`~다니`·`깜놀` (친구한테 하는 말 같다)
   - 사람 여럿을 나열하고 한 사람 얘기만 함: `가인, 조권 아우터.. 가인 재킷`
   - 이름·꾸밈말·명사를 줄줄이 이어 붙임: `조권♡재혼여행 간 가족같은브아걸 가인 옷 정보`
   - 물건이 사람처럼 움직임: `크리스마스 마켓에 간 임수향 핑크 롱코트`
   - 제목만 처음 보는 사람이 앞 훅을 바로 못 알아들음: 다른 행사·지난해 옷·본문에만 있는 사실을 가리킴.
     `부산에선 한복이었는데.. 춘사국제영화제 김혜자 남색 드레스`(부산에서 무슨 일인지 모름), `검은 깃털 입고 1년 뒤.. 수지 베이비 핑크 드레스`(깃털을 입었다는 게 뭔지 모름).
     훅은 제목 안의 그 옷·그 장면에서 보이는 것이어야 한다: `추리닝에 명품백..`, `더로우 감성인데...`, `이렇게 예쁜 게 잠옷이라고?`
   - 훅이 혼자서는 무슨 말인지 모름: `처음 들어보는데.. 김혜수 MAMA 하늘빛 드레스 브랜드는?`(무엇을 처음 듣는지 없음.
     `처음 들어보는데.. 이탈리아 명품 브랜드?`처럼 뒤에 단서가 있어야 말이 된다).
   - 한 번 더 생각해야 알아듣는 생략: `블랙 코트에 빨간색 하나.. 노현정 클러치`(무엇이 빨간지 없어 '아 클러치가 빨갛구나' 하고 되짚는다).
     훅은 한 번에 읽혀야 한다: `블랙 코트에 빨간 클러치 하나로 포인트 준 노현정`.
   - 억지 반전: 놀랄 게 없는데 `~인 줄 알았는데..`를 붙이거나 `소재가 반전인`·`네크라인이 반전인`처럼 '반전'을 말로 적음.
     `후드 집업인 줄 알았는데.. 소재가 반전인 공민정 아이보리 집업`. 잘된 예는 사실을 그대로: `레드카펫에 청바지 입은 장원영`, `코트보다 먼저 보인 안유진 모자`
   - 뜻이 애매하거나 말이 맺어지지 않아 무슨 말인지 모름, 조사·어순이 틀림, 프로그램 이름이 인물 이름과 붙어 헷갈림
   홈판에 실제로 뜬 제목에서 가장 흔한 꼴(59%)은 `{훅 꾸밈말} {인물} {아이템·룩}`이다. 꾸밈말이 길어도 인물+아이템으로 맺으면 자연스럽다:
   `나타나자마자 분위기 장악한 한효주 순백룩`, `더로우 감성인데... 가격은 30만원대인 엄지원 가방`, `여러번의 생일 파티 속 ... 달라진 송혜교 파티룩`, `비율이 사기급인 트레이닝 셋업.. 가격이 반전인 김채원 공항패션`.
   (꾸밈말 안에서 주어가 헷갈리거나 물건이 사람처럼 움직이면 그때만 false.)
   명사로 맺기(기본), `가격은?`, `얼마일까?`, `..`으로 한 박자 쉬기는 자연스러운 말이다. `~네요`·`~어요`도 틀린 말은 아니다.
   문어체·시 같은 말(`비엔나에 스며들었네요`)도 블로그 제목으로는 어색하다.
2. click: 홈판에서 이 제목을 보고 누르고 싶은 정도 1~5.
   5 = 답(가격·브랜드·이유)이 궁금해서 꼭 누름, 4 = 궁금한 게 하나 있음, 3 = 그냥 그럼, 2 = 설명뿐이라 누를 이유가 약함, 1 = 다 말해 버림.
   2 이하 예: `임수향 비엔나 여행룩, 겨울 코트가 꼭 검정일 필요는 없네요`(그 사람 얘기가 아닌 일반론, 핑크 코트라는 핵심이 빠짐), `~레드카펫이 다 환해졌네요`(감상뿐).
   2 예: `처음 들어보는데.. 브랜드가 아이반 영? 김혜수 드레스`(한국 사람 대부분이 모르는 브랜드 이름을 훅·답으로 내세움. 뜻 없는 말로 읽힌다).
   2 예: `30% 할인 중이라는 투어스 경민 블랙 브이넥 니트 어느 브랜드일까?`(무슨 옷인지 궁금하기 전에 할인부터 말함. 할인·판매 정보는 그 옷이 궁금해진 뒤에야 끌린다).
   3 예: `정소민이 연말 인사 사진에서 입은 블랙 레더 패딩 가격은?`처럼 장면 설명 + `가격은?`·`브랜드는?`뿐인 제목. 정직해서 글 읽는 느낌이고 훅이 없다.
   반응이 좋았던 제목은 "이 옷 어디 거지, 얼마지?"를 대신 물어 주거나, 놀람·반전 한마디가 있었다.

각 후보: i(번호), natural, awkward(어색한 곳과 이유 짧게, 자연스러우면 빈 문자열), click, click_why(한 줄)."""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"reviews": {"type": "array", "items": {"type": "object", "properties": {
        "i": {"type": "integer"}, "natural": {"type": "boolean"}, "awkward": {"type": "string"},
        "click": {"type": "integer"}, "click_why": {"type": "string"}},
        "required": ["i", "natural", "awkward", "click", "click_why"], "additionalProperties": False}}},
    "required": ["reviews"],
    "additionalProperties": False,
}


def click_points(click: int) -> int:
    """누르고 싶은 정도 1~5 → -4~+4. 2027-01-01 ±2 → ±4: 인물 맨 앞(+2)에 밀려 누르고 싶은 정도 3인 후보가 4인 후보를 이겼다."""
    return max(-4, min(4, 2 * (int(click) - 3)))


def review(rows: list[dict[str, Any]], mat: dict[str, Any], llm: Callable[..., Any],
           model: str = TITLE_QA_MODEL) -> dict[str, Any]:
    """코드 검사를 통과한 후보(rows 중 fail 없는 것)만 읽힌다. rows를 고쳐 쓴다:
    어색하면 fail에 이유를 넣고, 아니면 score에 '누르고 싶음'을 더한다."""
    todo = [r for r in rows if not r["fail"]]
    if not todo:
        return {"ok": True, "cost_usd": 0.0, "model": model, "prompt_version": PROMPT_VERSION, "reviews": []}
    user = (f"글감: {mat.get('person')} · {mat.get('item')} · 장면 {mat.get('scene')}\n\n후보:\n"
            + "\n".join(f"{i}. {r['text']}" for i, r in enumerate(todo, 1)))
    res = llm(system=SYSTEM, user=user, schema=SCHEMA, model=model, effort="low", timeout=300)
    cost = getattr(res, "cost_usd", 0.0) or 0.0
    if not res.ok or not isinstance(res.data, dict):  # 읽기에 실패하면 코드 점수대로 고른다 (발행을 막지 않음)
        return {"ok": False, "cost_usd": cost, "model": model, "prompt_version": PROMPT_VERSION,
                "error": getattr(res, "error", ""), "reviews": []}
    revs = {v.get("i"): v for v in res.data.get("reviews") or []}
    for i, r in enumerate(todo, 1):
        v = revs.get(i)
        if not v:
            continue
        r["read"] = {"natural": bool(v.get("natural")), "awkward": v.get("awkward", ""),
                     "click": v.get("click"), "click_why": v.get("click_why", "")}
        if not v.get("natural"):
            r["fail"] = [f"어색한 한국말: {v.get('awkward') or '읽기 어색함'}"]
            r["score"], r["total"] = {}, 0
        else:
            r["score"]["누르고 싶음"] = click_points(v.get("click") or 3)
            r["total"] = sum(r["score"].values())
    return {"ok": True, "cost_usd": cost, "model": model, "prompt_version": PROMPT_VERSION, "reviews": list(revs.values())}
