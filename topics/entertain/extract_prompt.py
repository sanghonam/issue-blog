# -*- coding: utf-8 -*-
"""연예 주제 — Stage 2 추출 프롬프트·사건 종류·응답 모양 (DESIGN §5 Stage 2, §9.3).
예전 stages/stage02_extract/extract.py에 있던 값을 그대로 옮김(2026-12-30). 바꾸면 PROMPT_VERSION도 올린다(캐시 키)."""
from __future__ import annotations

from typing import Any

PROMPT_VERSION = "extract-v2"

# 분류별 짧은 정의 — 프롬프트에 그대로 들어간다 (v2: 차트기록·시청률·기부선행 추가, DESIGN §5 Stage 2)
EVENT_DEFINITIONS: dict[str, str] = {
    "열애": "열애 사실·열애설·공개 연애",
    "결별": "연인과의 결별",
    "결혼": "결혼 발표·결혼식·예비 배우자 공개",
    "임신출산": "임신·출산 소식",
    "이혼": "이혼·이혼 소송",
    "컴백": "가수·그룹의 활동 재개(컴백)",
    "신곡": "싱글·신곡·음원 발표",
    "앨범": "앨범 발매·앨범 정보",
    "작품출연": "드라마·영화·예능 출연 확정·출연 중 활약",
    "캐스팅": "캐스팅 제안·검토·확정",
    "작품공개": "작품 첫 공개·방송 시작·종영·결말·예고편",
    "수상": "시상식 수상·후보 지명·표창",
    "차트기록": "음원·음반 차트 순위, 조회수, 판매량, 연속 1위 같은 기록",
    "시청률": "시청률·화제성 순위 등 작품 성적",
    "기부선행": "기부·봉사·후원 등 선행",
    "예능": "예능 프로그램 속 장면·에피소드 (특정 발언이 핵심이면 방송발언)",
    "방송발언": "방송·유튜브·인터뷰에서 한 고백·발언",
    "SNS": "본인 SNS 게시물·근황 사진·라이브",
    "사건사고": "음주운전·폭행·사고 등 사건",
    "법적분쟁": "소송·고소·계약 분쟁·재판",
    "논란": "태도·발언·과거 행적 등 논란",
    "건강": "부상·질병·수술·건강 상태",
    "사망": "별세·부고",
    "광고화보": "광고·화보·브랜드 모델",
    "행사": "시사회·팬미팅·콘서트·공항 등 행사 참석",
    "기타": "위 어디에도 맞지 않음 (연예와 무관한 글 포함)",
}
EVENT_TYPES = list(EVENT_DEFINITIONS)
STATUSES = ["보도", "공식입장", "루머", "의견/분석"]
DEFAULT_EVENT = "기타"
DEFAULT_STATUS = "보도"
MAX_KEY_FACTS = 3

_EVENT_LINES = "\n".join(f"  - {k}: {v}" for k, v in EVENT_DEFINITIONS.items())

SYSTEM_PROMPT = f"""너는 연예 이슈 분석가다. 반드시 JSON만 출력한다.

입력은 {{"items": [...]}} 형태이고 각 항목은 {{id, source_type(news|blog), title, text}}다.
모든 입력 항목마다 결과를 정확히 하나씩, 입력과 같은 id로 출력한다. 항목을 빠뜨리거나 합치지 않는다.

출력 필드:
- people: 이 글이 다루는 사건의 당사자만. 주인공, 상대방(연인·배우자·분쟁 상대), 사건의 피해자·가해자.
  - 지나가며 언급된 인물(출연진·후보 나열, 비교 대상, 다른 차트 순위의 가수, 진행자 등)은 넣지 않는다. 보통 1~3명.
  - 실명 또는 활동명만 쓴다. 직함·수식어·괄호 설명·프로그램 기수(예: "31기") 같은 접두어를 빼고, 띄어쓰기를 없앤다.
- groups: 공식 그룹명. 솔로 활동 글이라도 people에 넣은 인물의 소속 그룹이 글에서 확인되면 넣는다.
- works: 이 사건과 직접 관련된 드라마·영화·예능·앨범·곡 이름 (따옴표·괄호 없이).
- event_type: 아래 중 가장 맞는 하나:
{_EVENT_LINES}
- status: 아래 기준으로 하나:
  - 공식입장: 소속사·방송사·제작사·주최 측의 발표, 또는 본인이 SNS·방송·인터뷰에서 직접 밝힌 내용을 전하는 글. 기사로 전해졌어도 출처가 당사자 쪽이면 공식입장이다. (예: "소속사는 ~라고 밝혔다", 본인 SNS 게시물 소개, 방송에서의 고백)
  - 보도: 기자가 취재해 사실로 전하는 내용으로, 당사자 쪽 발표가 출처가 아닌 경우. (예: 시청률·차트 집계, 현장 목격, 수사 상황)
  - 루머: 확인되지 않은 의혹·열애설·네티즌 추측. 당사자가 부인했거나 답하지 않은 상태.
  - 의견/분석: 글쓴이의 해석·평가·정리·전망이 중심인 글.
- summary: 한국어 한 문장(80자 이내). 누가 무엇을 했는지 쓴다. 루머·보도는 "~라는 보도", "~라는 의혹"처럼 단정하지 않고, 공식입장은 "~라고 밝혔다"처럼 출처를 드러낸다.
- key_facts: 핵심 사실 최대 {MAX_KEY_FACTS}개, 각 한 문장. 입력 text에 있는 사실만 쓴다.
- importance: 1~5 정수. 5=사망·결혼·대형 사건사고/논란처럼 대중 전체의 화제, 4=주요 스타의 큰 소식, 3=일반적인 연예 소식, 2=작은 근황·홍보, 1=사소하거나 연예와 무관함.

규칙:
- 입력에 없는 사실을 지어내지 않는다. 모르면 빈 배열로 둔다.
- 연예와 무관한 글(정치·시사 등)은 event_type을 "기타", importance를 1로 한다.
- 출력은 JSON 객체 하나({{"items": [...]}})뿐이다."""

ITEM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "people": {"type": "array", "items": {"type": "string"}},
        "groups": {"type": "array", "items": {"type": "string"}},
        "works": {"type": "array", "items": {"type": "string"}},
        "event_type": {"type": "string", "enum": EVENT_TYPES},
        "status": {"type": "string", "enum": STATUSES},
        "summary": {"type": "string"},
        "key_facts": {"type": "array", "items": {"type": "string"}},
        "importance": {"type": "integer", "minimum": 1, "maximum": 5},
    },
    "required": ["id", "people", "groups", "works", "event_type", "status", "summary", "key_facts", "importance"],
}
BATCH_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": ITEM_SCHEMA}},
    "required": ["items"],
}
