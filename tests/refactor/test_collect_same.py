# -*- coding: utf-8 -*-
"""C1 수집 결과가 같다 (docs/archive/REFACTOR_ACCEPTANCE.md)."""
import pytest

import harness as h
from conftest import assert_same


@pytest.fixture(scope="module")
def collected(tmp_path_factory):
    return h.run_collect(tmp_path_factory.mktemp("collect"))


def test_collect_outputs_same(collected):
    g = h.golden("collect")
    assert collected["rc"] == g["rc"] == 0
    for key in ("news", "posts", "trend", "report"):
        assert_same(collected[key], g[key], f"수집 {key}")


def test_collect_requests_same(collected):
    assert_same(collected["requests"], h.golden("collect")["requests"], "보낸 요청 주소·순서")


def test_collect_cache_files_same(collected):
    g = h.golden("collect")
    assert_same(collected["cache_files"], g["cache_files"], "캐시 파일 이름·위치")
    assert_same(collected["out_files"], g["out_files"], "수집 출력 파일 이름·위치")


def test_collect_log_markers_same(collected):
    assert_same(collected["log_markers"], h.golden("collect")["log_markers"], "run.log 단계 표시")
