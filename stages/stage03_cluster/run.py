# -*- coding: utf-8 -*-
"""Stage 03 cluster 실행 진입점.

사용법:
    python stages/stage03_cluster/run.py --date today
    python stages/stage03_cluster/run.py --date 2026-12-29 --input extracted.claude-opus-5-5.jsonl

흐름: 설정 로드 → out/{date}/extracted.jsonl 읽기 → 규칙 묶기 → clusters.json·cluster_report.json 저장 → run.log append

종료 코드: 0 = 정상, 2 = 입력 없음·설정 오류
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.config import KST, load_config, resolve_date  # noqa: E402
from common.jsonl import read_jsonl, write_json  # noqa: E402
from stages.stage03_cluster.cluster import build_clusters  # noqa: E402

TOP_IN_REPORT = 15


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="stage03_cluster", description="추출 결과를 같은 사건끼리 규칙으로 묶기")
    parser.add_argument("--date", default="today", help="대상 날짜: today 또는 YYYY-MM-DD (KST)")
    parser.add_argument("--input", default="extracted.jsonl", help="out/<주제>/{date}/ 안의 추출 파일 이름 (기본: extracted.jsonl)")
    parser.add_argument("--sources", default=None, help="설정 파일 하나를 직접 줄 때 (기본: settings.yaml + topics/<주제>/topic.yaml)")
    parser.add_argument("--out-dir", default=None, help="출력 루트 (기본: out/<주제>/, 연예 out/entertain/)")
    return parser.parse_args(argv)


def append_log(log_path: Path, message: str) -> None:
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now(KST).isoformat(timespec='seconds')} {message}\n")
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        config = load_config(args.sources)
        date_iso = resolve_date(args.date).iso_date
    except (FileNotFoundError, ValueError, OSError, yaml.YAMLError) as exc:
        print(f"설정 오류: {exc}", file=sys.stderr)
        return 2

    started = time.monotonic()
    out_dir = (Path(args.out_dir) if args.out_dir else config.out_root) / date_iso
    log_path = out_dir / "run.log"
    src = out_dir / args.input
    if not src.is_file():
        print(f"입력 없음: {src} (Stage 2 먼저 실행)", file=sys.stderr)
        append_log(log_path, f"[cluster] fatal: no input {args.input}")
        return 2

    window = float(config.settings.get("cluster_window_hours") or 72)
    records = read_jsonl(src)
    clusters, stats = build_clusters(records, window_hours=window)

    write_json(out_dir / "clusters.json", {"date": date_iso, "input": args.input, "window_hours": window, "clusters": clusters})
    report = {
        "date": date_iso,
        "input": args.input,
        "window_hours": window,
        **stats,
        "elapsed_sec": round(time.monotonic() - started, 2),
        "top_clusters": [
            {"id": c["id"], "size": c["size"], "subjects": c["subjects"], "event_types": c["event_types"],
             "news": c["news_count"], "blogs": c["blog_count"], "best_rank": c["best_rank"], "title": c["items"][0]["title"]}
            for c in clusters[:TOP_IN_REPORT]
        ],
    }
    write_json(out_dir / "cluster_report.json", report)
    append_log(log_path, f"[cluster] input={args.input} nodes={stats['nodes']} clusters={stats['clusters']} "
                         f"singletons={stats['singletons']} edges={sum(stats['edges_by_rule'].values())}")
    print(f"묶기 완료: {out_dir / 'clusters.json'} (항목 {stats['nodes']}건 → 클러스터 {stats['clusters']}개, 1건짜리 {stats['singletons']}개)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
