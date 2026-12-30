# -*- coding: utf-8 -*-
"""Stage 06 — 기사 페이지 안의 '다른 기사' 사진 거르기.

구글 이미지는 기사 페이지에 붙은 관련 기사·사이드바 썸네일도 그 기사 사진처럼 묶어 보여 준다.
(2026-12-30 21:20 회차 전소미 편: cashfeed posts/16614313 페이지의 다른 기사 썸네일 post/16613924/thumbnail이
기사 제목의 '전소미'로 통과해 남자 연예인 사진이 들어감. 사용자 결정: "기사내에 다른 기사사진은 절대 사용하지 않는것")

판단: 기사 페이지 HTML에서 사진 파일 이름을 찾아, 나오는 자리가 **모두** 다른 글로 가는 링크(<a href>) 안이면 다른 기사 사진.
한 번이라도 링크 밖(본문)이나 자기 기사·이미지 링크 안에 나오면 본문 사진. 페이지를 못 받거나 파일 이름이 없으면 판단하지 않는다(None).
"""
from __future__ import annotations

import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

PageFn = Callable[[str], "str | None"]  # page_url → HTML
A_OPEN = re.compile(r"<a\b[^>]*?href\s*=\s*[\"']([^\"']+)[\"']", re.I)
IMG_EXT = re.compile(r"\.(jpe?g|png|gif|webp|bmp)(\?|$)", re.I)
LOOKBACK = 3000
SCRIPT = re.compile(r"<script\b.*?</script>", re.I | re.S)  # 페이지 데이터(JSON)에 든 파일 이름은 자리 판단에 안 씀
WORKERS = 8


def _norm(url: str, base: str) -> str:
    u = urllib.parse.urlsplit(urllib.parse.urljoin(base, url))
    return (u.netloc.lower().removeprefix("www.").removeprefix("m.") + u.path.rstrip("/")).lower()


def link_around(html: str, pos: int) -> str | None:
    """pos 자리를 감싸고 있는 <a href>의 주소. 링크 밖이면 None."""
    start = max(0, pos - LOOKBACK)
    chunk = html[start:pos]
    opens = list(A_OPEN.finditer(chunk))
    if not opens:
        return None
    last = opens[-1]
    if "</a" in chunk[last.end():].lower():
        return None
    return last.group(1).strip()


def other_article_photo(html: str | None, src: str, page_url: str) -> bool | None:
    if not html or not src:
        return None
    name = urllib.parse.urlsplit(src).path.rsplit("/", 1)[-1]
    if len(name) < 6:
        return None
    scripts = [(m.start(), m.end()) for m in SCRIPT.finditer(html)]
    hits = [m.start() for m in re.finditer(re.escape(name), html)
            if not any(a <= m.start() < b for a, b in scripts)]
    if not hits:
        return None
    me = _norm(page_url, page_url)
    for pos in hits:
        href = link_around(html, pos)
        if href is None or href.startswith(("#", "javascript")) or IMG_EXT.search(href) or _norm(href, page_url) == me:
            return False  # 본문(링크 밖)·자기 기사·사진 크게 보기 링크
    return True


def default_page_fn(timeout: int = 10, max_bytes: int = 3_000_000) -> PageFn:
    cache: dict[str, str | None] = {}

    def fetch(url: str) -> str | None:
        if url in cache:
            return cache[url]
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (기사 페이지)
                raw = r.read(max_bytes)
                enc = r.headers.get_content_charset() or "utf-8"
            text = raw.decode(enc, errors="replace")
        except (OSError, ValueError, LookupError):
            text = None
        cache[url] = text
        return text
    return fetch


def mark(cands: list[dict[str, Any]], page_fn: PageFn | None, done: dict[str, bool | None] | None = None) -> int:
    """구글 후보마다 다른 기사 사진인지 보고 c['other_article']=True를 붙인다. done: sha256 → 판정(회차마다 다시 안 봄). 표시한 수."""
    if page_fn is None:
        return 0
    done = {} if done is None else done
    todo = [c for c in cands if c.get("origin") == "google" and c.get("page_url") and c.get("source_url")
            and c.get("sha256") not in done]

    def check(c: dict[str, Any]) -> bool | None:
        return other_article_photo(page_fn(c["page_url"]), c["source_url"], c["page_url"])

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for c, r in zip(todo, ex.map(check, todo)):
            done[c.get("sha256")] = r
    n = 0
    for c in cands:
        if done.get(c.get("sha256")):
            c["other_article"] = True
            n += 1
    return n
