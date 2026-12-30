# -*- coding: utf-8 -*-
"""Stage 06 — 사진 계획: 이슈 종류 → 필요한 장면 → 장면별 검색어 (Haiku 1회, 2026-12-29 사용자 결정).

설계: docs/DESIGN.md Stage 6 "검색어 — 사진 계획".
기존 search.issue_queries는 '{주인공} {프로그램}' + 문장 조각이라 검색어가 어색하고 프로그램 없는 이슈를 다루지 못했다.
모델이 실패하면 None을 돌려주고, 부르는 쪽(extract)이 기존 방식으로 돌아간다.
"""
from __future__ import annotations

import re
from typing import Any, Callable

PROMPT_VERSION = "query-plan-v3"  # v2: 포스터·프로필 검색어 금지 / v3: 이슈 자체를 찾는 검색어(issue)
MAX_ISSUE_Q = 2      # 이슈 자체 검색어 수 (1회차 맨 앞)
KINDS = ["방송발언", "행사", "SNS근황", "논란", "열애결혼", "작품공개", "컴백음원", "사건사고", "기타"]
SOURCES = ["방송캡처", "행사현장", "본인SNS", "공식스틸", "최근공식석상"]
MAX_LEN = 30        # 검색어 최대 글자 수 (긴 작품 이름이 붙는 것 막기)
MAX_SCENE_Q = 9     # 1회차 검색어 수 (브라우저 3탭 × 3)
MAX_BROAD_Q = 4
SITES = ("youtube.com", "instagram.com")

SYSTEM = """너는 연예 뉴스 블로그의 사진 담당이다. 이슈 하나를 읽고, 블로그 글에 넣을 사진을 구글 이미지 검색으로 찾을 계획을 세운다.

1. kind: 이슈 종류 하나 — 방송발언(예능·토크 발언), 행사(시사회·시상식·제작발표회·공항), SNS근황, 논란(폭로·갈등), 열애결혼(열애·결혼·출산·이혼), 작품공개(드라마·영화 공개·캐스팅), 컴백음원, 사건사고(사고·건강·법적 문제), 기타
2. scenes: 글에 넣을 사진 장면 2~4개. 실제로 사진이 있을 만한 장면만.
   - desc: 사진에 보여야 할 것 (누가, 어디서, 무엇을). 예: "VIP 시사회장에 온 송혜교"
   - source: 그 장면 사진이 있을 곳 — 방송캡처, 행사현장, 본인SNS, 공식스틸, 최근공식석상
     · 사건사고·논란은 사고 현장·논란 이미지 대신 최근공식석상이나 방송캡처
   - queries: 그 장면을 찾는 검색어 2~3개
3. issue: **이 이슈 자체**를 보도한 기사 사진을 찾는 검색어 2개. 인물 + 이 일을 가리키는 핵심어 1~3개
   (기사 제목에 실제로 쓰인 말. 예: "박나래 무혐의", "박나래 매니저 갑질 무혐의", "박병은 결혼", "문근영 신인상")
   - 여기서는 사건·논란을 가리키는 단어를 써도 된다 (그 일을 보도한 기사 사진을 찾는 것이므로)
4. broad: 사진이 모자랄 때 쓸 넓은 검색어 2~4개 (인물 + 이슈 핵심어 1개 정도)

검색어 규칙
- 사람이 실제로 검색창에 칠 말. 명사 키워드만, 2~5단어. 문장 조각·조사·어미 금지 ("재반격하", "부부 보낸" 같은 말 금지)
- 인물 이름을 넣는다. 방송 출연자 별칭(옥순·영호)은 프로그램·기수를 함께 ("나는솔로 31기 옥순")
- 작품 이름이 길면 줄이거나 핵심 부분만 ("실연당한 사람들을 위한 일곱 시 조찬 모임" → "일곱 시 조찬 모임")
- 장면마다 출처에 맞는 말: 방송캡처 → 프로그램명·회차·"방송", 행사현장 → 행사명·"포토월"·"현장", 본인SNS → "인스타그램"
- 유튜브 검색 1개 이상, 인스타 검색 1개 이상을 넣는다: "site:youtube.com {인물} {핵심어}", "site:instagram.com {인물} {핵심어}"
- "포스터"·"프로필"·"화보 모음" 같은 말은 넣지 않는다 (포스터는 검수에서 탈락)
- scenes·broad 검색어에는 폭로·결별·논란 같은 자극적인 단어를 넣지 않는다 (카드뉴스·썸네일 문구 이미지만 걸림). issue 검색어만 예외
- 기사에 없는 사실을 지어내지 않는다"""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": KINDS},
        "scenes": {"type": "array", "items": {
            "type": "object",
            "properties": {"desc": {"type": "string"}, "source": {"type": "string", "enum": SOURCES},
                           "queries": {"type": "array", "items": {"type": "string"}}},
            "required": ["desc", "source", "queries"], "additionalProperties": False}},
        "issue": {"type": "array", "items": {"type": "string"}},
        "broad": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["kind", "scenes", "issue", "broad"],
    "additionalProperties": False,
}


def build_user(issue: dict[str, Any]) -> str:
    lines = [f"제목: {issue.get('title') or ''}", f"요약: {issue.get('summary') or ''}"]
    if issue.get("key_points"):
        lines.append("핵심 포인트: " + " / ".join(issue["key_points"]))
    lines.append("주인공: " + ", ".join(issue.get("headline_people") or issue.get("people") or []))
    if issue.get("people"):
        lines.append("등장 인물: " + ", ".join(issue["people"]))
    if issue.get("works"):
        lines.append("관련 작품·프로그램: " + ", ".join(issue["works"]))
    return "\n".join(lines)


def clean_query(q: str) -> str:
    q = re.sub(r"[\"'‘’“”]", " ", q or "")
    q = re.sub(r"\s+", " ", q).strip()
    if len(q) > MAX_LEN:  # 단어 단위로 자른다
        words, out = q.split(), []
        for w in words:
            if len(" ".join([*out, w])) > MAX_LEN:
                break
            out.append(w)
        q = " ".join(out)
    return q


def normalize(data: Any, issue: dict[str, Any]) -> dict[str, Any] | None:
    """모델 답을 검색 목록으로 정리. 쓸 만한 검색어가 없으면 None."""
    if not isinstance(data, dict) or not isinstance(data.get("scenes"), list):
        return None
    seen: set[str] = set()

    def take(q: str) -> str | None:
        q = clean_query(q)
        key = re.sub(r"\s+", "", q).lower()
        if len(q) < 2 or key in seen:
            return None
        seen.add(key)
        return q

    # 이슈 자체 검색어를 맨 앞에 (2026-12-30: 박나래 무혐의 편이 "박나래 공식석상" 같은 말만 찾아 통과 2장.
    # 사용자가 구글에서 그 이슈를 직접 찾으니 보도 사진이 수십 장 — "이렇게 사진이많은데 어떻게 2개만 된건지")
    issue_q: list[dict[str, Any]] = []
    for q in (data.get("issue") or [])[:MAX_ISSUE_Q]:
        q = take(q) if isinstance(q, str) else None
        if q:
            issue_q.append({"slot": "issue", "q": q, "note": f"이번 이슈를 보도한 기사 사진: {issue.get('title') or ''}",
                            "source": "이슈기사"})
    scene_q: list[dict[str, Any]] = []
    for k, sc in enumerate(data["scenes"], start=1):
        if not isinstance(sc, dict):
            continue
        for q in sc.get("queries") or []:
            q = take(q) if isinstance(q, str) else None
            if q:
                scene_q.append({"slot": f"s{k}", "q": q, "note": sc.get("desc") or "", "source": sc.get("source")})
    if not scene_q:
        return None
    # 유튜브·인스타 검색이 빠졌으면 첫 장면 검색어로 채운다 (사용자 결정: 둘 다 항상)
    plain = next((x for x in scene_q if not x["q"].startswith("site:")), scene_q[0])
    for site in SITES:
        if not any(x["q"].startswith(f"site:{site}") for x in scene_q):
            q = take(f"site:{site} {plain['q']}")
            if q:
                scene_q.append(dict(plain, slot=f"site:{site}", q=q))
    # 장면이 고루 들어가도록 장면별로 번갈아 고른 뒤 자른다 (site 검색은 남김)
    sites = [x for x in scene_q if x["q"].startswith("site:")]
    rest = [x for x in scene_q if not x["q"].startswith("site:")]
    by_slot: dict[str, list[dict[str, Any]]] = {}
    for x in rest:
        by_slot.setdefault(x["slot"], []).append(x)
    mixed: list[dict[str, Any]] = []
    while any(by_slot.values()):
        for v in by_slot.values():
            if v:
                mixed.append(v.pop(0))
    keep_rest = max(0, MAX_SCENE_Q - min(len(sites), 4) - len(issue_q))
    scene_q = issue_q + mixed[:keep_rest] + sites[:4]
    person = (issue.get("headline_people") or issue.get("people") or [""])[0]
    broad = []
    for q in data.get("broad") or []:
        q = take(q) if isinstance(q, str) else None
        if q:
            broad.append({"slot": "broad", "q": q, "note": f"{person}이(가) 잘 보이는 최근 사진"})
    return {"version": PROMPT_VERSION, "kind": data.get("kind"),
            "scenes": [{"desc": s.get("desc"), "source": s.get("source")} for s in data["scenes"] if isinstance(s, dict)],
            "scene_queries": scene_q, "broad_queries": broad[:MAX_BROAD_Q]}


def plan_queries(issue: dict[str, Any], call_fn: Callable[..., Any], model: str) -> tuple[dict[str, Any] | None, float]:
    res = call_fn(system=SYSTEM, user=build_user(issue), schema=SCHEMA, model=model, effort="low")
    cost = getattr(res, "cost_usd", 0.0) or 0.0
    if not getattr(res, "ok", False):
        return None, cost
    return normalize(res.data, issue), cost


def stage_queries(plan: dict[str, Any], stage: int) -> list[dict[str, Any]]:
    """extract의 검색어 단계(1·2·3)에 맞춘 목록: 1 = 장면 검색어, 2 = 없음(1회차에 함께 돈다), 3 = 넓은 검색어."""
    if stage == 1:
        return [dict(q) for q in plan["scene_queries"]]
    if stage == 3:
        return [dict(q) for q in plan["broad_queries"]]
    return []
