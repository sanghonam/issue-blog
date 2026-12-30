# -*- coding: utf-8 -*-
"""common/llm.py 단위 테스트 (Stage 02 Step 1) — 실제 claude 호출 없음."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from common.config import load_config
from common.llm import (
    build_command,
    call_claude,
    find_claude_bin,
    parse_cli_output,
    parse_json_text,
)

SCHEMA = {"type": "object", "properties": {"people": {"type": "array", "items": {"type": "string"}}}, "required": ["people"]}


def _cli_json(**over):
    base = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "duration_ms": 1471,
        "result": "인물은 아이유입니다.",
        "structured_output": {"people": ["아이유"]},
        "total_cost_usd": 0.0012,
        "usage": {"input_tokens": 6, "output_tokens": 80, "cache_read_input_tokens": 5171},
        "modelUsage": {"claude-haiku-5-5": {}},
    }
    base.update(over)
    return json.dumps(base, ensure_ascii=False).encode("utf-8")


class FakeRunner:
    def __init__(self, stdout=b"", stderr=b"", returncode=0, exc=None):
        self.stdout, self.stderr, self.returncode, self.exc = stdout, stderr, returncode, exc
        self.calls = []

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        if self.exc:
            raise self.exc
        return subprocess.CompletedProcess(cmd, self.returncode, self.stdout, self.stderr)


def test_build_command_no_shell_and_options():
    cmd = build_command("claude.exe", system="시스템", schema=SCHEMA, model="claude-haiku-5-5", effort="low")
    assert cmd[:2] == ["claude.exe", "-p"]
    assert cmd[cmd.index("--model") + 1] == "claude-haiku-5-5"
    assert cmd[cmd.index("--tools") + 1] == ""
    assert cmd[cmd.index("--effort") + 1] == "low"
    assert json.loads(cmd[cmd.index("--json-schema") + 1]) == SCHEMA
    assert "--no-session-persistence" in cmd
    no_schema = build_command("claude", system="s", schema=None, model="m")
    assert "--json-schema" not in no_schema and "--effort" not in no_schema


def test_call_claude_success_uses_stdin_and_temp_cwd():
    runner = FakeRunner(stdout=_cli_json())
    res = call_claude(system="s", user="아이유가 앨범을 냈다", schema=SCHEMA, model="claude-haiku-5-5", bin_path="claude.exe", runner=runner)
    assert res.ok and res.data == {"people": ["아이유"]}
    assert res.model == "claude-haiku-5-5"
    assert res.cost_usd == 0.0012 and res.duration_ms == 1471
    assert res.usage["output_tokens"] == 80
    cmd, kw = runner.calls[0]
    assert kw["input"] == "아이유가 앨범을 냈다".encode("utf-8")
    project_root = Path(__file__).resolve().parents[1]
    assert not Path(kw["cwd"]).resolve().is_relative_to(project_root)


def test_call_claude_is_error_401():
    runner = FakeRunner(stdout=_cli_json(is_error=True, api_error_status=401, result="Failed to authenticate.", structured_output=None))
    res = call_claude(system="s", user="u", schema=SCHEMA, model="m", bin_path="x", runner=runner)
    assert not res.ok
    assert "401" in res.error and "authenticate" in res.error


def test_call_claude_timeout_and_oserror():
    res = call_claude(system="s", user="u", schema=None, model="m", bin_path="x", runner=FakeRunner(exc=subprocess.TimeoutExpired("x", 5)), timeout=5)
    assert not res.ok and "시간 초과" in res.error
    res = call_claude(system="s", user="u", schema=None, model="m", bin_path="x", runner=FakeRunner(exc=FileNotFoundError("없음")))
    assert not res.ok and "실행 실패" in res.error


def test_call_claude_nonzero_exit():
    res = call_claude(system="s", user="u", schema=None, model="m", bin_path="x", runner=FakeRunner(stderr=b"boom", returncode=1))
    assert not res.ok and "1" in res.error and "boom" in res.error
    res = call_claude(system="s", user="u", schema=SCHEMA, model="m", bin_path="x", runner=FakeRunner(stdout=_cli_json(), returncode=3))
    assert not res.ok and "3" in res.error


def test_call_claude_without_bin(monkeypatch):
    monkeypatch.setattr("common.llm.find_claude_bin", lambda: None)
    res = call_claude(system="s", user="u", schema=None, model="m")
    assert not res.ok and "찾을 수 없습니다" in res.error


def test_parse_cli_output_fallback_to_text_json():
    out = _cli_json(structured_output=None, result='```json\n{"people": ["수지"]}\n```').decode("utf-8")
    res = parse_cli_output(out, "m")
    assert res.ok and res.data == {"people": ["수지"]}
    bad = parse_cli_output(_cli_json(structured_output=None, result="모르겠습니다").decode("utf-8"), "m")
    assert not bad.ok and "파싱" in bad.error
    assert not parse_cli_output("not json", "m").ok


def test_parse_json_text_variants():
    assert parse_json_text('{"a": 1}') == {"a": 1}
    assert parse_json_text('```\n{"a": 2}\n```') == {"a": 2}
    assert parse_json_text('결과입니다: {"a": 3} 끝') == {"a": 3}


def test_find_claude_bin_priority(tmp_path):
    assert find_claude_bin(env={"CLAUDE_BIN": "C:/x/claude.exe"}, which=lambda n: None) == "C:/x/claude.exe"
    assert find_claude_bin(env={}, which=lambda n: "/p/claude.exe" if n == "claude.exe" else None) == "/p/claude.exe"
    # npm 래퍼 옆 bin/claude.exe
    shim = tmp_path / "claude.cmd"
    shim.write_text("@echo off")
    exe = tmp_path / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    assert find_claude_bin(env={}, which=lambda n: str(shim) if n == "claude.cmd" else None) == str(exe)
    assert find_claude_bin(env={}, which=lambda n: None) is None


def test_llm_settings_defaults():
    llm = load_config().settings["llm"]
    assert llm["extract_model"] == "claude-haiku-5-5"
    assert llm["merge_model"] == "claude-haiku-5-5"
    assert llm["batch_size"] == 8


def test_retryable_flag_by_status():
    from common.llm import is_retryable_status
    assert not is_retryable_status(400) and not is_retryable_status(401)
    assert is_retryable_status(429) and is_retryable_status(408) and is_retryable_status(529)
    assert is_retryable_status(None)
    res = parse_cli_output(_cli_json(is_error=True, api_error_status=400, result="too old", structured_output=None).decode("utf-8"), "m")
    assert not res.ok and not res.retryable
    res = parse_cli_output(_cli_json(is_error=True, api_error_status=529, result="overloaded", structured_output=None).decode("utf-8"), "m")
    assert not res.ok and res.retryable


def test_clean_text_drops_lone_surrogate():
    """기사 페이지의 반쪽 이모지가 섞여도 UTF-8로 보낼 수 있다 (2026-12-30 17:00 회차 실패)."""
    from common.llm import clean_text
    bad = "엑소 \ud83d 탈퇴"
    assert clean_text(bad) == "엑소  탈퇴"
    clean_text(bad).encode("utf-8")
    assert clean_text("웃음 \ud83d\ude02") == "웃음 😂"  # 짝이 맞으면 원래 이모지로
    assert clean_text("그대로 😊") == "그대로 😊"


def test_call_claude_with_lone_surrogate_does_not_crash():
    from common.llm import call_claude
    seen = {}
    def runner(cmd, input=None, **kw):
        seen["input"] = input
        raise OSError("가짜 실행")
    r = call_claude(system="s", user="반쪽 \ud83d", schema=None, model="haiku", bin_path="claude", runner=runner)
    assert not r.ok and "가짜 실행" in r.error
    assert seen["input"] == "반쪽 ".encode("utf-8")
