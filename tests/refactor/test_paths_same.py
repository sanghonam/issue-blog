# -*- coding: utf-8 -*-
"""C16 출력 파일 이름·위치가 같다."""
import pytest

import harness as h
from conftest import assert_same


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("SOURCES_PATH", raising=False)
    monkeypatch.delenv("ISSUE_TOPIC", raising=False)


def test_stage_output_files_same(tmp_path, golden_issues):
    assert_same(h.run_cluster(tmp_path / "c")["files"], h.golden("cluster")["files"], "Stage 3 출력 파일")
    assert_same(h.run_merge(tmp_path / "m")["files"], h.golden("merge")["files"], "Stage 4 출력 파일")
    got, g = h.render_files(tmp_path / "r", golden_issues), h.golden("render_files")
    assert got["rc"] == g["rc"] == 0
    assert_same(got["files"], g["files"], "Stage 5 출력 파일")
    assert_same(got["titles"], g["titles"], "Stage 5 초안 제목")


def test_run_once_paths_same(tmp_path, monkeypatch, golden_issues, golden_assembled):
    got = h.run_once_calls(tmp_path, [], monkeypatch, golden_issues, golden_assembled)["result"]
    g = h.golden("run_once")["default"]
    assert_same(got["files"], g["files"], "run_once 기록·초안 위치")
    assert got["lock_during_calls"] == g["lock_during_calls"] and all(g["lock_during_calls"]), "도는 동안 data/run_once.lock"
    assert got["lock_after"] is g["lock_after"] is False
    assert all(c["cwd"] == "<TMP>" for c in got["calls"]), "자식 단계는 프로젝트 루트에서 실행"
