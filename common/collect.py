# -*- coding: utf-8 -*-
"""수집기 입력·결과 모양 (docs/DESIGN.md §9.4).

주제의 수집기는 topics/<주제>/collect/에 collect(ctx) -> CollectResult 하나를 둔다.
날짜·저장 위치·캐시 위치·파일 쓰기·collect_report.json·run.log는 공통 틀(stages/stage01_collect/run.py)이 한다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

# Stage 2가 읽는 항목 한 건의 필수 필드 (DESIGN §9.4)
ITEM_REQUIRED = ("id", "source_type", "title", "url", "published_at", "fetched_at")


@dataclass
class CollectContext:
    client: Any                      # common.http_client.HttpClient
    date_iso: str
    now: datetime
    settings: dict[str, Any]
    sources: list[dict[str, Any]]    # 주제 소스 목록 (연예: 켜진 블로그)
    cache_root: Path
    refresh: bool
    options: dict[str, Any]          # 실행 인자 (skip_news, skip_blogs, skip_bodies, skip_newsstand, body_top_n)
    log: Callable[[str], None]
    write: Callable[[str, Any], None] = lambda name, data: None  # 결과 파일을 바로 쓰기 (틀이 채움)
    config: Any = None               # common.config.Config (필요한 주제만)


@dataclass
class CollectResult:
    files: dict[str, Any] = field(default_factory=dict)   # 끝에 쓸 파일: 이름 → .jsonl이면 행 목록, .json이면 통째로
                                                          # (받자마자 쓰려면 ctx.write(이름, 데이터))
    report: dict[str, Any] = field(default_factory=dict)  # collect_report.json 본문 (date·시각은 틀이 붙임)
