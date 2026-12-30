# -*- coding: utf-8 -*-
"""Stage 02 extract 실행 진입점.

사용법:
    python stages/stage02_extract/run.py --date today
    python stages/stage02_extract/run.py --date 2026-12-29 --model claude-opus-5-5   # 모델 비교용

흐름: 설정 로드 → out/{date}/news.jsonl·posts.jsonl 읽기 → 항목 구성 → 배치 추출(claude -p)
→ extracted.jsonl·extract_report.json 저장 → run.log append

출력 (`--model`을 지정하면 파일명에 모델명이 붙음: extracted.{model}.jsonl):
    out/{date}/extracted.jsonl
    out/{date}/extract_report.json
    out/{date}/llm/extract/{model}/batch_NNN.json   배치별 입력·응답 원문

종료 코드: 0 = 정상(일부 항목 오류 포함), 2 = 입력 없음·claude 없음·전 항목 실패 등 치명적
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.config import KST, Config, load_config, resolve_date  # noqa: E402
from common.jsonl import read_jsonl, write_json, write_jsonl  # noqa: E402
from common.llm import call_claude, find_claude_bin  # noqa: E402
from common.topic import require_part  # noqa: E402
from stages.stage02_extract.extract import PROMPT_VERSION, build_items, extract_items  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="stage02_extract", description="뉴스·블로그 글별 구조화 추출 (Claude Code claude -p)")
    parser.add_argument("--date", default="today", help="대상 날짜: today 또는 YYYY-MM-DD (KST)")
    parser.add_argument("--model", default=None, help="추출 모델 (기본: settings.llm.extract_model). 지정 시 출력 파일명에 모델명을 붙임")
    parser.add_argument("--effort", default=None, help="claude --effort (기본: settings.llm.effort)")
    parser.add_argument("--batch-size", type=int, default=None, help="한 호출당 항목 수 (기본: settings.llm.batch_size)")
    parser.add_argument("--limit", type=int, default=None, help="앞에서 N개 항목만 (시험용)")
    parser.add_argument("--refresh", action="store_true", help="추출 캐시 무시")
    parser.add_argument("--sources", default=None, help="설정 파일 하나를 직접 줄 때 (기본: settings.yaml + topics/<주제>/topic.yaml)")
    parser.add_argument("--out-dir", default=None, help="출력 루트 (기본: out/<주제>/, 연예 out/entertain/)")
    parser.add_argument("--cache-dir", default=None, help="캐시 루트 (기본: data/cache/<주제>/)")
    return parser.parse_args(argv)


def append_log(log_path: Path, message: str) -> None:
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now(KST).isoformat(timespec='seconds')} {message}\n")
    except OSError:
        pass


def safe_name(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model).strip("_") or "model"


def output_paths(out_dir: Path, model: str, model_explicit: bool) -> tuple[Path, Path]:
    suffix = f".{safe_name(model)}" if model_explicit else ""
    return out_dir / f"extracted{suffix}.jsonl", out_dir / f"extract_report{suffix}.json"


def run_extract(config: Config, args: argparse.Namespace, call_fn: Callable[..., Any]) -> int:
    started = datetime.now(KST)
    started_mono = time.monotonic()
    date_iso = resolve_date(args.date).iso_date
    llm_cfg = config.settings.get("llm") or {}
    model = args.model or llm_cfg.get("extract_model")
    effort = args.effort or llm_cfg.get("effort")
    batch_size = args.batch_size or int(llm_cfg.get("batch_size") or 8)
    timeout = float(llm_cfg.get("timeout_sec") or 300)

    out_dir = (Path(args.out_dir) if args.out_dir else config.out_root) / date_iso
    cache_dir = (Path(args.cache_dir) if args.cache_dir else config.cache_root) / "extract"
    log_path = out_dir / "run.log"
    extracted_path, report_path = output_paths(out_dir, model, args.model is not None)

    news = read_jsonl(out_dir / "news.jsonl") if (out_dir / "news.jsonl").is_file() else []
    posts = read_jsonl(out_dir / "posts.jsonl") if (out_dir / "posts.jsonl").is_file() else []
    if not news and not posts:
        print(f"입력 없음: {out_dir}에 news.jsonl/posts.jsonl이 없습니다 (Stage 1 먼저 실행)", file=sys.stderr)
        append_log(log_path, f"[extract] fatal: no input model={model}")
        return 2

    items, dropped = build_items(news, posts, int(config.settings.get("body_excerpt_chars") or 2500))
    if args.limit is not None:
        items = items[: max(0, args.limit)]
    append_log(log_path, f"[extract start] model={model} effort={effort} items={len(items)} batch={batch_size} dup_dropped={dropped}")

    raw_dir = out_dir / "llm" / "extract" / safe_name(model)

    def on_batch(no: int, batch: list[dict[str, Any]], user: str, res: Any) -> None:
        write_json(raw_dir / f"batch_{no:03d}.json", {
            "batch": no,
            "ids": [it["id"] for it in batch],
            "ok": res.ok,
            "error": res.error,
            "duration_ms": res.duration_ms,
            "cost_usd": res.cost_usd,
            "usage": res.usage,
            "user": user,
            "response": res.data,
            "text": res.text,
        })
        print(f"  batch {no}: {'ok' if res.ok else 'FAIL'} {len(batch)}건 {res.duration_ms / 1000:.1f}s", flush=True)

    def bound_call(**kw: Any) -> Any:
        return call_fn(timeout=timeout, **kw)

    records, stats = extract_items(
        items,
        call_fn=bound_call,
        model=model,
        effort=effort,
        batch_size=batch_size,
        cache_dir=cache_dir,
        refresh=args.refresh,
        on_batch=on_batch,
        workers=int(llm_cfg.get("concurrency") or 4),  # 동시에 부를 배치 수 (settings.llm.concurrency)
    )
    write_jsonl(extracted_path, records)

    elapsed = time.monotonic() - started_mono
    report = {
        "date": date_iso,
        "model": model,
        "effort": effort,
        "prompt_version": PROMPT_VERSION,
        "started_at": started.isoformat(timespec="seconds"),
        "finished_at": datetime.now(KST).isoformat(timespec="seconds"),
        "elapsed_sec": round(elapsed, 1),
        "input": {"news": len(news), "posts": len(posts), "dup_dropped": dropped, "items": len(items)},
        "batch_size": batch_size,
        "calls": stats.calls,
        "failed_calls": stats.failed_calls,
        "cache_hits": stats.cache_hits,
        "retried_items": stats.retried_items,
        "ok": len(records) - stats.errors,
        "errors": stats.errors,
        "call_errors": stats.call_errors,
        "aborted": stats.aborted,
        "tokens": {
            "input": stats.input_tokens,
            "output": stats.output_tokens,
            "cache_read": stats.cache_read_tokens,
            "cache_creation": stats.cache_creation_tokens,
        },
        "cost_usd": round(stats.cost_usd, 6),
        "llm_sec": round(stats.llm_ms / 1000, 1),
        "output": extracted_path.name,
    }
    write_json(report_path, report)
    append_log(log_path, f"[extract done] model={model} ok={report['ok']} errors={stats.errors} calls={stats.calls} "
                         f"cache_hits={stats.cache_hits} cost=${stats.cost_usd:.4f} elapsed={elapsed:.1f}s")
    print(f"추출 완료: {extracted_path} (성공 {report['ok']} / 오류 {stats.errors}, 호출 {stats.calls}회, {elapsed:.1f}s)")

    if items and stats.errors == len(items):
        print(f"전 항목 추출 실패: {stats.call_errors[:1]}", file=sys.stderr)
        return 2
    return 0


def main(argv: list[str] | None = None, *, call_fn: Callable[..., Any] | None = None) -> int:
    args = parse_args(argv)
    try:
        config = load_config(args.sources)
        require_part(config.topic, "extract_prompt")  # 이 주제의 프롬프트가 없으면 멈춤 (DESIGN §9.5)
        resolve_date(args.date)
    except (FileNotFoundError, ValueError, OSError, yaml.YAMLError) as exc:
        print(f"설정 오류: {exc}", file=sys.stderr)
        return 2
    if call_fn is None:
        if not find_claude_bin():
            print("claude 실행 파일을 찾을 수 없습니다 (Claude Code 설치 또는 CLAUDE_BIN 설정)", file=sys.stderr)
            return 2
        call_fn = call_claude
    return run_extract(config, args, call_fn)


if __name__ == "__main__":
    sys.exit(main())
