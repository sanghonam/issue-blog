# -*- coding: utf-8 -*-
"""Stage 07 Step 5 — 글 끝 "같이 보면 좋은 글" 2개 고르기.

설계: docs/DESIGN.md Stage 7 (2026-12-29 사용자 결정)
- 후보: 같은 계정 블로그 RSS(https://rss.blog.naver.com/{blog_id}.xml)의 연예 카테고리 글 = 실제로 올라간 글만
  (예약만 걸린 글은 아직 RSS에 없음)
- 순서: 같은 인물(첫 태그) → 겹치는 태그 수 → 최근 순. 지금 쓰는 글과 같은 이슈(같은 제목)는 뺀다
- 무거운 글(사망·사고 등, 발행 기록 mood=무거움)은 무거운 글에만 붙인다
- 2개가 안 되면 넣지 않는다
"""
from __future__ import annotations

import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

TITLE = "같이 보면 좋은 글 👀"
COUNT = 2
CATEGORY = "스타·연예"


def fetch_rss(blog_id: str, timeout: int = 15) -> list[dict[str, Any]]:
    req = urllib.request.Request(f"https://rss.blog.naver.com/{blog_id}.xml", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 — 네이버 공개 RSS 고정 주소
        root = ET.fromstring(r.read())
    out = []
    for it in root.iter("item"):
        link = (it.findtext("link") or "").split("?")[0]
        try:
            when = parsedate_to_datetime(it.findtext("pubDate") or "").isoformat()
        except (TypeError, ValueError):
            when = ""
        out.append({"url": link, "title": (it.findtext("title") or "").strip(), "category": (it.findtext("category") or "").strip(),
                    "published": when})
    return out


def _norm(s: str) -> str:
    return re.sub(r"[\s#]", "", str(s)).lower()


def log_posts(pub_dir: Path, account: str) -> list[dict[str, Any]]:
    """그 계정의 날짜별 발행 기록(out/*/publish/{account}.json)에서 제목·태그·무게를 모은다."""
    rows = []
    for path in sorted(pub_dir.glob(f"*/publish/{account}.json")):
        try:
            rows += list((json.loads(path.read_text(encoding="utf-8")).get("posts") or {}).values())
        except (OSError, ValueError):
            continue
    return rows


def pick_related(feed: list[dict[str, Any]], logs: list[dict[str, Any]], *, title: str, tags: list[str], mood: str | None,
                 n: int = COUNT, category: str = CATEGORY) -> list[dict[str, Any]]:
    by_title = {_norm(r.get("title") or ""): r for r in logs if r.get("title")}
    mine = [_norm(t) for t in tags if str(t).strip()]
    lead = mine[0] if mine else None
    heavy = mood == "무거움"
    scored = []
    for k, item in enumerate(feed):  # RSS는 최근 순 → k가 작을수록 최근
        if item.get("category") != category or not item.get("url") or _norm(item["title"]) == _norm(title):
            continue
        rec = by_title.get(_norm(item["title"])) or {}
        if (rec.get("mood") == "무거움") != heavy:
            continue  # 무거운 글과 가벼운 글은 서로 붙이지 않음
        theirs = [_norm(t) for t in rec.get("tags") or []]
        same_lead = bool(lead and (lead in theirs or lead in _norm(item["title"])))
        overlap = len(set(mine) & set(theirs))
        scored.append(((not same_lead, -overlap, k), {**item, "same_person": same_lead, "overlap": overlap}))
    picked = [x for _, x in sorted(scored, key=lambda s: s[0])][:n]
    return picked if len(picked) >= n else []
