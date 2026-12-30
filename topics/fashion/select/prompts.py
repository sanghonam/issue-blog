# -*- coding: utf-8 -*-
"""스타 패션 글감 고르기 — LLM 프롬프트·스키마 (F1 제목 판정, F2 블로그 맞춰 보기, F2 쇼핑 판정)."""
from __future__ import annotations

TITLE_SYS = (
    "너는 네이버 블로그 글 제목에서 '어떤 연예인이 무엇을 입었는지'를 뽑는다. 번호마다: person=연예인 이름(그룹명 포함 가능, "
    "여러 명이면 쉼표로, 없으면 빈 문자열), item=대표 아이템 하나를 '색+종류'로 짧게(예: '그레이 헤링본 코트'), scene=장면을 짧게"
    "(예: '뉴욕 여행', '가요대전 레드카펫', '공항 출국', '인스타 사복', 모르면 빈 문자열). 연예인 착장 글이 아니면 person을 비워라.")
TITLE_SCHEMA = {"type": "object", "properties": {"labels": {"type": "array", "items": {"type": "object", "properties": {
    "i": {"type": "integer"}, "person": {"type": "string"}, "item": {"type": "string"}, "scene": {"type": "string"}},
    "required": ["i", "person", "item", "scene"]}}}, "required": ["labels"]}

CHECK_SYS = (
    "너는 블로그 글 여러 개(B1, B2 …)를 읽고, 각 글이 '정해진 연예인의 정해진 착장'에 대해 무엇을 말하는지 뽑는다. "
    "글마다 머리에 [B번호] (블로그아이디, 발행일)이 있다. 글마다:\n"
    "about=그 연예인의 그 종류 아이템을 다루면 true.\n"
    "scene=글이 말하는 착용 장면(언제·어디서)을 짧게.\n"
    "기준 장면은 글 제목에서 짐작한 것이라 틀릴 수 있다. 먼저 이 착장을 다룬 글들이 **가장 많이 말하는 장면**을 정해 scene_used에 쓰고, "
    "same_scene=그 장면과 같은 날·같은 자리의 착장이면 true. 다른 날 옷·다른 행사면 false.\n"
    "scene_date=그 장면의 날짜를 YYYY-MM-DD로. **글 속에 적힌 날짜만 쓴다.** '12월 25일', '지난 25일', '어제', '오늘'처럼 "
    "적혀 있으면 그 글의 발행일로 계산한다. 행사 이름에 연도·회차가 있으면(예: 2024 AAA, 2026 가요대전) 그 행사 날짜를 쓴다. "
    "'최근', '요즘', '인스타그램에 올린 사진'처럼 날짜가 적혀 있지 않으면 발행일로 채우지 말고 빈 문자열.\n"
    "date_basis=scene_date를 어디서 얻었나: '적힌 날짜' | '상대 날짜'(어제·지난 ○일 등) | '행사 이름' | '없음'.\n"
    "old_scene=글이 이 장면을 **지난 일**로 말하면 true: 지난 연도가 붙은 행사('2024 AAA'), '작년', '지난해', '몇 달 전', "
    "'과거', '예전 사진', '○년 전'. '지난 25일'·'지난 주말'·'얼마 전'·'최근'·'요즘'처럼 최근을 가리키는 말, 과거 착장과 **비교**로만 꺼낸 말은 지난 일이 아니다. "
    "old_evidence=그 근거가 된 말을 짧게(없으면 빈 문자열).\n"
    "brand·brand_en·product·price=글이 **분명히** 밝힌 것만(글에 적힌 대로). '비슷한 제품'·'추천템'·'따라 입기'면 similar=true, "
    "brand는 비운다. 추측 금지.")
CHECK_SCHEMA = {"type": "object", "properties": {"scene_used": {"type": "string"}, "claims": {"type": "array", "items": {
    "type": "object", "properties": {
        "blog": {"type": "string"}, "about": {"type": "boolean"}, "scene": {"type": "string"}, "same_scene": {"type": "boolean"},
        "scene_date": {"type": "string"}, "date_basis": {"type": "string"}, "old_scene": {"type": "boolean"},
        "old_evidence": {"type": "string"}, "similar": {"type": "boolean"}, "brand": {"type": "string"},
        "brand_en": {"type": "string"}, "product": {"type": "string"}, "price": {"type": "string"}},
    "required": ["blog", "about", "scene", "same_scene", "scene_date", "date_basis", "old_scene", "old_evidence", "similar", "brand", "brand_en", "product", "price"]}}},
    "required": ["scene_used", "claims"]}

SHOP_SYS = (
    "너는 네이버 쇼핑 검색 결과 화면 글자를 읽고, 찾는 제품(브랜드+제품명)과 **같은 제품**이 있는지 판단한다. "
    "같은 브랜드의 같은 모델(제품명이 같거나 품번이 같음)이면 same=true. 색만 다른 것도 같은 모델로 본다. "
    "비슷한 다른 모델·다른 브랜드·광고는 아니다. same=true면: official_price=브랜드 공식몰·공식 입점처·백화점 판매처의 판매가"
    "(그런 판매처가 없으면 빈 문자열), low_price=가장 낮은 새 상품 판매가('원' 포함), seller=official_price를 낸 판매처(없으면 최저가 판매처), "
    "sold_out=모든 판매처가 품절·판매 종료면 true. 결과가 없거나 엉뚱하면 found=false. evidence=상품명 일부(50자).")
SHOP_SCHEMA = {"type": "object", "properties": {
    "found": {"type": "boolean"}, "same": {"type": "boolean"}, "official_price": {"type": "string"},
    "low_price": {"type": "string"}, "seller": {"type": "string"}, "sold_out": {"type": "boolean"},
    "evidence": {"type": "string"}},
    "required": ["found", "same", "official_price", "low_price", "seller", "sold_out", "evidence"]}
