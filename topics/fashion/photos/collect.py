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


# ------------------------------------------------------------------ 구글 검색어를 LLM이 쓰기 (2026-12-30)
QUERY_SYS = """너는 구글 이미지 검색어를 쓰는 사람이다. 스타 패션 글감 1개의 재료를 받는다: 인물, 아이템, 장면 설명, 장면 날짜, (정보형이면) 브랜드·제품명, 이 장면을 다룬 블로그들이 적은 장면 메모.
이 장면에서 찍힌 그 인물의 사진을 찾을 검색어를 쓴다.

역할별로 하나씩, 모두 4~5개:
- scene: 인물 + 장면(행사·장소·상황). 예: "빅뱅 탑 크리스마스 데이트"
- with: 인물 + 같이 나온 사람 + 상황. 같이 나온 사람이 재료에 없으면 인물 + 장면의 다른 표현
- item: 인물 + 구체적인 아이템(색·종류·브랜드). 예: "탑 은색 발렌시아가 신발"
- event: 행사·방송·출처의 정식 이름 + 인물 + 사진 종류(레드카펫, 포토월, 공항, 인스타). 행사가 없으면 인물 + 장면 + "패션"
- product: 정보형일 때만. 브랜드 + 제품명(한글 이름 우선). 상품 사진을 찾는 검색어

규칙
1. 검색어는 2~5낱말. 문장, 쉼표, 따옴표, 괄호, 날짜 숫자, 모델번호는 넣지 않는다.
2. 이름이 다른 뜻으로 읽히거나 흔하면(탑, 뷔, 수지, 나나, 로제 등) 그룹·직업을 붙인다(빅뱅 탑, 배우 수지). 재료나 널리 알려진 사실로 확실할 때만 붙인다.
3. 재료에 없는 사람·행사·브랜드를 지어내지 않는다. 장면 설명에 "아님", "짐작"이라고 적힌 내용은 쓰지 않는다.
4. 검색어끼리 같은 말만 순서 바꿔 되풀이하지 않는다."""
QUERY_SCHEMA = {"type": "object", "properties": {"queries": {"type": "array", "items": {
    "type": "object", "properties": {"role": {"type": "string", "enum": ["scene", "with", "item", "event", "product"]},
                                     "q": {"type": "string"}},
    "required": ["role", "q"], "additionalProperties": False}}}, "required": ["queries"], "additionalProperties": False}


def clean_query(q: str) -> str:
    q = re.sub(r"[\"'“”‘’()\[\],·:]", " ", str(q))
    q = re.sub(r"\b[A-Z0-9]{8,}\b", " ", q)          # 모델번호
    return " ".join(q.split()[:6])


def llm_queries(c: dict[str, Any], call_fn: Any, model: str = "claude-haiku-5-5") -> tuple[list[dict[str, str]], str]:
    """구글 검색어를 LLM이 쓴다. 실패하면 규칙 방식(google_queries). 돌려주는 것: (검색어들, "llm" | "rule").
    2026-12-30 사용자: 규칙 방식이 '탑 신발', '탑 2026년 12월 25일 크리스마스,'를 만들어 구글 사진 26장 중 스타 사진 0장."""
    info = c.get("type") == "정보형"
    b = (c.get("m1") or {}).get("brand") or {}
    notes = [x.get("scene") for x in c.get("claims") or [] if x.get("same_scene") and x.get("scene")][:5]
    mat = {"인물": c.get("person"), "아이템": c.get("item"), "글 모양": c.get("type"),
           "장면 설명": c.get("scene_used") or c.get("scene"), "장면 날짜": (c.get("m1") or {}).get("scene_date"),
           "블로그들의 장면 메모": notes}
    if info and b:
        mat["브랜드"] = b.get("brand")
        mat["제품명"] = b.get("product")
    try:
        res = call_fn(system=QUERY_SYS, user=json.dumps(mat, ensure_ascii=False, indent=1), schema=QUERY_SCHEMA, model=model, effort="low")
        rows = res.data.get("queries") if getattr(res, "ok", False) and isinstance(res.data, dict) else None
    except Exception:  # noqa: BLE001
        rows = None
    qs = []
    for r in rows or []:
        q = clean_query(r.get("q") or "")
        if len(q.split()) >= 2 and (r.get("role") != "product" or info):
            qs.append(q)
    qs = list(dict.fromkeys(qs))[:5]
    if len(qs) < 3:
        return google_queries(c), "rule"
    return [{"slot": "fashion", "q": q} for q in qs], "llm"
