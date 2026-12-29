# -*- coding: utf-8 -*-
"""Claude Code 헤드리스(`claude -p`) 호출 래퍼.

설계: docs/DESIGN.md §4.4 (2026-12-29 변경: OpenAI 호환 API → Claude Code CLI)

- find_claude_bin(): claude 실행 파일 탐색 (Windows는 npm 래퍼 대신 claude.exe 직접)
- call_claude(): 시스템 프롬프트 + 사용자 메시지(stdin) + JSON 스키마 → LlmResult
  실패(인증·타임아웃·비정상 종료·JSON 파싱)는 예외 대신 ok=False 로 돌려준다.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

DEFAULT_TIMEOUT_SEC = 300
_EXE_REL = Path("node_modules") / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"


@dataclass
class LlmResult:
    """claude -p 호출 결과."""

    ok: bool
    data: Any = None  # 스키마 검증된 구조화 결과 (dict 등)
    text: str = ""  # 모델의 텍스트 응답(result)
    model: str = ""
    usage: dict[str, Any] = field(default_factory=dict)
    cost_usd: float = 0.0
    duration_ms: int = 0
    error: str | None = None
    raw: dict[str, Any] | None = None  # CLI JSON 원문 (디버깅용)
    retryable: bool = True  # False면 다시 불러도 같은 실패 (인증·CLI 버전·잘못된 요청 등 4xx)


def is_retryable_status(status: Any) -> bool:
    """API 오류 상태 코드가 재시도할 만한지. 408·429·5xx·알 수 없음은 재시도, 나머지 4xx는 중단."""
    try:
        code = int(status)
    except (TypeError, ValueError):
        return True
    return not (400 <= code < 500) or code in (408, 429)


def find_claude_bin(env: dict[str, str] | None = None, which: Callable[[str], str | None] = shutil.which) -> str | None:
    """claude 실행 파일 경로를 찾는다. 없으면 None.

    우선순위: CLAUDE_BIN → PATH의 claude.exe → npm 래퍼(claude.cmd) 옆 bin/claude.exe → PATH의 claude
    """
    env = os.environ if env is None else env
    explicit = (env.get("CLAUDE_BIN") or "").strip()
    if explicit:
        return explicit

    exe = which("claude.exe")
    if exe:
        return exe

    shim = which("claude.cmd") or which("claude")
    if shim:
        shim_path = Path(shim)
        if shim_path.suffix.lower() in {".cmd", ".ps1", ".bat", ""}:
            candidate = shim_path.parent / _EXE_REL
            if candidate.is_file():
                return str(candidate)
        return shim
    return None


def build_command(
    bin_path: str,
    *,
    system: str,
    schema: dict[str, Any] | None,
    model: str,
    effort: str | None = None,
) -> list[str]:
    """claude -p 명령 인자 리스트 (셸을 거치지 않음)."""
    cmd = [
        bin_path,
        "-p",
        "--model",
        model,
        "--tools",
        "",
        "--no-session-persistence",
        "--output-format",
        "json",
        "--system-prompt",
        system,
    ]
    if effort:
        cmd += ["--effort", effort]
    if schema is not None:
        cmd += ["--json-schema", json.dumps(schema, ensure_ascii=False)]
    return cmd


_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


def parse_json_text(text: str) -> Any:
    """텍스트 응답에서 JSON 추출 (코드펜스 제거, 첫 '{'~마지막 '}' 폴백). 실패 시 ValueError."""
    s = (text or "").strip()
    m = _FENCE_RE.match(s)
    if m:
        s = m.group(1).strip()
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        start, end = s.find("{"), s.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(s[start : end + 1])
            except json.JSONDecodeError:
                pass
    raise ValueError("JSON 응답을 파싱할 수 없습니다")


def parse_cli_output(stdout: str, model: str) -> LlmResult:
    """`--output-format json` 출력 한 덩어리를 LlmResult로 변환."""
    try:
        raw = json.loads(stdout)
    except json.JSONDecodeError:
        return LlmResult(ok=False, model=model, error=f"CLI 출력이 JSON이 아닙니다: {stdout[:200]!r}")
    if not isinstance(raw, dict):
        return LlmResult(ok=False, model=model, error="CLI 출력 형식이 올바르지 않습니다")

    usage = raw.get("usage") or {}
    model_usage = raw.get("modelUsage") or {}
    used_model = next(iter(model_usage), model) if isinstance(model_usage, dict) else model
    base = dict(
        model=used_model,
        text=str(raw.get("result") or ""),
        usage=usage if isinstance(usage, dict) else {},
        cost_usd=float(raw.get("total_cost_usd") or 0.0),
        duration_ms=int(raw.get("duration_ms") or 0),
        raw=raw,
    )
    if raw.get("is_error"):
        status = raw.get("api_error_status")
        msg = base["text"][:300] or raw.get("subtype") or "알 수 없는 오류"
        return LlmResult(ok=False, error=f"CLI 오류{f' {status}' if status else ''}: {msg}",
                         retryable=is_retryable_status(status), **base)

    data = raw.get("structured_output")
    if data is None:
        try:
            data = parse_json_text(base["text"])
        except ValueError as e:
            return LlmResult(ok=False, error=str(e), **base)
    return LlmResult(ok=True, data=data, **base)


Runner = Callable[..., subprocess.CompletedProcess]


def call_claude(
    *,
    system: str,
    user: str,
    schema: dict[str, Any] | None,
    model: str,
    effort: str | None = None,
    timeout: float = DEFAULT_TIMEOUT_SEC,
    bin_path: str | None = None,
    runner: Runner = subprocess.run,
) -> LlmResult:
    """claude -p 1회 호출. 어떤 실패도 예외 없이 LlmResult(ok=False)로 돌려준다."""
    bin_path = bin_path or find_claude_bin()
    if not bin_path:
        return LlmResult(ok=False, model=model, retryable=False,
                         error="claude 실행 파일을 찾을 수 없습니다 (CLAUDE_BIN 설정 또는 Claude Code 설치 필요)")

    cmd = build_command(bin_path, system=system, schema=schema, model=model, effort=effort)
    started = time.monotonic()
    # 프로젝트 CLAUDE.md/AGENTS.md가 프롬프트에 섞이지 않도록 프로젝트 밖 임시 폴더에서 실행
    with tempfile.TemporaryDirectory(prefix="issue_blog_llm_") as workdir:
        try:
            proc = runner(
                cmd,
                input=user.encode("utf-8"),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=workdir,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return LlmResult(ok=False, model=model, error=f"시간 초과 ({timeout:.0f}초)", duration_ms=int((time.monotonic() - started) * 1000))
        except OSError as e:
            return LlmResult(ok=False, model=model, retryable=False, error=f"claude 실행 실패: {e}")

    stdout = (proc.stdout or b"").decode("utf-8", errors="replace").strip()
    stderr = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
    if stdout:
        result = parse_cli_output(stdout, model)
        if proc.returncode != 0 and result.ok:
            result.ok = False
            result.error = f"비정상 종료 코드 {proc.returncode}"
        return result
    return LlmResult(ok=False, model=model, error=f"비정상 종료 코드 {proc.returncode}: {stderr[:300]}")
