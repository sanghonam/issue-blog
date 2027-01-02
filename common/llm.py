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
    stream: bool = False,
) -> list[str]:
    """claude -p 명령 인자 리스트 (셸을 거치지 않음). stream=True면 stream-json 입출력(이미지 입력용)."""
    cmd = [
        bin_path,
        "-p",
        "--model",
        model,
        "--tools",
        "",
        "--no-session-persistence",
        "--output-format",
        "stream-json" if stream else "json",
        "--system-prompt",
        system,
    ]
    if stream:
        cmd += ["--input-format", "stream-json", "--verbose"]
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


def image_message(text: str, images: list[str], max_side: int = 768) -> str:
    """stream-json 입력 1줄: 이미지(긴 변 max_side로 줄인 JPEG, base64) + 텍스트.

    사진이 2장 이상이면 사진마다 앞에 "[N번 사진]" 글자를 붙인다 — 모델이 순서를 눈으로 세다
    하나씩 밀려 답한 일이 있어서 (01-02 나연 대표 사진: 5장을 6장으로 세어 얼굴 잘린 안이 뽑힘)."""
    import base64
    import io

    from PIL import Image

    content: list[dict[str, Any]] = []
    for i, path in enumerate(images, 1):
        if len(images) > 1:
            content.append({"type": "text", "text": f"[{i}번 사진]"})
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((max_side, max_side))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=80)
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": base64.b64encode(buf.getvalue()).decode("ascii")}})
    content.append({"type": "text", "text": text})
    return json.dumps({"type": "user", "message": {"role": "user", "content": content}}, ensure_ascii=False) + "\n"


def last_result_line(stdout: str) -> str:
    """stream-json 출력에서 마지막 result 이벤트 줄(= json 출력과 같은 모양)."""
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if line.startswith("{") and '"type":"result"' in line.replace(" ", ""):
            return line
    return ""


Runner = Callable[..., subprocess.CompletedProcess]


def clean_text(s: str) -> str:
    """UTF-8로 못 바꾸는 깨진 문자(짝 잃은 서로게이트, 예: 이모지 반쪽 '\\ud83d')를 지운다.
    짝이 맞는 서로게이트는 원래 글자로 합친다 (2026-12-30 17:00 회차: 기사 페이지의 반쪽 이모지로 사진 단계가 멈춤)."""
    if not s:
        return s
    try:
        s.encode("utf-8")
        return s
    except UnicodeEncodeError:
        return s.encode("utf-16", "surrogatepass").decode("utf-16", "replace").replace("\ufffd", "")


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
    images: list[str] | None = None,
) -> LlmResult:
    """claude -p 1회 호출. 어떤 실패도 예외 없이 LlmResult(ok=False)로 돌려준다.
    images: 이미지 파일 경로 목록 — 있으면 stream-json으로 이미지와 user 텍스트를 함께 보낸다."""
    system, user = clean_text(system), clean_text(user)
    bin_path = bin_path or find_claude_bin()
    if not bin_path:
        return LlmResult(ok=False, model=model, retryable=False,
                         error="claude 실행 파일을 찾을 수 없습니다 (CLAUDE_BIN 설정 또는 Claude Code 설치 필요)")

    cmd = build_command(bin_path, system=system, schema=schema, model=model, effort=effort, stream=bool(images))
    if images:
        try:
            payload = image_message(user, images).encode("utf-8")
        except OSError as e:
            return LlmResult(ok=False, model=model, retryable=False, error=f"이미지 읽기 실패: {e}")
    else:
        payload = user.encode("utf-8")
    started = time.monotonic()
    # 프로젝트 CLAUDE.md/AGENTS.md가 프롬프트에 섞이지 않도록 프로젝트 밖 임시 폴더에서 실행
    with tempfile.TemporaryDirectory(prefix="issue_blog_llm_") as workdir:
        try:
            proc = runner(
                cmd,
                input=payload,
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
    if images and stdout:
        stdout = last_result_line(stdout)
    if stdout:
        result = parse_cli_output(stdout, model)
        if proc.returncode != 0 and result.ok:
            result.ok = False
            result.error = f"비정상 종료 코드 {proc.returncode}"
        return result
    return LlmResult(ok=False, model=model, error=f"비정상 종료 코드 {proc.returncode}: {stderr[:300]}")
