# -*- coding: utf-8 -*-
"""구조 개편 비교 테스트 공통 (docs/archive/REFACTOR_ACCEPTANCE.md). 구조 개편 중에 고치지 않는다."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness as h  # noqa: E402

TOPICS_READY = (h.ROOT / "topics").is_dir()
# 새 구조에서만 되는 조건(C12-b·C15·C18): topics/가 생기기 전에는 건너뛰고, 생기면 자동으로 돈다
new_feature = pytest.mark.skipif(not TOPICS_READY, reason="새 기능 조건 — 구조 개편 전(topics/ 없음)")


def first_diff(a: Any, b: Any, path: str = "") -> str | None:
    """처음 다른 곳의 경로와 두 값 (읽기 쉬운 실패 메시지용)."""
    if type(a) is not type(b):
        return f"{path or '/'}: 타입 다름 {type(a).__name__} ≠ {type(b).__name__}"
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b), key=str):
            if k not in a:
                return f"{path}/{k}: 새 결과에 없음"
            if k not in b:
                return f"{path}/{k}: 새 결과에만 있음"
            d = first_diff(a[k], b[k], f"{path}/{k}")
            if d:
                return d
        return None
    if isinstance(a, list):
        for k, (x, y) in enumerate(zip(a, b)):
            d = first_diff(x, y, f"{path}[{k}]")
            if d:
                return d
        if len(a) != len(b):
            return f"{path}: 길이 다름 {len(a)} ≠ {len(b)}"
        return None
    if a != b:
        sa, sb = json.dumps(a, ensure_ascii=False), json.dumps(b, ensure_ascii=False)
        return f"{path or '/'}: 새 결과 {sa[:300]} ≠ 기대 {sb[:300]}"
    return None


def assert_same(actual: Any, expected: Any, what: str) -> None:
    actual = h.jsonable(actual)
    if actual != expected:
        raise AssertionError(f"{what} 이 골든과 다름 → {first_diff(actual, expected)}")


@pytest.fixture(scope="session")
def golden_issues() -> dict[str, Any]:
    """C3 골든 issues.json (뒤 단계 테스트의 고정 입력)."""
    return h.golden("merge")["issues"]


@pytest.fixture(scope="session")
def golden_assembled() -> dict[str, Any]:
    return h.golden("assembled")
