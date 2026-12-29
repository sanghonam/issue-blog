# -*- coding: utf-8 -*-
"""Stage 05 material — 이슈 1개 → Writer에 넘길 글감(재료) 묶음. LLM 없음.

설계: docs/DESIGN.md §5 Stage 5 "원문 사용 원칙"

- 이슈 기본 정보(제목·요약·핵심 포인트·상태·톤·분류)
- 항목별 key_facts (Stage 2)
- 원문 발췌: 뉴스(순위 좋은 순) → 블로그(최신순), 최대 6건, 건당 1,500자, 합계 8,000자
- 따옴표 발언 목록: 발췌·제목에 실제로 있는 "…" / “…” 문장 (Writer 힌트 + 검사 기준)
- 참고 출처: 뉴스 최대 3(언론사별 1), 블로그 최대 2(블로그별 1)

원문은 issue.sources[].url 로 news.jsonl·posts.jsonl·extracted.jsonl 레코드를 찾는다.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

MAX_EXCERPTS = 6
EXCERPT_CHARS = 1500
TOTAL_CHARS = 8000
MAX_NEWS_REFS = 3
MAX_BLOG_REFS = 2
QUOTE_MIN, QUOTE_MAX = 4, 150

_QUOTE_RE = re.compile(r'"([^"\n]+)"|“([^”\n]+)”')


def _norm_space(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def norm_quote(text: str) -> str:
    """대조용 정규화: 공백·문장부호 제거."""
    return re.sub(r"[\s\W_]+", "", text or "")


def extract_quotes(text: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for m in _QUOTE_RE.finditer(text or ""):
        q = _norm_space(m.group(1) or m.group(2) or "")
        key = norm_quote(q)
        if QUOTE_MIN <= len(q) <= QUOTE_MAX and key and key not in seen:
            seen.add(key)
            out.append(q)
    return out


def _cut(text: str, limit: int) -> tuple[str, bool]:
    text = (text or "").strip()
    if len(text) <= limit:
        return text, False
    return text[:limit].rstrip(), True


def index_by_url(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {r["url"]: r for r in rows if r.get("url")}


def _source_name(src: dict[str, Any]) -> str:
    return (src.get("press") if src.get("type") == "news" else src.get("name")) or ""


def select_sources(sources: list[dict[str, Any]], raw_by_url: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """본문이 있는 원문 우선, 뉴스는 순위 순 → 블로그는 최신순. 본문 없는 항목은 뒤로."""
    def body(src: dict[str, Any]) -> str:
        return ((raw_by_url.get(src.get("url") or "") or {}).get("body_text") or "").strip()

    news = [s for s in sources if s.get("type") == "news"]
    blogs = [s for s in sources if s.get("type") == "blog"]
    news.sort(key=lambda s: (s.get("rank") if isinstance(s.get("rank"), int) else 10**6, s.get("published_at") or ""))
    blogs.sort(key=lambda s: s.get("published_at") or "", reverse=True)
    ordered = news + blogs
    with_body = [s for s in ordered if body(s)]
    without = [s for s in ordered if not body(s)]
    return with_body + without


def build_excerpts(sources: list[dict[str, Any]], raw_by_url: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    excerpts: list[dict[str, Any]] = []
    used = 0
    for src in select_sources(sources, raw_by_url):
        if len(excerpts) >= MAX_EXCERPTS or used >= TOTAL_CHARS:
            break
        raw = raw_by_url.get(src.get("url") or "") or {}
        body = (raw.get("body_text") or "").strip()
        has_body = bool(body)
        if not has_body:  # 본문을 못 받은 기사: 요약으로 대신 (짧음)
            body = (raw.get("summary") or "").strip()
            if not body:
                continue
        text, truncated = _cut(body, min(EXCERPT_CHARS, TOTAL_CHARS - used))
        used += len(text)
        excerpts.append({
            "n": len(excerpts) + 1,
            "type": src.get("type"),
            "source": _source_name(src),
            "title": src.get("title"),
            "url": src.get("url"),
            "published_at": src.get("published_at"),
            "rank": src.get("rank"),
            "has_body": has_body,
            "truncated": truncated,
            "text": text,
        })
    return excerpts


def build_references(sources: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    refs: dict[str, list[dict[str, Any]]] = {"news": [], "blogs": []}
    seen: set[tuple[str, str]] = set()
    for src in select_sources(sources, {}):
        kind = "news" if src.get("type") == "news" else "blogs"
        name = _source_name(src)
        cap = MAX_NEWS_REFS if kind == "news" else MAX_BLOG_REFS
        if not name or (kind, name) in seen or len(refs[kind]) >= cap:
            continue
        seen.add((kind, name))
        refs[kind].append({"source": name, "title": src.get("title"), "url": src.get("url")})
    return refs


def build_material(
    issue: dict[str, Any],
    raw_by_url: dict[str, dict[str, Any]],
    extracted_by_url: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """이슈 1개 → Writer 입력 재료."""
    extracted_by_url = extracted_by_url or {}
    sources = issue.get("sources") or []
    excerpts = build_excerpts(sources, raw_by_url)

    quotes: list[dict[str, Any]] = []
    seen_q: set[str] = set()
    for ex in excerpts:
        for q in extract_quotes(f"{ex.get('title') or ''}\n{ex['text']}"):
            key = norm_quote(q)
            if key not in seen_q:
                seen_q.add(key)
                quotes.append({"text": q, "excerpt": ex["n"]})

    key_facts = []
    for src in sources:
        rec = extracted_by_url.get(src.get("url") or "")
        if rec and rec.get("key_facts"):
            key_facts.append({"source": _source_name(src), "facts": list(rec["key_facts"])})

    event_types = issue.get("event_types") or {}
    main_event = Counter(event_types).most_common(1)[0][0] if event_types else None
    return {
        "issue_id": issue.get("id"),
        "post_order": issue.get("post_order"),
        "title": issue.get("title"),
        "summary": issue.get("summary"),
        "key_points": issue.get("key_points") or [],
        "status": issue.get("status"),
        "tone": issue.get("tone") or "normal",
        "event_type": main_event,
        "event_types": event_types,
        "headline_people": issue.get("headline_people") or [],
        "people": issue.get("people") or [],
        "groups": issue.get("groups") or [],
        "works": issue.get("works") or [],
        "time_range": issue.get("time_range") or [],
        "key_facts": key_facts,
        "excerpts": excerpts,
        "excerpt_chars": sum(len(e["text"]) for e in excerpts),
        "quotes": quotes,
        "references": build_references(sources),
    }


def source_text(material: dict[str, Any]) -> str:
    """검사용: Writer가 본 원문 전체(제목+발췌)."""
    return "\n".join(f"{e.get('title') or ''}\n{e['text']}" for e in material.get("excerpts") or [])
