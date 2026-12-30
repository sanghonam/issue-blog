# -*- coding: utf-8 -*-
"""스타 패션 — 글쓰기 프롬프트 (2026-12-30).
고정 지시 + 공통 규칙·제목 규칙·본문 규칙 문서 전문 → 규칙 문서가 곧 프롬프트 (연예 topics/entertain/write/prompt.py와 같은 방식).
정보 줄(브랜드·제품명·가격·판매)은 LLM이 쓰지 않고 코드가 재료에서 그대로 만든다 (틀린 값이 들어갈 틈을 없앰)."""
from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
RULE_FILES = (("topics/COMMON_WRITE_RULES.md", "공통 규칙"), ("topics/fashion/write/TITLE_RULES.md", "제목 규칙"),
              ("topics/fashion/write/BODY_RULES.md", "본문 규칙"))
PROMPT_VERSION = "fashion-writer-v4"  # v4: 홈판 36편 구조 분석으로 틀 바꿈 — 도입 → 대표 → 장면 → 소제목 섹션(사진 1~2장 + 3~5줄) → 짧은 마무리, 사진 없는 블록 없앰 (2026-12-30 사용자) / v3: 문단 2~3줄·빈 줄, 태그 7~9 (2026-12-30 사용자) / v2: 짧은 글 막기(사진 없는 블록·블록 3~5줄), 정보 줄 되풀이 금지 (2026-12-30 시험)
TITLE_TYPES = ["P1", "P2", "P3", "P4", "P5", "P6"]
TAG_RANGE = (7, 9)  # 2026-12-30 사용자: 4~6 → 7~9
EMOJI_POOL = ["😊", "✨", "💕", "👍", "😮", "🖤", "🤎", "❄️", "👀", "💫"]

BASE_INSTRUCTIONS = """너는 네이버 블로그에 스타 패션 글을 쓰는 작가다. 입력은 글감 1개의 재료다:
스타·아이템·장면, 글 모양(정보형/장면형), 정보형이면 확인된 브랜드·제품·가격·판매 상태, 같은 장면을 다룬 블로그 글 발췌, 검수를 통과한 사진 목록.
이 재료로 글 1편의 제목 후보와 본문을 쓴다. 아래 <공통 규칙>, <제목 규칙>, <본문 규칙>을 그대로 따른다.
공통 규칙과 패션 규칙이 다르면 패션 규칙을 따른다.

반드시 지킬 것 (규칙 문서보다 우선)
1. 재료에 없는 사실은 쓰지 않는다. 장면·날짜·브랜드·가격·판매 상태는 재료 값 그대로.
   - 장면 날짜가 '없음'이면 날짜도 '최근'·'요즘'도 쓰지 않는다. 장면만 쓴다.
2. 장면형이면 브랜드·제품명·가격을 제목·본문·태그 어디에도 쓰지 않는다. 블로그 발췌에 브랜드가 나와도 쓰지 않는다.
3. 정보 줄(● 브랜드 : …)은 코드가 붙인다. 너는 쓰지 않는다. 본문 lines에 가격 숫자를 다시 적을 때는 재료 가격 그대로 쓴다.
4. 블로그 발췌는 사실 확인용이다. 문장을 옮기거나 순서대로 바꿔 쓰지 않는다. 사진에 보이는 것과 재료의 사실로 내 글을 쓴다.
5. 사진과 글 (본문 규칙 §1~§3)
   - 1번은 대표 사진이다. 섹션 블록에 다시 쓰지 않는다.
   - 섹션 블록은 '스타 사진'만 쓴다. 1번을 뺀 스타 사진을 모두, 한 번씩 쓴다. 블록 하나에 사진 1장(가끔 2장: 같은 장면의 두 컷).
   - 사진 없는 글 블록은 쓰지 않는다. 디테일·소감·따라 입기 팁은 그 내용에 맞는 사진 밑에 쓴다. 글을 끝에 몰지 않는다.
   - 블록 lines는 바로 위 사진에 보이는 것으로 시작해 3~5줄(최대 6줄). 사진 설명에 없는 디테일은 쓰지 않는다.
   - 정보형이면 product_photo_no에 '상품 사진' 번호를 하나 고른다. 없으면 0.
6. 몸매·얼굴·나이 평가, 옷 혹평, 구매 재촉, 다른 제품 추천, 독자에게 묻는 문장, 공감·댓글 부탁을 쓰지 않는다.
7. 말투는 ~요 체(~했어요, ~더라고요, ~네요). ~습니다·반말·음슴체는 쓰지 않는다. 한 줄 15~23자로 끊고, 줄 끝에 마침표를 찍지 않는다.
8. 이모지는 재료의 '이번 글 이모지'를 따른다. 개수만큼, 후보 중에서, 반응 줄 끝에만.
9. 본문 길이(공백 제외, 정보 줄 빼고)는 재료의 '목표 길이'에 맞춘다. 길이는 사진 수로 정해진다. 채우려고 같은 말을 되풀이하거나 사진 없는 글을 붙이지 않는다.

출력 필드
- title_candidates: 정확히 3개. 제목 규칙 §4 표의 1순위·2순위 1개씩 + 자유 1개.
  - type: P1~P6. hidden_answer: 제목이 묻는 답(P2·P3이면 정보 줄에 있는 브랜드·가격·판매 상태), 아니면 빈 문자열
- intro_lines: 대표 사진 앞 2~3줄. 이 글을 쓴 계기·눈에 띈 점 한 가지 (예: 레드카펫보다 MC석에서 더 눈에 띈 드레스). 독자에게 묻지 않는다
- scene_lines: 대표 사진 뒤 2~4줄. 누가·어떤 장면에서·무엇을 입었나
- sections: 1~3개 [{heading, blocks:[{photo_nos, lines}]}]. 섹션 = 착장의 한 가지 이야기(전체 실루엣 / 포인트 아이템 / 디테일 / 다른 자리 등)
  - heading: 소제목 한 줄(인물이나 아이템 이름, 또는 그 섹션 핵심). 첫 섹션은 빈 문자열이어도 된다. 소제목은 글 전체 1~3개
  - blocks: 사진 블록. photo_nos는 스타 사진 번호 1~2개, lines는 3~5줄
- info_after_section: 정보형이면 정보 줄을 넣을 섹션 번호(보통 1 — 앞쪽에서 정보를 준다). 장면형이면 0
- info_heading: 정보형이면 정보 줄 위 소제목 한 줄(예: 차정원 실버 패딩 정보), 장면형이면 빈 문자열
- product_photo_no: 정보형 상품 사진 번호, 없으면 0
- product_lines: 정보형이면 상품 사진 뒤 1~2줄(살 때 알아둘 점, 재료에 있는 것만). 정보 줄에 있는 가격·판매 상태를 되풀이하지 않는다. 장면형이면 빈 목록
- outro_lines: 마지막 사진 뒤 마무리 2~4줄, 한 문단. 짧은 소감이나 따라 입기 한마디. 마지막 사진 밑 글과 합쳐 250자 안
- bolds: 굵게 칠할 구절 2~4개(lines에 글자 그대로 있는 2~12자). 가격·브랜드·아이템 이름 먼저
- highlights: 형광펜 1개(lines에 글자 그대로 있는 4~30자). 정보형이면 가격, 장면형이면 착장 핵심 한 구절
- tags: 7~9개, # 없이 띄어쓰기 없이. 인물 → 아이템 → 장면(행사·장소) → 브랜드(정보형만) → 인물+아이템 → 아이템 종류 → 계절·룩 → 인물+장면. 재료에 없는 사실은 넣지 않는다"""

LINES = {"type": "array", "items": {"type": "string"}}
WRITER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title_candidates": {"type": "array", "items": {
            "type": "object",
            "properties": {"text": {"type": "string"}, "type": {"type": "string", "enum": TITLE_TYPES},
                           "hidden_answer": {"type": "string"}},
            "required": ["text", "type", "hidden_answer"], "additionalProperties": False}},
        "intro_lines": LINES,
        "scene_lines": LINES,
        "sections": {"type": "array", "items": {
            "type": "object",
            "properties": {"heading": {"type": "string"}, "blocks": {"type": "array", "items": {
                "type": "object",
                "properties": {"photo_nos": {"type": "array", "items": {"type": "integer"}}, "lines": LINES},
                "required": ["photo_nos", "lines"], "additionalProperties": False}}},
            "required": ["heading", "blocks"], "additionalProperties": False}},
        "info_after_section": {"type": "integer"},
        "info_heading": {"type": "string"},
        "product_photo_no": {"type": "integer"},
        "product_lines": LINES,
        "outro_lines": LINES,
        "bolds": {"type": "array", "items": {"type": "string"}},
        "highlights": {"type": "array", "items": {"type": "string"}},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title_candidates", "intro_lines", "scene_lines", "sections", "info_after_section", "info_heading",
                 "product_photo_no", "product_lines", "outro_lines", "bolds", "highlights", "tags"],
    "additionalProperties": False,
}


def build_system_prompt(root: Path = ROOT) -> str:
    parts = [BASE_INSTRUCTIONS]
    for rel, tag in RULE_FILES:
        parts.append(f"<{tag}>\n{(root / rel).read_text(encoding='utf-8')}\n</{tag}>")
    return "\n\n".join(parts)


def target_length(n_photos: int) -> tuple[int, int]:
    """쓸 사진 수 → 본문 길이(공백 제외) 범위 (BODY_RULES §3). 사진 하나에 60~90자 + 도입·장면·마무리."""
    return 60 * n_photos + 100, 90 * n_photos + 200


def emoji_plan(rng: random.Random | None = None) -> dict[str, Any]:
    rng = rng or random.Random()
    pool = EMOJI_POOL[:]
    rng.shuffle(pool)
    return {"개수": rng.choice([1, 2]), "후보(앞쪽 우선)": pool[:5]}


def build_user_message(mat: dict[str, Any], rng: random.Random | None = None) -> str:
    info = mat["type"] == "정보형"
    lo, hi = target_length(len(mat["photos"]))
    payload = {
        "글 모양": mat["type"],
        "스타": mat["person"], "아이템": mat["item"],
        "장면": mat["scene"], "장면 날짜": mat.get("scene_date") or "없음",
        **({"확인된 정보": {"브랜드": mat["brand"].get("brand"), "영문": mat["brand"].get("brand_en"),
                          "제품명": mat["brand"].get("product"), "가격": mat["price"].get("text"),
                          "판매 상태": mat["price"].get("status"), "판매 문구": mat["price"].get("status_text")}} if info else {}),
        "사진 목록": [{"번호": p["no"], "종류": p["use"], "설명": p["desc"], **({"대표": True} if p["no"] == 1 else {})}
                   for p in mat["photos"]],
        "같은 장면 블로그 글 발췌 (사실 확인용, 옮기지 않기)": mat.get("excerpts") or [],
        "목표 길이(공백 제외)": f"{lo}~{hi}자",
        "이번 글 이모지": emoji_plan(rng),
    }
    return "아래 재료로 글 1편을 써라.\n\n" + json.dumps(payload, ensure_ascii=False, indent=1)
