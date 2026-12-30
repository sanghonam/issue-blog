# -*- coding: utf-8 -*-
"""C12 설정값이 같다."""
import pytest

import harness as h
from conftest import assert_same, new_feature


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("SOURCES_PATH", raising=False)
    monkeypatch.delenv("ISSUE_TOPIC", raising=False)


def test_settings_same():
    assert_same(h.config_now()["settings"], h.golden("config")["settings"], "최종 settings")


def test_blogs_same():
    got, g = h.config_now(), h.golden("config")
    assert_same(got["blogs"], g["blogs"], "소스 블로그 목록")
    assert_same(got["enabled_blogs"], g["enabled_blogs"], "켜진 소스 블로그")


def test_config_root_is_project_root():
    assert h.config_now()["root"] == h.golden("config")["root"] == "<ROOT>"


@new_feature
def test_settings_same_with_topic_env(monkeypatch):
    monkeypatch.setenv("ISSUE_TOPIC", "entertain")
    assert_same(h.config_now(), h.golden("config"), "ISSUE_TOPIC=entertain 설정")


@new_feature
def test_unknown_topic_rejected(monkeypatch, tmp_path):
    from common.config import load_config
    monkeypatch.setenv("ISSUE_TOPIC", "no_such_topic")
    with pytest.raises((ValueError, FileNotFoundError)):
        load_config()
    run = h.load_script("stages/stage03_cluster/run.py", "_rf_stage03_unknown")
    assert run.main(["--date", h.D, "--out-dir", str(tmp_path)]) == 2  # 설정 오류와 같은 종료 코드
