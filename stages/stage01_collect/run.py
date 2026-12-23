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

try:
    from stages.stage01_collect.blogs import collect_blogs
    from stages.stage01_collect.news import collect_news
except ModuleNotFoundError:  # pragma: no cover - 스크립트 직접 실행 시
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from blogs import collect_blogs  # type: ignore
    from news import collect_news  # type: ignore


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
    parser.add_argument("--sources", default=None, help="sources.yaml 경로 (기본: 프로젝트 루트)")
    parser.add_argument("--out-dir", default=None, help="출력 루트 디렉터리 (기본: sources.yaml 옆 out/)")
    parser.add_argument("--cache-dir", default=None, help="캐시 루트 디렉터리 (기본: sources.yaml 옆 data/cache/)")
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
    """수집 1회 실행. 반환값은 종료 코드(0)."""
    now = now or datetime.now(KST)
    started_at = now.isoformat(timespec="seconds")
    started_mono = time.monotonic()

    date_info = resolve_date(args.date, now=now)
    date_iso = date_info.iso_date

    out_root = Path(args.out_dir) if args.out_dir else config.root / "out"
    out_dir = out_root / date_iso
    cache_root = Path(args.cache_dir) if args.cache_dir else config.root / "data" / "cache"
    news_cache = cache_root / "news" / date_iso
    blog_cache = cache_root / "raw" / date_iso
    log_path = out_dir / "run.log"

    def log(message: str, at: datetime | None = None) -> None:
        append_log(log_path, message, at or datetime.now(now.tzinfo))

    settings = config.settings
    news_cfg = settings.get("news") or {}
    news_ran = (not args.skip_news) and bool(news_cfg.get("enabled", True))
    blogs_ran = (not args.skip_blogs) and bool(config.enabled_blogs)

    log(
        f"[start] date={date_iso} news={news_ran} blogs={blogs_ran} "
        f"refresh={args.refresh} skip_bodies={args.skip_bodies} skip_newsstand={args.skip_newsstand} "
        f"sources={config.sources_path}"
    )

    news_report: dict[str, Any] | None = None
    trend: dict[str, Any] | None = None
    blog_report: list[dict[str, Any]] = []

    if news_ran:
        rows, trend, news_report = collect_news(
            client,
            date_iso=date_iso,
            settings=settings,
            cache_dir=news_cache,
            body_top_n=args.body_top_n,
            skip_bodies=args.skip_bodies,
            skip_newsstand=args.skip_newsstand,
            refresh=args.refresh,
            now=now,
        )
        write_jsonl(out_dir / "news.jsonl", rows)
        if trend is not None:
            write_json(out_dir / "trend_keywords.json", trend)
        n_err = len(news_report.get("errors") or [])
        log(
            f"[news] articles={news_report.get('unique_articles', 0)} "
            f"bodies={news_report.get('bodies_fetched', 0)} trend={news_report.get('trend_keywords', 0)} "
            f"newsstand={news_report.get('newsstand_ct6', '-')} errors={n_err}"
        )
    else:
        log("[news] skipped")

    if blogs_ran:
        posts, blog_report = collect_blogs(
            client,
            config.enabled_blogs,
            date_iso=date_iso,
            settings=settings,
            cache_dir=blog_cache,
            skip_bodies=args.skip_bodies,
            refresh=args.refresh,
            now=now,
        )
        write_jsonl(out_dir / "posts.jsonl", posts)
        blogs_ok = sum(1 for r in blog_report if not r.get("errors"))
        log(f"[blogs] posts={len(posts)} blogs_ok={blogs_ok}/{len(blog_report)}")
    else:
        log("[blogs] skipped")

    finished = datetime.now(now.tzinfo)
    report = {
        "date": date_iso,
        "started_at": started_at,
        "finished_at": finished.isoformat(timespec="seconds"),
        "skipped": {"news": not news_ran, "blogs": not blogs_ran},
        "news": news_report,
        "blogs": blog_report,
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
            log_path = (Path(args.out_dir) if args.out_dir else config.root / "out") / date_iso / "run.log"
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
