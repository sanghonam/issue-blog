# -*- coding: utf-8 -*-
"""사진 후보 모으기: 글감 확인에 쓴 블로그 글의 본문 사진 + (정보형) 쇼핑 검색 상품 이미지 (+ 모자라면 구글 이미지).

2026-12-30 사용자 결정: 블로그 사진을 써도 된다. 거르는 기준은 review.py.
같은 장면이라고 확인된 글(about·same_scene)의 사진만 모은다.
"""
from __future__ import annotations

import hashlib
import html as H
import json
import re
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

from topics.fashion.select import match as M

LINKDATA = re.compile(r"data-linkdata='(\{[^']*\})'")
CAPTION = re.compile(r'<div class="se-module se-module-text se-caption"[^>]*>(.*?)</div>', re.S)
MIN_SIDE = 400        # 이보다 작은 사진은 버린다 (연예 Stage 6과 같은 폭 기준)
PER_POST = 10         # 글 하나에서 받을 사진 수
MIN_BYTES = 8000


def parse_post_images(page: str) -> list[dict[str, Any]]:
    """m.blog 글 HTML → 본문 사진 [{src, width, height, caption}] (글 순서). 스티커·작은 사진은 뺀다."""
    out = []
    comps = re.split(r'<div class="se-component ', page)
    for comp in comps[1:]:
        if not comp.startswith("se-image") and not comp.startswith("se-imageStrip") and not comp.startswith("se-imageGroup"):
            continue
        cap = CAPTION.search(comp)
        caption = re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", "", cap.group(1)))).replace("\u200b", "").strip() if cap else ""
        for m in LINKDATA.finditer(comp):
            try:
                d = json.loads(m.group(1))
            except ValueError:
                continue
            w, h = int(d.get("originalWidth") or 0), int(d.get("originalHeight") or 0)
            src = (d.get("src") or "").split("?")[0]
            if not src or min(w, h) < MIN_SIDE:
                continue
            out.append({"src": src + "?type=w966", "width": w, "height": h, "caption": caption})
    return out


def download(url: str, path: Path, referer: str = "https://m.blog.naver.com/") -> bool:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": referer})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310 (네이버 블로그·쇼핑 이미지 서버)
            data = r.read()
    except OSError:
        return False
    if len(data) < MIN_BYTES:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return True


def scene_sources(c: dict[str, Any]) -> list[dict[str, Any]]:
    """같은 장면이라고 확인된 블로그의 글 [{blog, url}]. F2 결과(read)를 쓰고, 옛 결과면 후보 글 목록으로."""
    ok_blogs = {cl["blog"] for cl in c.get("claims") or [] if cl.get("about") and cl.get("same_scene")}
    read = c.get("read") or [{"blog": p["blog_id"], "url": f"https://m.blog.naver.com/{p['blog_id']}/{p['log_no']}"}
                             for p in c.get("posts") or []]
    return [r for r in read if r["blog"] in ok_blogs]


def collect_blog(c: dict[str, Any], get_page: Callable[[str], str | None], work: Path,
                 download_fn: Callable[[str, Path], bool] = download, pause: float = 0.3) -> list[dict[str, Any]]:
    """글감 c의 같은 장면 글에서 사진을 받는다 → 후보 [{file, src, origin:'blog', blog, post_url, caption, width, height}]."""
    out, seen = [], set()
    for s in scene_sources(c):
        page = get_page(s["url"])
        if not page:
            continue
        for k, im in enumerate(parse_post_images(page)[:PER_POST]):
            if im["src"] in seen:
                continue
            seen.add(im["src"])
            name = hashlib.sha1(im["src"].encode()).hexdigest()[:16]
            f = work / "files" / f"{c['id']}_{name}.jpg"
            if not f.exists():
                if not download_fn(im["src"], f):
                    continue
                time.sleep(pause)
            out.append({"file": str(f), "src": im["src"], "origin": "blog", "blog": s["blog"], "post_url": s["url"],
                        "caption": im["caption"], "width": im["width"], "height": im["height"]})
    return out


def collect_shop(c: dict[str, Any], shop_page: dict[str, Any] | None, work: Path,
                 download_fn: Callable[[str, Path], bool] = download, limit: int = 6) -> list[dict[str, Any]]:
    """정보형: 쇼핑 검색 화면의 상품 이미지 (브라우저가 읽은 imgs). 같은 제품인지는 검수가 본다."""
    out = []
    for im in ((shop_page or {}).get("imgs") or [])[:limit]:
        name = hashlib.sha1(im["src"].encode()).hexdigest()[:16]
        f = work / "files" / f"{c['id']}_shop_{name}.jpg"
        if f.exists() or download_fn(im["src"], f):
            out.append({"file": str(f), "src": im["src"], "origin": "shop", "blog": "shopping", "post_url": shop_page.get("url"),
                        "caption": im.get("alt") or "", "width": im.get("w"), "height": im.get("h")})
    return out


def google_queries(c: dict[str, Any]) -> list[dict[str, str]]:
    """구글 이미지 검색어 (연예 Stage 6 ego/google_images.mjs 형식). 2026-12-30: 2~3개 → 4~5개.
    인물+아이템, 인물+장면, 인물+장면 이름(행사·장소, 날짜·설명 빼고), 인물+아이템+착장, 정보형이면 브랜드 제품."""
    raw = re.sub(r"\([^)]*\)", "", c.get("scene_used") or c.get("scene") or "")
    raw = re.sub(r"^\s*\d{4}-\d{2}-\d{2}\s*", "", raw)
    raw = re.split(r"\s*\.\s|\sB\d", raw)[0]            # '. B1·B2…' 같은 판정 꼬리 빼기
    words = raw.replace(":", " ").split()
    scene = " ".join(words[:4])                             # 장면 앞 4낱말
    m = re.search(r"(.+?)(에서|에 참석|출국길|입국길)", raw)    # 행사·장소 이름
    event = " ".join((m.group(1) + ("" if m.group(2) == "에서" else " " + m.group(2))).replace(":", " ").split()[:3]) if m else ""
    p = c["person_key"]
    qs = [f"{p} {c['item']}", f"{p} {scene}".strip(), f"{p} {event}".strip() if event else "", f"{p} {c['item']} 착장"]
    b = (c.get("m1") or {}).get("brand") or {}
    if c.get("type") == "정보형" and b:
        qs.append(M.shop_query(b))
    return [{"slot": "fashion", "q": q} for q in dict.fromkeys(q for q in qs if q.strip())]
