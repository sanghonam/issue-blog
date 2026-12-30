# -*- coding: utf-8 -*-
"""C13 run_once 단계 명령 · C14 --help · C15 --topic entertain."""
import pytest

import harness as h
from conftest import assert_same, new_feature


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("SOURCES_PATH", raising=False)
    monkeypatch.delenv("ISSUE_TOPIC", raising=False)


def test_run_once_commands_same(tmp_path, monkeypatch, golden_issues, golden_assembled):
    got = h.run_once_calls(tmp_path, [], monkeypatch, golden_issues, golden_assembled)["result"]
    assert_same(got, h.golden("run_once")["default"], "run_once(인자 없음)")


@pytest.mark.parametrize("name", [k for k in h.RUN_ONCE_VARIANTS if k != "default"])
def test_run_once_variants_same(name, tmp_path, monkeypatch, golden_issues, golden_assembled):
    got = h.run_once_calls(tmp_path, h.RUN_ONCE_VARIANTS[name], monkeypatch, golden_issues, golden_assembled)["result"]
    assert_same(got, h.golden("run_once")[name], f"run_once({name})")


@pytest.mark.parametrize("script", h.HELP_SCRIPTS)
def test_stage_help_same(script):
    got = h.help_text(script)
    assert got["rc"] == 0
    assert got["out"] == h.golden("help")[script]["out"], f"{script} --help 가 다름"


@new_feature
def test_run_once_topic_entertain_same(tmp_path, monkeypatch, golden_issues, golden_assembled):
    got = h.run_once_calls(tmp_path / "t", ["--topic", "entertain"], monkeypatch, golden_issues, golden_assembled)
    assert_same(got["result"], h.golden("run_once")["default"], "run_once --topic entertain")
    assert got["topic_env"] and all(t == "entertain" for t in got["topic_env"]), got["topic_env"]
    plain = h.run_once_calls(tmp_path / "p", [], monkeypatch, golden_issues, golden_assembled)
    assert all(t == "entertain" for t in plain["topic_env"]), plain["topic_env"]  # 인자 없어도 자식에 주제를 넘김
