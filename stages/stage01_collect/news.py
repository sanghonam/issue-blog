# -*- coding: utf-8 -*-
"""Stage 01-A: 네이버 엔터 랭킹·트렌드 키워드·상위 기사 본문 수집.

- 랭킹 API 3종(많이 본 / 5분 많이 본 / 공감 많은) → 기사 병합(`channels[]`, 최소 `rank`)
- 트렌드 키워드 top 20 → `trend_keywords.json`
- 상위 `body_top_n` 기사 본문 + 메타(언론사·입력시각) 보강
- (선택) 뉴스스탠드 ct6 = ego-browser가 저장한 `newsstand_ct6.json` 병합
- 실패 채널/기사는 `errors[]`에 남기고 계속 진행(예외를 밖으로 던지지 않음)
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from common.config import KST
from common.http_client import HttpClient

try:  # 프로젝트 루트 / 스테이지 폴더 어느 쪽에서 import 돼도 동작
    from stages.stage01_collect.parsers import (
        clean_text,
        extract_news_article,
        normalize_text,
        parse_naver_json,
        parse_news_date,
        truncate_text,
    )
except ModuleNotFoundError:  # pragma: no cover
    from parsers import (  # type: ignore
        clean_text,
        extract_news_article,
        normalize_text,
        parse_naver_json,
        parse_news_date,
        truncate_text,
    )

# ---------------------------------------------------------------------------
# 상수 (2026-12 응답 검증 완료)
# ---------------------------------------------------------------------------

ENTERTAIN_API = "https://api-gw.entertain.naver.com"
RANKING_ENDPOINTS: dict[str, str] = {
    "most_viewed": "/ranking/most-viewed",
    "five_minutes": "/ranking/five-minutes",
    "sympathy": "/ranking/sympathy",
}
TREND_KEYWORDS = "/ranking/trend-keyword"
REFERER = "https://m.entertain.naver.com/ranking"

NEWSSTAND_CHANNEL = "newsstand_ct6"
DEFAULT_RANKING_SOURCES: tuple[str, ...] = ("most_viewed", "five_minutes", "sympathy")
CHANNEL_ORDER: tuple[str, ...] = (*DEFAULT_RANKING_SOURCES, NEWSSTAND_CHANNEL)

NEWS_ARTICLE_URL = "https://n.news.naver.com/article/{office_id}/{article_id}"
NEWS_FIELDS: tuple[str, ...] = (
    "id",
    "source_type",
    "channels",
    "rank",
    "title",
    "press",
    "office_id",
    "article_id",
    "url",
    "published_at",
    "summary",
    "count",
    "body_text",
    "fetched_at",
)


# ---------------------------------------------------------------------------
# 작은 헬퍼
# ---------------------------------------------------------------------------


def now_kst() -> datetime:
    return datetime.now(KST)


def _to_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _cache_dir(path: str | Path | None) -> Path | None:
    return Path(path) if path is not None else None


def _channel_sort_key(channel: str) -> tuple[int, str]:
    try:
        return (CHANNEL_ORDER.index(channel), channel)
    except ValueError:
        return (len(CHANNEL_ORDER), channel)


def _sort_channels(channels: list[str]) -> list[str]:
    seen: list[str] = []
    for ch in channels:
        if ch not in seen:
            seen.append(ch)
    return sorted(seen, key=_channel_sort_key)


# ---------------------------------------------------------------------------
# 정규화·병합
# ---------------------------------------------------------------------------


def normalize_ranking_article(raw: dict[str, Any], channel: str) -> dict[str, Any] | None:
    """랭킹 API 기사 1건 → news 레코드(중간 형태). id/url 없으면 None.

    - `thumbnail` 필드는 버림 (이미지 수집 안 함)
    - `officeName`/`date`가 없는 채널(5분/공감)은 빈 값/None → 나중에 기사 HTML로 보강
    """
    if not isinstance(raw, dict):
        return None
    office_id = str(raw.get("officeId") or "").strip()
    article_id = str(raw.get("articleId") or "").strip()
    if not office_id or not article_id:
        return None
    return {
        "id": f"news_{office_id}_{article_id}",
        "source_type": "news",
        "channels": [channel],
        "rank": _to_int(raw.get("rank")),
        "title": clean_text(raw.get("title")),
        "press": normalize_text(raw.get("officeName")),
        "office_id": office_id,
        "article_id": article_id,
        "url": NEWS_ARTICLE_URL.format(office_id=office_id, article_id=article_id),
        "published_at": parse_news_date(raw.get("date")),
        "summary": normalize_text(raw.get("subContent")),
        "count": _to_int(raw.get("count")),
        "body_text": "",
        "fetched_at": "",
    }


def is_date_only(iso: str | None) -> bool:
    """날짜만 있는 시각(자정 정각, 랭킹 API `date` 필드 유래)인지."""
    return isinstance(iso, str) and "T00:00:00" in iso


def normalize_newsstand_items(raw_items: Any) -> tuple[list[dict[str, Any]], int]:
    """뉴스스탠드 ct6 항목 `{title, press, url}` → news 레코드 목록 (+제외 수).

    - URL이 네이버 기사(`/article/{oid}/{aid}` 등)면 랭킹 기사와 같은 `id` → 채널만 합쳐짐
    - 언론사 원문 URL(대부분)은 `office_id`/`article_id`가 없으므로 `news_ns_{해시}` id로 별도 항목
    """
    if not isinstance(raw_items, list):
        return ([], 0)
    items: list[dict[str, Any]] = []
    skipped = 0
    for raw in raw_items:
        if not isinstance(raw, dict):
            skipped += 1
            continue
        url = str(raw.get("url") or "").strip()
        title = clean_text(raw.get("title"))
        press = normalize_text(raw.get("press") or raw.get("officeName"))
        if not url or not title:
            skipped += 1
            continue
        ids = parse_news_url(url)
        if ids is not None:
            office_id, article_id = ids
            rec_id = f"news_{office_id}_{article_id}"
            canonical_url = NEWS_ARTICLE_URL.format(office_id=office_id, article_id=article_id)
        else:
            office_id, article_id = "", ""
            rec_id = "news_ns_" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]
            canonical_url = url
        items.append(
            {
                "id": rec_id,
                "source_type": "news",
                "channels": [NEWSSTAND_CHANNEL],
                "rank": None,
                "title": title,
                "press": press,
                "office_id": office_id,
                "article_id": article_id,
                "url": canonical_url,
                "published_at": None,
                "summary": "",
                "count": None,
                "body_text": "",
                "fetched_at": "",
            }
        )
    return (items, skipped)


def parse_news_url(url: str) -> tuple[str, str] | None:
    """기사 URL → (officeId, articleId). 네이버 뉴스/엔터 URL 형태만 인식."""
    if not url:
        return None
    m = re.search(r"/(?:article|mnews/article)/(\d{1,4})/(\d{6,})", url)
    if m:
        return (m.group(1), m.group(2))
    m = re.search(r"[?&]oid=(\d{1,4})[^#]*?[?&]aid=(\d{6,})", url)
    if m:
        return (m.group(1), m.group(2))
    return None


def merge_news_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """같은 기사(`id`, 없으면 `office_id`/`article_id`)를 합친다.

    - `channels`: 합집합(정규 순서)
    - `rank`: 가장 작은(좋은) 순위. 모두 없으면 None
    - 빈 `press`/`summary`/`published_at`/`title`은 다른 레코드 값으로 보강
    - 정렬: rank 오름차순(순위 없는 항목은 뒤, 입력 순서 유지)
    """
    merged: dict[Any, dict[str, Any]] = {}
    for it in items:
        if not isinstance(it, dict):
            continue
        key = it.get("id") or (it.get("office_id", ""), it.get("article_id", ""))
        cur = merged.get(key)
        if cur is None:
            merged[key] = {
                **it,
                "channels": list(it.get("channels") or []),
            }
            continue
        cur["channels"].extend(it.get("channels") or [])
        ranks = [r for r in (cur.get("rank"), it.get("rank")) if r is not None]
        cur["rank"] = min(ranks) if ranks else None
        for field in ("title", "press", "published_at", "summary"):
            if not cur.get(field) and it.get(field):
                cur[field] = it[field]
        if cur.get("count") is None and it.get("count") is not None:
            cur["count"] = it["count"]
        if not cur.get("body_text") and it.get("body_text"):
            cur["body_text"] = it["body_text"]
        if not cur.get("fetched_at") and it.get("fetched_at"):
            cur["fetched_at"] = it["fetched_at"]

    out: list[dict[str, Any]] = []
    for rec in merged.values():
        rec["channels"] = _sort_channels(rec["channels"])
        out.append(rec)
    out.sort(key=lambda r: (r.get("rank") is None, r.get("rank") if r.get("rank") is not None else 0))
    return out


# ---------------------------------------------------------------------------
# 수집: 랭킹 / 트렌드 키워드 / 기사 HTML
# ---------------------------------------------------------------------------


def fetch_rankings(
    client: HttpClient,
    *,
    sources: list[str] | tuple[str, ...] | None = None,
    cache_dir: str | Path | None = None,
    refresh: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """랭킹 채널들 수집 → (병합된 기사 목록, {"channels": {ch: 건수}, "errors": [...]})."""
    channel_list = list(sources) if sources is not None else list(DEFAULT_RANKING_SOURCES)
    cache = _cache_dir(cache_dir)
    raw_items: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    errors: list[dict[str, Any]] = []

    for channel in channel_list:
        endpoint = RANKING_ENDPOINTS.get(channel)
        if endpoint is None:
            counts[channel] = 0
            errors.append({"channel": channel, "error": "unknown channel"})
            continue
        res = client.get_text(
            ENTERTAIN_API + endpoint,
            headers={"Referer": REFERER},
            cache_path=(cache / f"ranking_{channel}.json") if cache else None,
            refresh=refresh,
        )
        if not res.ok:
            counts[channel] = 0
            errors.append({"channel": channel, "error": res.error or f"HTTP {res.status}"})
            continue
        try:
            data = parse_naver_json(res.text)
            articles = data["result"]["articles"]
            if not isinstance(articles, list):
                raise TypeError("articles is not a list")
        except (ValueError, KeyError, TypeError) as exc:
            counts[channel] = 0
            errors.append({"channel": channel, "error": f"parse error: {exc}"})
            continue
        n = 0
        for raw in articles:
            rec = normalize_ranking_article(raw, channel)
            if rec is None:
                continue
            raw_items.append(rec)
            n += 1
        counts[channel] = n

    return (merge_news_items(raw_items), {"channels": counts, "errors": errors})


def normalize_trend_keywords(data: dict[str, Any]) -> dict[str, Any]:
    """트렌드 키워드 응답 → `{"basis_date": ..., "keywords": [{rank, keyword, topicId, searchUrl}]}`.

    `thumbnail`·`doc`·`isNew` 등은 버림. rank 순 정렬.
    """
    result = data.get("result") if isinstance(data, dict) else None
    result = result if isinstance(result, dict) else {}
    status = result.get("status") if isinstance(result.get("status"), dict) else {}
    keywords: list[dict[str, Any]] = []
    for kw in result.get("keywords") or []:
        if not isinstance(kw, dict):
            continue
        keyword = normalize_text(kw.get("keyword"))
        if not keyword:
            continue
        keywords.append(
            {
                "rank": _to_int(kw.get("rank")),
                "keyword": keyword,
                "topicId": str(kw.get("topicId") or ""),
                "searchUrl": str(kw.get("searchUrl") or ""),
            }
        )
    keywords.sort(key=lambda k: (k["rank"] is None, k["rank"] if k["rank"] is not None else 0))
    return {"basis_date": status.get("basisDate"), "keywords": keywords}


def fetch_trend_keywords(
    client: HttpClient,
    *,
    cache_dir: str | Path | None = None,
    refresh: bool = False,
) -> tuple[dict[str, Any] | None, str | None]:
    """트렌드 키워드 수집 → (결과 dict | None, 오류 문자열 | None)."""
    cache = _cache_dir(cache_dir)
    res = client.get_text(
        ENTERTAIN_API + TREND_KEYWORDS,
        headers={"Referer": REFERER},
        cache_path=(cache / "trend_keywords.json") if cache else None,
        refresh=refresh,
    )
    if not res.ok:
        return (None, res.error or f"HTTP {res.status}")
    try:
        data = parse_naver_json(res.text)
    except ValueError as exc:
        return (None, f"parse error: {exc}")
    out = normalize_trend_keywords(data)
    if not out["keywords"]:
        return (None, "no keywords")
    return (out, None)


def fetch_article(
    client: HttpClient,
    office_id: str,
    article_id: str,
    *,
    cache_dir: str | Path | None = None,
    refresh: bool = False,
) -> tuple[dict[str, Any] | None, str | None]:
    """기사 HTML 1건 → `{press, published_at, published_at_precision, body_text}` (전체 본문)."""
    cache = _cache_dir(cache_dir)
    url = NEWS_ARTICLE_URL.format(office_id=office_id, article_id=article_id)
    res = client.get_text(
        url,
        cache_path=(cache / f"article_{office_id}_{article_id}.html") if cache else None,
        refresh=refresh,
    )
    if not res.ok:
        return (None, res.error or f"HTTP {res.status}")
    try:
        parsed = extract_news_article(res.text)
    except Exception as exc:  # 파서 방어
        return (None, f"parse error: {type(exc).__name__}: {exc}")
    return (parsed, None)


def load_newsstand_items(path: str | Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """ego-browser가 저장한 `newsstand_ct6.json` → (정규화 항목, 오류 목록).

    파일 형식: `[{"title","press","url"}]` 또는 `{"items": [...], ...}`.
    """
    errors: list[dict[str, Any]] = []
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return ([], [{"channel": NEWSSTAND_CHANNEL, "error": f"read error: {exc}"}])
    items_raw = raw.get("items") if isinstance(raw, dict) else raw
    items, skipped = normalize_newsstand_items(items_raw)
    if skipped:
        errors.append({"channel": NEWSSTAND_CHANNEL, "error": f"unparseable items: {skipped}"})
    return (items, errors)


# ---------------------------------------------------------------------------
# 한 번에 수집
# ---------------------------------------------------------------------------


def collect_news(
    client: HttpClient,
    *,
    date_iso: str,
    settings: dict[str, Any] | None = None,
    cache_dir: str | Path | None = None,
    body_top_n: int | None = None,
    skip_bodies: bool = False,
    skip_newsstand: bool = False,
    refresh: bool = False,
    now: datetime | None = None,
    newsstand_path: str | Path | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, dict[str, Any]]:
    """뉴스 전체 수집 (랭킹 → 트렌드 → 뉴스스탠드 병합 → 상위 본문·메타 보강).

    반환: (news_rows, trend_obj | None, report["news"] 부분)
    """
    settings = settings or {}
    news_cfg = settings.get("news") or {}
    cache = _cache_dir(cache_dir)
    now = now or now_kst()
    fetched_at = now.isoformat(timespec="seconds")
    body_limit = settings.get("body_excerpt_chars", 2500)

    sources = list(news_cfg.get("ranking_sources") or DEFAULT_RANKING_SOURCES)
    rows, rank_info = fetch_rankings(client, sources=sources, cache_dir=cache, refresh=refresh)
    channels: dict[str, int] = dict(rank_info["channels"])
    errors: list[dict[str, Any]] = list(rank_info["errors"])

    # 트렌드 키워드
    trend: dict[str, Any] | None = None
    if news_cfg.get("trend_keywords", True):
        trend, trend_err = fetch_trend_keywords(client, cache_dir=cache, refresh=refresh)
        if trend_err:
            errors.append({"channel": "trend_keywords", "error": trend_err})

    # 뉴스스탠드 ct6 (선택: 설정 true + ego-browser 수집 파일 존재 시)
    newsstand_status = "skipped"
    if not skip_newsstand and news_cfg.get(NEWSSTAND_CHANNEL):
        ns_file: Path | None
        if newsstand_path is not None:
            ns_file = Path(newsstand_path)
        elif cache is not None:
            ns_file = cache / f"{NEWSSTAND_CHANNEL}.json"
        else:
            ns_file = None
        if ns_file is not None and ns_file.is_file():
            ns_items, ns_errors = load_newsstand_items(ns_file)
            errors.extend(ns_errors)
            if ns_items:
                rows = merge_news_items(rows + ns_items)
                channels[NEWSSTAND_CHANNEL] = len(ns_items)
                newsstand_status = "merged"
            else:
                channels[NEWSSTAND_CHANNEL] = 0
        else:
            channels[NEWSSTAND_CHANNEL] = 0
    else:
        channels.setdefault(NEWSSTAND_CHANNEL, 0)

    # 상위 본문 + 부족한 메타(언론사·입력시각) 보강
    top_n = body_top_n if body_top_n is not None else int(news_cfg.get("body_top_n", 15) or 0)
    fetch_articles = (not skip_bodies) and bool(news_cfg.get("fetch_article_body", True))
    top_ids = {r["id"] for r in rows[:top_n]} if fetch_articles and top_n > 0 else set()
    bodies_fetched = 0

    if fetch_articles:
        for row in rows:
            if not row.get("office_id") or not row.get("article_id"):
                continue  # 뉴스스탠드 언론사 원문 링크 등 네이버 기사가 아닌 항목
            need_body = row["id"] in top_ids
            # 랭킹 API의 date는 날짜만(YYYYMMDD → 자정) 있다. 기사 HTML을 받는 경우 그 입력 시각으로 바꾼다
            date_only = is_date_only(row.get("published_at"))
            need_meta = not row.get("press") or not row.get("published_at")
            if not (need_body or need_meta):
                continue
            meta, err = fetch_article(
                client, row["office_id"], row["article_id"], cache_dir=cache, refresh=refresh
            )
            if meta is None:
                errors.append({"article": row["id"], "error": err or "fetch failed"})
                continue
            if meta.get("press") and not row.get("press"):
                row["press"] = meta["press"]
            meta_time = meta.get("published_at")
            if meta_time and (not row.get("published_at") or (date_only and not is_date_only(meta_time))):
                row["published_at"] = meta_time
            if need_body:
                body = truncate_text(meta.get("body_text") or "", body_limit)
                if body:
                    row["body_text"] = body
                    bodies_fetched += 1
                else:
                    errors.append({"article": row["id"], "error": "body not found"})

    final_rows: list[dict[str, Any]] = []
    for row in rows:
        row["fetched_at"] = fetched_at
        final_rows.append({k: row.get(k) for k in NEWS_FIELDS})

    report = {
        "channels": channels,
        "unique_articles": len(final_rows),
        "bodies_fetched": bodies_fetched,
        "trend_keywords": len(trend["keywords"]) if trend else 0,
        "newsstand_ct6": newsstand_status,
        "errors": errors,
    }
    return (final_rows, trend, report)
