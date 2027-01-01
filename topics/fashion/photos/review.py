# -*- coding: utf-8 -*-
"""패션 사진 검수 (2026-12-30 사용자 결정, topics/fashion/README.md §9).

순서 (한 장씩 빠지는 이유를 reject에 남긴다):
  0. 크기·비율 (연예 Stage 6 ratio_ok, 짧은 변 400px), 같은 파일·거의 같은 사진(dHash), 우리 사진 이력과 겹침
  1. 분류 (Haiku): 스타 / 상품컷 / 블로거 개인 / 기타 + 착장 일치·AI 생성·글자 많은 캡처·상품컷의 모델·같은 제품
     → 남기는 것: 그 스타 사진(착장 맞음), 정보형의 브랜드 상품컷. 블로거 본인 착샷·실물 사진·일상 사진은 뺀다
  2. 워터마크·얹은 문구·콜라주. 가장자리 띠(1/5 안)에만 있으면 그쪽을 잘라 내고 다시 검사, 최대 2번 (연예 REVIEW_RULES I-5d와 같음).
     가운데·인물 위에 있거나 잘라도 남으면 버린다. 2026-12-30 사용자 결정: 처음엔 패션은 자르지 않고 버렸으나
     (언론사 사진이 다 빠져 행사 글감 사진이 2~5장) 연예와 같이 잘라 쓰기로. 연예 검사와 달리 구석의 작은 언론사 로고도 워터마크로 본다
  3. 같은 사람: 스타 사진을 머리·문신·액세서리·배경으로 사람별로 묶어 그 스타의 묶음만 남긴다 (얼굴로 판별하지 않음.
     연예 Stage 6 ref_check는 옷이 같으면 통과라, 같은 옷을 입은 다른 사람을 못 거른다)
  4. 같은 원본 (연예 Stage 6 same_original): 여러 블로그에 똑같이 올라간 사진은 한 장만
  3-1. 2단 사진: 같은 사람 검사 뒤 (늘), 두 장을 붙인 2칸 사진을 경계에서 잘라 각각 다시 검사한다 (split.py, 2026-12-30 사용자)
  4-1. 골라 쓰기: 남은 스타 사진을 비슷한 사진끼리(같은 자리·같은 구도, 자세·표정만 조금 다름) 묶고 묶음마다 1장,
       전신·상반신·디테일·다른 자리를 섞어 최대 PICK_MAX장 (2026-12-30 사용자: 워터마크를 잘라 쓰니 나연 17장, 비슷한 사진이 많음)
  5. 대표 사진 1:1 (연예 Stage 6 square_main). 쓸 사진이 2장보다 적으면 그 글감은 바꾼다
"""
from __future__ import annotations

import hashlib
from collections import Counter
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from stages.stage06_images import review as R6  # 읽어 쓰기만 (공통 코드는 고치지 않음)
from stages.stage06_images.pick_main import square_main
from stages.stage06_images.run import image_size
from stages.stage06_images.search import DUP_MAX, dhash
from topics.fashion.photos.split import split_file

MIN_OK = 4  # 글에 들어갈 사진 수 (2026-12-30 사용자: 2 → 4)
SPLIT_BELOW = 10 ** 6  # 2단 사진은 늘 잘라 쓴다. 2026-12-30 처음엔 4장 미만일 때만 → 같은 날 사용자: 핏덕 나연 글에 2단 사진이 대표로 나가서 늘 자르기로
MIN_SIDE = 400
KINDS = ["스타", "상품컷", "블로거 개인", "기타"]

CLASSIFY_SYS = """너는 스타 패션 블로그 사진 검수자다. 사진 1장과, 이 글감의 스타·착장 설명, 사진이 실린 곳(블로그 글/쇼핑 검색)과 사진 설명을 받는다.
얼굴로 누구인지 판별하지 말고, 옷·장면·사진 성격으로 판단한다.
kind (하나):
- 스타: 연예인이 나온 사진 — 행사·포토월·공항 사진, 기사 사진, 연예인 본인 SNS 사진, 방송·영상 캡처
- 상품컷: 브랜드·쇼핑몰의 공식 상품 사진 — 흰/단색 배경 상품만 찍은 컷, 브랜드 화보·룩북(모델이 입은 것 포함)
- 블로거 개인: 블로그 글쓴이가 직접 찍은 사진 — 글쓴이의 거울 셀카·착샷(얼굴을 가린 착용 사진 포함), 집·방·매장 바닥에 놓인 실물,
  언박싱·택배 상자·쇼핑백, 매장에서 찍은 사진, 글쓴이의 음식·풍경·일상 사진
  주의: 셀카·스냅이라도 **설명한 착장(같은 아이템·색 조합)과 장면이 그대로 맞으면** 그 스타가 본인 SNS에 올린 사진을 옮긴 것이다 → 스타.
  얼굴을 스티커·그림으로 가렸거나, 설명과 다른 옷·다른 장소면 블로거 개인으로 본다
- 기타: 위에 해당하지 않음 (글자만 있는 이미지, 지도, 아이콘, 다른 주제 사진 등)
outfit_match: 사진 속 사람이 설명한 착장(아이템·장면)을 입고 있으면 맞음, 다른 옷이면 아님, 사람이 없거나 알 수 없으면 판단불가.
  착장은 '착장'·'장면' 줄로만 판단한다. '제품' 줄(블로그들이 말한 브랜드 제품명)은 상품컷 판단에만 쓴다
ai_generated: AI로 만든 이미지로 보이면 예 — 지나치게 매끈한 피부·손가락·글자 뭉개짐, 같은 배경에 비슷한 얼굴이 여러 포즈로 반복, 실제 촬영이 아닌 그림 같은 질감
text_heavy: 사진 위에 글자가 많으면 예 — 유튜브 자막, 블로거가 넣은 글자·말풍선·화살표·테두리·가격표, 캡처 화면 UI. 작은 방송사 로고 하나는 아니오.
  스타 본인 SNS 스토리에 작게 적힌 짧은 말·계정 태그(@아이디)·이모지는 아니오 (연예 사진 검수와 같은 기준)
model_person: 상품컷에 사람(모델)이 입고 있으면 예, 상품만 있으면 아니오, 상품컷이 아니면 아니오
product_match: 상품컷이면 설명한 제품과 같은 제품(같은 모델·색만 다를 수 있음)이면 맞음, 다른 제품이면 아님, 알 수 없으면 판단불가. 상품컷이 아니면 판단불가
face_visible: 사람의 얼굴이 정면이나 옆으로 보이면 예, 뒷모습·얼굴을 가림·사람 없음이면 아니오
panels: 서로 다른 사진을 이어 붙인 이미지면 붙은 사진 수(2, 3…), 한 장짜리 사진이면 1. 여러 장이 붙어 있으면 그 사진들 전체를 보고 판단한다
press_mark: 사진에 언론사·연예 매체 표시가 찍혀 있으면 예 — 구석의 작은 로고라도(예: OSEN, imbc 연예, 디스패치, 텐아시아, 스포츠조선,
  뉴스1, 한경닷컴, 'ⓒ매체명'). 방송 화면 속 방송사 로고(SBS·tvN 등 송출 로고)와 행사장 배경 현수막 글자는 아니오
reason: 근거 한 줄"""
CLASSIFY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"kind": {"type": "string", "enum": KINDS},
                   "outfit_match": {"type": "string", "enum": ["맞음", "아님", "판단불가"]},
                   "ai_generated": {"type": "string", "enum": ["예", "아니오"]},
                   "text_heavy": {"type": "string", "enum": ["예", "아니오"]},
                   "model_person": {"type": "string", "enum": ["예", "아니오"]},
                   "product_match": {"type": "string", "enum": ["맞음", "아님", "판단불가"]},
                   "press_mark": {"type": "string", "enum": ["예", "아니오"]},
                   "face_visible": {"type": "string", "enum": ["예", "아니오"]},
                   "panels": {"type": "integer"},
                   "reason": {"type": "string"}},
    "required": ["kind", "outfit_match", "ai_generated", "text_heavy", "model_person", "product_match", "press_mark", "face_visible", "panels", "reason"],
    "additionalProperties": False,
}


PERSON_SYS = """너는 스타 패션 블로그 사진 검수자다. 같은 스타의 같은 착장이라고 모은 사진 여러 장(번호 1부터)을 받는다.
같은 사람이 같은 옷을 입은 사진끼리 묶는다. 둘 중 하나라도 다르면 다른 묶음이다.
- 사람: 머리 모양·길이·앞머리·머리색, 문신·점, 귀걸이·목걸이 등 액세서리, 체형·키 느낌. 얼굴 생김새로 누구인지 판별하지 않는다.
- 옷: 색, 어깨·목선 모양(스트랩리스/원숄더/끈), 소재(새틴/벨벳/비즈/레이스), 무늬, 길이, 장식(리본 등). "드레스"처럼 종류만 같고 색·모양·소재가 다르면 다른 옷이다.
- 자리: 같은 날 같은 행사인지(배경 글자·연도·조명). 배경의 행사 이름이나 연도가 다르면 다른 묶음이다.
같은 행사에 온 다른 연예인, 같은 옷을 입은 브랜드 모델, 같은 스타의 다른 날 다른 옷 사진이 섞여 있을 수 있다.
여러 사람이 같이 찍힌 사진은 그 묶음의 사람이 그 옷을 입고 또렷이 보일 때만 같은 묶음에 넣는다.
groups: 같은 사람·같은 옷끼리 묶은 번호 목록들 (모든 번호가 한 묶음에 들어가게). 사람이 안 보이거나 판단할 수 없는 사진은 unsure에.
reason: 묶은 근거 한 줄"""
PERSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"groups": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}},
                   "unsure": {"type": "array", "items": {"type": "integer"}}, "reason": {"type": "string"}},
    "required": ["groups", "unsure", "reason"],
    "additionalProperties": False,
}
PERSON_MAX = 16
# 사람·옷 비교는 글 품질에 결정적이라 Opus로 한다 (글감마다 1~2번). 2026-12-31: Haiku는 16장 비교에서 머리 길이가 다른 사람, 다른 드레스를 같은 묶음에 넣었다
PERSON_MODEL = "claude-opus-5-5"   # 여러 장 비교(사람·옷·자리)와 보태는 사진 고르기만. 한 장씩 보는 단계는 Haiku (2026-12-31 사용자: 전체 Opus → "한 장씩 하는 거는 하이쿠로 내려")
REVIEW_MAX = 40   # 한 글감에서 검수할 사진 수. 글에는 8장까지만 쓰므로 100장을 다 볼 필요가 없다 (Opus라 시간·비용이 큼)

PICK_MAX = 8          # 글에 쓰는 스타 사진 최대 장수 (홈판 패션 글 중앙 11장, 사진 하나에 2~3줄 → 8장이면 글 길이와 맞음)
PICK_IN_MAX = 24      # 고르기에 한 번에 보내는 사진 수
# 대표 사진(홈피드 카드 썸네일) 고르기 — 2027-01-02 사용자 "패션쪽은 얼굴이 확대되면서 옷이나 가방같은 것들이 잘리긴하네"
# → 홈판에 뜬 패션 글 썸네일은 상반신 65%·얼굴 클로즈업 3%(docs/research/FASHION_HOMEFEED_ANALYSIS.md §4). 아이템이 보이는 상반신 + 눈길.
# 발행 글 16편 시험: 지금 규칙 상반신 9·전신 7 → 이 기준 상반신 15·얼굴 1, 아이템 보임 16/16
MAIN_SHOWN = 6
MAIN_TIGHT = 0.8   # 얼굴 쪽으로 당겨도 짧은 변의 80%까지만 (65%는 드레스·가방이 잘렸다)
MAIN_SYS = """너는 네이버 블로그 홈피드 편집자다. 연예인 패션 글의 대표 사진을 고른다. 폰에서 글이 카드(정사각형 썸네일 + 제목)로 1~2초 지나갈 때 '이 사람 이 옷 뭐지?' 하고 눌러 보고 싶게 만드는 사진이어야 한다.
기준(앞쪽이 더 중요):
1. 글의 아이템(착장)이 알아볼 만큼 보인다. 아이템이 안 보이거나 잘린 사진은 낮게.
2. 인물이 잘 보인다: 스타 얼굴이 선명하고, 허리 위 상반신 정도로 크게 잡혀 있다. 멀리서 찍어 사람이 작은 사진·단체 사진·흐린 사진은 낮게. (홈판에 뜬 패션 글 썸네일은 상반신이 65%, 얼굴 클로즈업은 3%뿐이다)
3. 눈길을 끈다: 강렬한 색, 몸매 라인이 드러나는 옷, 또렷한 표정·포즈.
4. 정사각형으로 잘라도 얼굴과 아이템이 함께 남는다. 여러 컷을 붙인 이미지, 글자가 화면을 많이 가린 이미지는 피한다.
사진은 보낸 순서대로 번호 1부터다. 얼굴로 누구인지 판별하지 말고, 장면·구도·옷만 본다."""
MAIN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"ranking": {"type": "array", "items": {"type": "integer"}}, "reason": {"type": "string"}},
    "required": ["ranking", "reason"], "additionalProperties": False,
}
MAIN_SQUARE_SYS = """너는 네이버 블로그 홈피드 편집자다. 연예인 패션 글의 대표 사진을 정사각형 썸네일로 잘라 쓴다. 폰 카드에서 작게 보인다.
보낸 사진은 같은 사진을 서로 다른 위치·크기로 정사각형으로 자른 안들이다(번호 1부터). 앞쪽 안은 사진 전체 폭, 뒤쪽 안은 조금 당긴 안이다.
가장 좋은 안: 얼굴이 잘리지 않고(이마·턱 온전) 크게 보이면서, 글의 아이템({item})이 알아볼 만큼 함께 남는다. 허리 위 상반신 정도가 좋다.
나쁜 안: 얼굴만 남고 아이템이 잘린 안(얼굴 클로즈업), 사람이 너무 작은 안, 글자만 남은 안. 가방·신발처럼 아래쪽 아이템이면 그 아이템이 보이는 안을 고른다.
가장 좋은 안 번호를 best로. 쓸 만한 안이 하나도 없으면 best = 0. 얼굴로 누구인지 판별하지 말고 구도만 본다."""

PICK_SYS = """너는 스타 패션 블로그 사진 편집자다. 같은 스타의 같은 착장 사진 여러 장(번호 1부터)을 받는다. 모두 검수를 통과한 사진이다.
글에 넣을 사진을 고른다. 독자가 같은 사진을 또 보는 느낌이 들지 않게 한다.
1) groups: 비슷한 사진끼리 묶는다. 같은 자리·같은 배경·같은 구도(같은 거리에서 찍음)이고 자세·손 모양·표정·고개 방향만 조금 다르면 한 묶음.
   자리나 배경이 다르거나, 전신과 상반신처럼 구도가 확실히 다르면 다른 묶음. 모든 번호가 꼭 한 묶음에 들어간다.
2) 묶음마다 best: 그 묶음에서 쓸 1장. 옷이 잘 보이고(잘림 적음), 얼굴이 자연스럽고, 흐리지 않고 큰 사진.
   framing: 그 사진의 구도 — 전신 / 상반신 / 얼굴 / 디테일(옷·소품 가까이) / 뒷모습. place: 자리를 짧게 (예: 레드카펫, 무대, 셀카, 대기실)
3) order: 글에 넣을 순서로 묶음 번호(groups 안 순서, 1부터)를 나열한다. 앞쪽일수록 꼭 넣을 것.
   첫째는 옷 전체가 보이는 정면 전신이나 상반신. 그다음은 구도·자리가 겹치지 않게 섞는다(전신 → 상반신 → 다른 자리 → 디테일 …)."""
PICK_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"groups": {"type": "array", "items": {"type": "object", "properties": {
                       "photos": {"type": "array", "items": {"type": "integer"}}, "best": {"type": "integer"},
                       "framing": {"type": "string", "enum": ["전신", "상반신", "얼굴", "디테일", "뒷모습"]},
                       "place": {"type": "string"}}, "required": ["photos", "best", "framing", "place"], "additionalProperties": False}},
                   "order": {"type": "array", "items": {"type": "integer"}}, "reason": {"type": "string"}},
    "required": ["groups", "order", "reason"],
    "additionalProperties": False,
}


def pick_plan(r: dict[str, Any], n: int, limit: int = PICK_MAX) -> tuple[list[int], dict[int, int | None]]:
    """고르기 답 → (쓸 번호 순서대로, 뺄 번호 → 대신 쓴 번호(비슷한 사진) 또는 None(장수 넘침)). 답이 이상하면 번호를 고쳐 쓰고, 묶음에 없는 번호는 혼자 한 묶음."""
    groups, seen = [], set()
    for g in r.get("groups") or []:
        ph = [k for k in dict.fromkeys(g.get("photos") or []) if isinstance(k, int) and 1 <= k <= n and k not in seen]
        if not ph:
            continue
        seen.update(ph)
        best = g.get("best") if g.get("best") in ph else ph[0]
        groups.append({"photos": ph, "best": best})
    groups += [{"photos": [k], "best": k} for k in range(1, n + 1) if k not in seen]
    order = [o - 1 for o in dict.fromkeys(r.get("order") or []) if isinstance(o, int) and 1 <= o <= len(groups)]
    order += [k for k in range(len(groups)) if k not in order]
    use = [groups[k]["best"] for k in order][:limit]
    drop: dict[int, int | None] = {}
    for k in order:
        g = groups[k]
        for x in g["photos"]:
            if x != g["best"]:
                drop[x] = g["best"]
        if g["best"] not in use:
            drop[g["best"]] = None
    return use, drop


def trim_stars(stars: list[dict[str, Any]], names: set[str], limit: int) -> list[dict[str, Any]]:
    """사람 검사에 보낼 스타 사진을 limit장으로 줄인다. 넘치는 사진은 검사 없이 통과시키지 않고 버린다.
    (2026-12-31 장도연 글: 앞 16장만 사람 검사를 받고 나머지 수십 장이 그대로 통과해, 다른 사람 드레스 사진 34장이 발행됨)
    먼저 남기는 순서: 블로그 글 사진 → 설명에 스타 이름이 있는 사진 → 큰 사진."""
    def named(p: dict[str, Any]) -> bool:
        return any(nm and nm in (p.get("caption") or "") for nm in names)
    order = sorted(stars, key=lambda p: (p.get("origin") != "blog", not named(p), -(p.get("width") or 0) * (p.get("height") or 0)))
    for p in order[limit:]:
        p["reject"] = f"장수 넘침 (사람 검사는 {limit}장까지)"
    keep = {id(p) for p in order[:limit]}
    return [p for p in stars if id(p) in keep]


EXTRA_BELOW = 8   # 본문 스타 사진이 최대 장수(8)보다 적으면 보태는 사진을 찾는다 (처음엔 6 → 장도연 글감이 7장이라 안 붙어서 8로)
EXTRA_MAX = 3
EXTRA_IN_MAX = 12
EXTRA_SYS = """너는 스타 패션 블로그 사진 편집자다. 이 글의 본문 사진(앞쪽 '기준' 사진)과, 같은 스타의 다른 자리 사진 후보 여러 장(번호 1부터)을 받는다.
후보마다 사진이 실린 글의 제목(설명)이 붙어 있다. 글 끝에 '같은 스타가 다른 자리에서 입은 옷'으로 2~3장 보탤 사진을 고르려는 것이다.
본문 주제와 이어져야 한다. 시상식 드레스 글에 낚시 예능 옷이 나오면 안 된다. 후보마다 판단한다:
- event: 그 사진의 행사·자리 이름. **설명에 적힌 글자를 그대로** 옮긴다(예: "2025 MBC 방송연예대상", "SBS 연예대상"). 설명에 행사 이름이 없으면 빈 문자열. 사진 배경 글자를 읽어 채우지 않는다.
- other_event: 본문 장면과 다른 자리인가(다른 해, 다른 행사). 본문과 같은 날 같은 행사면 false.
- same_place_kind: 본문과 같은 종류의 자리인가(시상식↔시상식·레드카펫, 공항↔공항). 종류가 다르면 false.
- same_item_kind: 본문 착장과 같은 종류의 옷인가(드레스↔드레스, 패딩↔패딩). 종류가 다르면 false.
- clear_subject: 그 옷을 입은 사람이 한 명으로 또렷한가. 설명에 이름이 여럿이면, 그 종류의 옷(예: 드레스)을 입은 사람이 한 명뿐일 때만 true. 얼굴로 누구인지 판별하지 않는다.
- clean_photo: 행사장에서 찍은 깨끗한 사진인가. 방송 화면 캡처, 자막·이름표·순위 같은 글자가 얹힌 사진, 여러 장을 이어 붙인 사진, 흐리거나 옷이 거의 안 보이는 사진이면 false.
- outfit: 그 옷을 짧게 (예: "검은 벨벳 원숄더 드레스")
- look: 같은 옷·같은 자리 사진끼리 같은 번호(1부터). 다른 옷이면 다른 번호."""
EXTRA_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
        "no": {"type": "integer"}, "event": {"type": "string"}, "other_event": {"type": "boolean"},
        "same_place_kind": {"type": "boolean"}, "same_item_kind": {"type": "boolean"}, "clear_subject": {"type": "boolean"}, "clean_photo": {"type": "boolean"},
        "outfit": {"type": "string"}, "look": {"type": "integer"}},
        "required": ["no", "event", "other_event", "same_place_kind", "same_item_kind", "clear_subject", "clean_photo", "outfit", "look"],
        "additionalProperties": False}}},
    "required": ["items"],
    "additionalProperties": False,
}
EXTRA_FROM = ("다른 착장", "다른 사람·다른 옷", "장수 넘침")


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def extra_candidates(photos: list[dict[str, Any]], names: set[str], limit: int = EXTRA_IN_MAX) -> list[dict[str, Any]]:
    """보태는 사진 후보: 탈락한 사진 중 설명(실린 글 제목)에 스타 이름이 있는 것. 연도가 적힌 설명을 앞에."""
    out = [p for p in photos if (p.get("reject") or "").startswith(EXTRA_FROM) and not p.get("split_from")
           and any(nm and nm in (p.get("caption") or "") for nm in names)]
    out.sort(key=lambda p: (not re.search(r"20\d\d", p.get("caption") or ""), -(p.get("width") or 0) * (p.get("height") or 0)))
    return out[:limit]


def extra_plan(items: list[dict[str, Any]], cands: list[dict[str, Any]], limit: int = EXTRA_MAX) -> list[tuple[int, str, str]]:
    """LLM 판단 → 보탤 사진 [(후보 번호, 행사 이름, 옷)]. 세 기준(다른 자리·같은 종류 자리·같은 종류 옷)과 또렷한 주인공을 모두 채우고,
    행사 이름이 설명에 글자 그대로 있어야 한다. 같은 옷(look)은 1장만."""
    out, looks = [], set()
    for it in items:
        k, ev = it.get("no"), (it.get("event") or "").strip()
        if not isinstance(k, int) or not 1 <= k <= len(cands) or len(_squash(ev)) < 4:
            continue
        if not (it.get("other_event") and it.get("same_place_kind") and it.get("same_item_kind") and it.get("clear_subject")
                and it.get("clean_photo", True)):
            continue
        if _squash(ev) not in _squash(cands[k - 1].get("caption") or "") or it.get("look") in looks:
            continue
        looks.add(it.get("look"))
        out.append((k, ev, (it.get("outfit") or "").strip()))
    return out[:limit]


def main_person_group(groups: list[list[int]], n: int, named: set[int]) -> set[int]:
    """사람별 묶음 중 그 스타의 묶음: 사진 설명에 스타 이름이 있는 사진이 많은 묶음 → 그다음 큰 묶음. 번호는 1..n."""
    gs = [set(k for k in g if 1 <= k <= n) for g in groups]
    gs = [g for g in gs if g]
    if not gs:
        return set()
    return max(gs, key=lambda g: (len(g & named), len(g)))


# ------------------------------------------------------------------ 순수 판정
def judge(kept: list[dict[str, Any]]) -> tuple[bool, str]:
    """남은 사진으로 글감을 쓸지. 글에 들어갈 사진 MIN_OK(4)장 이상 + 얼굴이 보이는 스타 사진 1장 이상(대표 사진감).
    글에 들어갈 사진 = 스타 사진 전부 + 상품 사진 1장(있으면). 모델 화보는 글에 안 들어가 세지 않는다.
    (2026-12-30 사용자 "사진은 최소 4장은 있어야 할 듯": 탑 신발 글이 스타 사진 2장 + 상품 사진 1장으로 나갔다. 처음 기준은 2장)
    (2026-12-30 시험: f14 수지는 산타 탈·스티커로 얼굴 가린 사진만 남아, 누구 글인지 사진으로 알 수 없었다)"""
    usable = [p for p in kept if p.get("use") != "상품 확인용 (모델 화보)"]
    n_post = sum(p.get("use") == "스타 사진" for p in usable) + (1 if any(p.get("use") == "상품 사진" for p in usable) else 0)
    if n_post < MIN_OK:
        return False, f"글감 바꿈 (글에 넣을 사진 {MIN_OK}장 미만)"
    if not any(p.get("use") == "스타 사진" and (p.get("classify") or {}).get("face_visible") == "예" for p in usable):
        return False, "글감 바꿈 (얼굴 보이는 스타 사진 없음)"
    return True, "사용"


def classify_reject(r: dict[str, Any], info: bool) -> str | None:
    """분류 결과 → 뺄 이유 (None이면 다음 검사로). info: 정보형 글감인가."""
    if not r.get("ok", True):
        return "분류 실패"
    if r.get("ai_generated") == "예":
        return "AI 생성 이미지"
    if r.get("text_heavy") == "예":
        return "글자 많은 캡처"
    k = r.get("kind")
    if k == "블로거 개인":
        return "블로거 개인 사진"
    if k == "기타":
        return "기타 사진"
    if k == "스타":
        return None if r.get("outfit_match") == "맞음" else ("다른 착장" if r.get("outfit_match") == "아님" else "착장 확인 안 됨")
    if k == "상품컷":
        if not info:
            return "상품컷 (장면형이라 안 씀)"
        return None if r.get("product_match") == "맞음" else "다른 제품"
    return "분류 실패"


def use_of(r: dict[str, Any]) -> str:
    """남긴 사진의 쓰임: 스타 사진 / 상품 사진 / 상품 확인용(다른 모델이 입은 화보 — 스타 사진처럼 쓰지 않음)."""
    if r.get("kind") == "상품컷":
        return "상품 확인용 (모델 화보)" if r.get("model_person") == "예" else "상품 사진"
    return "스타 사진"


# 연예 Stage 6 워터마크 검사 + 패션 추가 규칙: 구석의 작은 언론사 로고도 워터마크다 (연예는 방송사 송출 로고 때문에 구석 로고를 통과시킴)
WM_SYSTEM = R6.WM_SYSTEM.replace(
    "   화면 구석의 작은 방송사 로고(예: 오른쪽 위 'coupang play')는 워터마크가 아니다.",
    "   구석의 작은 로고라도 언론사·연예 매체 표시(OSEN, topstarnews, imbc 연예, 마이데일리, 뉴스1, 'ⓒ매체명' 등)면 있음.\n"
    "   방송 화면 속 방송사 송출 로고(예: 오른쪽 위 'SBS', 'coupang play')와 행사장 배경 현수막 글자는 워터마크가 아니다.")
assert WM_SYSTEM != R6.WM_SYSTEM


def wm_once(file: str, call_fn: Callable[..., Any], model: str) -> dict[str, Any]:
    res = call_fn(system=WM_SYSTEM, user="이 사진에 워터마크나 썸네일 문구가 있는가?", schema=R6.WM_SCHEMA, model=model, effort="low",
                  images=[file])
    if not getattr(res, "ok", False) or not isinstance(res.data, dict):
        return {"ok": False, "error": getattr(res, "error", None), "cost_usd": getattr(res, "cost_usd", 0.0) or 0.0}
    return {"ok": True, **res.data, "cost_usd": res.cost_usd or 0.0}


def watermark_check(file: str, call_fn: Callable[..., Any], model: str) -> dict[str, Any]:
    """연예 R6.watermark_check와 같은 흐름 (가장자리 띠만 잘라 다시 검사, 최대 R6.CROP_TRIES번, 얼굴이 잘리면 못 씀). 검사 문구만 패션용."""
    r = wm_once(file, call_fn, model)
    cur, cost, crops = file, r.get("cost_usd") or 0.0, []
    try:
        w, h = image_size(file)
        orig_area = (w or 0) * (h or 0)
    except Exception:
        orig_area = 0
    while r.get("ok") and "있음" in (r.get("found"), r.get("overlay")) and len(crops) < R6.CROP_TRIES:
        edge = r.get("edge") or "가운데"
        if edge in ("가운데", "없음"):
            break
        out = str(Path(file).with_name(f"{Path(file).stem}_crop{len(crops) + 1}.jpg"))
        size = R6.crop_edge(cur, edge, out, orig_area=orig_area)
        if size is None:
            break
        crops.append({"edge": edge, "size": list(size)})
        cur = out
        r = wm_once(cur, call_fn, model)
        cost += r.get("cost_usd") or 0.0
        if r.get("ok") and r.get("face_ok") == "아니오":
            r = dict(r, found="있음", edge="가운데", where=f"잘라 내면 얼굴이 잘림 ({edge})")
            break
    out = dict(r, cost_usd=cost, crops=crops)
    if crops and r.get("ok") and r.get("found") == "없음" and r.get("overlay") == "없음":
        out.update(crop_file=cur.replace("\\", "/"), crop_size=crops[-1]["size"])
    return out


def wm_reject(r: dict[str, Any]) -> str | None:
    if not r.get("ok"):
        return "워터마크 검사 실패"
    if r.get("found") == "있음":
        return "워터마크 (잘라도 남음)" if r.get("crops") else "워터마크 (가운데라 못 자름)"
    if r.get("overlay") == "있음":
        return "얹은 문구"
    if (r.get("panels") or 1) >= R6.COLLAGE_PANELS:
        return "콜라주"
    return None


def near_dups(items: list[dict[str, Any]]) -> list[tuple[int, int]]:
    """dHash 거리가 DUP_MAX 이하인 쌍 (i, j) — 크기·압축만 다른 같은 사진."""
    hs = [dhash(x["file"]) for x in items]
    return [(i, j) for i in range(len(items)) for j in range(i + 1, len(items))
            if hs[i] is not None and hs[j] is not None and bin(hs[i] ^ hs[j]).count("1") <= DUP_MAX]


def sha256(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ------------------------------------------------------------------ 상품 사진끼리 비교 (2026-12-30)
PRODUCT_SYS = """너는 상품 사진 검수자다. 같은 제품의 상품 사진이라고 모은 사진 여러 장을 받는다(번호는 받은 순서).
글로 된 제품 설명만 보고 통과시킨 사진들이라, 같은 브랜드의 다른 모델이 섞여 있을 수 있다.
사진끼리 직접 비교해서 같은 모델·같은 색인 것끼리 묶는다.
- 모양(실루엣·굽·앞코·끈·밑창·주머니·깃·무늬)이 다르면 다른 모델이다. 브랜드가 같아도, 색이 비슷해도 다른 묶음이다.
- 색만 다른 같은 모델도 다른 묶음이다.
- 같은 제품을 다른 각도에서 찍은 것은 같은 묶음이다.
모든 사진을 어느 한 묶음에 넣는다. 묶음마다 무엇인지 한 줄로 적는다(what)."""
PRODUCT_SCHEMA = {"type": "object", "properties": {"groups": {"type": "array", "items": {
    "type": "object", "properties": {"photos": {"type": "array", "items": {"type": "integer"}}, "what": {"type": "string"}},
    "required": ["photos", "what"], "additionalProperties": False}}}, "required": ["groups"], "additionalProperties": False}
_GENERIC = {"모델번호", "남성", "여성", "공용", "color", "the"}


def caption_names_product(caption: str, product: str, brand_words: tuple[str, ...] = ()) -> bool:
    """사진이 실린 페이지 제목에 제품 이름이 있는가. 긴 낱말(4자 이상) 1개 또는 낱말 2개가 겹치면 예.
    (발렌시아가 공식몰 '남성 슈즈' 목록 페이지의 러너 스니커즈가 스페이스 슈 상품 사진으로 통과한 일을 막는다)"""
    cap = (caption or "").lower()
    toks = {t for t in re.findall(r"[a-z]+|[가-힣]+", (product or "").lower()) if len(t) >= 2}
    toks -= _GENERIC | {w.lower() for w in brand_words if w}
    hit = [t for t in toks if t in cap]
    return any(len(t) >= 4 for t in hit) or len(hit) >= 2


def product_keep(groups: list[dict[str, Any]], prods: list[dict[str, Any]], product: str, brand_words: tuple[str, ...]) -> set[int]:
    """남길 상품 사진 번호(1부터). 기준 = 이 장면을 다룬 블로그 글에 실린 상품 사진이 가장 많은 묶음.
    블로그 상품 사진이 없으면, 페이지 제목에 제품 이름이 있는 사진이 든 묶음 중 가장 큰 것. 그것도 없으면 아무것도 안 남긴다."""
    gs = [set(k for k in (g.get("photos") or []) if 1 <= k <= len(prods)) for g in groups]
    gs = [g for g in gs if g]
    if not gs:
        return set()
    blog = lambda g: sum(prods[k - 1].get("origin") == "blog" for k in g)
    named = lambda g: sum(caption_names_product(prods[k - 1].get("caption") or "", product, brand_words) for k in g)
    if any(blog(g) for g in gs):
        return max(gs, key=lambda g: (blog(g), named(g), len(g)))
    if any(named(g) for g in gs):
        return max(gs, key=lambda g: (named(g), len(g)))
    return set()


# ------------------------------------------------------------------ 검수
class Reviewer:
    def __init__(self, call_fn: Callable[..., Any], model: str = "claude-haiku-5-5", workers: int = 6,
                 history: Any = None, log: Callable[[str], None] = print, max_llm: int = 12) -> None:
        # 글감 여러 개를 같이 검수해도(photos/run.py) LLM을 한꺼번에 max_llm개까지만 부른다
        gate = threading.BoundedSemaphore(max_llm)

        def gated(*args: Any, **kw: Any) -> Any:
            with gate:
                return call_fn(*args, **kw)

        self.call, self.model, self.workers, self.history, self.log = gated, model, workers, history, log
        self.cost = 0.0
        self.calls = 0

    def pmap(self, fn, items):
        with ThreadPoolExecutor(max_workers=self.workers) as ex:
            return list(ex.map(fn, items))

    def _ask(self, system: str, user: str, schema: dict[str, Any], images: list[str], model: str | None = None) -> dict[str, Any]:
        res = self.call(system=system, user=user, schema=schema, model=model or self.model, effort="medium" if model else "low", images=images)
        self.cost += getattr(res, "cost_usd", 0.0) or 0.0
        self.calls += 1
        if not getattr(res, "ok", False) or not isinstance(res.data, dict):
            return {"ok": False, "error": getattr(res, "error", None)}
        return {"ok": True, **res.data}

    def _track(self, r: dict[str, Any]) -> dict[str, Any]:
        self.cost += r.get("cost_usd") or 0.0
        self.calls += 1
        return r

    def review(self, c: dict[str, Any], photos: list[dict[str, Any]], work: Path) -> dict[str, Any]:
        info = c.get("type") == "정보형"
        b = (c.get("m1") or {}).get("brand") or {}
        target = (f"스타: {c['person']}\n착장: {c['item']}\n장면: {c.get('scene_used') or c.get('scene')}\n"
                  + (f"제품 (상품컷 판단용): {b.get('brand')} {b.get('brand_en') or ''} {b.get('product') or ''}\n" if info else ""))
        photos = [p for p in photos if not p.get("split_from")]  # 반쪽은 이번 검수에서 새로 만든다 (구글로 채워 다시 검수할 때 겹치지 않게)
        # 0. 크기·비율·같은 파일·거의 같은 사진·이력
        seen_sha: dict[str, int] = {}
        for k, p in enumerate(photos, 1):
            p["n"] = k
            w, h = image_size(p["file"])
            p["width"], p["height"] = w or p.get("width"), h or p.get("height")
            if not w or min(w, h) < MIN_SIDE:
                p["reject"] = "작은 사진"
                continue
            if not R6.ratio_ok(p):
                p["reject"] = "이어 붙인 긴 이미지"
                continue
            p["sha256"] = sha256(p["file"])
            if p["sha256"] in seen_sha:
                p["reject"] = f"같은 사진 (#{seen_sha[p['sha256']]})"
                continue
            seen_sha[p["sha256"]] = k
            if self.history is not None and p["sha256"] in getattr(self.history, "images", {}) and self.history.use_count(p["sha256"]) > 0:
                p["reject"] = "우리 사진 이력과 겹침"
        live = [p for p in photos if not p.get("reject")]
        for i, j in near_dups(live):
            a, bb = live[i], live[j]
            if a.get("reject") or bb.get("reject"):
                continue
            small = a if (a["width"] or 0) * (a["height"] or 0) < (bb["width"] or 0) * (bb["height"] or 0) else bb
            small["reject"] = f"같은 사진 (#{(bb if small is a else a)['n']})"
        # 0-1. 검수할 사진을 REVIEW_MAX장으로 추린다 (블로그 글 사진 → 설명에 스타 이름 → 큰 사진). 넘치면 탈락
        names0 = {c.get("person_key") or "", *c["person"].replace(",", " ").split()}
        for p in sorted([p for p in photos if not p.get("reject")],
                        key=lambda p: (p.get("origin") == "google", not any(nm and nm in (p.get("caption") or "") for nm in names0),
                                       -(p.get("width") or 0) * (p.get("height") or 0)))[REVIEW_MAX:]:
            p["reject"] = f"장수 넘침 (검수는 {REVIEW_MAX}장까지)"
        # 1. 분류  2. 워터마크 (가장자리면 잘라 냄)
        def cls(p):
            user = target + f"\n사진이 실린 곳: {'쇼핑 검색' if p['origin'] == 'shop' else '블로그 글 ' + p['blog']}\n사진 설명: {p.get('caption') or '(없음)'}"
            return self._ask(CLASSIFY_SYS, user, CLASSIFY_SCHEMA, [p["file"]])

        def check(subset):
            for p, r in zip(subset, self.pmap(cls, subset)):
                p["classify"] = r
                p["kind"] = r.get("kind") or "분류 실패"
                p["reject"] = classify_reject(r, info)
                parent = by_n.get(p.get("split_from"))
                if (p["reject"] == "착장 확인 안 됨" and r.get("outfit_match") == "판단불가"
                        and parent and (parent.get("classify") or {}).get("outfit_match") == "맞음"):
                    # 같은 사진에서 자른 반쪽(뒷모습 등)은 원본의 착장 판정을 물려받는다 (2026-12-30 f04: 뒷모습이라 시스루가 안 보여 판단불가)
                    p["reject"] = None
                    p["outfit_from_parent"] = True
            alive = [p for p in subset if not p.get("reject")]
            for p, r in zip(alive, self.pmap(lambda p: self._track(watermark_check(p["file"], self.call, self.model)), alive)):
                p["watermark"] = {k: r.get(k) for k in ("found", "overlay", "where", "text", "panels", "edge", "crops")}
                p["reject"] = wm_reject(r)
                if not p["reject"] and r.get("crop_file"):   # 가장자리 워터마크를 잘라 낸 사본으로 바꿔 쓴다
                    p["orig_file"], p["file"] = p["file"], r["crop_file"]
                    p["width"], p["height"] = r["crop_size"]
        by_n = {p["n"]: p for p in photos}
        check([p for p in photos if not p.get("reject")])
        # 3. 같은 사람 (스타 사진만): 옷은 다 같으니 머리·문신·액세서리·배경으로 사람별로 묶고 그 스타의 묶음만 남긴다
        #    (2026-12-30 시험: 연예 Stage 6 ref_check는 '옷이 같으면 같음'이라 같은 드레스를 입은 다른 사람이 통과했다)
        def person_step():
            names = {c.get("person_key") or "", *c["person"].replace(",", " ").split()}
            stars = trim_stars([p for p in photos if not p.get("reject") and p["kind"] == "스타"], names, PERSON_MAX)
            if len(stars) >= 2:
                named = {k for k, p in enumerate(stars, 1) if any(nm and nm in (p.get("caption") or "") for nm in names)}
                ask = lambda: self._ask(PERSON_SYS, target + f"\n사진 {len(stars)}장. 설명에 스타 이름이 있는 사진: {sorted(named) or '없음'}",
                                        PERSON_SCHEMA, [p["file"] for p in stars], model=PERSON_MODEL)
                r = ask()
                r = r if r.get("ok") else ask()
                if not r.get("ok"):   # 사람 검사를 못 했으면 확인 없이 통과시키지 않는다: 블로그 글 사진과 이름이 적힌 사진만 남김
                    for k, p in enumerate(stars, 1):
                        if p.get("origin") != "blog" and k not in named:
                            p["reject"] = "사람 확인 안 됨 (검사 실패)"
                else:
                    main_g = main_person_group(r.get("groups") or [], len(stars), named)
                    unsure = set(r.get("unsure") or [])
                    for k, p in enumerate(stars, 1):
                        p["person_group"] = "스타 묶음" if k in main_g else ("판단불가" if k in unsure else "다른 묶음")
                        if k not in main_g:
                            p["reject"] = "다른 사람·다른 옷 (머리·옷·배경이 다름)" if k not in unsure else "사람 확인 안 됨"
        person_step()
        # 3-1. 2단 사진 자르기 (사람 검사 뒤, SPLIT_BELOW로 끌 수 있게 남겨 둠): 2칸짜리를 경계에서 잘라 두 장으로 다시 검사
        #      (2026-12-30 사용자 결정. 워터마크 자르기가 아니라 붙은 두 사진을 나누는 것)
        if sum(1 for p in photos if not p.get("reject")) < SPLIT_BELOW:
            halves = []
            # 칸 수는 분류·워터마크 두 검사 중 하나라도 2칸이면 (2026-12-30 f04: 같은 사진을 워터마크 검사가 한 번은 2칸, 한 번은 1칸으로 봄)
            for p in [p for p in photos if not p.get("reject") and not p.get("split_from")
                      and 2 in ((p.get("watermark") or {}).get("panels"), (p.get("classify") or {}).get("panels"))]:
                files = split_file(p["file"], work / "split", Path(p["file"]).stem)
                if not files:
                    continue
                ns = []
                for f in files:
                    w, h = image_size(str(f))
                    q = {k: p.get(k) for k in ("origin", "blog", "post_url", "src", "caption")}
                    q.update(file=str(f), n=len(photos) + len(halves) + 1, width=w, height=h, split_from=p["n"])
                    halves.append(q)
                    ns.append(q["n"])
                p["reject"] = f"2단 사진 → 잘라 씀 (#{ns[0]}·#{ns[1]})"
            if halves:
                photos.extend(halves)
                check(halves)
                person_step()  # 반쪽도 같은 사람 검사를 다시 받는다 (2단 비교 사진의 다른 사람 반쪽 거르기)
                # 뒷모습 반쪽은 '사람 확인 안 됨'이 되기 쉽다. 짝 반쪽이 스타 묶음이면 같은 사진이니 통과 ('다른 사람'은 그대로 버림)
                for q in halves:
                    if q.get("reject") == "사람 확인 안 됨" and any(
                            o is not q and o.get("split_from") == q["split_from"] and o.get("person_group") == "스타 묶음" for o in halves):
                        q["reject"] = None
                        q["person_from_pair"] = True
        # 4. 같은 원본 (남은 사진끼리, dHash가 못 잡는 다른 자르기)
        live = [p for p in photos if not p.get("reject")]
        if len(live) >= 2:
            d = self._track(R6.duplicate_groups(live, self.call, self.model))
            for g in d.get("groups") or []:
                group = [live[k - 1] for k in g]
                keep = max(group, key=lambda x: (x["kind"] == "스타", (x["width"] or 0) * (x["height"] or 0)))
                for x in group:
                    if x is not keep:
                        x["reject"] = f"같은 원본 (#{keep['n']})"
        kept = [p for p in photos if not p.get("reject")]
        for p in kept:
            p["use"] = use_of(p.get("classify") or {})
        # 4-0. 상품 사진끼리 비교: 글 설명만 보고 통과한 다른 모델을 걸러 낸다 (2026-12-30 사용자 "이상한 사진이 들어있긴 하네")
        prods = [p for p in kept if p["use"] in ("상품 사진", "상품 확인용 (모델 화보)")][:12]
        if prods and any(p.get("origin") != "blog" for p in prods):
            bi = (c.get("m1") or {}).get("brand") or {}
            product, bw = str(bi.get("product") or ""), (str(bi.get("brand") or ""), str(bi.get("brand_en") or ""))
            if len(prods) >= 2:
                r = self._ask(PRODUCT_SYS, f"제품 설명: {bi.get('brand')} {product}\n사진 {len(prods)}장", PRODUCT_SCHEMA, [p["file"] for p in prods])
                groups = r.get("groups") if r.get("ok") else [{"photos": [k]} for k in range(1, len(prods) + 1)]
            else:
                groups = [{"photos": [1]}]
            keep_k = product_keep(groups, prods, product, bw)
            for k, p in enumerate(prods, 1):
                if k not in keep_k:
                    p["reject"] = "다른 제품 (기준 상품 사진과 다른 모델)" if keep_k else "다른 제품 (제품 이름 확인 안 됨)"
            kept = [p for p in photos if not p.get("reject")]
        # 4-1. 골라 쓰기 (스타 사진만. 상품 사진은 그대로)
        all_stars = [p for p in kept if p["use"] == "스타 사진"]
        stars = all_stars[:PICK_IN_MAX]
        for p in all_stars[PICK_IN_MAX:]:
            p["reject"] = f"장수 넘침 (최대 {PICK_MAX}장)"
        if len(stars) >= 2:
            r = self._ask(PICK_SYS, target + f"\n사진 {len(stars)}장. 글에 넣을 사진은 최대 {PICK_MAX}장",
                          PICK_SCHEMA, [p["file"] for p in stars])
            if r.get("ok"):
                use, drop = pick_plan(r, len(stars))
                by_k = {k: p for k, p in enumerate(stars, 1)}
                for k, best in drop.items():
                    by_k[k]["reject"] = f"비슷한 사진 (#{by_k[best]['n']})" if best else f"장수 넘침 (최대 {PICK_MAX}장)"
                g_of = {x: g for g in r.get("groups") or [] for x in (g.get("photos") or [])}
                for rank, k in enumerate(use, 1):
                    g = g_of.get(k) or {}
                    by_k[k]["pick"] = {"rank": rank, "framing": g.get("framing"), "place": g.get("place")}
        # 고르기가 실패해도 최대 장수는 넘기지 않는다
        for p in [p for p in photos if not p.get("reject") and p.get("use") == "스타 사진"][PICK_MAX:]:
            p["reject"] = f"장수 넘침 (최대 {PICK_MAX}장)"
        kept = [p for p in photos if not p.get("reject")]
        # 5. 대표 1:1 — 스타 사진 우선, 큰 순
        main = None
        star_kept = sorted([p for p in kept if p["use"] == "스타 사진"],
                           key=lambda x: ((x.get("classify") or {}).get("face_visible") != "예", (x.get("pick") or {}).get("rank", 99),
                                          -(x["width"] or 0) * (x["height"] or 0)))
        if len(star_kept) > 1:   # 눌러 보고 싶은 대표 사진 순위 (Opus, 글감마다 1번). 실패하면 지금 순서 그대로
            top = star_kept[:MAIN_SHOWN]
            r = self._ask(MAIN_SYS, target + f"\n사진 {len(top)}장의 순위를 매겨라(대표 사진으로 좋은 순).",
                          MAIN_SCHEMA, [p["file"] for p in top], model=PERSON_MODEL)
            rank = [top[k - 1] for k in dict.fromkeys(r.get("ranking") or []) if isinstance(k, int) and 1 <= k <= len(top)] if r.get("ok") else []
            star_kept = rank + [p for p in star_kept if p not in rank]
        order = star_kept + [p for p in kept if p["use"] == "상품 사진"]
        usable = [p for p in kept if p["use"] != "상품 확인용 (모델 화보)"]
        if order:
            mi = {"n": order[0]["n"], "alternatives": [p["n"] for p in order[1:4]]}
            sq = square_main(mi, order, self.call, self.model, work, c["id"],
                             system=MAIN_SQUARE_SYS.replace("{item}", c.get("item") or "착장"), tight=MAIN_TIGHT)
            self.cost += sq.get("cost_usd") or 0.0
            self.calls += len(sq.get("tried") or [])
            main = {k: sq.get(k) for k in ("ok", "n", "file", "tried")}
        enough, decision = judge(kept)
        # 6. 보태는 사진: 본문 사진이 적으면 같은 스타의 다른 자리 사진 2~3장 (같은 종류의 자리·옷일 때만)
        #    2026-12-31 사용자 "장도연이 다른 시상식에서는 어떤 드레스 입었는지 2~3장", "시상식 하는데 갑자기 낚시 옷이 나오면 안 되잖어"
        n_star = sum(1 for p in kept if p["use"] == "스타 사진")
        if enough and n_star < EXTRA_BELOW:
            names_x = {c.get("person_key") or "", *c["person"].replace(",", " ").split()}
            cands = extra_candidates(photos, names_x)
            refs = [p for p in star_kept[:2]]
            if cands and refs:
                user = (target + f"\n기준 사진 {len(refs)}장 다음에 후보 {len(cands)}장.\n"
                        + "\n".join(f"후보 {k}: {p.get('caption')}" for k, p in enumerate(cands, 1)))
                r = self._ask(EXTRA_SYS, user, EXTRA_SCHEMA, [p["file"] for p in refs + cands], model=PERSON_MODEL)
                for k, ev, outfit in (extra_plan(r.get("items") or [], cands) if r.get("ok") else []):
                    p = cands[k - 1]
                    w = self._track(watermark_check(p["file"], self.call, self.model))
                    if wm_reject(w):
                        continue
                    if w.get("crop_file"):
                        p["orig_file"], p["file"] = p["file"], w["crop_file"]
                        p["width"], p["height"] = w["crop_size"]
                    p["was_reject"], p["reject"] = p["reject"], None
                    p["use"], p["extra"] = "보탬 사진", {"event": ev, "outfit": outfit}
                kept = [p for p in photos if not p.get("reject")]
                usable = [p for p in kept if p["use"] != "상품 확인용 (모델 화보)"]
        return {
            "id": c["id"], "person": c["person"], "item": c["item"], "type": c.get("type"),
            "total": len(photos), "kept": len(usable), "enough": enough, "decision": decision,
            "by_kind": dict(Counter(p.get("kind") or "검수 전 탈락" for p in photos)),
            "kept_by_use": dict(Counter(p["use"] for p in kept)),
            "rejects": dict(Counter(p["reject"].split(" (#")[0] for p in photos if p.get("reject"))),
            "main": main, "photos": photos,
        }
