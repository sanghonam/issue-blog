# -*- coding: utf-8 -*-
"""주제 고르기·불러오기 (docs/DESIGN.md §9).

주제마다 다른 것(수집기, 고르는 기준, 글쓰기 규칙, 소스 목록)은 topics/<주제>/에 있다.
주제는 환경변수 ISSUE_TOPIC으로 고른다(없으면 entertain). run_once.py --topic이 자식 단계에 넘긴다.
"""
from __future__ import annotations

import importlib
import os
import re
from pathlib import Path
from types import ModuleType

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TOPICS_DIR = PROJECT_ROOT / "topics"
DEFAULT_TOPIC = "entertain"
ENV_NAME = "ISSUE_TOPIC"
_NAME_RE = re.compile(r"^[a-z_][a-z0-9_]*$")  # 밑줄로 시작하면 시험 전용 주제


def check_name(name: str) -> str:
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise ValueError(f"주제 이름 형식이 올바르지 않습니다(영어 소문자·숫자·밑줄): {name!r}")
    return name


def current_topic() -> str:
    """지금 주제: 환경변수 ISSUE_TOPIC, 없거나 비어 있으면 entertain."""
    return check_name((os.environ.get(ENV_NAME) or "").strip() or DEFAULT_TOPIC)


def topic_dir(name: str) -> Path:
    return TOPICS_DIR / check_name(name)


def topic_file(name: str) -> Path:
    """주제 설정 파일 (소스 목록 + 주제 settings)."""
    return topic_dir(name) / "topic.yaml"


def load_topic(name: str) -> ModuleType:
    """topics.<name> 패키지. 수집기(.collect)가 있으면 함께 불러 속성으로 붙여 둔다."""
    if not topic_dir(name).is_dir():
        raise FileNotFoundError(f"주제가 없습니다: {name} ({topic_dir(name)})")
    mod = importlib.import_module(f"topics.{name}")
    if (topic_dir(name) / "collect").is_dir() or (topic_dir(name) / "collect.py").is_file():
        importlib.import_module(f"topics.{name}.collect")
    return mod


def require_part(name: str, part: str) -> None:
    """주제에 이 단계 몫(예: extract_prompt)이 있는지. 없으면 ValueError → 단계는 종료 코드 2 (DESIGN §9.5).
    지금 단계 코드는 연예 몫을 쓰므로, 몫이 없는 주제가 연예 값으로 도는 일을 여기서 막는다."""
    d = topic_dir(name)
    if not ((d / f"{part}.py").is_file() or (d / part).is_dir()):
        raise ValueError(f"주제 {name}에는 {part}가 아직 없습니다 (topics/{name}/)")


def settings_defaults(name: str) -> dict:
    """주제 코드 기본값 (설정 읽는 순서 2번, DESIGN §9.6). 없으면 빈 dict."""
    if not topic_dir(name).is_dir():
        raise FileNotFoundError(f"주제가 없습니다: {name} ({topic_dir(name)})")
    return dict(getattr(importlib.import_module(f"topics.{name}"), "SETTINGS_DEFAULTS", {}) or {})


def out_rel(name: str) -> Path:
    """프로젝트 루트 기준 출력 폴더: out/<주제>/ (연예도 out/entertain/, 2026-12-30 사용자 결정 — DESIGN §9.7)."""
    return Path("out") / check_name(name)


def cache_rel(name: str) -> Path:
    """프로젝트 루트 기준 캐시 폴더: data/cache/<주제>/."""
    return Path("data") / "cache" / check_name(name)


def lock_name(name: str) -> str:
    """잠금은 결과물이 아니라서 data/ 바로 아래 (연예 data/run_once.lock은 그대로)."""
    return "run_once.lock" if check_name(name) == DEFAULT_TOPIC else f"run_once.{name}.lock"


def out_root(name: str) -> Path:
    return PROJECT_ROOT / out_rel(name)


def cache_root(name: str) -> Path:
    return PROJECT_ROOT / cache_rel(name)


def lock_path(name: str) -> Path:
    return PROJECT_ROOT / "data" / lock_name(name)
