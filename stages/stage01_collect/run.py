# -*- coding: utf-8 -*-
"""Stage 01 collect 실행 진입점.

사용법:
    python stages/stage01_collect/run.py --date today
    python stages/stage01_collect/run.py --date 2026-12-23 --skip-blogs --skip-newsstand

흐름: 설정 로드 → 뉴스(랭킹→트렌드→뉴스스탠드 병합→상위 본문) → 블로그(목록→본문)
→ 출력 저장(`out/{date}/`) → `collect_report.json` 작성 → `run.log` append

출력:
    out/{date}/news.jsonl           뉴스 기사 (스킵 시 기존 파일 유지)
    out/{date}/trend_keywords.json  트렌드 키워드 top 20
    out/{date}/posts.jsonl          소스 블로그 오늘 글
    out/{date}/collect_report.json  채널·블로그별 수집 건수/오류
    out/{date}/run.log              실행 로그 (append)

종료 코드: 0 = 정상(일부 채널/블로그 오류 포함), 2 = 설정 없음·형식 오류 등 치명적
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.config import Config, KST, load_config, resolve_date  # noqa: E402
from common.http_client import HttpClient  # noqa: E402
from common.jsonl import write_json, write_jsonl  # noqa: E402

from common.collect import CollectContext  # noqa: E402
from common.topic import load_topic  # noqa: E402


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="stage01_collect",
        description="네이버 연예 이슈 수집 (뉴스 랭킹 + 소스 블로그)",
    )
    parser.add_argument("--date", default="today", help="수집 대상 날짜: today 또는 YYYY-MM-DD (KST)")
    parser.add_argument("--skip-news", action="store_true", help="뉴스 수집 생략")
    parser.add_argument("--skip-blogs", action="store_true", help="블로그 수집 생략")
    parser.add_argument("--skip-newsstand", action="store_true", help="뉴스스탠드 ct6 병합 생략")
    parser.add_argument("--skip-bodies", action="store_true", help="본문(기사·블로그) 수집 생략")
    parser.add_argument("--refresh", action="store_true", help="캐시를 무시하고 재다운로드")
    parser.add_argument("--body-top-n", type=int, default=None, help="본문을 받을 상위 기사 수 (기본: settings.news.body_top_n)")
    parser.add_argument("--sources", default=None, help="설정 파일 하나를 직접 줄 때 (기본: settings.yaml + topics/<주제>/topic.yaml)")
    parser.add_argument("--out-dir", default=None, help="출력 루트 (기본: out/<주제>/, 연예 out/entertain/)")
    parser.add_argument("--cache-dir", default=None, help="캐시 루트 (기본: data/cache/<주제>/)")
    return parser.parse_args(argv)


# ---------------------------------------------------------------------------
# 로그
# ---------------------------------------------------------------------------


def append_log(log_path: Path, message: str, now: datetime) -> None:
    """run.log에 한 줄 append (원자성 불필요, 실패해도 수집은 계속)."""
    line = f"{now.isoformat(timespec='seconds')} {message}"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------------------
# 실행
# ---------------------------------------------------------------------------


def run_collect(
    client: HttpClient,
    config: Config,
    args: argparse.Namespace,
    *,
    now: datetime | None = None,
) -> int:
    """수집 1회 실행 (공통 틀). 수집 자체는 주제의 collect(ctx). 반환값은 종료 코드(0)."""
    now = now or datetime.now(KST)
    started_at = now.isoformat(timespec="seconds")
    started_mono = time.monotonic()

    date_info = resolve_date(args.date, now=now)
    date_iso = date_info.iso_date

    out_root = Path(args.out_dir) if args.out_dir else config.out_root
    out_dir = out_root / date_iso
    cache_root = Path(args.cache_dir) if args.cache_dir else config.cache_root
    log_path = out_dir / "run.log"

    def log(message: str, at: datetime | None = None) -> None:
        append_log(log_path, message, at or datetime.now(now.tzinfo))

    def write(name: str, data: Any) -> None:
        if name.endswith(".jsonl"):
            write_jsonl(out_dir / name, data)
        else:
            write_json(out_dir / name, data)

    collector = load_topic(config.topic).collect
    ctx = CollectContext(write=write, 
        client=client, date_iso=date_iso, now=now, settings=config.settings, sources=config.enabled_blogs,
        cache_root=cache_root, refresh=args.refresh, log=log, config=config,
        options={"skip_news": args.skip_news, "skip_blogs": args.skip_blogs, "skip_bodies": args.skip_bodies,
                 "skip_newsstand": args.skip_newsstand, "body_top_n": args.body_top_n},
    )
    note = collector.start_note(ctx) if hasattr(collector, "start_note") else f"topic={config.topic}"
    log(f"[start] date={date_iso} {note} sources={config.sources_path}")

    result = collector.collect(ctx)
    for name, data in result.files.items():
        write(name, data)

    finished = datetime.now(now.tzinfo)
    report = {
        "date": date_iso,
        "started_at": started_at,
        "finished_at": finished.isoformat(timespec="seconds"),
        **result.report,
    }
    write_json(out_dir / "collect_report.json", report)

    elapsed = time.monotonic() - started_mono
    log(f"[done] elapsed={elapsed:.1f}s exit=0", finished)
    print(f"수집 완료: {out_dir}")
    return 0


def main(argv: list[str] | None = None, *, client: HttpClient | None = None, now: datetime | None = None) -> int:
    """CLI 진입점. 반환값이 종료 코드."""
    args = parse_args(argv)
    try:
        config = load_config(args.sources)
        date_info = resolve_date(args.date, now=now)
    except (FileNotFoundError, ValueError, OSError, yaml.YAMLError) as exc:
        print(f"설정 오류: {exc}", file=sys.stderr)
        return 2

    owns_client = client is None
    if client is None:
        client = HttpClient()
    try:
        return run_collect(client, config, args, now=now)
    except Exception as exc:  # 예상 못한 오류도 치명적으로 취급
        try:
            date_iso = date_info.iso_date
            log_path = (Path(args.out_dir) if args.out_dir else config.out_root) / date_iso / "run.log"
            append_log(log_path, f"[fatal] {type(exc).__name__}: {exc}", datetime.now(KST))
        except Exception:
            pass
        print(f"실행 오류: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    finally:
        if owns_client:
            client.close()


if __name__ == "__main__":
    sys.exit(main())
