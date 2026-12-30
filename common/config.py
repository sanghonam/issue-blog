# -*- coding: utf-8 -*-
"""설정·날짜 유틸.

- load_config(): 설정 겹쳐 읽기 (DESIGN §9.6)
  공통 기본값 → 주제 기본값 → settings.yaml → topics/<주제>/topic.yaml
  파일을 직접 주거나 SOURCES_PATH가 있으면 예전처럼 그 파일 하나만 읽는다(기존 테스트·--sources 호환)
- resolve_date(): KST 기준 대상 날짜 확정
- load_env(): .env 로드 (선택)
"""
from __future__ import annotations

import copy
import os
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

KST = ZoneInfo("Asia/Seoul")
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCES_PATH = PROJECT_ROOT / "settings.yaml"  # 공통 설정 (2026-12-30: sources.yaml을 공통·주제로 나눔)

# 1. 공통 기본값 (주제와 상관없는 값)
COMMON_DEFAULTS: dict[str, Any] = {
    "timezone": "Asia/Seoul",
    "posts_per_day": 5,
    "cluster_window_hours": 72,
    "body_excerpt_chars": 2500,
    # LLM 호출 — Claude Code CLI `claude -p` (DESIGN §4.4, 2026-12-29)
    "llm": {
        "extract_model": "claude-haiku-5-5",
        "merge_model": "claude-haiku-5-5",
        "writer_model": "claude-opus-5-5",
        "qa_model": "claude-haiku-5-5",
        "effort": "low",
        "timeout_sec": 300,
        "batch_size": 8,
    },
}


@dataclass(frozen=True)
class Config:
    """sources.yaml 로드 결과."""

    sources_path: Path
    root: Path
    blogs: list[dict[str, Any]]
    settings: dict[str, Any]
    topic: str = "entertain"
    topic_path: Path | None = None  # topics/<주제>/topic.yaml (파일 하나만 읽은 경우 None)

    @property
    def out_root(self) -> Path:
        """출력 루트: out/<주제>/ (DESIGN §9.7). 파일 하나만 읽은 경우(--sources·SOURCES_PATH)는 예전처럼 그 파일 옆 out/."""
        from common.topic import out_rel
        return self.root / (out_rel(self.topic) if self.topic_path is not None else "out")

    @property
    def cache_root(self) -> Path:
        """캐시 루트: data/cache/<주제>/. 파일 하나만 읽은 경우는 그 파일 옆 data/cache/."""
        from common.topic import cache_rel
        return self.root / (cache_rel(self.topic) if self.topic_path is not None else Path("data") / "cache")

    @property
    def enabled_blogs(self) -> list[dict[str, Any]]:
        return [b for b in self.blogs if b.get("enabled", True)]


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """base를 복사한 뒤 override를 재귀 병합 (리스트·스칼라는 override로 교체)."""
    merged = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _normalize_blog(raw: Any, index: int) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"blogs[{index}]는 매핑이어야 합니다: {raw!r}")
    blog_id = str(raw.get("id") or "").strip()
    if not blog_id:
        raise ValueError(f"blogs[{index}]에 id가 없습니다")
    if "/" in blog_id or " " in blog_id:
        raise ValueError(f"blogs[{index}].id 형식이 올바르지 않습니다: {blog_id!r}")
    return {
        "id": blog_id,
        "name": str(raw.get("name") or blog_id),
        "enabled": bool(raw.get("enabled", True)),
        "categories": list(raw.get("categories") or []),
        "exclude_title": [str(x) for x in (raw.get("exclude_title") or [])],
    }


def _read_yaml(source: Path, label: str) -> dict[str, Any]:
    if not source.is_file():
        raise FileNotFoundError(f"{label}을 찾을 수 없습니다: {source}")
    with source.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError(f"{label} 형식이 올바르지 않습니다(최상위 매핑 필요): {source}")
    return data


def _read_blogs(data: dict[str, Any], source: Path) -> list[dict[str, Any]]:
    raw_blogs = data.get("blogs") or []
    if not isinstance(raw_blogs, list):
        raise ValueError(f"{source.name} 형식이 올바르지 않습니다: 'blogs'는 리스트여야 합니다: {source}")
    blogs = [_normalize_blog(raw, i) for i, raw in enumerate(raw_blogs)]
    ids = [b["id"] for b in blogs]
    dup = sorted({x for x in ids if ids.count(x) > 1})
    if dup:
        raise ValueError(f"{source.name}에 중복 blog id가 있습니다: {dup}")
    return blogs


def default_settings(topic: str) -> dict[str, Any]:
    """설정 읽는 순서 1·2번: 공통 기본값 + 주제 코드 기본값."""
    from common.topic import settings_defaults
    return deep_merge(COMMON_DEFAULTS, settings_defaults(topic))


def load_config(path: str | Path | None = None) -> Config:
    """설정을 읽어 Config 반환 (DESIGN §9.6).

    - 인자 path 또는 환경변수 SOURCES_PATH가 있으면: 그 파일 하나(blogs + settings)를 읽는다. root = 그 파일 폴더
    - 없으면: 주제(ISSUE_TOPIC, 기본 entertain)로 겹쳐 읽는다. root = 프로젝트 루트
      공통 기본값 → 주제 기본값 → settings.yaml → topics/<주제>/topic.yaml
    """
    from common.topic import current_topic, topic_file

    topic = current_topic()
    explicit = path if path is not None else os.environ.get("SOURCES_PATH")
    if explicit:
        source = Path(explicit).resolve()
        data = _read_yaml(source, "sources.yaml")
        blogs = _read_blogs(data, source)
        settings = deep_merge(default_settings(topic), data.get("settings") or {})
        return Config(sources_path=source, root=source.parent, blogs=blogs, settings=settings, topic=topic)

    tfile = topic_file(topic)
    if not tfile.is_file():
        raise FileNotFoundError(f"주제 설정을 찾을 수 없습니다: {topic} ({tfile})")
    common = _read_yaml(DEFAULT_SOURCES_PATH.resolve(), "settings.yaml")
    tdata = _read_yaml(tfile, "topic.yaml")
    settings = deep_merge(deep_merge(default_settings(topic), common.get("settings") or {}), tdata.get("settings") or {})
    return Config(sources_path=DEFAULT_SOURCES_PATH.resolve(), root=PROJECT_ROOT, blogs=_read_blogs(tdata, tfile),
                  settings=settings, topic=topic, topic_path=tfile)


@dataclass(frozen=True)
class ResolvedDate:
    """대상 날짜 (KST 기준)."""

    date: date
    iso_date: str  # "2026-12-23"
    yyyymmdd: str  # "20261223"


def resolve_date(value: str | None = "today", *, now: datetime | None = None) -> ResolvedDate:
    """'today' 또는 'YYYY-MM-DD'를 KST 날짜로 확정.

    - 'today': now(없으면 현재 시각)를 Asia/Seoul로 변환한 날짜
    - now는 timezone이 없으면 KST로 간주
    - 잘못된 형식은 ValueError
    """
    value = (value or "today").strip()
    if value.lower() == "today":
        if now is None:
            d = datetime.now(KST).date()
        else:
            d = (now.replace(tzinfo=KST) if now.tzinfo is None else now.astimezone(KST)).date()
    else:
        try:
            d = datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError as e:
            raise ValueError(f"날짜 형식은 'today' 또는 'YYYY-MM-DD'여야 합니다: {value!r}") from e
    return ResolvedDate(date=d, iso_date=d.strftime("%Y-%m-%d"), yyyymmdd=d.strftime("%Y%m%d"))


def load_env(root: str | Path | None = None) -> Path | None:
    """프로젝트 루트의 .env를 환경변수로 로드 (파일이 없으면 None)."""
    from dotenv import load_dotenv

    env_path = Path(root or PROJECT_ROOT) / ".env"
    if not env_path.is_file():
        return None
    load_dotenv(env_path, override=False)
    return env_path
