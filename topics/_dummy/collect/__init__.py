# -*- coding: utf-8 -*-
"""가짜 수집기: 네트워크 없이 항목 1건."""
from __future__ import annotations

from common.collect import CollectContext, CollectResult


def collect(ctx: CollectContext) -> CollectResult:
    row = {"id": "dummy_1", "source_type": "blog", "title": "가짜 항목", "url": "https://example.com/dummy_1",
           "published_at": None, "fetched_at": ctx.now.isoformat(timespec="seconds")}
    ctx.log("[dummy] items=1")
    return CollectResult(files={"items.jsonl": [row]}, report={"dummy": {"items": 1}})
