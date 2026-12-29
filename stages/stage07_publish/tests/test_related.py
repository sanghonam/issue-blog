# -*- coding: utf-8 -*-
"""Stage 07 Step 5 테스트: 같이 보면 좋은 글 고르기 (RSS·기록은 가짜)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stages.stage07_publish import related as rl  # noqa: E402

FEED = [  # 최근 순
    {"url": "u1", "title": "유재석 연예대상", "category": "스타·연예"},
    {"url": "u2", "title": "임옥서 사망", "category": "스타·연예"},
    {"url": "u3", "title": "강남역 맛집", "category": "맛집"},
    {"url": "u4", "title": "최준희 새 출발", "category": "스타·연예"},
    {"url": "u5", "title": "이효리 눈물", "category": "스타·연예"},
]
LOGS = [
    {"title": "유재석 연예대상", "tags": ["유재석", "놀면뭐하니"]},
    {"title": "임옥서 사망", "tags": ["임옥서"], "mood": "무거움"},
    {"title": "최준희 새 출발", "tags": ["최준희"]},
    {"title": "이효리 눈물", "tags": ["이효리", "저스트메이크업2"], "mood": "감동"},
]


def test_same_person_first_then_recent_and_no_heavy():
    got = rl.pick_related(FEED, LOGS, title="이효리 새 앨범", tags=["이효리"], mood="설렘")
    assert [g["url"] for g in got] == ["u5", "u1"]  # 같은 인물 → 최근 순, 무거운 글·맛집 제외


def test_excludes_self_and_needs_two():
    got = rl.pick_related(FEED, LOGS, title="유재석 연예대상", tags=["유재석"], mood="응원")
    assert "u1" not in [g["url"] for g in got] and len(got) == 2
    assert rl.pick_related(FEED[:2], LOGS, title="x", tags=["x"], mood=None) == []


def test_heavy_only_with_heavy():
    feed = FEED + [{"url": "u6", "title": "다른 사고", "category": "스타·연예"}]
    logs = LOGS + [{"title": "다른 사고", "tags": ["a"], "mood": "무거움"}]
    got = rl.pick_related(feed, logs, title="새 사고", tags=["b"], mood="무거움")
    assert [g["url"] for g in got] == ["u2", "u6"]


def test_log_posts_reads_all_dates(tmp_path):
    for d in ("2026-12-28", "2026-12-29"):
        p = tmp_path / d / "publish"
        p.mkdir(parents=True)
        (p / "a.json").write_text(json.dumps({"posts": {"i01": {"title": d}}}), encoding="utf-8")
    assert [r["title"] for r in rl.log_posts(tmp_path, "a")] == ["2026-12-28", "2026-12-29"]
