# -*- coding: utf-8 -*-
"""Stage 01-B: 네이버 블로그(소스 블로그 목록) 글 목록·본문 수집.

- 목록: `PostTitleListAsync.naver` (최신 30건 고정, `viewdate` 무시 → 날짜 필터는 클라이언트에서 `addDate`로)
- 시각 보강: RSS(`rss.blog.naver.com/{id}.xml`)의 초 단위 `pubDate`를 `logNo`로 매칭 → `published_at_precision: "minute"`
- 폴백 체인: 목록 API 실패 → `PostList.naver` HTML 파싱 → RSS(최근 50건, `source="rss"`)
- 본문: `m.blog.naver.com/{blogId}/{logNo}` → `.se-main-container` → `#postViewArea` → `.post-view`, 해시태그 추출, 8000자 컷
- 실패 블로그/글은 `errors`에 남기고 계속 진행 (예외를 밖으로 던지지 않음)
- 이미지/썸네일은 내려받지 않는다 (텍스트만)
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any

from common.config import KST
from common.http_client import HttpClient

try:  # 프로젝트 루트 / 스테이지 폴더 어느 쪽에서 import 돼도 동작
    from stages.stage01_collect.parsers import (
        clean_text,
        decode_title,
        extract_blog_post,
        normalize_text,
        parse_blog_add_date,
        parse_naver_json,
        parse_rss_pubdate,
        truncate_text,
    )
except ModuleNotFoundError:  # pragma: no cover
    from parsers import (  # type: ignore
        clean_text,
        decode_title,
        extract_blog_post,
        normalize_text,
        parse_blog_add_date,
        parse_naver_json,
        parse_rss_pubdate,
        truncate_text,
    )

# ---------------------------------------------------------------------------
# 상수 (2026-12-23 실제 응답 검증)
# ---------------------------------------------------------------------------

BLOG_LIST_URL = "https://blog.naver.com/PostTitleListAsync.naver"
BLOG_LIST_HTML_URL = "https://blog.naver.com/PostList.naver"
BLOG_RSS_URL = "https://rss.blog.naver.com/{blog_id}.xml"
BLOG_POST_URL = "https://m.blog.naver.com/{blog_id}/{log_no}"
BLOG_POST_LINK = "https://blog.naver.com/{blog_id}/{log_no}"

BLOG_LIST_PAGE_SIZE = 30  # countPerPage는 30 고정 (30 초과 요청 시 서버가 5로 잘라버림)
BLOG_LIST_MAX_PAGES = 20
BLOG_BODY_LIMIT = 8000

POST_FIELDS: tuple[str, ...] = (
    "id",
    "source_type",
    "blog_id",
    "source_name",
    "log_no",
    "title",
    "url",
    "published_at",
    "published_at_precision",
    "category_no",
    "tags",
    "body_text",
    "body_chars",
    "fetched_at",
)

_DATE_SEARCH_RE = re.compile(r"\d{4}\s*[.\-/]\s*\d{1,2}\s*[.\-/]\s*\d{1,2}\.?")
_RSS_LOGN_RE = re.compile(r"/(\d{6,})(?:[/?#]|$)")


def now_kst() -> datetime:
    return datetime.now(KST)


def _cache_dir(path: str | Path | None) -> Path | None:
    return Path(path) if path is not None else None


def _to_bool_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() not in ("", "0", "false", "none")


# ---------------------------------------------------------------------------
# 파싱: 목록 JSON / 목록 HTML / RSS
# ---------------------------------------------------------------------------


def parse_blog_list_json(raw_text: str) -> tuple[list[dict[str, Any]], int]:
    """`PostTitleListAsync` 응답(비표준 이스케이프 포함) → (글 목록, totalCount).

    항목: {log_no, title, add_date, category_no, is_not_open}. 제목은 퍼센트 인코딩 해제.
    """
    data = parse_naver_json(raw_text)
    if not isinstance(data, dict):
        raise TypeError("blog list response is not an object")
    raw_posts = data.get("postList") or []
    if not isinstance(raw_posts, list):
        raise TypeError("postList is not a list")
    items: list[dict[str, Any]] = []
    for raw in raw_posts:
        if not isinstance(raw, dict):
            continue
        log_no = str(raw.get("logNo") or "").strip()
        if not log_no:
            continue
        items.append(
            {
                "log_no": log_no,
                "title": decode_title(raw.get("title")),
                "add_date": normalize_text(raw.get("addDate")),
                "category_no": str(raw.get("categoryNo") or "").strip(),
                "is_not_open": _to_bool_flag(raw.get("isPostNotOpen")),
            }
        )
    try:
        total = int(str(data.get("totalCount") or "0").strip() or 0)
    except (TypeError, ValueError):
        total = 0
    return (items, total)


def parse_blog_list_html(html_text: str, blog_id: str) -> list[dict[str, Any]]:
    """`PostList.naver` 폴백 HTML에서 글 링크·제목·날짜 추출 (best-effort).

    - `blog.naver.com/{blog_id}/{logNo}` 앵커의 텍스트를 제목으로
    - 날짜는 앵커 **뒤** 구간(다음 앵커 직전까지)에서 먼저 찾고, 없으면 앞 200자에서 찾는다
      (항목별 구간을 나눠야 다음 글의 날짜를 잘못 가져오는 일이 없다)
    - 날짜를 못 찾으면 제외
    """
    if not html_text or not blog_id:
        return []
    anchor_re = re.compile(
        r'<a\b[^>]*?href=["\'][^"\']*?blog\.naver\.com/'
        + re.escape(blog_id)
        + r'/(\d{6,})[^"\']*["\'][^>]*>(.*?)</a>',
        re.I | re.S,
    )
    matches = list(anchor_re.finditer(html_text))
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i, m in enumerate(matches):
        log_no = m.group(1)
        title = clean_text(m.group(2))
        if not log_no or log_no in seen or not title:
            continue
        zone_end = matches[i + 1].start() if i + 1 < len(matches) else m.end() + 600
        add_date = ""
        for chunk in (html_text[m.end() : zone_end], html_text[max(0, m.start() - 200) : m.start()]):
            for dm in _DATE_SEARCH_RE.finditer(chunk):
                iso, _precision = parse_blog_add_date(dm.group(0))
                if iso:
                    add_date = dm.group(0)
                    break
            if add_date:
                break
        if not add_date:
            continue
        seen.add(log_no)
        items.append(
            {
                "log_no": log_no,
                "title": title,
                "add_date": add_date,
                "category_no": "",
                "is_not_open": False,
            }
        )
    return items


def parse_blog_rss(xml_text: str) -> dict[str, dict[str, Any]]:
    """블로그 RSS XML → {logNo: {title, published_at, tags}}.

    `pubDate`가 초 단위(`+0900`)라 발행 시각 보강에 쓴다. XML 오류는 ET.ParseError.
    """
    root = ET.fromstring(xml_text)
    channel = root.find("channel")
    if channel is None:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for item in channel.findall("item"):
        guid = (item.findtext("guid") or "").strip()
        link = (item.findtext("link") or "").strip()
        m = _RSS_LOGN_RE.search(guid) or _RSS_LOGN_RE.search(link)
        if not m:
            continue
        log_no = m.group(1)
        raw_tags = item.findtext("tag") or ""
        tags = [normalize_text(t) for t in raw_tags.split(",")]
        tags = [t for t in tags if t]
        out[log_no] = {
            "title": clean_text(item.findtext("title")),
            "published_at": parse_rss_pubdate(item.findtext("pubDate")),
            "tags": tags,
        }
    return out


# ---------------------------------------------------------------------------
# 필터
# ---------------------------------------------------------------------------


def select_blog_posts(
    items: list[dict[str, Any]],
    *,
    date_iso: str,
    blog: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """목록 항목을 대상 날짜·블로그 필터로 걸러 최신순 정렬.

    - 날짜: `published_at`이 있으면 그대로, 없으면 `add_date`를 `parse_blog_add_date`로 계산
    - 카테고리: `blog.categories`가 비어 있지 않으면 categoryNo 포함만
    - 제외어: `blog.exclude_title` 중 하나라도 제목에 포함되면 제외(대소문자 무시)
    - 비공개(`isPostNotOpen`) 제외
    """
    now = now or now_kst()
    blog = blog or {}
    cats = {str(c).strip() for c in (blog.get("categories") or []) if str(c).strip()}
    excludes = [str(x).strip().lower() for x in (blog.get("exclude_title") or []) if str(x).strip()]

    out: list[dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        log_no = str(it.get("log_no") or "").strip()
        title = str(it.get("title") or "")
        if not log_no or not title:
            continue
        if it.get("is_not_open"):
            continue
        category_no = str(it.get("category_no") or "").strip()
        if cats and category_no not in cats:
            continue
        if any(x in title.lower() for x in excludes):
            continue
        published_at = it.get("published_at")
        precision = it.get("published_at_precision")
        if not published_at:
            published_at, precision = parse_blog_add_date(it.get("add_date"), now)
        if not published_at or published_at[:10] != date_iso:
            continue
        out.append(
            {
                "log_no": log_no,
                "title": title,
                "category_no": category_no,
                "published_at": published_at,
                "published_at_precision": precision or "date",
                "tags": list(it.get("tags") or []),
            }
        )
    out.sort(key=lambda r: r["published_at"], reverse=True)
    return out


def _page_only_older(items: list[dict[str, Any]], date_iso: str, now: datetime) -> bool:
    """페이지의 모든 파싱 가능 날짜가 대상 날짜보다 이전이면 True (페이지네이션 중단용)."""
    dates: list[str] = []
    for it in items:
        iso = it.get("published_at")
        if not iso:
            iso, _ = parse_blog_add_date(it.get("add_date"), now)
        if iso:
            dates.append(str(iso)[:10])
    return bool(dates) and max(dates) < date_iso


# ---------------------------------------------------------------------------
# 수집: 목록 / RSS / 본문
# ---------------------------------------------------------------------------


def fetch_blog_rss(
    client: HttpClient,
    blog_id: str,
    *,
    cache_dir: str | Path | None = None,
    refresh: bool = False,
) -> tuple[dict[str, dict[str, Any]], str | None]:
    """블로그 RSS → ({logNo: {...}}, 오류 | None)."""
    cache = _cache_dir(cache_dir)
    res = client.get_text(
        BLOG_RSS_URL.format(blog_id=blog_id),
        cache_path=(cache / "rss.xml") if cache else None,
        refresh=refresh,
    )
    if not res.ok:
        return ({}, res.error or f"HTTP {res.status}")
    try:
        return (parse_blog_rss(res.text), None)
    except (ET.ParseError, ValueError) as exc:
        return ({}, f"parse error: {exc}")


def fetch_blog_list(
    client: HttpClient,
    blog: dict[str, Any],
    date_iso: str,
    *,
    cache_dir: str | Path | None = None,
    refresh: bool = False,
    now: datetime | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """블로그 하루치 글 목록(필터·RSS 시각 승격·폴백 체인 포함).

    반환: (선택된 글 목록, {"source": "api"|"html"|"rss"|"none", "errors": [str, ...]})
    - `cache_dir`는 그 블로그의 캐시 폴더 (`list_p{n}.json`, `list_fallback.html`, `rss.xml`).
    """
    now = now or now_kst()
    cache = _cache_dir(cache_dir)
    blog_id = str(blog.get("id") or "").strip()
    errors: list[str] = []
    if not blog_id:
        return ([], {"source": "none", "errors": ["missing blog id"]})

    # 1) 목록 API (최신 30건씩, 대상 날짜 이전만 나오면 중단)
    api_items: list[dict[str, Any]] = []
    api_error: str | None = None
    page = 1
    while page <= BLOG_LIST_MAX_PAGES:
        res = client.get_text(
            BLOG_LIST_URL,
            params={
                "blogId": blog_id,
                "currentPage": page,
                "countPerPage": BLOG_LIST_PAGE_SIZE,
                "categoryNo": 0,
                "parentCategoryNo": 0,
            },
            headers={"Referer": f"https://blog.naver.com/{blog_id}"},
            cache_path=(cache / f"list_p{page}.json") if cache else None,
            refresh=refresh,
        )
        if not res.ok:
            err = res.error or f"HTTP {res.status}"
            if page == 1:
                api_error = err
                api_items = []
            else:
                errors.append(f"list api p{page}: {err}")
            break
        try:
            page_items, total = parse_blog_list_json(res.text)
        except (ValueError, TypeError) as exc:
            if page == 1:
                api_error = f"parse error: {exc}"
                api_items = []
            else:
                errors.append(f"list api p{page}: parse error: {exc}")
            break
        api_items.extend(page_items)
        if len(page_items) < BLOG_LIST_PAGE_SIZE:
            break
        if total and len(api_items) >= total:
            break
        if _page_only_older(page_items, date_iso, now):
            break
        page += 1

    list_items: list[dict[str, Any]] = api_items
    source = "api" if api_items else "none"
    if api_error is not None:
        errors.append(f"list api: {api_error}")

    # 2) 폴백: 목록 HTML
    if not list_items:
        res = client.get_text(
            BLOG_LIST_HTML_URL,
            params={"blogId": blog_id, "viewdate": date_iso.replace("-", ""), "categoryNo": 0},
            headers={"Referer": f"https://blog.naver.com/{blog_id}"},
            cache_path=(cache / "list_fallback.html") if cache else None,
            refresh=refresh,
        )
        if not res.ok:
            errors.append(f"list html: {res.error or f'HTTP {res.status}'}")
        else:
            html_items = parse_blog_list_html(res.text, blog_id)
            if html_items:
                list_items = html_items
                source = "html"
            else:
                errors.append("list html: no items parsed")

    # 3) RSS: 시각(pubDate) 보강 + 목록 실패 시 목록 폴백
    rss_entries, rss_error = fetch_blog_rss(client, blog_id, cache_dir=cache, refresh=refresh)
    if list_items:
        for it in list_items:
            entry = rss_entries.get(it["log_no"])
            if not entry:
                continue
            if entry.get("published_at"):
                it["published_at"] = entry["published_at"]
                it["published_at_precision"] = "minute"
            if not it.get("tags") and entry.get("tags"):
                it["tags"] = list(entry["tags"])
    else:
        if rss_error:
            errors.append(f"list rss: {rss_error}")
        rss_items = [
            {
                "log_no": log_no,
                "title": entry.get("title") or "",
                "add_date": "",
                "category_no": "",
                "is_not_open": False,
                "published_at": entry.get("published_at"),
                "published_at_precision": "minute" if entry.get("published_at") else None,
                "tags": list(entry.get("tags") or []),
            }
            for log_no, entry in rss_entries.items()
        ]
        if rss_items:
            list_items = rss_items
            source = "rss"
        elif rss_entries == {} and rss_error is None:
            errors.append("list rss: no items parsed")

    if not list_items:
        return ([], {"source": "none", "errors": errors})

    selected = select_blog_posts(list_items, date_iso=date_iso, blog=blog, now=now)
    return (selected, {"source": source, "errors": errors})


def fetch_blog_body(
    client: HttpClient,
    blog_id: str,
    log_no: str,
    *,
    cache_dir: str | Path | None = None,
    refresh: bool = False,
    body_limit: int | None = BLOG_BODY_LIMIT,
) -> tuple[dict[str, Any] | None, str | None]:
    """블로그 글 본문 HTML 1건 → ({"body_text", "tags"}, 오류 | None)."""
    cache = _cache_dir(cache_dir)
    res = client.get_text(
        BLOG_POST_URL.format(blog_id=blog_id, log_no=log_no),
        headers={"Referer": f"https://blog.naver.com/{blog_id}"},
        cache_path=(cache / f"{log_no}.html") if cache else None,
        refresh=refresh,
    )
    if not res.ok:
        return (None, res.error or f"HTTP {res.status}")
    try:
        parsed = extract_blog_post(res.text, body_limit=body_limit)
    except Exception as exc:  # 파서 방어
        return (None, f"parse error: {type(exc).__name__}: {exc}")
    return (parsed, None)


# ---------------------------------------------------------------------------
# 한 번에 수집 (블로그 단위 격리)
# ---------------------------------------------------------------------------


def collect_blogs(
    client: HttpClient,
    blogs: list[dict[str, Any]] | None,
    *,
    date_iso: str,
    settings: dict[str, Any] | None = None,
    cache_dir: str | Path | None = None,
    skip_bodies: bool = False,
    refresh: bool = False,
    now: datetime | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """블로그 전체 수집 → (posts 레코드 목록, 블로그별 리포트 목록).

    - `cache_dir`: 날짜 단위 캐시 루트(예: `data/cache/raw/{date}`). 블로그별 `{cache_dir}/{blog_id}/`.
    - `enabled: false` 블로그는 조회·리포트에서 제외.
    - 블로그 하나가 실패해도 나머지 블로그는 계속 저장하고, 실패는 `errors`에 기록.
    """
    now = now or now_kst()
    fetched_at = now.isoformat(timespec="seconds")
    cache_root = _cache_dir(cache_dir)
    posts: list[dict[str, Any]] = []
    report: list[dict[str, Any]] = []

    for blog in blogs or []:
        if not isinstance(blog, dict):
            continue
        blog_id = str(blog.get("id") or "").strip()
        if not blog_id or not blog.get("enabled", True):
            continue
        name = str(blog.get("name") or blog_id)
        errors: list[str] = []
        blog_cache = (cache_root / blog_id) if cache_root is not None else None
        posts_today = 0
        bodies_fetched = 0
        source = "none"
        try:
            items, meta = fetch_blog_list(
                client, blog, date_iso, cache_dir=blog_cache, refresh=refresh, now=now
            )
            source = str(meta.get("source") or "none")
            errors.extend(str(e) for e in (meta.get("errors") or []))
            for it in items:
                log_no = it["log_no"]
                rec: dict[str, Any] = {
                    "id": f"{blog_id}_{log_no}",
                    "source_type": "blog",
                    "blog_id": blog_id,
                    "source_name": name,
                    "log_no": log_no,
                    "title": it["title"],
                    "url": BLOG_POST_LINK.format(blog_id=blog_id, log_no=log_no),
                    "published_at": it.get("published_at"),
                    "published_at_precision": it.get("published_at_precision") or "date",
                    "category_no": it.get("category_no") or "",
                    "tags": list(it.get("tags") or []),
                    "body_text": "",
                    "body_chars": 0,
                    "fetched_at": fetched_at,
                }
                if not skip_bodies:
                    body, err = fetch_blog_body(
                        client, blog_id, log_no, cache_dir=blog_cache, refresh=refresh
                    )
                    if body is None:
                        errors.append(f"{log_no}: {err or 'fetch failed'}")
                    else:
                        text = truncate_text(body.get("body_text") or "", BLOG_BODY_LIMIT)
                        rec["body_text"] = text
                        rec["body_chars"] = len(text)
                        if body.get("tags"):
                            rec["tags"] = list(body["tags"])
                        if text:
                            bodies_fetched += 1
                posts.append({k: rec.get(k) for k in POST_FIELDS})
                posts_today += 1
        except Exception as exc:  # 예상치 못한 오류도 블로그 단위로 격리
            errors.append(f"unexpected: {type(exc).__name__}: {exc}")
        report.append(
            {
                "blog_id": blog_id,
                "name": name,
                "posts_today": posts_today,
                "bodies_fetched": bodies_fetched,
                "source": source,
                "errors": errors,
            }
        )
    return (posts, report)
