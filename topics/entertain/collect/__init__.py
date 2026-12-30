# -*- coding: utf-8 -*-
"""연예 수집기 — 네이버 엔터 랭킹·트렌드 키워드·뉴스스탠드(1-A) + 소스 블로그(1-B) (DESIGN §5 Stage 1, §9.4).

결과 파일: news.jsonl, trend_keywords.json, posts.jsonl — 받자마자 ctx.write로 쓴다 (건너뛴 것은 안 씀 → 이전 파일 유지)
"""
from __future__ import annotations

from typing import Any

from common.collect import CollectContext, CollectResult


def _ran(ctx: CollectContext) -> tuple[bool, bool]:
    news_cfg = ctx.settings.get("news") or {}
    news_ran = (not ctx.options.get("skip_news")) and bool(news_cfg.get("enabled", True))
    blogs_ran = (not ctx.options.get("skip_blogs")) and bool(ctx.sources)
    return news_ran, blogs_ran


def start_note(ctx: CollectContext) -> str:
    news_ran, blogs_ran = _ran(ctx)
    o = ctx.options
    return (f"news={news_ran} blogs={blogs_ran} "
            f"refresh={ctx.refresh} skip_bodies={o.get('skip_bodies')} skip_newsstand={o.get('skip_newsstand')}")


def collect(ctx: CollectContext) -> CollectResult:
    from topics.entertain.collect.blogs import collect_blogs
    from topics.entertain.collect.news import collect_news

    news_ran, blogs_ran = _ran(ctx)
    o = ctx.options
    news_report: dict[str, Any] | None = None
    blog_report: list[dict[str, Any]] = []

    if news_ran:
        rows, trend, news_report = collect_news(
            ctx.client,
            date_iso=ctx.date_iso,
            settings=ctx.settings,
            cache_dir=ctx.cache_root / "news" / ctx.date_iso,
            body_top_n=o.get("body_top_n"),
            skip_bodies=o.get("skip_bodies"),
            skip_newsstand=o.get("skip_newsstand"),
            refresh=ctx.refresh,
            now=ctx.now,
        )
        ctx.write("news.jsonl", rows)  # 받자마자 쓴다 (블로그 수집이 실패해도 뉴스 파일은 남게, 예전과 같음)
        if trend is not None:
            ctx.write("trend_keywords.json", trend)
        n_err = len(news_report.get("errors") or [])
        ctx.log(
            f"[news] articles={news_report.get('unique_articles', 0)} "
            f"bodies={news_report.get('bodies_fetched', 0)} trend={news_report.get('trend_keywords', 0)} "
            f"newsstand={news_report.get('newsstand_ct6', '-')} errors={n_err}"
        )
    else:
        ctx.log("[news] skipped")

    if blogs_ran:
        posts, blog_report = collect_blogs(
            ctx.client,
            ctx.sources,
            date_iso=ctx.date_iso,
            settings=ctx.settings,
            cache_dir=ctx.cache_root / "raw" / ctx.date_iso,
            skip_bodies=o.get("skip_bodies"),
            refresh=ctx.refresh,
            now=ctx.now,
        )
        ctx.write("posts.jsonl", posts)
        blogs_ok = sum(1 for r in blog_report if not r.get("errors"))
        ctx.log(f"[blogs] posts={len(posts)} blogs_ok={blogs_ok}/{len(blog_report)}")
    else:
        ctx.log("[blogs] skipped")

    return CollectResult(report={
        "skipped": {"news": not news_ran, "blogs": not blogs_ran},
        "news": news_report,
        "blogs": blog_report,
    })
