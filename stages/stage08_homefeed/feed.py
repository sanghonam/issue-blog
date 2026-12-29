# -*- coding: utf-8 -*-
"""홈피드(모바일 네이버 메인 '추천' 탭)·블로그 홈 주제별 보기 응답을 카드 레코드로 바꾼다.

네트워크를 쓰지 않는 순수 함수만 둔다. 수집은 collect.py, 집계는 analyze.py.

- 홈피드 API: m.naver.com/nvhaproxy_craft/v1/homefeed/mainHomefeed/1/feeds
  한 세션 = page 1부터 hasNext가 false가 될 때까지(보통 10쪽, 카드 150개 안팎).
- 주제별 보기 API: section.blog.naver.com/ajax/DirectoryPostList.naver?directorySeq=N&pageNo=P
  (응답 앞에 `)]}',` 접두어가 붙는다)
"""
from __future__ import annotations

import json
import re
import urllib.parse
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
HOMEFEED_URL = "https://m.naver.com/nvhaproxy_craft/v1/homefeed/mainHomefeed/1/feeds"
SECTION_URL = "https://section.blog.naver.com/ajax/DirectoryPostList.naver"
SECTION_TOP_URL = "https://section.blog.naver.com/ajax/DirectoryTopPostList.naver"

# 블로그 홈 주제 번호 (DirectoryList.naver로 확인, 2026-12-30)
ENTER_DIRECTORIES = {12: "스타·연예인", 10: "방송", 9: "드라마", 6: "영화", 11: "음악"}
# 글 HTML의 directoryName(글 주제)이 이 중 하나면 '연예 글'로 본다
ENTER_DIRECTORY_NAMES = set(ENTER_DIRECTORIES.values())

_POST_ID = re.compile(r"^(?P<blog>[A-Za-z0-9_-]+)_(?P<log>\d{9,})$")
_BLOG_URL = re.compile(r"blog\.naver\.com/(?P<blog>[A-Za-z0-9_-]+)/(?P<log>\d{9,})")


def ts_to_iso(value: Any) -> str | None:
    """초 또는 밀리초 유닉스 시각 → KST ISO 문자열."""
    if value in (None, "", 0):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v > 1e11:  # 밀리초
        v /= 1000.0
    return datetime.fromtimestamp(v, KST).isoformat(timespec="seconds")


def next_params(page_json: dict[str, Any]) -> dict[str, Any] | None:
    """다음 쪽 요청 파라미터. 마지막 쪽이면 None."""
    pi = page_json.get("pageInfo") or {}
    if not pi.get("hasNext"):
        return None
    return {
        "sessionId": (page_json.get("feedInfo") or {}).get("sessionId", ""),
        "page": int(pi.get("page", 1)) + 1,
        "pullToRefresh": 0,
        "nextCursor": pi.get("nextCursor"),
        "adAfterCardsCount": pi.get("adAfterCardsCount", 0),
        "adNextSeq": pi.get("adNextSeq", 0),
    }


def first_page_params() -> dict[str, Any]:
    return {"page": 1, "pullToRefresh": 0}


def page_url(params: dict[str, Any]) -> str:
    return HOMEFEED_URL + "?" + urllib.parse.urlencode(params)


def _post_ids(item: dict[str, Any]) -> tuple[str | None, int | None]:
    """블로그 '글'이면 (blogId, logNo). 클립·카페·기타는 (None, None)."""
    reaction = item.get("reaction") or {}
    if reaction.get("likeServiceId") == "BLOG" and reaction.get("categoryId") == "post":
        m = _POST_ID.match(str(reaction.get("contentId") or ""))
        if m:
            return m.group("blog"), int(m.group("log"))
    m = _BLOG_URL.search(str(item.get("url") or ""))
    if m and "/clip/" not in str(item.get("url")):
        return m.group("blog"), int(m.group("log"))
    return None, None


def content_kind(item: dict[str, Any], service: str | None) -> str:
    url = str(item.get("url") or "")
    blog_id, _ = _post_ids(item)
    if blog_id:
        return "influencer_post" if "in.naver.com" in url else "blog_post"
    if item.get("clip") or "/clip/" in url or "shorts" in url:
        return "clip"
    if service == "CAFE" or "cafe.naver.com" in url:
        return "cafe"
    return (service or "other").lower()


def parse_feed_page(page_json: dict[str, Any], *, snapshot_id: str, source: str,
                    collected_at: str, page_no: int, start_pos: int) -> list[dict[str, Any]]:
    """홈피드 한 쪽 → 카드 레코드 목록. pos는 세션 안 전체 순번(1부터, 광고 포함)."""
    rows: list[dict[str, Any]] = []
    session_id = (page_json.get("feedInfo") or {}).get("sessionId")
    for i, card in enumerate(page_json.get("cards") or []):
        contents = card.get("contents") or {}
        item = contents.get("item") or {}
        bp = contents.get("byPass") or {}
        channel = contents.get("channel") or {}
        service = bp.get("service")
        row: dict[str, Any] = {
            "snapshot_id": snapshot_id,
            "source": source,
            "collected_at": collected_at,
            "session_id": session_id,
            "page": page_no,
            "pos": start_pos + i,
            "code": card.get("code"),
        }
        if not item:
            # 광고·숏텐츠·웹툰 같은 모듈 카드. 숏텐츠(엔터 토픽)는 이슈 신선도 기준으로 쓰므로 토픽만 남긴다.
            if card.get("code") == "searchShortentsNow":
                row["topics"] = [
                    {"category": t.get("category"), "keyword": t.get("airsKeyword"),
                     "created_at": ts_to_iso(t.get("createdTime")), "title": t.get("title")}
                    for t in contents.get("items") or []
                ]
            rows.append(row)
            continue
        blog_id, log_no = _post_ids(item)
        media = item.get("mediaItems") or []
        crop = (media[0].get("bestCropUrl") or {}) if media else {}
        summary = item.get("summary") or {}
        row.update({
            "service": service,
            "kind": content_kind(item, service),
            "retriever": bp.get("retriever"),
            "template": bp.get("templateId"),
            "searched_keyword": bp.get("searched_keyword") or "",
            "seed_keyword": bp.get("seed_keyword") or "",
            "is_curated": bool(bp.get("is_curated")),
            "title": item.get("title") or "",
            "summary": (summary.get("text") or "")[:300] if isinstance(summary, dict) else "",
            "url": item.get("url"),
            "blog_id": blog_id,
            "log_no": log_no,
            "channel_name": channel.get("name"),
            "channel_blog_id": ((channel.get("extra") or {}).get("blog") or {}).get("blogId"),
            "created_at": ts_to_iso(item.get("created")),
            "image_count": len(item.get("images") or []),
            "crop_ratios": sorted(crop.keys()),
        })
        rows.append(row)
    return rows


def parse_session(pages: list[dict[str, Any]], *, snapshot_id: str, source: str,
                  collected_at: str) -> list[dict[str, Any]]:
    """한 세션의 여러 쪽을 이어서 카드 레코드로."""
    out: list[dict[str, Any]] = []
    for n, pj in enumerate(pages, start=1):
        out.extend(parse_feed_page(pj, snapshot_id=snapshot_id, source=source,
                                   collected_at=collected_at, page_no=n, start_pos=len(out) + 1))
    return out


# ---------------------------------------------------------------- 블로그 홈 주제별 보기
def strip_xssi(text: str) -> Any:
    """`)]}',\\n{...}` 같은 접두어를 떼고 JSON 파싱."""
    i = text.find("{")
    if i < 0:
        raise ValueError("JSON 본문이 없다")
    return json.loads(text[i:])


def parse_section_list(text: str, *, directory_seq: int, collected_at: str,
                       page_no: int, top: bool = False) -> list[dict[str, Any]]:
    """주제별 보기(또는 주제별 TOP) 응답 → 글 레코드."""
    data = strip_xssi(text)
    result = data.get("result")
    if isinstance(result, dict):
        posts = result.get("postList") or []
    elif isinstance(result, list):
        posts = result
    else:
        posts = []
    rows = []
    for rank, p in enumerate(posts, start=1):
        blog_id = p.get("domainIdOrBlogId") or p.get("blogId")
        rows.append({
            "collected_at": collected_at,
            "directory_seq": directory_seq,
            "directory_name": ENTER_DIRECTORIES.get(directory_seq),
            "list": "top" if top else "list",
            "page": page_no,
            "rank": rank,
            "blog_id": blog_id,
            "log_no": int(p["logNo"]) if p.get("logNo") else None,
            "nickname": p.get("nickname"),
            "title": p.get("title") or "",
            "like": p.get("sympathyCnt"),
            "comment": p.get("commentCnt"),
            "added_at": ts_to_iso(p.get("addDate")),
            "thumb_count": len(p.get("thumbnails") or []),
        })
    return rows
