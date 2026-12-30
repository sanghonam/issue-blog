# -*- coding: utf-8 -*-
"""Stage 06 — 이슈 기사 목록 → 관련 없는 기사 제외 → 점수 높은 기사 몇 개의 사진 (2026-12-29 사용자 결정).

설계: docs/DESIGN.md Stage 6 "사진 출처 — 이슈 기사 먼저".
구글 이미지 검색은 검색어와 대충 맞으면 작년 글·광고 후기까지 가져왔다(i02 '검은 수녀들' 시사회 후기).
이번 이슈를 다룬 기사에서 출발하면 연관 없는 사진이 들어올 틈이 줄고, 기사 사진 설명으로 누구인지 확인된다.

1. 목록: 이슈 원문 기사 + 네이버 뉴스 검색(사진 계획의 장면 검색어)
2. 제외: 날짜(이슈 날짜 -3일 ~ +1일, 코드) → 이번 이슈 기사인지(Haiku 1회, 제목·첫 문단만)
3. 점수: 사진 수 + 설명에 인물 이름 있는 사진 → 상위 TOP_N 기사만 사진을 받는다
"""
from __future__ import annotations

import html as htmllib
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

SEARCH_URL = "https://search.naver.com/search.naver?where=news&sort=0&query={q}"
ARTICLE_URL = "https://n.news.naver.com/article/{oid}/{aid}"
LINK_RE = re.compile(r"https://(?:n\.news|m\.entertain|entertain)\.naver\.com/(?:mnews/)?article/(\d{3})/(\d{10})")
OG_TITLE_RE = re.compile(r'<meta property="og:title" content="([^"]*)"')
PER_SEARCH = 10   # 검색어 하나에서 볼 기사 수
MAX_ARTICLES = 30
TOP_N = 5         # 사진을 받을 기사 수
MAX_PHOTOS = 12   # 기사 하나에서 받을 사진 수
DAYS_BEFORE, DAYS_AFTER = 3, 1
PROMPT_VERSION = "article-relevance-v1"

TextFn = Callable[[str, Path | None], "str | None"]  # (url, cache_path) → HTML


def search_links(html_text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for oid, aid in LINK_RE.findall(html_text or ""):
        if (oid, aid) not in out:
            out.append((oid, aid))
    return out


def parse_article(html_text: str, oid: str, aid: str) -> dict[str, Any]:
    """네이버 뉴스·엔터 기사 → 제목·매체·시각·첫 문단·사진(설명 포함).
    사진: 본문의 `imgnews…/image/{oid}/{yyyy}/{mm}/{dd}/…` 이미지. 바로 뒤 `<em class="img_desc">`가 그 사진 설명."""
    from topics.entertain.collect.parsers import extract_news_article  # DESIGN §9.10

    try:
        meta = extract_news_article(html_text)
    except Exception:  # noqa: BLE001 — 파서 방어
        meta = {}
    m = OG_TITLE_RE.search(html_text or "")
    title = htmllib.unescape(m.group(1)) if m else ""
    photos: list[dict[str, str]] = []
    # 파일 이름은 매체마다 다르다({aid}_001_… / 202612290930122310_3_…) → 날짜 폴더 아래 본문 이미지면 사진. QR 코드는 뺀다
    img_re = re.compile(r'<img[^>]+src="(https://imgnews\.pstatic\.net/image/' + oid + r'/\d{4}/\d{2}/\d{2}/[^"?]+)[^"]*"[^>]*>')
    for im in img_re.finditer(html_text or ""):
        src = im.group(1)
        if "QRCODE" in src or any(p["src"] == src for p in photos):
            continue
        tail = html_text[im.end(): im.end() + 600]
        nxt = tail.find("<img")
        cap_m = re.search(r'<em class="img_desc">(.*?)</em>', tail[: nxt if nxt >= 0 else None], re.S)
        cap = " ".join(htmllib.unescape(re.sub(r"<[^>]+>", " ", cap_m.group(1))).split()) if cap_m else ""
        photos.append({"src": src, "caption": cap})
    body = (meta.get("body_text") or "").strip()
    return {"oid": oid, "aid": aid, "url": ARTICLE_URL.format(oid=oid, aid=aid), "title": title,
            "press": meta.get("press") or "", "published_at": meta.get("published_at"),
            "lead": " ".join(body.split())[:200], "photos": photos[:MAX_PHOTOS]}


def default_text_fn() -> TextFn:
    from common.http_client import HttpClient

    client = HttpClient()

    def fetch(url: str, cache_path: Path | None) -> str | None:
        res = client.get_text(url, cache_path=cache_path)
        return res.text if res.ok else None
    return fetch


def list_articles(issue: dict[str, Any], queries: list[str], text_fn: TextFn, cache_dir: Path | None) -> list[dict[str, Any]]:
    """이슈 원문 기사 + 검색 기사 → 기사 정보 목록 (중복 없이, 최대 MAX_ARTICLES)."""
    ids: list[tuple[str, str]] = []
    for src in issue.get("sources") or []:
        m = re.search(r"/article/(\d{3})/(\d{10})", src.get("url") or "")
        if src.get("type") == "news" and m and m.groups() not in ids:
            ids.append(m.groups())  # type: ignore[arg-type]
    for q in queries:
        page = text_fn(SEARCH_URL.format(q=quote(q)), None)
        for x in search_links(page or "")[:PER_SEARCH]:
            if x not in ids:
                ids.append(x)
    out = []
    for oid, aid in ids[:MAX_ARTICLES]:
        cache = cache_dir / f"article_{oid}_{aid}.html" if cache_dir else None
        page = text_fn(ARTICLE_URL.format(oid=oid, aid=aid), cache)
        if page:
            out.append(parse_article(page, oid, aid))
    return out


def in_date_range(published_at: str | None, issue_date: str) -> bool:
    if not published_at:
        return True  # 날짜를 못 읽으면 모델 판단에 맡긴다
    try:
        d = datetime.fromisoformat(published_at).date()
        base = date.fromisoformat(issue_date)
    except ValueError:
        return True
    return base - timedelta(days=DAYS_BEFORE) <= d <= base + timedelta(days=DAYS_AFTER)


SYSTEM = """너는 연예 뉴스 편집자다. 이슈 하나와 기사 목록(번호. [매체 날짜] 제목 — 첫 문단)을 받는다.
이 이슈 자체를 다룬 기사 번호만 related에 넣는다.
- 같은 인물이어도 다른 일(지난 작품·다른 행사·다른 발언)을 다룬 기사는 넣지 않는다
- 이 이슈를 한 줄 언급만 하고 다른 이야기를 하는 기사, 광고·쇼핑 기사도 넣지 않는다
- 이 이슈를 다뤘으면 매체·제목 말투는 상관없다"""
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"related": {"type": "array", "items": {"type": "integer"}}},
    "required": ["related"],
    "additionalProperties": False,
}


def filter_related(issue: dict[str, Any], articles: list[dict[str, Any]], call_fn: Callable[..., Any],
                   model: str) -> tuple[list[dict[str, Any]], float, bool]:
    """이번 이슈 기사만. 모델이 실패하면 전부 남긴다(ok=False)."""
    if not articles:
        return [], 0.0, True
    lines = [f"{k}. [{a['press']} {(a.get('published_at') or '')[:10]}] {a['title']} — {a['lead'][:120]}"
             for k, a in enumerate(articles, start=1)]
    user = (f"이슈 제목: {issue.get('title')}\n이슈 요약: {issue.get('summary')}\n\n기사 목록:\n" + "\n".join(lines))
    res = call_fn(system=SYSTEM, user=user, schema=SCHEMA, model=model, effort="low")
    cost = getattr(res, "cost_usd", 0.0) or 0.0
    if not getattr(res, "ok", False) or not isinstance(res.data, dict) or "related" not in res.data:
        return articles, cost, False
    keep = {k for k in res.data.get("related") or [] if isinstance(k, int)}
    return [a for k, a in enumerate(articles, start=1) if k in keep], cost, True


def score(article: dict[str, Any], names: list[str]) -> float:
    """사진 수 + 설명에 인물 이름이 있는 사진(누구인지 확실)에 가산."""
    photos = article.get("photos") or []
    named = sum(any(n and n in (p.get("caption") or "") for n in names) for p in photos)
    return len(photos) + 2 * named


def pick_articles(issue: dict[str, Any], queries: list[str], issue_date: str, call_fn: Callable[..., Any], model: str,
                  text_fn: TextFn, cache_dir: Path | None, top_n: int = TOP_N) -> dict[str, Any]:
    """기사 목록 → 날짜·관련 제외 → 점수 상위 top_n. 단계별 시간·수를 함께 돌려준다."""
    t0 = time.perf_counter()
    arts = list_articles(issue, queries, text_fn, cache_dir)
    t1 = time.perf_counter()
    dated = [a for a in arts if in_date_range(a.get("published_at"), issue_date)]
    related, cost, ok = filter_related(issue, dated, call_fn, model)
    t2 = time.perf_counter()
    names = list(dict.fromkeys([*(issue.get("headline_people") or []), *(issue.get("people") or [])]))
    ranked = sorted((a for a in related if a.get("photos")), key=lambda a: -score(a, names))
    for a in arts:
        a["status"] = ("선택" if a in ranked[:top_n] else "관련·사진 있음(점수 밖)" if a in ranked
                       else "관련·사진 없음" if a in related else "관련 없음" if a in dated else "날짜 밖")
        a["score"] = score(a, names)
    return {"articles": arts, "picked": ranked[:top_n], "relevance_ok": ok, "cost_usd": cost,
            "timing": {"list_s": round(t1 - t0, 1), "filter_s": round(t2 - t1, 1)},
            "counts": {"listed": len(arts), "in_date": len(dated), "related": len(related), "picked": len(ranked[:top_n])}}


def to_pages(picked: list[dict[str, Any]], work_dir: Path, download_fn: Callable[[str, Path], bool]) -> list[dict[str, Any]]:
    """고른 기사 사진을 받아 search.register가 받는 페이지 모양으로."""
    from stages.stage06_images.article_photos import credit_of

    pages = []
    for a in picked:
        images = []
        for k, ph in enumerate(a["photos"]):
            path = work_dir / f"n_{a['oid']}_{a['aid']}_{k:02d}.jpg"
            if path.is_file() or download_fn(ph["src"], path):
                images.append({"file": str(path).replace("\\", "/"), "src": ph["src"], "caption": ph["caption"],
                               "credit": credit_of(ph["caption"], a["press"] or "뉴스")})
        if images:
            pages.append({"page_url": a["url"], "site": a["press"] or "뉴스", "title": a["title"], "images": images})
    return pages


PAGE_SYSTEM = """너는 연예 뉴스 편집자다. 이슈 하나와, 구글 이미지 검색에서 나온 사진 출처 페이지 목록(번호. [사이트] 페이지 제목·설명)을 받는다.
이 이슈 자체를 다룬 페이지 번호만 related에 넣는다.
- 같은 인물이어도 다른 일(지난 작품·다른 행사·광고 후기·화보)을 다룬 페이지는 넣지 않는다
- 제목·설명만으로 이 이슈인지 알 수 없으면 넣지 않는다 (예: 이름만 있는 영상 제목)"""


def filter_pages(issue: dict[str, Any], queries: list[dict[str, Any]], call_fn: Callable[..., Any],
                 model: str) -> tuple[list[dict[str, Any]], float, dict[str, int]]:
    """구글 결과 페이지 중 이번 이슈 페이지만 남긴다 (사진 검수 전, 글자만 — 2026-12-29 '검은 수녀들' 광고 후기 사진).
    모델이 실패하면 그대로 둔다."""
    pages = [(qi, pi, p) for qi, q in enumerate(queries) for pi, p in enumerate(q.get("pages") or [])]
    if not pages:
        return queries, 0.0, {"pages": 0, "related": 0}
    lines = [f"{k}. [{p.get('site')}] {(p.get('title') or '')[:150]}" for k, (_, _, p) in enumerate(pages, start=1)]
    user = f"이슈 제목: {issue.get('title')}\n이슈 요약: {issue.get('summary')}\n\n페이지 목록:\n" + "\n".join(lines)
    res = call_fn(system=PAGE_SYSTEM, user=user, schema=SCHEMA, model=model, effort="low")
    cost = getattr(res, "cost_usd", 0.0) or 0.0
    if not getattr(res, "ok", False) or not isinstance(res.data, dict) or "related" not in res.data:
        return queries, cost, {"pages": len(pages), "related": len(pages)}
    keep = {k for k in res.data.get("related") or [] if isinstance(k, int)}
    out = [dict(q, pages=[]) for q in queries]
    for k, (qi, _, p) in enumerate(pages, start=1):
        if k in keep:
            out[qi]["pages"].append(p)
    return out, cost, {"pages": len(pages), "related": len(keep & set(range(1, len(pages) + 1)))}
