# -*- coding: utf-8 -*-
"""연예 주제 — Stage 4 병합 프롬프트·응답 모양 (DESIGN §5 Stage 4, §9.3).
예전 stages/stage04_merge/merge.py에 있던 값을 그대로 옮김(2026-12-30)."""
from __future__ import annotations

from typing import Any

PROMPT_VERSION = "merge-v1"
ISSUE_STATUSES = ["보도", "공식입장", "루머", "의견/분석", "복합"]
HEAVY_EVENTS = {"사망", "사건사고"}
TITLE_MAX = 60
SUMMARY_MAX = 300
MAX_KEY_POINTS = 4
MAX_TITLES_IN_INPUT = 3
MAX_SUMMARIES_IN_INPUT = 2

SYSTEM_PROMPT = """너는 한국 연예 뉴스 편집자다. 입력은 오늘 수집한 기사·블로그 글을 규칙으로 1차 묶은 클러스터 목록이다.
할 일: 같은 '실제 사건'을 다룬 클러스터를 하나의 이슈로 합치고, 이슈마다 제목·요약을 쓴다.

병합 규칙
- 같은 사건이면 합친다: 같은 인물·같은 일인데 표현이나 분류만 다른 경우(예: 폭로와 그 반박, 같은 시상식 후보 소식과 수상 소식).
- 같은 인물이라도 다른 사건이면 합치지 않는다(예: 한 가수의 차트 기록과 기부 소식은 별개 이슈).
- 모든 cluster_id는 정확히 하나의 이슈에 들어가야 한다. 합칠 것이 없으면 클러스터 1개짜리 이슈로 둔다.

이슈 필드
- title: 60자 이내. 누가 무엇을 했는지 사실대로. 과장·낚시 표현 금지.
- summary: 2문장 이내. 확인된 사실과 공식 입장을 구분하고, 한쪽 주장은 '~라고 주장했다'로 쓴다.
- key_points: 핵심 사실 2~4개, 짧은 문장.
- status: 보도 / 공식입장 / 루머 / 의견/분석 / 복합(둘 이상 섞임).
- headline_people: 이슈의 주인공 1~3명(없으면 그룹이나 프로그램명).
- importance: 1~5. 대중적 파급력 기준.
입력에 없는 사실을 지어내지 않는다."""

ISSUE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "cluster_ids": {"type": "array", "items": {"type": "string"}},
        "title": {"type": "string"},
        "summary": {"type": "string"},
        "key_points": {"type": "array", "items": {"type": "string"}},
        "status": {"type": "string", "enum": ISSUE_STATUSES},
        "headline_people": {"type": "array", "items": {"type": "string"}},
        "importance": {"type": "integer", "minimum": 1, "maximum": 5},
    },
    "required": ["cluster_ids", "title", "summary", "key_points", "status", "headline_people", "importance"],
    "additionalProperties": False,
}
MERGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"issues": {"type": "array", "items": ISSUE_SCHEMA}},
    "required": ["issues"],
    "additionalProperties": False,
}
