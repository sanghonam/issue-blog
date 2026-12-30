# -*- coding: utf-8 -*-
"""연예 주제 — 지금 돌고 있는 파이프라인 (docs/DESIGN.md §9, topics/entertain/README.md)."""
from __future__ import annotations

from typing import Any

NAME = "entertain"
TITLE = "연예"

# 설정 읽는 순서 2번: 주제 코드 기본값 (예전 common/config.py DEFAULT_SETTINGS의 연예 몫)
SETTINGS_DEFAULTS: dict[str, Any] = {
    "news": {
        "enabled": True,
        "ranking_sources": ["most_viewed", "five_minutes", "sympathy"],
        "trend_keywords": True,
        "newsstand_ct6": False,
        "newsstand_rounds": 2,
        "fetch_article_body": True,
        "body_top_n": 15,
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
