# -*- coding: utf-8 -*-
"""Stage 02 Step 3 테스트: run.py CLI + extract_report (가짜 LLM)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.jsonl import read_jsonl, write_jsonl  # noqa: E402
from common.llm import LlmResult  # noqa: E402
from stages.stage02_extract import run as run_mod  # noqa: E402

DATE = "2026-12-29"


def fake_call(fail=False):
    calls = []

    def call(*, system, user, schema, model, effort, timeout):
        calls.append({"model": model, "effort": effort, "timeout": timeout, "n": len(json.loads(user)["items"])})
        if fail:
            return LlmResult(ok=False, model=model, error="CLI 오류 401: Failed to authenticate.")
        rows = [{"id": it["id"], "people": ["수지"], "groups": [], "works": [], "event_type": "행사", "status": "보도",
                 "summary": "s", "key_facts": [], "importance": 2} for it in json.loads(user)["items"]]
        return LlmResult(ok=True, model=model, data={"items": rows}, usage={"input_tokens": 100, "output_tokens": 50,
                         "cache_read_input_tokens": 9000}, cost_usd=0.002, duration_ms=1500, text="")

    call.calls = calls
    return call


def setup_dir(tmp_path, n_news=3, n_posts=2):
    out = tmp_path / "out" / DATE
    write_jsonl(out / "news.jsonl", [{"id": f"news_{i}", "source_type": "news", "title": f"기사 {i}", "press": "P",
                                      "summary": "요약", "rank": i, "channels": ["most_viewed"]} for i in range(n_news)])
    write_jsonl(out / "posts.jsonl", [{"id": f"blog_{i}", "source_type": "blog", "title": f"글 {i}", "body_text": "본문"}
                                      for i in range(n_posts)])
    return out


def base_args(tmp_path, *extra):
    return ["--date", DATE, "--out-dir", str(tmp_path / "out"), "--cache-dir", str(tmp_path / "cache"), *extra]


def test_run_default_model_outputs(tmp_path):
    out = setup_dir(tmp_path)
    call = fake_call()
    code = run_mod.main(base_args(tmp_path, "--batch-size", "2"), call_fn=call)
    assert code == 0
    rows = read_jsonl(out / "extracted.jsonl")
    assert len(rows) == 5 and rows[0]["model"] == "claude-haiku-5-5"
    assert [c["n"] for c in call.calls] == [2, 2, 1]
    assert call.calls[0]["effort"] == "low" and call.calls[0]["timeout"] == 300
    report = json.loads((out / "extract_report.json").read_text(encoding="utf-8"))
    assert report["model"] == "claude-haiku-5-5" and report["ok"] == 5 and report["errors"] == 0
    assert report["calls"] == 3 and report["input"] == {"news": 3, "posts": 2, "dup_dropped": 0, "items": 5}
    assert report["tokens"]["cache_read"] == 27000 and abs(report["cost_usd"] - 0.006) < 1e-9
    raw = json.loads((out / "llm" / "extract" / "claude-haiku-5-5" / "batch_001.json").read_text(encoding="utf-8"))
    assert raw["ok"] and raw["ids"] == ["news_0", "news_1"] and raw["response"]["items"][0]["people"] == ["수지"]
    assert "[extract done]" in (out / "run.log").read_text(encoding="utf-8")


def test_run_explicit_model_suffix_and_limit(tmp_path):
    out = setup_dir(tmp_path)
    call = fake_call()
    code = run_mod.main(base_args(tmp_path, "--model", "claude-opus-5-5", "--limit", "3", "--effort", "medium"), call_fn=call)
    assert code == 0
    assert not (out / "extracted.jsonl").exists()
    rows = read_jsonl(out / "extracted.claude-opus-5-5.jsonl")
    assert len(rows) == 3 and rows[0]["model"] == "claude-opus-5-5"
    assert call.calls[0]["model"] == "claude-opus-5-5" and call.calls[0]["effort"] == "medium"
    assert (out / "extract_report.claude-opus-5-5.json").is_file()


def test_run_second_time_uses_cache(tmp_path):
    out = setup_dir(tmp_path)
    run_mod.main(base_args(tmp_path), call_fn=fake_call())
    call = fake_call()
    assert run_mod.main(base_args(tmp_path), call_fn=call) == 0
    assert call.calls == []
    report = json.loads((out / "extract_report.json").read_text(encoding="utf-8"))
    assert report["cache_hits"] == 5 and report["calls"] == 0


def test_run_missing_input_is_fatal(tmp_path):
    (tmp_path / "out" / DATE).mkdir(parents=True)
    assert run_mod.main(base_args(tmp_path), call_fn=fake_call()) == 2


def test_run_all_failed_is_fatal_but_writes_report(tmp_path):
    out = setup_dir(tmp_path, n_news=1, n_posts=0)
    assert run_mod.main(base_args(tmp_path), call_fn=fake_call(fail=True)) == 2
    rows = read_jsonl(out / "extracted.jsonl")
    assert rows[0]["extract_error"] and "401" in rows[0]["error"]
    report = json.loads((out / "extract_report.json").read_text(encoding="utf-8"))
    assert report["errors"] == 1 and report["failed_calls"] == 2


def test_run_without_claude_bin(tmp_path, monkeypatch):
    setup_dir(tmp_path)
    monkeypatch.setattr(run_mod, "find_claude_bin", lambda: None)
    assert run_mod.main(base_args(tmp_path)) == 2


def test_safe_name():
    assert run_mod.safe_name("claude-opus-5-5") == "claude-opus-5-5"
    assert run_mod.safe_name("a/b c") == "a_b_c"
