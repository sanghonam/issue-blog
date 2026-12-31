# -*- coding: utf-8 -*-
"""Stage 05 render 실행 진입점 (이슈 1개 = 포스트 1편 초안).

사용법:
    python stages/stage05_render/run.py --date today
    python stages/stage05_render/run.py --date 2026-12-29 --only i04 --effort medium
    python stages/stage05_render/run.py --date 2026-12-29 --model claude-haiku-5-5   # drafts.claude-haiku-5-5/

흐름: issues.json(selected) → 선별 이슈 뉴스 본문 보강 → 재료 → Writer 1회/편 → drafts/{NN}_{id}.json·.md → render_report.json

종료 코드: 0 = 1편 이상 성공, 2 = 입력 없음·설정 오류·claude 없음·전부 실패
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.config import KST, load_config, resolve_date  # noqa: E402
from common.jsonl import read_jsonl, write_json  # noqa: E402
from common.llm import call_claude, find_claude_bin  # noqa: E402
from common.topic import require_part  # noqa: E402
from stages.stage05_render.fix import review_post  # noqa: E402
from stages.stage05_render.material import backfill_news_bodies, build_material, index_by_url  # noqa: E402
from stages.stage05_render.writer import build_system_prompt, photos_from_extract, render_markdown, write_post  # noqa: E402

FetchFn = Callable[[str, str], Any]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="stage05_render", description="선별 이슈별 포스트 초안 작성")
    p.add_argument("--date", default="today")
    p.add_argument("--model", default=None, help="작성 모델 (기본: settings.llm.writer_model). 지정 시 drafts.{model}/")
    p.add_argument("--effort", default=None, help="기본: settings.llm.effort")
    p.add_argument("--only", action="append", default=None, help="이 이슈 id만 (여러 번 가능)")
    p.add_argument("--no-backfill", action="store_true", help="뉴스 본문 보강(기사 페이지 요청) 생략")
    p.add_argument("--no-photos", action="store_true", help="Stage 6 사진 목록 없이(이미지 자리 메모 방식)")
    p.add_argument("--no-review", action="store_true", help="검수·고치기 생략 (초안만)")
    p.add_argument("--sources", default=None)
    p.add_argument("--out-dir", default=None)
    p.add_argument("--cache-dir", default=None)
    return p.parse_args(argv)


def safe_name(model: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in model)


def append_log(log_path: Path, message: str) -> None:
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now(KST).isoformat(timespec='seconds')} {message}\n")
    except OSError:
        pass


def default_fetch(cache_dir: Path) -> tuple[FetchFn, Callable[[], None]]:
    from common.http_client import HttpClient
    from topics.entertain.collect.news import fetch_article  # 연예 기사 본문 (DESIGN §9.10: 패션 때 주제에서 받게)

    client = HttpClient()
    return (lambda office, article: fetch_article(client, office, article, cache_dir=cache_dir)), client.close


def run_render(config: Any, args: argparse.Namespace, call_fn: Callable[..., Any], fetch_fn: FetchFn | None) -> int:
    started = time.monotonic()
    date_iso = resolve_date(args.date).iso_date
    llm = config.settings.get("llm") or {}
    model = args.model or llm.get("writer_model")
    qa_model = llm.get("qa_model") or model
    effort = args.effort or llm.get("writer_effort") or llm.get("effort")  # 글쓰기·고쳐 쓰기 (검사는 low 그대로)
    timeout = float(llm.get("timeout_sec") or 300)
    out_root = Path(args.out_dir) if args.out_dir else config.out_root
    out_dir = out_root / date_iso
    log_path = out_dir / "run.log"

    try:
        issues_doc = json.loads((out_dir / "issues.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print(f"입력 없음: {out_dir / 'issues.json'} (Stage 4 먼저 실행)", file=sys.stderr)
        return 2
    selected = sorted((i for i in issues_doc.get("issues") or [] if i.get("selected")), key=lambda i: i.get("post_order") or 0)
    sel_path = out_dir / "images" / "selection.json"  # Stage 6가 사진 부족 이슈를 빼고 바꾼 목록 (2026-12-29)
    if not args.no_photos and sel_path.is_file():
        sel = json.loads(sel_path.read_text(encoding="utf-8"))
        by_id = {i["id"]: i for i in issues_doc.get("issues") or []}
        selected = [dict(by_id[x], post_order=k + 1) for k, x in enumerate(sel.get("posts") or []) if x in by_id]
        for x in sel.get("skipped") or []:
            print(f"  {x['id']}: 빠짐 — {x.get('reason')}")
    if args.only:
        selected = [i for i in selected if i.get("id") in set(args.only)]
    if not selected:
        print("작성할 이슈가 없습니다 (selected 없음 또는 --only 불일치)", file=sys.stderr)
        return 2

    def rows(name: str) -> list[dict[str, Any]]:
        return read_jsonl(out_dir / name) if (out_dir / name).is_file() else []

    raws = index_by_url(rows("news.jsonl") + rows("posts.jsonl"))
    extracted = index_by_url(rows("extracted.jsonl"))
    backfill = {"tried": 0, "filled": 0, "failed": 0, "time_fixed": 0, "errors": []}
    if fetch_fn is not None and not args.no_backfill:
        raws, backfill = backfill_news_bodies(selected, raws, fetch_fn,
                                              int(config.settings.get("body_excerpt_chars") or 2500))

    drafts_dir = out_dir / ("drafts" if not args.model else f"drafts.{safe_name(model)}")
    raw_dir = out_dir / "llm" / "render" / safe_name(model)
    system = build_system_prompt(config.root)
    append_log(log_path, f"[render start] model={model} effort={effort} posts={len(selected)} backfill={backfill['filled']}/{backfill['tried']}")

    def bound(**kw: Any) -> Any:
        return call_fn(timeout=timeout, **kw)

    def one(issue: dict[str, Any]) -> dict[str, Any]:
        material = build_material(issue, raws, extracted)
        photos_path = out_dir / "images" / f"{issue['id']}_photos.json"  # Stage 6 이미지 먼저(2026-12-29)
        if not args.no_photos and photos_path.is_file():
            material["photos"] = photos_from_extract(json.loads(photos_path.read_text(encoding="utf-8")))
        draft, info = write_post(material, bound, model=model, effort=effort, date=date_iso, system_prompt=system)
        review_log: list[dict[str, Any]] = []
        if draft is not None and not args.no_review:  # 검수: 원문 거리 → 본문 검사·고치기 → 제목 (REVIEW_RULES, 2026-12-29)
            draft, rv = review_post(draft, material, bound, writer_model=model, qa_model=qa_model, effort=effort)
            info["cost_usd"] += rv["cost_usd"]
            review_log = rv["log"]
        write_json(raw_dir / f"{issue['id']}.json", {"material": material, **info})
        name = f"{int(issue.get('post_order') or 0):02d}_{issue['id']}"
        row = {"issue_id": issue["id"], "post_order": issue.get("post_order"), "ok": draft is not None,
               "error": info["error"], "cost_usd": info["cost_usd"], "sec": round(info["duration_ms"] / 1000, 1)}
        if draft is not None:
            write_json(drafts_dir / f"{name}.json", draft)
            (drafts_dir / f"{name}.md").write_text(render_markdown(draft, drafts_dir), encoding="utf-8")
            row.update(title=draft["title"], stats=draft["stats"], file=f"{drafts_dir.name}/{name}.md",
                       review=(draft.get("review") or {}).get("grade"), review_log=review_log)
            print(f"  {name}: {draft['title']} ({draft['stats']['chars_no_space']}자, {row['sec']}s)")
        else:
            print(f"  {name}: 실패 — {info['error']}", file=sys.stderr)
        return row

    # 편마다 동시에 쓴다 (2026-12-29 사용자: 동시에 처리 가능한 건 동시에). 결과 순서는 post_order 순
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=max(1, min(len(selected), int(llm.get("concurrency") or 4)))) as ex:
        results = list(ex.map(one, selected))
    total_cost = sum(r.get("cost_usd") or 0 for r in results)

    ok = sum(r["ok"] for r in results)
    write_json(out_dir / (f"render_report.{safe_name(model)}.json" if args.model else "render_report.json"), {
        "date": date_iso, "model": model, "effort": effort, "posts": len(results), "ok": ok,
        "backfill": backfill, "cost_usd": round(total_cost, 6), "elapsed_sec": round(time.monotonic() - started, 1),
        "results": results,
    })
    append_log(log_path, f"[render done] model={model} ok={ok}/{len(results)} cost=${total_cost:.4f}")
    print(f"작성 완료: {drafts_dir} ({ok}/{len(results)}편, ${total_cost:.4f})")
    return 0 if ok else 2


def main(argv: list[str] | None = None, *, call_fn: Callable[..., Any] | None = None, fetch_fn: FetchFn | None = None) -> int:
    args = parse_args(argv)
    try:
        config = load_config(args.sources)
        require_part(config.topic, "write")  # 이 주제의 글쓰기 몫이 없으면 멈춤 (DESIGN §9.5)
        date_iso = resolve_date(args.date).iso_date
    except (FileNotFoundError, ValueError, OSError, yaml.YAMLError) as exc:
        print(f"설정 오류: {exc}", file=sys.stderr)
        return 2
    if call_fn is None:
        if not find_claude_bin():
            print("claude 실행 파일을 찾을 수 없습니다 (Claude Code 설치 또는 CLAUDE_BIN 설정)", file=sys.stderr)
            return 2
        call_fn = call_claude
    close = None
    if fetch_fn is None and not args.no_backfill:
        cache = (Path(args.cache_dir) if args.cache_dir else config.cache_root) / "news" / date_iso
        fetch_fn, close = default_fetch(cache)
    try:
        return run_render(config, args, call_fn, fetch_fn)
    finally:
        if close:
            close()


if __name__ == "__main__":
    sys.exit(main())
