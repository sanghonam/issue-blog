# -*- coding: utf-8 -*-
"""Stage 05 writer — 재료(material) 1개 → 포스트 초안 1편 (③ Writer, claude -p 1회).

설계: docs/DESIGN.md §5 Stage 5 · 제목 docs/TITLE_RULES.md · 본문 docs/BODY_RULES.md

- 시스템 프롬프트: 고정 지시 + TITLE_RULES.md·BODY_RULES.md 전문 (파일에서 읽음 → 규칙 문서가 곧 프롬프트)
- user 메시지: 재료 JSON (이슈 정보·원문 발췌·따옴표 발언·key_facts) + 확보한 사진 목록(Stage 6, 2026-12-29 이미지 먼저)
  → Writer는 블록마다 사진 번호를 고르고 그 사진에 맞는 문단을 쓴다. 1번 = 대표 사진(고정)
- LLM 출력(스키마 강제) → 코드가 블록 순서대로 조립 → 미리보기 .md 렌더
"""
from __future__ import annotations

import json
import os
import random
import re
from pathlib import Path
from typing import Any, Callable

HIGHLIGHT_MAX, BOLD_MAX = 2, 4  # 형광펜 1~2·굵게 2~4 (2026-12-30 홈판 분석: 다른 연예 글은 굵게가 가장 흔함)
TAG_MAX = 10  # 목표 8~10개(검사는 6~10개 허용, checks.py B-10) (2026-12-30 홈판 분석: 연예 글 태그 중앙값 10개)
PROMPT_VERSION = "writer-v17"  # v17: 형광펜 두 줄 걸침 허용(2026-12-30) / v16: 스티커 뺌·본문에 별표 금지(2026-12-30) / v15: 제목 이름 앞쪽·모양 섞기·근황형(2026-12-30 홈판 분석) / v14: 소제목에 인물·프로그램 이름(2026-12-30 홈판 분석) / v13: 굵게 2~4·형광펜 1~2(2026-12-30 홈판 분석) / v12: 태그 8~10개(2026-12-30 홈판 분석) / v11: 이모지 자리·후보 글마다 무작위(2026-12-30) / v7: 사진 용도(이번 장면·인물 사진) / v8: 분위기 반대 사진 피하기 / v9: 소제목·형광펜 구절
MAX_BODY_PHOTOS = 9  # 사진 목표 10장 = 대표 1 + 본문 9 (BODY_RULES §4)
ROOT = Path(__file__).resolve().parents[2]
RULE_FILES = ("docs/TITLE_RULES.md", "docs/BODY_RULES.md")
TITLE_TYPES = ["T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8"]

BASE_INSTRUCTIONS = """너는 네이버 연예 블로그 글을 쓰는 작가다. 입력은 이슈 1개의 재료(이슈 정보, 원문 발췌, 원문의 따옴표 발언, 핵심 사실)다.
이 재료로 블로그 포스트 1편의 제목 후보와 본문을 쓴다. 아래 <제목 규칙>과 <본문 규칙> 문서를 그대로 따른다.

반드시 지킬 것 (규칙 문서보다 우선)
1. 재료에 없는 사실은 쓰지 않는다. 날짜·방송사·프로그램·숫자는 원문 발췌에 있는 그대로 쓴다.
2. 큰따옴표 안 발언은 재료의 '따옴표 발언' 또는 원문 발췌에 있는 문장만 쓴다. 바꾸거나 지어내지 않는다. 줄이 길면 여러 줄로 나눠도 된다.
3. 원문 문장을 순서대로 바꿔 쓰지 않는다. 사실을 장면 순서로 다시 구성해 내 글로 쓴다.
4. 한쪽 주장은 "~라고 주장했습니다" / "~라고 밝혔습니다"로 쓰고, 누가 옳은지 판단하지 않는다.
5. 인물을 비난하거나 추측하지 않는다. 1인칭 한마디는 글쓴이의 가벼운 반응만 쓴다(글 전체 2~4번).
   - 공감 문단은 글 길이에 맞춰: 본문 약 400자당 1개(짧은 글 0~1개, 긴 글 2~3개), 연달아 두지 않는다. 이슈 사실과 직접 이어지는 감정이나 누구나 겪을 법한 비슷한 경험 2~3줄을 한 전개 블록 끝에 붙인다
     (예: 반려견 싸움 → "강아지 여러 마리 키우는 집이라면 / 싸움 말리다 아찔했던 순간이 / 한 번쯤은 있을 텐데요")
   - 글쓴이가 직접 겪은 일처럼 지어낸 구체적 경험, 재료에 없는 지난 시즌·다른 작품 이야기, 독자에게 묻는 문장은 쓰지 않는다
   - tone이 heavy이거나 이어질 일상 경험이 없으면 넣지 않는다. 모든 블록에 감정을 넣지 않는다
6. 사진: 재료에 '사진 목록'이 있으면 각 전개 블록에 photo_no(사진 번호)를 하나 고르고, 그 사진에 보이는 장면에 맞는 문단을 쓴다.
   - 사진이 문단 내용과 꼭 같은 장면이 아니어도 글 흐름을 방해하지 않으면 써도 된다. 분위기가 반대인 사진만 피한다
     (예: 눈물 고백 문단 옆 활짝 웃는 화보). 그런 자리에는 다른 사진을 고르거나 photo_no 0(글만)으로 둔다
   - 1번은 대표 사진이라 전개 블록에 쓰지 않는다. 같은 번호를 두 번 쓰지 않는다
   - 용도가 '인물 사진(이번 장면 아님)'이면 인물 소개·근황·마무리 문단에 쓰고, 그 사진이 이번 장면인 것처럼 쓰지 않는다
   - 설명이 비슷한 사진(같은 장면)은 연달아 쓰지 말고, 둘 중 하나만 쓰거나 떨어뜨려 쓴다
   - 전개 블록 수 = 쓸 사진 수(최대 9). 사진이 모자라면 photo_no 0인 블록(사진 없이 글만)을 1~2개 더해도 된다
   - image_note에는 고른 사진을 한 줄로 적는다. 사진 목록이 없으면 photo_no 0, image_note에 필요한 장면 설명
7. 인사말, 블로그 소개, 공감·댓글·구독 부탁을 쓰지 않는다. 출처 줄은 코드가 붙이므로 쓰지 않는다.
8. 제목은 이 이슈를 모르는 사람이 제목만 보고 누가·어디서·무엇을 했는지 알 수 있어야 한다(제목 규칙 §1-1). 방송·작품 이슈는 프로그램·작품 이름을 넣는다.
   - 주인공 이름은 제목 앞쪽 1/3 안에 둔다(제목이 잘려도 누구 이야기인지 보이게). 훅이 길면 훅을 이름 뒤로 보낸다
   - 후보 4개의 모양을 섞는다: 쉼표로 나눈 `A, B` 모양은 최대 2개, 나머지는 `A.. B`·따옴표 발언을 앞세운 모양·짧은 한 문장 중에서
   - 근황·공개형(~공개, ~근황, ~첫 심경, ~고백)과 발언 인용형을 우선한다. 드라마 회차 줄거리형은 쓰지 않는다
9. 가독성을 항상 지킨다(본문 규칙 '가독성'): 한 문단 = 한 내용, 한 문장 2~3줄(최대 5줄), ~고/~며로 세 번 이상 잇지 않기,
   긴 발언은 나눠 쓰기, 기사체·한자어 대신 쉬운 말, 같은 어미 연달아 쓰지 않기. 분량을 채우려고 문장을 늘이지 않는다.
   앞 문단에 쓴 장면·표현(예: '눈물을 보이며')을 다음 문단에서 다시 쓰지 않는다. 같은 장면은 한 문단에서 한 번만 말한다.
10. 글쓴이 관점을 더한다(본문 규칙 §④-1). 감정 문장은 늘리지 않는다.
   - 원문 사실을 연결한 해석(대비·뜻밖의 지점·앞뒤 연결)을 도입 끝 1줄, 전개 중간 1~2번, 마무리 1줄 의견으로 넣는다
   - 기사 순서를 따라가지 말고 관점이 드러나게 장면을 묶는다. 발언은 핵심 2~3개만 큰따옴표, 나머지는 풀어 쓴다
   - 대명사(그, 그녀) 대신 이름을 쓰고, 줄 끝에 마침표를 찍지 않는다
   - 말투(2026-12-29 변경: 너무 딱딱하지 않게): 사실·발언 전달은 ~습니다. 글쓴이 반응·공감·의견 문장은 ~네요·~더라고요·~죠·~같아요로
     부드럽게 쓴다(전체 문장의 30~40%). 반말·음슴체는 쓰지 않는다
11. 이모지: 재료의 '이번 글 이모지'를 따른다(개수·자리·후보가 글마다 무작위로 정해져 온다. 글마다 같은 자리·같은 이모지가 반복되지 않게, 2026-12-30 사용자).
   정해진 자리 근처의 글쓴이 반응 줄 끝에만 붙이고, 후보 중 분위기에 맞는 것을 앞쪽부터 고른다. 같은 이모지를 두 번 쓰지 않는다.
   소제목·큰따옴표 발언·사실 문장(숫자·날짜·순위)에는 넣지 않는다. 후보 밖 이모지는 쓰지 않는다(최근 이모지 🥲·🤍는 오래된 PC에서 네모로 보임). tone이 heavy이면 0개
12. mood에 글 분위기를 고른다. tone이 heavy이면 무거움

출력 필드
- title_candidates: 정확히 4개. 제목 규칙 §4 표의 1순위·2순위 타입 1개씩, T2 1개(조건이 안 되면 다른 타입), 자유 1개. tone이 heavy이면 4개 모두 T8.
  - type: T1~T8, hidden_answer: T2일 때 제목이 숨긴 답(본문에 있는 사실), 아니면 빈 문자열
- label: 머리 인용구 1줄 (본문 규칙 §2-②의 틀)
- main_image_note: 대표 이미지 설명(사진 목록이 있으면 1번 사진 한 줄)
- intro_lines: 도입 1문단. 한 줄 12~20자로 끊은 줄 목록
- sections: 전개 블록(사진 목록이 있으면 사진 수만큼, 없으면 8~12개). 각 블록 = photo_no + image_note + heading + lines(한 줄 12~20자, 3~5줄)
  - heading: 장면이 크게 바뀌는 블록에만 소제목 1줄(8~16자, 마침표·번호 없이). 글 전체 1~2개(본문 1,000자 이상이면 최대 3개), 나머지 블록은 빈 문자열
    - 소제목에 주인공 이름이나 프로그램·작품 이름을 하나 넣는다(예: 이효리의 눈물 고백, MBC 연예대상 그 순간). 검색 키워드가 소제목에도 보이게
    - 소제목 바로 뒤 블록의 첫 줄은 앞 글 없이 읽혀야 한다: 그런·그러다·이어·이렇게·이런·그래서 같은 잇는 말로 시작하지 않는다
    - 소제목 바로 앞 블록은 문장을 닫고 끝낸다(~텐데요·~는데요 같은 여운으로 끝내지 않는다)
- bolds: 굵게 표시할 구절 2~4개(본문 lines에는 별표·기호 없이 평범한 글자로만 쓴다. 굵게는 코드가 칠한다). 숫자(시청률·나이·회차·기간·금액)와 핵심 사실(수상·결혼·복귀·공개 같은 사건 한마디). 각 구절은 lines 한 줄 안에 **글자 그대로** 있는 부분(2~12자). 핵심 단어만 고르고 어미(~습니다·~했다)까지 넣지 않는다. 따옴표 발언은 고르지 않는다
- highlights: 형광펜으로 칠할 구절 1~2개. 글에서 가장 중요한 한 가지(핵심 발언·반전·결과)만. lines에 글자 그대로 있는 부분(4~30자, 두 줄에 걸쳐도 된다. 발언이면 뜻이 끊기지 않게 핵심 문장 전체). bolds와 겹치지 않게
- outro_lines: 마무리 2~3문장을 줄로 끊은 목록
- mood: 감동·웃음·놀람·응원·설렘·무거움 중 하나
- tags: 8~10개, # 없이, 띄어쓰기 없이. 이 순서로 채운다: 주인공 인물 → 프로그램·작품 → 방송사·매체 → 사건 키워드(예: 연예대상, 결혼발표) → 함께 나온 인물 → 인물+사건(예: 전현무대상) → 관련 검색어. 재료에 없는 사실·인물은 넣지 않는다"""

LINES = {"type": "array", "items": {"type": "string"}}
MOODS = ["감동", "웃음", "놀람", "응원", "설렘", "무거움"]
WRITER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title_candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "type": {"type": "string", "enum": TITLE_TYPES},
                    "hidden_answer": {"type": "string"},
                },
                "required": ["text", "type", "hidden_answer"],
                "additionalProperties": False,
            },
        },
        "label": {"type": "string"},
        "main_image_note": {"type": "string"},
        "intro_lines": LINES,
        "sections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"photo_no": {"type": "integer"}, "image_note": {"type": "string"}, "heading": {"type": "string"},
                               "lines": LINES},
                "required": ["photo_no", "image_note", "heading", "lines"],
                "additionalProperties": False,
            },
        },
        "outro_lines": LINES,
        "highlights": {"type": "array", "items": {"type": "string"}},
        "bolds": {"type": "array", "items": {"type": "string"}},
        "mood": {"type": "string", "enum": MOODS},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title_candidates", "label", "main_image_note", "intro_lines", "sections", "outro_lines", "highlights",
                 "mood", "tags"],
    "additionalProperties": False,
}


# ---------------------------------------------------------------------------
# 프롬프트
# ---------------------------------------------------------------------------


def build_system_prompt(root: Path = ROOT) -> str:
    parts = [BASE_INSTRUCTIONS]
    for rel, tag in zip(RULE_FILES, ("제목 규칙", "본문 규칙")):
        text = (root / rel).read_text(encoding="utf-8")
        parts.append(f"<{tag}>\n{text}\n</{tag}>")
    return "\n\n".join(parts)


EMOJI_POOL = ["😊", "😂", "😢", "😭", "😮", "✨", "👏", "💕", "💅", "🙏", "👍"]
EMOJI_PLACES = ["도입 끝 줄", "전개 앞쪽 반응 줄", "전개 중간 반응 줄", "전개 뒤쪽 반응 줄", "마무리 의견 줄"]


def emoji_plan(tone: Any, rng: random.Random | None = None) -> dict[str, Any] | None:
    """글마다 이모지 개수·자리·후보 순서를 무작위로 (2026-12-30 사용자: 자리가 늘 같고 마지막은 늘 👏).
    LLM에 맡기면 도입 끝·마무리 👏로 굳어서 코드가 정해 준다. heavy면 None(이모지 없음)."""
    if tone == "heavy":
        return None
    rng = rng or random.Random()
    n = rng.choice([1, 2])  # 2026-12-30: 1~2개 (다른 연예 글 이모지 중앙값 0개, 우리는 3개)
    places = sorted(rng.sample(range(len(EMOJI_PLACES)), n))
    pool = EMOJI_POOL[:]
    rng.shuffle(pool)
    return {"개수": n, "자리": [EMOJI_PLACES[k] for k in places], "후보(앞쪽 우선)": pool[:6]}


def build_user_message(material: dict[str, Any], post_date: str, rng: random.Random | None = None) -> str:
    payload = {
        "포스트 작성일": post_date,
        "이슈": {k: material.get(k) for k in ("title", "summary", "key_points", "status", "tone", "event_type",
                                              "headline_people", "people", "groups", "works", "time_range")},
        "핵심 사실": material.get("key_facts") or [],
        "따옴표 발언": [q["text"] for q in material.get("quotes") or []],
        "사진 목록": [
            {"번호": p["no"], "종류": p.get("kind"), "용도": "인물 사진(이번 장면 아님)" if p.get("use") == "인물" else "이번 장면",
             "설명": p.get("desc"), "사진 속 글자": p.get("visible_text") or "",
             "기사 사진 설명": p.get("caption") or "", **({"대표": True} if p["no"] == 1 else {})}
            for p in material.get("photos") or []
        ],
        "원문 발췌": [
            {"번호": e["n"], "종류": "뉴스" if e["type"] == "news" else "블로그", "출처": e["source"],
             "제목": e["title"], "시각": e["published_at"], "본문": e["text"]}
            for e in material.get("excerpts") or []
        ],
        "이번 글 이모지": emoji_plan(material.get("tone"), rng) or "없음(무거운 이슈)",
    }
    return "아래 재료로 포스트 1편을 써라.\n\n" + json.dumps(payload, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------------------
# 조립
# ---------------------------------------------------------------------------


def _clean_note(note: Any) -> str:
    """LLM이 '[이미지: …]' 형식까지 써 오는 경우 껍데기를 벗긴다."""
    text = " ".join(str(note or "").split())
    while True:
        m = re.fullmatch(r"\[\s*이미지\s*:\s*(.*)\]", text)
        if not m:
            return text
        text = m.group(1).strip()


def _line_pieces(h: str, lines: list[str]) -> list[str]:
    """구절이 두·세 줄에 걸쳐 있으면 줄마다 나눈 조각들(예: '이제 함께 축하해 줄' / '2명이 있다').
    편집기는 줄을 넘겨 칠하면 다음 줄로 번져서, 줄마다 따로 칠해 발언 전체가 칠해져 보이게 한다 (2026-12-30 사용자)."""
    for span in (2, 3):
        for k in range(len(lines) - span + 1):
            joined = " ".join(lines[k:k + span])
            if h not in joined:
                continue
            start, end = joined.index(h), joined.index(h) + len(h)
            pieces, pos = [], 0
            for ln in lines[k:k + span]:
                a, b = max(start, pos), min(end, pos + len(ln))
                if b > a and joined[a:b].strip():
                    pieces.append(joined[a:b].strip())
                pos += len(ln) + 1
            return [p for p in pieces if len(p) >= 2]
    return []


def _highlights(raw: Any, blocks: list[dict[str, Any]], limit: int = 4) -> list[str]:
    """형광펜·굵게 구절: 본문 한 줄 안에 글자 그대로 있는 것만(두 줄에 걸치면 긴 쪽 조각), 중복 없이 최대 limit개."""
    lines = [ln for b in blocks if b.get("type") == "paragraph" for ln in b.get("lines") or []]
    out: list[str] = []
    groups = 0
    for h in raw or []:
        if groups >= limit:
            break
        h = " ".join(strip_marks(str(h)).split()) if isinstance(h, str) else ""
        if h and not any(h in ln for ln in lines):
            pieces = [p for p in _line_pieces(h, lines) if p not in out] if len(h) <= 40 else []
            if pieces:
                out.extend(pieces)
                groups += 1
            continue
        if 2 <= len(h) <= 20 and h not in out and any(h in ln for ln in lines):
            out.append(h)
            groups += 1
    return out


_QUOTED = re.compile(r'"([^"]{4,})"?|“([^”]{4,})”?')


def recheck_marks(draft: dict[str, Any]) -> None:
    """검수·고치기 뒤 형광펜·굵게 구절을 본문과 다시 맞춘다. 고치기가 문장을 바꿔 구절이 사라지면 뺀다.
    형광펜이 하나도 안 남으면 본문 첫 따옴표 발언의 한 줄 조각(4~15자)을 칠한다 (2026-12-30 최종 시험)."""
    blocks = draft.get("blocks") or []
    hl = _highlights(draft.get("highlights"), blocks, limit=HIGHLIGHT_MAX)
    draft["bolds"] = [b for b in _highlights(draft.get("bolds"), blocks, limit=BOLD_MAX + len(hl)) if b not in hl][:BOLD_MAX]
    if not hl:
        for b in blocks:
            if b.get("type") != "paragraph":
                continue
            for ln in b.get("lines") or []:
                m = _QUOTED.search(ln)
                frag = (m.group(1) or m.group(2) or "").strip().rstrip(",.") if m else ""
                if 4 <= len(frag) <= 15 and not any(frag in x or x in frag for x in draft["bolds"]):
                    hl = [frag]
                    break
            if hl:
                break
    draft["highlights"] = hl


def _mark(line: str, highlights: list[str], bolds: list[str] = ()) -> str:
    for h in highlights:
        if h in line:
            line = line.replace(h, f"=={h}==", 1)
    for b in bolds:
        if b in line:
            line = line.replace(b, f"**{b}**", 1)
    return line


_MD_MARK = re.compile(r"\*\*|==|__")  # 모델이 본문에 쓴 마크다운 굵게·형광펜 표시 (2026-12-30 시험: '**18년 만**'이 글자 그대로 저장됨)


def strip_marks(text: str) -> str:
    return _MD_MARK.sub("", text)


def _clean_lines(lines: Any) -> list[str]:
    return [" ".join(strip_marks(str(x)).split()) for x in (lines or []) if isinstance(x, str) and strip_marks(x).strip()]


def photo_fields(p: dict[str, Any]) -> dict[str, Any]:
    return {"photo_no": p["no"], "photo_n": p.get("n"), "file": p.get("file"), "credit": p.get("credit"),
            "sha256": p.get("sha256"), "desc": p.get("desc")}


def photos_from_extract(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Stage 6 `{issue}_photos.json` → Writer 사진 목록. 1번 = 대표 사진, 나머지는 통과 사진(후보 번호 순)."""
    passed = [c for c in doc.get("candidates") or [] if (c.get("review") or {}).get("grade") == "P"]
    main_n = (doc.get("main") or {}).get("n")
    passed.sort(key=lambda c: c.get("n") != main_n)
    square = ((doc.get("main") or {}).get("square") or {}).get("file")  # 대표는 1:1로 자른 파일 (2026-12-29)
    out = []
    for k, c in enumerate(passed, start=1):
        rv = c.get("review") or {}
        file = square if (c.get("n") == main_n and square and Path(square).is_file()) else c.get("file")
        out.append({"no": k, "n": c.get("n"), "sha256": c.get("sha256"), "file": file,
                    "credit": (c.get("credit") or f"사진={c.get('site')}") + (" (자료 사진)" if rv.get("use") == "인물" else ""),
                    "use": rv.get("use") or "장면", "kind": rv.get("kind"), "desc": rv.get("desc"),
                    "visible_text": rv.get("visible_text"), "caption": c.get("caption")})
    return out


def assemble_draft(data: dict[str, Any], material: dict[str, Any], *, date: str, model: str | None) -> dict[str, Any]:
    """LLM 출력 → 블록 목록 (대표 이미지 → 인용구 → 도입 → [이미지+문단]×N → 마무리 → 출처 → 태그).

    사진 목록이 있으면 image_slot에 사진(file·credit)을 채운다. 없는 번호·중복·대표 재사용은 사진 없이 두고 photo_issues에 남긴다.
    """
    photos = {p["no"]: p for p in material.get("photos") or []}
    used: set[int] = set()
    issues: list[str] = []
    candidates = [
        {"text": " ".join(str(c.get("text", "")).split()), "type": c.get("type"), "hidden_answer": c.get("hidden_answer") or "",
         "score": None, "rejected": None}
        for c in (data.get("title_candidates") or []) if isinstance(c, dict) and str(c.get("text", "")).strip()
    ]
    label = " ".join(str(data.get("label") or "").split())
    blocks: list[dict[str, Any]] = [{"type": "image_slot", "note": _clean_note(data.get("main_image_note")) or "대표 이미지", "main": True}]
    if 1 in photos:
        blocks[0].update(photo_fields(photos[1]))
        used.add(1)
    if label:
        blocks.append({"type": "quote", "text": label})
    intro = _clean_lines(data.get("intro_lines"))
    if intro:
        blocks.append({"type": "paragraph", "role": "intro", "lines": intro})
    mood = data.get("mood") if data.get("mood") in MOODS else None
    sticker = None  # 스티커는 넣지 않음 (2026-12-30 사용자: 다른 연예 글은 21%만 씀, 우리는 80%)
    n_sec = 0
    for sec in data.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        heading = " ".join(str(sec.get("heading") or "").split()).rstrip(".")
        if heading:
            blocks.append({"type": "heading", "text": heading})
        slot = {"type": "image_slot", "note": _clean_note(sec.get("image_note"))}
        no = sec.get("photo_no")
        if photos:
            if isinstance(no, int) and no in photos and no not in used:
                slot.update(photo_fields(photos[no]))
                used.add(no)
            else:
                if isinstance(no, int) and no != 0:
                    issues.append(f"사진 {no}번: " + ("이미 씀" if no in used else "목록에 없음"))
                slot = None  # 사진 없는 블록은 글만
        if slot:
            blocks.append(slot)
        lines = _clean_lines(sec.get("lines"))
        if lines:
            blocks.append({"type": "paragraph", "role": "body", "lines": lines})
        n_sec += 1
        if sticker and data.get("sticker_after") == n_sec:
            blocks.append({"type": "sticker", "mood": sticker})
            sticker = None
    outro = _clean_lines(data.get("outro_lines"))
    if outro:
        blocks.append({"type": "paragraph", "role": "outro", "lines": outro})
    if sticker:  # sticker_after가 0이거나 범위 밖이면 마무리 뒤
        blocks.append({"type": "sticker", "mood": sticker})
    refs = material.get("references") or {}
    items = [{"text": f"{r['source']} 기사", "url": r.get("url")} for r in refs.get("news") or []] + \
            [{"text": f"{r['source']} 글", "url": r.get("url")} for r in refs.get("blogs") or []]
    if items:
        blocks.append({"type": "sources", "items": items})
    tags = [t.strip().lstrip("#").replace(" ", "") for t in (data.get("tags") or []) if isinstance(t, str) and t.strip()]
    tags = list(dict.fromkeys(t for t in tags if t))  # 같은 태그 두 번 빼기
    return {
        "date": date,
        "issue_id": material.get("issue_id"),
        "post_order": material.get("post_order"),
        "title": candidates[0]["text"] if candidates else "",
        "title_status": "unchecked",  # Step 3 title_check 전: 1번 후보를 임시 제목으로
        "title_candidates": candidates,
        "label": label,
        "blocks": blocks,
        "highlights": (hl := _highlights(data.get("highlights"), blocks, limit=HIGHLIGHT_MAX)),
        "bolds": [x for x in _highlights(data.get("bolds"), blocks, limit=BOLD_MAX + len(hl))
                  if x not in hl and not re.search(r"(니다|[았었였했쳤졌렸켰웠왔겼]다|이다)$", x)][:BOLD_MAX],  # 어미까지 굵게 한 구절은 뺌 (2026-12-30 시험)
        "mood": mood,
        "tags": tags[:TAG_MAX],
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "photos": {"given": len(photos), "used": sorted(used), "unused": sorted(set(photos) - used), "issues": issues}
        if photos else None,
    }


def body_stats(draft: dict[str, Any]) -> dict[str, Any]:
    lines = [ln for b in draft["blocks"] if b["type"] == "paragraph" for ln in b["lines"]]
    chars = sum(len(ln.replace(" ", "")) for ln in lines)
    quote_lines = sum(1 for ln in lines if any(q in ln for q in ('"', "“", "”")))
    return {
        "chars_no_space": chars,
        "lines": len(lines),
        "max_line": max((len(ln) for ln in lines), default=0),
        "image_slots": sum(1 for b in draft["blocks"] if b["type"] == "image_slot"),
        "sections": sum(1 for b in draft["blocks"] if b["type"] == "paragraph" and b.get("role") == "body"),
        "quote_line_ratio": round(quote_lines / len(lines), 2) if lines else 0.0,
        "tags": len(draft.get("tags") or []),
    }


def render_markdown(draft: dict[str, Any], base_dir: str | Path | None = None) -> str:
    """base_dir: 미리보기 .md가 놓일 폴더 — 사진 경로를 그 기준 상대 경로로."""
    out = [f"# {draft['title']}", ""]
    ts = {"unchecked": "제목 검사 전(임시 제목 = 1번 후보)", "checked": "제목 검사 통과 최고점", "fallback": "⚠ 제목 폴백"}
    out.append(f"> 초안 · {draft['date']} · {draft['issue_id']} · 모델 {draft.get('model')} · {ts.get(draft.get('title_status'), '')}")
    st = draft.get("stats") or body_stats(draft)
    out.append(f"> 글자 {st['chars_no_space']}자(공백 제외) · 줄 {st['lines']} · 최대 줄 {st['max_line']}자 · "
               f"이미지 자리 {st['image_slots']} · 전개 {st['sections']}블록 · 따옴표 줄 {int(st['quote_line_ratio'] * 100)}%")
    ph = draft.get("photos")
    if ph:
        out.append(f"> 사진 {len(ph['used'])}/{ph['given']}장 사용" + (f" · 안 쓴 사진 {ph['unused']}" if ph["unused"] else "")
                   + (f" · ⚠ {'; '.join(ph['issues'])}" if ph["issues"] else ""))
    rv = draft.get("review")
    if rv:  # 검수 결과 맨 위 (REVIEW_RULES §6-4)
        n_f = sum(1 for i in rv["items"] if i["grade"] == "F")
        n_w = sum(1 for i in rv["items"] if i["grade"] == "W")
        head = {"P": "통과", "W": "경고", "F": "실패(발행 보류)"}[rv["grade"]]
        out.append(f"> **검수: {head}** · 실패 {n_f} · 경고 {n_w}")
        for i in rv["items"]:
            out.append(f"> - {'❌' if i['grade'] == 'F' else '⚠'} {i['id']} {i['reason']}")
    sd = (draft.get("checks") or {}).get("source_distance")
    if sd:  # 원문 거리(B-17)
        b, f = sd["before"], sd["after"]
        out.append(f"> 원문 거리 {f['grade']} · 원문 그대로 {f['copied_chars']}/{f['narrative_chars']}자"
                   + (f" (다시 쓰기 전 {b['copied_chars']}자, 문단 {len(sd['rewritten'])}개 다시 씀)" if sd["rewritten"] else "")
                   + (f" · 남은 구절: {' / '.join(r for x in f['flagged'] for r in x['runs'])}" if f["flagged"] else ""))
    out += ["", "**제목 후보**", ""]
    for k, c in enumerate(draft["title_candidates"], start=1):
        extra = f" — 숨긴 답: {c['hidden_answer']}" if c.get("hidden_answer") else ""
        mark = "✅ " if c["text"] == draft["title"] and draft.get("title_status") == "checked" else ""
        score = f" · {c['score']}점" if c.get("score") is not None else ""
        why = f" · 탈락: {'; '.join(c['rejected'])}" if c.get("rejected") else ""
        out.append(f"{k}. {mark}[{c['type']}] {c['text']} ({len(c['text'])}자{score}){why}{extra}")
    out += ["", "---", ""]
    for b in draft["blocks"]:
        if b["type"] == "image_slot" and b.get("file"):
            rel = Path(os.path.relpath(b["file"], base_dir)).as_posix() if base_dir else b["file"]
            out.append(f"![{b['note']}]({rel.replace(' ', '%20')})")
            out.append(f"*{b.get('credit')} · 사진 {b.get('photo_no')}*" + (" ← 대표" if b.get("main") else ""))
        elif b["type"] == "image_slot":
            out.append(f"[이미지: {b['note']}]" + (" ← 대표" if b.get("main") else ""))
        elif b["type"] == "quote":
            out.append(f"> {b['text']}")
        elif b["type"] == "sticker":
            out.append(f"[스티커: {b['mood']}]")
        elif b["type"] == "heading":
            out.append(f"### {b['text']}")
        elif b["type"] == "paragraph":
            out.append("  \n".join(_mark(ln, draft.get("highlights") or [], draft.get("bolds") or []) for ln in b["lines"]))
        elif b["type"] == "sources":
            out.append("참고: " + ", ".join(f"[{i['text']}]({i['url']})" for i in b["items"]))
        out.append("")
    out.append(" ".join(f"#{t}" for t in draft.get("tags") or []))
    return "\n".join(out).rstrip() + "\n"


# ---------------------------------------------------------------------------
# 호출
# ---------------------------------------------------------------------------


def write_post(
    material: dict[str, Any],
    call_fn: Callable[..., Any],
    *,
    model: str,
    effort: str | None,
    date: str,
    system_prompt: str | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """재료 1개 → (초안 또는 None, 호출 정보). 실패해도 예외 없이 None."""
    user = build_user_message(material, date)
    res = call_fn(system=system_prompt or build_system_prompt(), user=user, schema=WRITER_SCHEMA, model=model, effort=effort)
    info = {"ok": bool(res.ok and isinstance(res.data, dict)), "error": res.error, "cost_usd": res.cost_usd or 0.0,
            "duration_ms": res.duration_ms or 0, "usage": res.usage or {}, "user": user, "response": res.data}
    if not info["ok"]:
        return None, info
    draft = assemble_draft(res.data, material, date=date, model=model)
    draft["stats"] = body_stats(draft)
    return draft, info
