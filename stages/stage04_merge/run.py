# -*- coding: utf-8 -*-
"""Stage 04 merge 실행 진입점.

사용법:
    python stages/stage04_merge/run.py --date today
    python stages/stage04_merge/run.py --date 2026-12-29 --model claude-haiku-5-5 --posts 10
    python stages/stage04_merge/run.py --date 2026-12-29 --no-llm      # 규칙 결과만으로 이슈화

흐름: clusters.json → LLM 1회 병합(검증·보정) → 이슈 조립 → Heat·Opportunity → 화제성 관문 + 비율 슬롯 선별
     → issues.json·merge_report.json 저장 → run.log append

종료 코드: 0 = 정상(LLM 실패 폴백 포함), 2 = 입력 없음·설정 오류·claude 없음
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.config import KST, load_config, resolve_date  # noqa: E402
from common.jsonl import write_json  # noqa: E402
from common.llm import call_claude, find_claude_bin  # noqa: E402
from common.topic import require_part  # noqa: E402
from stages.stage04_merge.merge import merge_clusters  # noqa: E402
from stages.stage04_merge.score import score_issue, select_issues, simple_sum_pick  # noqa: E402

import json  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="stage04_merge", description="클러스터 병합·점수·발행 대상 선별")
    p.add_argument("--date", default="today", help="today 또는 YYYY-MM-DD (KST)")
    p.add_argument("--model", default=None, help="병합 모델 (기본: settings.llm.merge_model). 지정 시 출력 파일명에 모델명")
    p.add_argument("--effort", default=None)
    p.add_argument("--posts", type=int, default=None, help="하루 발행 편수 (기본: settings.posts_per_day)")
    p.add_argument("--no-llm", action="store_true", help="LLM 없이 클러스터 = 이슈")
    p.add_argument("--sources", default=None)
    p.add_argument("--out-dir", default=None)
    return p.parse_args(argv)


def append_log(log_path: Path, message: str) -> None:
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now(KST).isoformat(timespec='seconds')} {message}\n")
    except OSError:
        pass


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def safe_name(model: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in model)


def reference_now(out_dir: Path) -> datetime:
    """점수 기준 시각 = Stage 1 수집 종료 시각 (없으면 지금)."""
    rep = _read_json(out_dir / "collect_report.json") or {}
    for key in ("finished_at", "started_at"):
        try:
            return datetime.fromisoformat(rep[key])
        except (KeyError, TypeError, ValueError):
            continue
    return datetime.now(KST)


def run_merge(config: Any, args: argparse.Namespace, call_fn: Callable[..., Any] | None) -> int:
    started = time.monotonic()
    date_iso = resolve_date(args.date).iso_date
    settings = config.settings
    llm_cfg = settings.get("llm") or {}
    model = args.model or llm_cfg.get("merge_model")
    effort = args.effort or llm_cfg.get("effort")
    timeout = float(llm_cfg.get("timeout_sec") or 300)
    posts = args.posts if args.posts is not None else int(settings.get("posts_per_day") or 5)
    scoring = settings.get("scoring") or {}

    root_out = Path(args.out_dir) if args.out_dir else config.root / "out"
    out_dir = root_out / date_iso
    log_path = out_dir / "run.log"
    data = _read_json(out_dir / "clusters.json")
    if not isinstance(data, dict) or not isinstance(data.get("clusters"), list):
        print(f"입력 없음: {out_dir / 'clusters.json'} (Stage 3 먼저 실행)", file=sys.stderr)
        append_log(log_path, "[merge] fatal: no clusters.json")
        return 2
    clusters = data["clusters"]

    trends = (_read_json(out_dir / "trend_keywords.json") or {}).get("keywords") or []
    prev_date = (date.fromisoformat(date_iso) - timedelta(days=1)).isoformat()
    prev = _read_json(root_out / prev_date / "issues.json")
    prev_issues = prev.get("issues") if isinstance(prev, dict) else None
    now = reference_now(out_dir)

    def bound(**kw: Any) -> Any:
        return call_fn(timeout=timeout, **kw)

    use_llm = call_fn is not None and not args.no_llm
    append_log(log_path, f"[merge start] clusters={len(clusters)} model={model if use_llm else 'none'} posts={posts}")
    issues, info = merge_clusters(clusters, bound if use_llm else None, model, effort)
    scored = [score_issue(i, now=now, trend_keywords=trends, prev_issues=prev_issues, scoring=scoring) for i in issues]
    final, sel_info = select_issues(scored, posts, scoring)
    simple = simple_sum_pick(scored, posts, sel_info["pick_weights"])

    suffix = f".{safe_name(model)}" if (args.model and use_llm) else ""
    issues_path = out_dir / f"issues{suffix}.json"
    report_path = out_dir / f"merge_report{suffix}.json"
    write_json(issues_path, {"date": date_iso, "reference_time": now.isoformat(timespec="seconds"),
                             "model": model if use_llm else None, "selection": sel_info, "issues": final})
    if info.get("llm_used"):
        write_json(out_dir / "llm" / "merge" / f"{safe_name(model)}.json", info)

    selected = [i for i in final if i["selected"]]
    report = {
        "date": date_iso,
        "model": model if use_llm else None,
        "effort": effort if use_llm else None,
        "clusters": len(clusters),
        "issues": len(final),
        "llm": {k: info.get(k) for k in ("llm_used", "llm_ok", "fallback", "error", "cost_usd", "duration_ms", "usage", "fixes")},
        "merged_groups": info.get("merged_groups"),
        "selection": sel_info,
        "selected": [{"post_order": i["post_order"], "id": i["id"], "role": i["role"], "title": i["title"],
                      "heat": i["heat"], "opportunity": i["opportunity"], "pick_score": i["pick_score"]} for i in selected],
        "simple_sum_would_pick": [{"title": i["title"], "heat": i["heat"], "opportunity": i["opportunity"]} for i in simple],
        "elapsed_sec": round(time.monotonic() - started, 1),
        "output": issues_path.name,
    }
    write_json(report_path, report)
    append_log(log_path, f"[merge done] model={report['model']} clusters={len(clusters)} issues={len(final)} "
                         f"merged={len(info.get('merged_groups') or [])} fallback={info.get('fallback')} "
                         f"cost=${info.get('cost_usd') or 0:.4f}")
    print(f"병합 완료: {issues_path} (클러스터 {len(clusters)} → 이슈 {len(final)}, 선별 {len(selected)}편"
          f"{', LLM 실패로 규칙 결과 사용' if info.get('fallback') else ''})")
    for i in selected:
        print(f"  {i['post_order']}. [{i['role']}] {i['title']}  (화제성 {i['heat']} / 진입 {i['opportunity']})")
    return 0


def main(argv: list[str] | None = None, *, call_fn: Callable[..., Any] | None = None) -> int:
    args = parse_args(argv)
    try:
        config = load_config(args.sources)
        require_part(config.topic, "merge_prompt")  # 이 주제의 프롬프트가 없으면 멈춤 (DESIGN §9.5)
        require_part(config.topic, "pick")  # 고르는 기준도 주제 몫
        resolve_date(args.date)
    except (FileNotFoundError, ValueError, OSError, yaml.YAMLError) as exc:
        print(f"설정 오류: {exc}", file=sys.stderr)
        return 2
    if call_fn is None and not args.no_llm:
        if not find_claude_bin():
            print("claude 실행 파일을 찾을 수 없습니다 (Claude Code 설치 또는 CLAUDE_BIN 설정, 또는 --no-llm)", file=sys.stderr)
            return 2
        call_fn = call_claude
    return run_merge(config, args, call_fn)


if __name__ == "__main__":
    sys.exit(main())
