# -*- coding: utf-8 -*-
"""Stage 06 — 원문 기사 사진 (이슈를 처음 가져온 뉴스 기사의 사진 + 사진 설명).

원문 기사는 사진 설명에 누구인지 적혀 있는 경우가 많다("이효리가 … 눈물을 쏟았다./사진제공=쿠팡플레이").
→ 그대로 후보에 넣고, 설명 글에 주인공 이름이 있는 사진은 다른 후보를 확인하는 '기준 사진'으로 쓴다.

네이버 뉴스 기사 HTML(Stage 1 캐시 `data/cache/news/{date}/article_{oid}_{aid}.html`, 없으면 받아서 캐시)에서
`<span class="end_photo_org"> … <img src> … <em class="img_desc">설명</em>`을 읽는다.
"""
from __future__ import annotations

import html as htmllib
import re
import urllib.request
from pathlib import Path
from typing import Any, Callable

ARTICLE_URL_RE = re.compile(r"/article/(\d+)/(\d+)")
PHOTO_RE = re.compile(r'<span class="end_photo_org">(.*?)</em>\s*</span>', re.S)
IMG_SRC_RE = re.compile(r'<img[^>]+?(?:data-src|src)="([^"]+)"')
DESC_RE = re.compile(r'<em class="img_desc">(.*)$', re.S)
CREDIT_RE = re.compile(r"(?:사진|사진제공|제공|출처)\s*[=:]\s*([^/\s][^/]*)$")

HtmlFn = Callable[[str, str], "str | None"]  # (office_id, article_id) → HTML
DownloadFn = Callable[[str, Path], bool]


def parse_photos(page: str) -> list[dict[str, str]]:
    out = []
    for block in PHOTO_RE.findall(page or ""):
        src = IMG_SRC_RE.search(block)
        desc = DESC_RE.search(block)
        if not src:
            continue
        cap = re.sub(r"<[^>]+>", " ", desc.group(1)) if desc else ""
        cap = " ".join(htmllib.unescape(cap).split())
        url = htmllib.unescape(src.group(1)).split("?")[0]  # ?type=w647 같은 축소 옵션 제거 → 원본 크기
        out.append({"src": url, "caption": cap})
    return out


def credit_of(caption: str, press: str) -> str:
    m = CREDIT_RE.search(caption or "")
    return f"사진={m.group(1).strip()}" if m else f"사진={press}"


def default_html(cache_dir: Path) -> HtmlFn:
    def fetch(office: str, article: str) -> str | None:
        path = cache_dir / f"article_{office}_{article}.html"
        if path.is_file():
            return path.read_text(encoding="utf-8", errors="replace")
        from common.http_client import HttpClient
        from topics.entertain.collect.news import NEWS_ARTICLE_URL  # DESIGN §9.10

        client = HttpClient()
        try:
            res = client.get_text(NEWS_ARTICLE_URL.format(office_id=office, article_id=article), cache_path=path)
            return res.text if res.ok else None
        finally:
            client.close()
    return fetch


def default_download(url: str, path: Path) -> bool:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://n.news.naver.com/"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310 (뉴스 이미지 서버)
            data = r.read()
    except OSError:
        return False
    if len(data) < 8000:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return True


def collect(issue: dict[str, Any], work_dir: Path, html_fn: HtmlFn, download_fn: DownloadFn = default_download,
            limit: int = 6) -> list[dict[str, Any]]:
    """이슈 원문 뉴스들의 사진 → search.register가 받는 페이지 목록 모양 [{page_url, site, title, images:[…]}]."""
    pages = []
    k = 0
    for src in issue.get("sources") or []:
        if src.get("type") != "news":
            continue
        m = ARTICLE_URL_RE.search(src.get("url") or "")
        if not m:
            continue
        page = html_fn(m.group(1), m.group(2))
        if not page:
            continue
        press = src.get("source") or src.get("press") or "뉴스"
        images = []
        for ph in parse_photos(page):
            if k >= limit:
                break
            path = work_dir / f"a_{k:02d}.jpg"
            k += 1
            if download_fn(ph["src"], path):
                images.append({"file": str(path).replace("\\", "/"), "src": ph["src"], "caption": ph["caption"],
                               "credit": credit_of(ph["caption"], press)})
        if images:
            pages.append({"page_url": src["url"], "site": press, "title": src.get("title") or "", "images": images})
    return pages
