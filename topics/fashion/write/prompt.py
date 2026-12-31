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
PROMPT_VERSION = "fashion-writer-v7"  # v7: 보탬 사진 섹션(같은 스타가 다른 자리에서 입은 같은 종류의 옷 2~3장, extra_heading·extra_blocks), 사진 배경 글자 읽지 않기 (2026-12-31 사용자) / v6: 문단은 끝난 문장으로 맺기 — 이음말(~고·~는데)·명사 조각으로 문단을 끝내지 않음, 맺음은 여러 가지를 섞음. ~요 줄 20~25%·명사 끝 25% 비율 맞추기는 없앰 (2026-12-31 사용자 "고·차이 이런 식으로 끝내니까 읽다 끊기는 느낌") / v5: 홈판 36편 말투·꾸밈·목소리 분석(docs/research/FASHION_STYLE_ANALYSIS.md)으로 다시 잡음 — 문단 끝 섞기(~요 55%·명사 25%·~습니다 11%), 사진 밑 4~6줄, 블록마다 글쓴이 의견·감정 한마디, 가벼운 말 걸기 허용, ~요 줄 20~25%(2026-12-30 사용자 "이것도 다 요 짜로 끝나는데?"), 도입 첫 문장에 스타 이름·장면(사용자 "시작이 뜬금없는데"), 문단 4줄 넘으면 빈 줄로 나눔·뜻 덩어리로 줄 끊기(사용자 "가독성", "띄워쓰기도 적절히"), 형광펜은 옷 제품 1곳(정보형은 코드가 제품명에, 사용자 "옷 제품에 형광펜 하나는"), 굵게 2~3곳, 이모지 0~2 (2026-12-30 사용자 "조사한거 기반으로 규칙 다시 잡어봐") / v4: 홈판 36편 구조 분석으로 틀 바꿈 — 도입 → 대표 → 장면 → 소제목 섹션(사진 1~2장 + 3~5줄) → 짧은 마무리, 사진 없는 블록 없앰 (2026-12-30 사용자) / v3: 문단 2~3줄·빈 줄, 태그 7~9 (2026-12-30 사용자) / v2: 짧은 글 막기(사진 없는 블록·블록 3~5줄), 정보 줄 되풀이 금지 (2026-12-30 시험)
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
   - 블록 lines는 바로 위 사진에 보이는 것으로 시작해 5~7줄(최대 8줄, 문단 2개). 사진 설명에 없는 디테일은 쓰지 않는다.
   - 사진 배경에 찍힌 글자·로고·간판·워터마크는 읽어서 옮기지 않는다. 잘리거나 가려진 글자("'026' 글자가 걸린 포토월")는 더욱 쓰지 않는다. 행사·장소는 재료의 장면 이름으로만 말한다 (2026-12-31 사용자 "읽지도 못할 거면 이런 건 읽지 마"). 사진을 구별해 말할 때는 구도·자세·옷으로 말한다("전신 컷", "손을 흔드는 컷").
   - 사진 5장 이상이면 소제목 섹션을 2~3개로 나눈다.
   - 종류가 '보탬 사진'인 사진은 이번 착장이 아니다. 같은 스타가 다른 자리(재료의 '행사')에서 입은 다른 옷이다. sections에는 쓰지 않고 extra_blocks에만 쓴다.
     이번 옷인 것처럼 쓰지 않는다. 어느 자리였는지를 재료의 '행사' 글자 그대로 밝히고("2025 MBC 방송연예대상에서는"), 이번 옷과 견주는 한마디를 붙인다. 보탬 사진이 없으면 extra_heading은 빈 문자열, extra_blocks는 빈 목록.
   - 정보형이면 product_photo_no에 '상품 사진' 번호를 하나 고른다. 없으면 0.
6. 글쓴이 목소리 (본문 규칙 §4-1). 홈판 글은 문단 64%에 글쓴이 의견·감정이 있다. 사진 설명만 늘어놓지 않는다.
   - 블록마다 의견·감정 한마디를 넣는다. 예: "니트가 길게 나오는 게 예쁘더라고요", "이렇게 잘 어울릴 줄이야", "이 조합이 제일 눈에 들어왔어요"
   - intro 첫 문장에 스타 이름과 어디서 봤는지(장면)를 넣고, 거기에 계기를 붙인다. 이름 없이 "노란 체크가 먼저 눈에 들어오더라고요"로 시작하면 뜬금없다 (2026-12-30 사용자 "시작이 뜬금없는데").
     예: "수지가 전시회에 다녀온 / 사진 속 복슬복슬한 퍼자켓 / 어디 제품인지 궁금해서 찾아봤어요", "부산 바닷가 여행 사진 속 / 차정원 실버 패딩이 / 유독 눈에 들어오더라고요", "김고은 뉴욕 사진 보셨나요?"
   - 바람·취향은 써도 된다("저도 따라 입어 보고 싶더라고요", "제 취향은 블랙 쪽"). 실제로 겪은 일처럼 지어낸 구체적 경험("어제 매장에서 입어 봤는데")은 쓰지 않는다.
   - 정보형이면 가격에 대한 반응을 본문에서 한 번 쓴다. 숫자는 재료 그대로. 예: "후드집업 하나가 560만 원이라니"
   - 독자에게 가볍게 말 거는 문장은 글 전체 1~2번까지 된다. 예: "명품인 줄 알았죠?", "검정 패딩만 있다면 이런 색도 좋겠죠", "~해 보셔도 좋아요". 공감·댓글·구독·이웃 부탁은 쓰지 않는다.
   - 몸매·얼굴·나이 평가, 옷 혹평, 구매 재촉, 다른 제품 추천은 쓰지 않는다.
7. 말투 (본문 규칙 §4): 소리 내어 읽었을 때 자연스러운 한국말로 쓴다. 문단은 반드시 끝난 문장으로 맺는다.
   - 한 문장을 2~4줄에 걸쳐 쓴다. 중간 줄은 이음말(~는데, ~고, ~라서, ~지만)로 다음 줄에 잇고, 문단의 마지막 줄에서 문장을 맺는다.
   - 문단의 마지막 줄을 "~고", "~는데", "~라서", "~까지"로 끝내지 않는다. 읽다가 끊긴다 (2026-12-31 사용자 "읽다 끊기는 느낌"). 나쁜 예: "빛 받는 쪽이 더 환하게 빛나고", "스트래플리스 라인도 그대로인데"
   - 문단 끝에 명사 조각을 덧붙이지 않는다. 나쁜 예: "광택 있는 소재라 가능한 차이", "컷마다 표정만 바뀌는 재미까지", "분위기가 살아난 한 끗". 문장으로 풀어 쓴다: "광택 있는 소재라 이런 차이가 나더라고요"
   - 명사로 끝내는 문단은 글 전체에서 2개까지. 제품·아이템 이름을 짚을 때만 쓴다. 예: "어깨를 시원하게 드러낸 / 스트래플리스 블랙 롱드레스"
   - 문단 끝은 여러 맺음을 섞는다: ~어요·~더라고요·~네요·~죠·~거든요·~는데요, 사실은 가끔 ~습니다("미우미우 제품이라고 합니다", 문단 끝의 15%까지), 가끔 감탄·물음("이렇게 잘 어울릴 줄이야", "매번 화보로 만들어 버리는 윈터!", "명품인 줄 알았죠?"). 같은 맺음을 세 문단 잇달아 쓰지 않고, 한 가지가 절반을 넘지 않게 한다.
   - 줄마다 "~요"로 끝내지 않는다. 문단 하나에 문장은 보통 1개, 많아야 2개다. 그래야 "다 ~요로 끝난다"고 읽히지 않는다 (2026-12-30 사용자).
   - 반말·음슴체는 쓰지 않는다.
   - 한 줄 15~23자로 끊고, 줄 끝에 마침표를 찍지 않는다.
   - 줄은 뜻 덩어리로 끊는다. 꾸미는 말과 꾸밈 받는 말("로고가 / 새겨진 배경"), 조사와 그 앞 말을 다른 줄로 떼지 않는다. 소리 내어 읽었을 때 쉬는 자리에서 끊는다.
10. 가독성 — 문단과 빈 줄 (본문 규칙 §3)
   - 문단은 2~4줄. 4줄을 넘으면 빈 줄("")로 나눈다. 사진 밑 5~7줄 블록은 보통 [보이는 것 3~4줄] 빈 줄 [의견·감정 2~3줄] 두 문단이다.
   - 빈 줄은 이야기가 바뀌는 자리에 둔다. 문장마다 빈 줄을 넣지 않는다(1줄짜리 문단은 감탄 한마디일 때만).
   - intro·scene·outro는 2~4줄이면 한 문단, 더 길면 나눈다.
8. 이모지는 재료의 '이번 글 이모지'를 따른다. 개수만큼(0이면 쓰지 않는다), 후보 중에서, 반응 줄 끝에만.
9. 본문 길이(공백 제외, 정보 줄 빼고)는 재료의 '목표 길이'에 맞춘다. 길이는 사진 수로 정해진다. 채우려고 같은 말을 되풀이하거나 사진 없는 글을 붙이지 않는다.

출력 필드
- title_candidates: 정확히 3개. 제목 규칙 §4 표의 1순위·2순위 1개씩 + 자유 1개.
  - type: P1~P6. hidden_answer: 제목이 묻는 답(P2·P3이면 정보 줄에 있는 브랜드·가격·판매 상태), 아니면 빈 문자열
- intro_lines: 대표 사진 앞 2~4줄. [스타 이름 + 장면 + 아이템] + 이 글을 쓴 계기·눈에 띈 점. 첫 줄이나 둘째 줄에 스타 이름이 나와야 한다. 인사·블로그 소개로 시작하지 않는다
- scene_lines: 대표 사진 뒤 2~4줄. intro에서 말한 것을 되풀이하지 않고, 날짜·함께한 사람·같이 입은 아이템처럼 장면을 더 자세히
- sections: 1~3개 [{heading, blocks:[{photo_nos, lines}]}]. 섹션 = 착장의 한 가지 이야기(전체 실루엣 / 포인트 아이템 / 디테일 / 다른 자리 등)
  - heading: 소제목 한 줄(인물이나 아이템 이름, 또는 그 섹션 핵심). 첫 섹션은 빈 문자열이어도 된다. 소제목은 글 전체 1~3개
  - blocks: 사진 블록. photo_nos는 스타 사진 번호 1~2개, lines는 5~7줄
- info_after_section: 정보형이면 정보 줄을 넣을 섹션 번호(보통 1 — 앞쪽에서 정보를 준다). 장면형이면 0
- info_heading: 정보형이면 정보 줄 위 소제목 한 줄(예: 차정원 실버 패딩 정보), 장면형이면 빈 문자열
- product_photo_no: 정보형 상품 사진 번호, 없으면 0
- product_lines: 정보형이면 상품 사진 뒤 1~2줄(살 때 알아둘 점, 재료에 있는 것만). 정보 줄에 있는 가격·판매 상태를 되풀이하지 않는다. 장면형이면 빈 목록
- extra_heading: 보탬 사진이 있으면 그 섹션 소제목 한 줄. 본문 주제와 이어지게 (예: "지난 시상식에서는 이런 드레스"). 없으면 빈 문자열
- extra_blocks: 보탬 사진 블록 [{photo_nos, lines}]. 사진 1장에 lines 2~4줄(한 문단). 첫 줄에 어느 자리였는지(재료의 '행사' 그대로)를 쓴다. 보탬 사진을 모두 한 번씩 쓴다
- outro_lines: 마지막 사진 뒤 마무리 2~4줄, 한 문단. 짧은 소감이나 따라 입기 한마디. 마지막 사진 밑 글과 합쳐 250자 안
- bolds: 굵게 칠할 구절 2~3개(lines에 글자 그대로 있는 것). 정보형은 제품명 또는 가격 1개 + 핵심 문장 1개, 장면형은 아이템 이름 1개 + 핵심 문장 1개. 핵심 문장은 착장 포인트를 한 줄로 말한 것(그 줄 전체, 25자 안)
- highlights: 형광펜 1개 = 옷 제품. 정보형이면 빈 목록이어도 된다(코드가 정보 줄의 제품명에 칠한다). 장면형이면 구체적인 아이템 이름이 lines에 있을 때만 1개(두 단어 이상, 글자 그대로, 예: "스트래플리스 블랙 롱드레스"). "드레스"·"패딩"처럼 한 단어뿐이면 빈 목록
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
        "extra_heading": {"type": "string"},
        "extra_blocks": {"type": "array", "items": {
            "type": "object",
            "properties": {"photo_nos": {"type": "array", "items": {"type": "integer"}}, "lines": LINES},
            "required": ["photo_nos", "lines"], "additionalProperties": False}},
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
                 "product_photo_no", "product_lines", "extra_heading", "extra_blocks", "outro_lines", "bolds", "highlights", "tags"],
    "additionalProperties": False,
}


def build_system_prompt(root: Path = ROOT) -> str:
    parts = [BASE_INSTRUCTIONS]
    for rel, tag in RULE_FILES:
        parts.append(f"<{tag}>\n{(root / rel).read_text(encoding='utf-8')}\n</{tag}>")
    return "\n\n".join(parts)


def target_length(n_photos: int) -> tuple[int, int]:
    """쓸 사진 수 → 본문 길이(공백 제외) 범위 (BODY_RULES §3). 사진 하나에 90~130자 + 도입·장면·마무리.
    2026-12-31 사용자 "사진 사이 글 조금 더": 75~110 → 90~130."""
    return 90 * n_photos + 100, 130 * n_photos + 200


def emoji_plan(rng: random.Random | None = None) -> dict[str, Any]:
    rng = rng or random.Random()
    pool = EMOJI_POOL[:]
    rng.shuffle(pool)
    return {"개수": rng.choice([0, 0, 1, 2]), "후보(앞쪽 우선)": pool[:5]}  # 홈판 패션 글 11/36편만 이모지 (2026-12-30)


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
        "사진 목록": [{"번호": p["no"], "종류": p["use"], "설명": p["desc"], **({"대표": True} if p["no"] == 1 else {}),
                    **({"행사": p.get("event"), "옷": p.get("outfit")} if p["use"] == "보탬 사진" else {})}
                   for p in mat["photos"]],
        "같은 장면 블로그 글 발췌 (사실 확인용, 옮기지 않기)": mat.get("excerpts") or [],
        "목표 길이(공백 제외)": f"{lo}~{hi}자",
        "이번 글 이모지": emoji_plan(rng),
    }
    return "아래 재료로 글 1편을 써라.\n\n" + json.dumps(payload, ensure_ascii=False, indent=1)
