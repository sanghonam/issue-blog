# -*- coding: utf-8 -*-
"""설정·날짜 유틸.

- load_config(): sources.yaml 로드 + settings 기본값 병합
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
DEFAULT_SOURCES_PATH = PROJECT_ROOT / "sources.yaml"

DEFAULT_SETTINGS: dict[str, Any] = {
    "timezone": "Asia/Seoul",
    "posts_per_day": 5,
    "cluster_window_hours": 72,
    "body_excerpt_chars": 2500,
    "news": {
        "enabled": True,
        "ranking_sources": ["most_viewed", "five_minutes", "sympathy"],
        "trend_keywords": True,
        "newsstand_ct6": False,
        "newsstand_rounds": 2,
        "fetch_article_body": True,
        "body_top_n": 15,
    },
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
    "scoring": {
        "heat_weights": {"reach": 40, "spread": 25, "velocity": 20, "substance": 15},
        "pick_weights": {"heat": 0.6, "opportunity": 0.4},
        "candidate_ratio": 4,
        "anchor_ratio": 0.4,
        "reach_weights": {"most_viewed": 40, "five_minutes": 15, "sympathy": 20, "trend": 15},
        "blog_point": 5,
        "press_point": 2.5,
        "snapshot_interval_hours": 1,
    },
}


@dataclass(frozen=True)
class Config:
    """sources.yaml 로드 결과."""

    sources_path: Path
    root: Path
    blogs: list[dict[str, Any]]
    settings: dict[str, Any]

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


def load_config(path: str | Path | None = None) -> Config:
    """sources.yaml을 읽어 Config 반환.

    path 우선순위: 인자 > 환경변수 SOURCES_PATH > 프로젝트 루트 sources.yaml
    """
    source = Path(path) if path is not None else Path(os.environ.get("SOURCES_PATH", DEFAULT_SOURCES_PATH))
    source = source.resolve()
    if not source.is_file():
        raise FileNotFoundError(f"sources.yaml을 찾을 수 없습니다: {source}")

    with source.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError(f"sources.yaml 형식이 올바르지 않습니다(최상위 매핑 필요): {source}")

    raw_blogs = data.get("blogs") or []
    if not isinstance(raw_blogs, list):
        raise ValueError(f"sources.yaml 형식이 올바르지 않습니다: 'blogs'는 리스트여야 합니다: {source}")
    blogs = [_normalize_blog(raw, i) for i, raw in enumerate(raw_blogs)]
    ids = [b["id"] for b in blogs]
    dup = sorted({x for x in ids if ids.count(x) > 1})
    if dup:
        raise ValueError(f"sources.yaml에 중복 blog id가 있습니다: {dup}")

    settings = deep_merge(DEFAULT_SETTINGS, data.get("settings") or {})
    return Config(sources_path=source, root=source.parent, blogs=blogs, settings=settings)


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
