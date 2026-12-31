# -*- coding: utf-8 -*-
"""Stage 8 — 연예인 패션 글 분석 공통 도구 (홈판 A · 검색 B 둘 다 쓴다, 2026-12-31).

- features(): 글 HTML → 수치 (post.parse_post + 패션 분석용 추가 지표)
- tag_titles(): Haiku로 제목을 쪼갠다 (연예인·브랜드·아이템·가격·상황, 낱말 순서, 제목 유형)
- opinion(): Haiku로 본문 중 '글쓴이 견해·공감' 문장 비율을 잰다 (표본)
- thumbs(): 대표 사진(썸네일)을 작게 받아 같은 사진 찾기(dHash) + Haiku 유형 판정, Opus 검산
- summarize()/md_table(): 묶음별 통계와 표

본문 원문은 data/ 아래 캐시에만 두고 보고서에는 옮기지 않는다.
"""
from __future__ import annotations

import gzip
import html as H
import io
import json
import re
import statistics as st
import sys
import urllib.parse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Iterable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stages.stage08_homefeed.post import (EMOJI_RE, FIRST_PERSON_RE, parse_components,  # noqa: E402
                                          parse_post, title_keywords)

HAIKU, OPUS = "claude-haiku-5-5", "claude-opus-5-6"
LOW_FILE = re.compile(r"^IMG[_＿\-]?\d+|^image(\(\d+\))?\.|screenshot|스크린샷|캡처|캡쳐|capture|kakaotalk", re.I)
CAPTURE_FILE = re.compile(r"screenshot|스크린샷|캡처|캡쳐|capture|screen", re.I)
RISK_WORD = re.compile(r"협찬|광고|원고료|소정의|수수료|파트너스|제휴|체험단|제공받")
RISK_LINK = re.compile(r"coupang|smartstore|brand\.naver|aliexpress|link\.|musinsa\.com|29cm|zigzag|ably|kream|wconcept|ssg\.com|lotteon|11st|gmarket")
OPINION_END = re.compile(r"(같아요|같네요|싶어요|싶네요|좋겠|예쁘네요|예쁘더라|느껴|느낌이|생각해|생각이|개인적|솔직히|제\s*눈|저는|제가|저도|궁금하네요|궁금해요|부럽|반했|최애|인정)")


def pct(n: float, d: float) -> float | None:
    return round(100.0 * n / d, 1) if d else None


def med(xs: Iterable[Any]) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 1) if xs else None


def mean(xs: Iterable[Any]) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(st.mean(xs), 1) if xs else None


def q(xs: Iterable[Any], p: float) -> float | None:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 1)


def ratio_kind(w: int | None, h: int | None) -> str | None:
    if not w or not h:
        return None
    r = w / h
    for name, v in (("1:1", 1.0), ("4:5", 0.8), ("3:4", 0.75), ("2:3", 0.667), ("9:16", 0.5625),
                    ("4:3", 1.333), ("3:2", 1.5), ("16:9", 1.778)):
        if abs(r - v) / v < 0.04:
            return name
    return "세로(기타)" if r < 1 else "가로(기타)"


def read_html(path: Path) -> str:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return f.read()


def body_lines(page: str) -> list[str]:
    comps = [c for c in parse_components(page) if c["type"] != "documentTitle"]
    return [p["text"] for c in comps for p in c.get("paras", []) if p["text"]]


def og_image(page: str) -> str:
    m = re.search(r'<meta property="og:image" content="([^"]+)"', page)
    return H.unescape(m.group(1)) if m else ""


SE_COMP = re.compile(r'<div class="se-component se-(\w+) se-l-([\w-]+)"')


def photo_gaps(page: str) -> list[tuple[int, int]]:
    """사진과 사진 사이 글 덩어리마다 (글자 수(공백 뺌), 줄 수). 첫 사진 앞·마지막 사진 뒤는 뺀다."""
    ms = list(SE_COMP.finditer(page))
    out: list[list[str]] = []
    cur: list[str] = []
    for i, m in enumerate(ms):
        kind = m.group(1)
        chunk = page[m.start(): ms[i + 1].start() if i + 1 < len(ms) else len(page)]
        if kind in ("image", "imageStrip", "imageGroup"):
            out.append(cur)
            cur = []
        elif kind in ("text", "quotation", "sectionTitle"):
            for para in re.findall(r"<p[^>]*>(.*?)</p>", chunk, re.S):
                t = H.unescape(re.sub(r"<[^>]+>", "", para)).replace("\u200b", "").strip()
                if t:
                    cur.append(t)
    out.append(cur)
    mid = out[1:-1]
    return [(sum(len(x.replace(" ", "")) for x in g), len(g)) for g in mid]


def features(page: str) -> dict[str, Any]:
    p = parse_post(page)
    lines = body_lines(page)
    text = "\n".join(t for t in lines if not t.startswith("#"))
    imgs = p["images"]
    kinds = [ratio_kind(i["w"], i["h"]) for i in imgs]
    kinds_known = [k for k in kinds if k]
    top_kind, top_n = (Counter(kinds_known).most_common(1)[0] if kinds_known else (None, 0))
    deco = Counter(k for d in p["decorations"] for k in d["kinds"])
    head_el = Counter(h["element"].split(":")[0] for h in p["headings"])
    kw = [k for k in title_keywords(p["title"]) if len(k) >= 2]
    kw_rep = {k: text.count(k) for k in kw}
    own = re.search(r'blogId\s*=\s*["\']([\w-]+)["\']', page)
    own_id = own.group(1) if own else ""
    body_html = page[page.find('<div class="se-main-container">'):]
    hrefs = re.findall(r'<a [^>]*href="([^"]+)"', body_html[: body_html.find('<div class="_checkVisible"')] if
                       '<div class="_checkVisible"' in body_html else body_html)
    hrefs = [H.unescape(h) for h in hrefs if h.startswith("http")]
    own_links = [h for h in hrefs if own_id and own_id in h and "blog.naver.com" in h]
    risk_links = [h for h in hrefs if RISK_LINK.search(h)]
    op_lines = [t for t in lines if OPINION_END.search(t) or FIRST_PERSON_RE.search(t)]
    rep = p["rep_image"] or {}
    gaps = photo_gaps(page)
    return {
        "gap_chars_med": med(g[0] for g in gaps), "gap_lines_med": med(g[1] for g in gaps),
        "title": p["title"], "added_at": p["added_at"], "directory": p["directory"], "tags": len(p["tags"] or []),
        "chars": p["chars"], "lines": p["lines"], "avg_line_len": p["avg_line_len"],
        "empty_line_share": pct(p["empty_lines"], p["lines"] + p["empty_lines"]),
        "n_images": p["n_images"], "img_kinds": dict(Counter(kinds_known)),
        "img_square_share": pct(sum(1 for k in kinds_known if k == "1:1"), len(kinds_known)),
        "img_top_kind": top_kind, "img_uniform": bool(kinds_known) and top_n / len(kinds_known) >= 0.8,
        "img_width_med": med(i["w"] for i in imgs),
        "capture_share": pct(sum(1 for i in imgs if CAPTURE_FILE.search(i["file"] or "")), len(imgs)),
        "rep_kind": ratio_kind(rep.get("w"), rep.get("h")), "rep_w": rep.get("w"), "rep_h": rep.get("h"),
        "rep_index": rep.get("index"), "og_image": og_image(page),
        "chars_before_first_image": p["chars_before_first_image"],
        "first_line_len": len(lines[0]) if lines else 0,
        "emoji": p["emoji"], "stickers": len(p["stickers"]),
        "bold": deco["bold"], "color": deco["color"], "highlight": deco["highlight"], "bigger": deco["bigger"],
        "quotations": len(p["quotations"]), "hr": len(p["hr"]), "headings": len(p["headings"]),
        "heading_kinds": dict(head_el), "videos": len(p["videos"]), "tables": p["tables"], "maps": p["maps"],
        "oglink_internal": p["internal_links"], "oglink_external": p["external_links"],
        "own_text_links": len(own_links), "related_heading": p["related_heading"],
        "related_any": bool(p["internal_links"] or own_links or p["related_heading"]),
        "related_count": p["internal_links"] + len(own_links),
        "source_lines": len(p["source_lines"]), "asks_reaction": p["ending"]["asks_reaction"],
        "first_person": p["first_person"], "opinion_line_share": pct(len(op_lines), len(lines)),
        "kw_rep_mean": mean(kw_rep.values()) if kw_rep else None, "kw_rep_max": max(kw_rep.values()) if kw_rep else None,
        "risk_words": len(RISK_WORD.findall(text)), "risk_links": len(risk_links),
        "price_lines": sum(1 for t in lines if re.search(r"\d[\d,]*\s*(원|만\s*원)|₩|\$\s*\d", t)),
        "brand_info_lines": sum(1 for t in lines if re.search(r"(브랜드|제품명|가격|품번|컬러)\s*[:：]", t)),
        "laugh": p["laugh"], "exclaim": p["exclaim"], "question_marks": p["question_marks"],
    }


# ------------------------------------------------------------------ LLM 공통
def _llm_batches(items: list[Any], size: int, cache: Path, key: Callable[[int], str],
                 call: Callable[[list[Any]], Any], threads: int = 4) -> list[Any]:
    cache.mkdir(parents=True, exist_ok=True)
    batches = [items[i:i + size] for i in range(0, len(items), size)]

    def one(i_b: tuple[int, list[Any]]) -> Any:
        i, b = i_b
        f = cache / f"{key(i)}.json"
        if f.exists():
            return json.loads(f.read_text(encoding="utf-8"))
        for _ in range(2):
            got = call(b)
            if got is not None:
                f.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
                return got
        return None

    with ThreadPoolExecutor(threads) as ex:
        return list(ex.map(one, enumerate(batches)))


TITLE_SYS = """너는 네이버 블로그 연예인 패션 글 제목을 분석한다. 번호마다 아래를 답해라.
- parts: 제목에 나오는 요소를 나오는 순서대로. 값은 person(연예인 이름), group(그룹·프로그램명), item(옷·가방 등 아이템), brand, price(가격·금액), occasion(공항·시상식·드라마·예능·인스타 같은 상황), look(룩·코디·패션·스타일 같은 말), hook(감탄·질문·궁금증·반전 같은 낚는 말), age(나이) 중에서. 같은 종류가 연달아 나오면 한 번만.
- person: 연예인 이름 목록. item: 아이템 낱말 목록. brand: 브랜드 목록. occasion: 공항/시상식·행사/드라마·영화/예능·방송/인스타·SNS/화보·광고/일상·근황/기타 중 하나.
- type: 정보형(브랜드·가격·제품 정보가 중심) / 호기심형(질문·궁금증·숨김) / 감탄형(칭찬·감탄) / 자극형(논란·충격·비난·과장) / 비교형(누가 더·vs·같은 옷) / 모음형(여러 명·N가지) / 스토리형(근황·사연·관계) 중 가장 맞는 하나.
- outfit_key: 같은 착장을 다룬 글끼리 묶을 수 있게 '사람 이름|상황 또는 핵심 아이템' 짧게 (예: 제니|공항, 수지|패딩)."""
TITLE_SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "i": {"type": "integer"}, "parts": {"type": "array", "items": {"type": "string"}},
    "person": {"type": "array", "items": {"type": "string"}}, "item": {"type": "array", "items": {"type": "string"}},
    "brand": {"type": "array", "items": {"type": "string"}}, "occasion": {"type": "string"},
    "type": {"type": "string"}, "outfit_key": {"type": "string"}},
    "required": ["i", "parts", "person", "item", "brand", "occasion", "type", "outfit_key"]}}}, "required": ["items"]}


def tag_titles(titles: list[str], cache: Path) -> dict[str, dict[str, Any]]:
    from common.llm import call_claude
    """제목별 결과를 한 파일(cache/titles.json)에 모아 두고, 처음 보는 제목만 40개씩 묶어 묻는다."""
    cache.mkdir(parents=True, exist_ok=True)
    store_f = cache / "titles.json"
    store: dict[str, dict[str, Any]] = json.loads(store_f.read_text(encoding="utf-8")) if store_f.exists() else {}
    todo = sorted(set(t for t in titles if t and t not in store))

    def call(b: list[str]) -> Any:
        r = call_claude(system=TITLE_SYS, user="\n".join(f"{i}. {t}" for i, t in enumerate(b)), schema=TITLE_SCHEMA,
                        model=HAIKU, effort="low", timeout=400)
        if not (r.ok and isinstance(r.data, dict)):
            return None
        return {b[x["i"]]: x for x in r.data["items"] if 0 <= x.get("i", -1) < len(b)}

    batches = [todo[i:i + 40] for i in range(0, len(todo), 40)]
    with ThreadPoolExecutor(5) as ex:
        for got in ex.map(lambda b: call(b) or call(b), batches):
            store.update(got or {})
    if todo:
        store_f.write_text(json.dumps(store, ensure_ascii=False), encoding="utf-8")
    return {t: store[t] for t in titles if t in store}


OPINION_SYS = """너는 블로그 글 본문을 읽고 문장 성격 비율을 잰다. 번호마다 답해라.
- opinion_share: 본문 중 글쓴이 개인의 견해·감상·공감(예쁘다, 내 생각엔, 이런 느낌이 좋다, 독자에게 말 걸기)을 담은 부분의 비율(0~100).
- info_share: 사실·정보(누가 언제 무엇을 입었나, 브랜드·가격·제품 설명) 비율(0~100). 둘의 합은 100을 넘지 않는다.
- tone: 정보 전달 / 수다·친근 / 감탄·찬양 / 비평 중 하나."""
OPINION_SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "i": {"type": "integer"}, "opinion_share": {"type": "integer"}, "info_share": {"type": "integer"},
    "tone": {"type": "string"}}, "required": ["i", "opinion_share", "info_share", "tone"]}}}, "required": ["items"]}


def opinion(posts: list[tuple[str, str]], cache: Path) -> dict[str, dict[str, Any]]:
    """posts: (key, 본문) 목록 → key별 견해 비율. 본문은 앞 1800자만 보낸다."""
    from common.llm import call_claude

    def call(b: list[tuple[str, str]]) -> Any:
        user = "\n\n".join(f"### {i}\n{txt[:1800]}" for i, (_, txt) in enumerate(b))
        r = call_claude(system=OPINION_SYS, user=user, schema=OPINION_SCHEMA, model=HAIKU, effort="low", timeout=400)
        if not (r.ok and isinstance(r.data, dict)):
            return None
        return {b[x["i"]][0]: x for x in r.data["items"] if 0 <= x.get("i", -1) < len(b)}

    got = _llm_batches(posts, 5, cache, lambda i: "_".join(k for k, _ in posts[i * 5:(i + 1) * 5])[:150], call)
    out: dict[str, dict[str, Any]] = {}
    for g in got:
        out.update(g or {})
    return out


# ------------------------------------------------------------------ 썸네일
def thumb_url(og: str) -> str:
    if not og:
        return ""
    base = og.split("?")[0].replace("://blogthumb.pstatic.net/", "://mblogthumb-phinf.pstatic.net/")
    return base + "?type=w400"


def download_thumbs(items: list[tuple[str, str]], folder: Path) -> dict[str, Path]:
    """(key, og:image) → 가로 400px 썸네일 파일. 이미 받은 것은 건너뛴다 (판정·같은 사진 찾기에만 쓴다)."""
    import time
    import urllib.request
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for key, og in items:
        f = folder / f"{key}.jpg"
        if not f.exists():
            u = thumb_url(og)
            if not u:
                continue
            try:
                req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://m.blog.naver.com/"})
                f.write_bytes(urllib.request.urlopen(req, timeout=15).read())
            except Exception:
                continue
            time.sleep(0.3)
        out[key] = f
    return out


def dhash(path: Path) -> str | None:
    try:
        from PIL import Image
        im = Image.open(path).convert("L").resize((9, 8))
        px = list(im.getdata())
        bits = "".join("1" if px[r * 9 + c] > px[r * 9 + c + 1] else "0" for r in range(8) for c in range(8))
        return f"{int(bits, 2):016x}"
    except Exception:
        return None


def ham(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


THUMB_SYS = """너는 네이버 홈·검색에 뜨는 블로그 글의 썸네일(대표 사진)을 판정한다. 사진마다 번호 순서대로 답해라. 함께 준 글 제목도 참고한다.
- kind: 자극형(충격·논란·과감한 노출·놀란 표정을 앞세움) / 유머형(웃긴 표정·밈·말풍선·재미) / 정보형(제품 사진·가격표·브랜드 로고·제품 나열) / 화보형(예쁘고 멋진 인물 사진 그대로) / 비교형(두 사람·전후·같은 옷 비교) 중 하나
- shot: 얼굴 클로즈업 / 상반신 / 전신 / 제품만 / 여러 장면
- collage: 여러 사진을 한 장에 붙였으면 true
- text_overlay: 사진 위에 글자(제목·설명·가격)를 얹었으면 true
- watermark: 블로그 이름·출처 표시 같은 워터마크가 보이면 true
- capture: 방송·인스타·영상 화면을 캡처한 사진이면 true
- title_match: 썸네일이 제목 내용(그 사람, 그 아이템)을 바로 보여 주면 true
- click_score: 홈 피드에서 지나가다 눌러 보고 싶은 정도 1~5"""
THUMB_SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "i": {"type": "integer"}, "kind": {"type": "string"}, "shot": {"type": "string"}, "collage": {"type": "boolean"},
    "text_overlay": {"type": "boolean"}, "watermark": {"type": "boolean"}, "capture": {"type": "boolean"},
    "title_match": {"type": "boolean"}, "click_score": {"type": "integer"}},
    "required": ["i", "kind", "shot", "collage", "text_overlay", "watermark", "capture", "title_match", "click_score"]}}},
    "required": ["items"]}


def judge_thumbs(items: list[tuple[str, Path, str]], cache: Path, model: str = HAIKU, size: int = 6,
                 threads: int = 4) -> dict[str, dict[str, Any]]:
    """items: (key, 썸네일 파일, 제목)."""
    from common.llm import call_claude

    def call(b: list[tuple[str, Path, str]]) -> Any:
        user = "사진은 순서대로 0번부터다.\n" + "\n".join(f"{i}. 제목: {t}" for i, (_, _, t) in enumerate(b))
        r = call_claude(system=THUMB_SYS, user=user, schema=THUMB_SCHEMA, model=model, effort="low", timeout=500,
                        images=[str(p) for _, p, _ in b])
        if not (r.ok and isinstance(r.data, dict)):
            return None
        return {b[x["i"]][0]: x for x in r.data["items"] if 0 <= x.get("i", -1) < len(b)}

    got = _llm_batches(items, size, cache, lambda i: model.split("-")[1] + "_" + "_".join(k for k, _, _ in items[i * size:(i + 1) * size])[:140],
                       call, threads)
    out: dict[str, dict[str, Any]] = {}
    for g in got:
        out.update(g or {})
    return out


# ------------------------------------------------------------------ 표
def md_table(rows: list[list[Any]], head: list[str]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for r in rows:
        out.append("| " + " | ".join("-" if v is None else str(v) for v in r) + " |")
    return "\n".join(out)


def share(rs: list[dict[str, Any]], f: Callable[[dict[str, Any]], Any]) -> float | None:
    vals = [f(r) for r in rs]
    vals = [v for v in vals if v is not None]
    return pct(sum(1 for v in vals if v), len(vals))


def dist(rs: list[dict[str, Any]], f: Callable[[dict[str, Any]], Any], top: int = 6) -> str:
    c = Counter(v for r in rs for v in ([f(r)] if not isinstance(f(r), list) else f(r)) if v)
    n = sum(c.values())
    return " · ".join(f"{k} {round(100 * v / n)}%" for k, v in c.most_common(top)) if n else "-"


def compare(groups: dict[str, list[dict[str, Any]]], metrics: list[tuple[str, Callable[[list[dict[str, Any]]], Any]]]) -> str:
    names = [g for g, rs in groups.items() if rs]
    rows = [["글 수"] + [len(groups[g]) for g in names]]
    for label, fn in metrics:
        rows.append([label] + [fn(groups[g]) for g in names])
    return md_table(rows, ["항목"] + names)
