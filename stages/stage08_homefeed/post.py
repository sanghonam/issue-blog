# -*- coding: utf-8 -*-
"""네이버 블로그 글 HTML(스마트에디터 SE ONE) → 분석 지표.

텍스트·구조만 읽는다. 이미지 파일은 받지 않고 HTML에 적힌 가로·세로·캡션·파일명만 쓴다.
`parse_post(html)` → dict (본문 원문은 넣지 않는다. 꾸밈·소제목·마무리는 짧은 조각만).
"""
from __future__ import annotations

import html as H
import re
import statistics
import urllib.parse
from typing import Any

from stages.stage08_homefeed.feed import ts_to_iso

COMP = re.compile(r'<div class="se-component se-(\w+) se-l-([\w-]+)"')
PARA = re.compile(r'<p class="se-text-paragraph se-text-paragraph-align-(\w*)\s*"[^>]*>(.*?)</p>', re.S)
SPAN = re.compile(r"<span([^>]*)>(.*?)</span>", re.S)
TAG = re.compile(r"<[^>]+>")
NEUTRAL_COLORS = {"#000000", "#111111", "#141414", "#191919", "#222222", "#333333", "#444444", "#555555",
                  "#666666", "#777777", "#888888", "#999999", "#ffffff"}
SOURCE_RE = re.compile(r"출처|사진을?\s*(활용|인용|참고)|이미지를?\s*(활용|인용)|저작권|사진\s*[=:]|ⓒ|©|캡처|캡쳐|제공\s*[=:]?|방송\s*화면|화면\s*캡|via\s|인스타그램|instagram|유튜브\s*채널|공식\s*(SNS|계정)|\bsource\b", re.I)
RELATED_RE = re.compile(r"같이\s*보면|함께\s*보면|관련\s*글|추천\s*글|이전\s*글|다른\s*글|더\s*보기")
ASK_RE = re.compile(r"공감|댓글|이웃|구독|좋아요|하트")
FIRST_PERSON_RE = re.compile(r"저는|제가|저도|저희|나는|내가|나도|개인적으로|솔직히|제\s*생각|같아요|같네요|생각해요|생각합니다|느낌|싶네요|싶어요|궁금하네요|궁금해요")
EMOTION_RE = re.compile(r"충격|눈물|대박|논란|화제|깜짝|감동|폭로|경악|반전|최초|드디어|결국|난리|헉|ㅠ|ㅜ|ㅋ|!")
QUOTE_CHARS = re.compile(r"[\"“”'‘’「」『』]")
EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF\u2B50\u2B06\u2194-\u21FF\u2763\u2764\u203C\u2049]")
NUMBERED_RE = re.compile(r"^\s*(\d+[.)\s]|[①-⑳]|[❶-❿]|[1-9]️⃣|첫\s*번째|두\s*번째|세\s*번째|첫째|둘째|셋째|Q\d|#\d)")
HANGUL_WORD = re.compile(r"[가-힣A-Za-z0-9]{2,}")
PARTICLE_TAIL = re.compile(r"(은|는|이|가|을|를|의|에|에서|과|와|도|로|으로|만|까지|부터|께서|이라|라고|이다)$")


def clean_text(fragment: str) -> str:
    t = H.unescape(TAG.sub("", fragment)).replace("\u200b", "").replace("\xa0", " ")
    return re.sub(r"\s+", " ", t).strip()


def count_emoji(text: str) -> int:
    return len(EMOJI_RE.findall(text))


def title_keywords(title: str) -> set[str]:
    """제목에서 2글자 이상 낱말(조사 떼기). 꾸밈·소제목이 제목 키워드를 반복하는지 볼 때 쓴다."""
    out = set()
    for w in HANGUL_WORD.findall(title or ""):
        w2 = PARTICLE_TAIL.sub("", w)
        if len(w2) >= 2:
            out.add(w2)
    return out


def ending_style(line: str) -> str | None:
    """한 줄의 끝맺음 말투. formal(~습니다) / polite(~요) / eum(음슴체·명사형) / plain(~다) / None."""
    s = re.sub(r"[\s\"'”’)\]…\.!?~ㅋㅎㅠㅜ^♡♥😀-🫶]+$", "", line)
    s = EMOJI_RE.sub("", s).rstrip()
    if not s or len(s) < 4:
        return None
    if re.search(r"(습니다|니다|습니까|니까)$", s):
        return "formal"
    if re.search(r"(요|죠|네요|어요|아요|에요|예요|해요|세요)$", s):
        return "polite"
    if re.search(r"(음|함|임|됨|듯|중|각|거|것|ㅋ)$", s):
        return "eum"
    if re.search(r"다$", s):
        return "plain"
    return None


def _spans(inner: str) -> list[dict[str, Any]]:
    """문단 안 span 조각별 꾸밈. span이 없으면 문단 전체를 한 조각으로."""
    out = []
    found = list(SPAN.finditer(inner))
    if not found:
        found_items = [("", inner)]
    else:
        found_items = [(m.group(1), m.group(2)) for m in found]
    for attrs, body in found_items:
        text = clean_text(body)
        if not text:
            continue
        fs = re.search(r"se-fs-(fs\d+)", attrs)
        color = re.search(r"(?<!background-)color:\s*(#[0-9a-fA-F]{6})", attrs)
        bg = re.search(r"background-color:\s*(#[0-9a-fA-F]{6})", attrs)
        out.append({
            "text": text,
            "bold": "<b>" in body or "font-weight:bold" in attrs or "se-weight-bold" in attrs,
            "fs": fs.group(1) if fs else "",
            "color": (color.group(1).lower() if color else ""),
            "bg": (bg.group(1).lower() if bg else ""),
        })
    return out


def paragraphs(chunk: str) -> list[dict[str, Any]]:
    out = []
    for align, inner in PARA.findall(chunk):
        spans = _spans(inner)
        out.append({"align": align or "left", "text": clean_text(inner), "spans": spans,
                    "hashtag": "__se-hash-tag" in inner, "link": "se-link" in inner and "href" in inner})
    return out


def image_list(chunk: str) -> list[dict[str, Any]]:
    imgs = []
    for m in re.finditer(r'<img [^>]*class="se-image-resource[^"]*"[^>]*>', chunk):
        tag = m.group(0)
        src = re.search(r'data-lazy-src="([^"]+)"', tag) or re.search(r'src="([^"]+)"', tag)
        src = H.unescape(src.group(1)) if src else ""
        path = urllib.parse.urlsplit(src).path
        fname = urllib.parse.unquote(path.rsplit("/", 1)[-1])
        w = re.search(r'data-width="(\d+)"', tag)
        h = re.search(r'data-height="(\d+)"', tag)
        imgs.append({"path": path, "file": fname, "w": int(w.group(1)) if w else None,
                     "h": int(h.group(1)) if h else None})
    return imgs


def parse_components(page: str) -> list[dict[str, Any]]:
    start = page.find('<div class="se-main-container">')
    if start < 0:
        return []
    end = page.find('<div class="_checkVisible"', start)
    body = page[start:end if end > 0 else None]
    marks = list(COMP.finditer(body))
    comps = []
    for i, m in enumerate(marks):
        chunk = body[m.start(): marks[i + 1].start() if i + 1 < len(marks) else None]
        ctype, style = m.group(1), m.group(2)
        c: dict[str, Any] = {"type": ctype, "style": style}
        cap = re.search(r'se-module-text se-caption">(.*?)</div>', chunk, re.S)
        if ctype in ("text", "sectionTitle", "quotation", "wrappingParagraph"):
            paras = paragraphs(chunk)
            if cap:  # 캡션 문단은 본문에서 뺀다
                cap_paras = paragraphs(cap.group(1))
                paras = paras[: len(paras) - len(cap_paras)] if cap_paras else paras
            c["paras"] = paras
        if ctype in ("image", "imageGroup", "imageStrip", "wrappingParagraph"):
            c["images"] = image_list(chunk)
            c["ai"] = '"ai": "true"' in chunk
        if ctype == "sticker":
            pack = re.search(r'"packCode"\s*:\s*"([^"]*)"', chunk)
            c["pack"] = pack.group(1) if pack else ""
        if ctype == "oglink":
            link = re.search(r'class="se-oglink-(?:thumbnail|info)[^"]*"[^>]*href="([^"]+)"', chunk) or \
                re.search(r'href="(https?://[^"]+)"', chunk)
            title = re.search(r'class="se-oglink-title">(.*?)</strong>', chunk, re.S)
            c["url"] = H.unescape(link.group(1)) if link else ""
            c["title"] = clean_text(title.group(1)) if title else ""
        if ctype in ("oembed", "video"):
            src = re.search(r"(youtube\.com|youtu\.be|tv\.naver\.com|naver\.me|instagram\.com|tiktok\.com)", chunk)
            c["domain"] = src.group(1) if src else ctype
        c["caption"] = clean_text(cap.group(1)) if cap else ""
        comps.append(c)
    return comps


def _meta(page: str) -> dict[str, Any]:
    prop = re.search(r'<div id="_post_property"(.*?)>', page, re.S)
    attrs = prop.group(1) if prop else ""

    def attr(name: str) -> str:
        m = re.search(name + r'\s*=\s*"([^"]*)"', attrs)
        return m.group(1) if m else ""
    og_title = re.search(r'<meta property="og:title" content="([^"]*)"', page)
    og_image = re.search(r'<meta property="og:image" content="([^"]*)"', page)
    tags = re.search(r'\\"tagNames\\":\\"(.*?)\\"', page)
    tagnames: list[str] = []
    if tags and tags.group(1):
        try:
            raw = tags.group(1).encode("latin-1", "backslashreplace").decode("unicode_escape")
        except UnicodeDecodeError:
            raw = tags.group(1)
        tagnames = [t for t in raw.split(",") if t]
    return {
        "title": H.unescape(og_title.group(1)) if og_title else H.unescape(attr("browserTitle")).replace(" : 네이버 블로그", ""),
        "added_at": ts_to_iso(attr("addDate")),
        "comment_count": int(attr("commentCount")) if attr("commentCount").isdigit() else None,
        "directory": urllib.parse.unquote(attr("directoryName")),
        "category_no": attr("categoryNo"),
        "og_image_path": urllib.parse.urlsplit(H.unescape(og_image.group(1))).path if og_image else "",
        "tags": tagnames,
    }


def _position(idx: int, total: int) -> str:
    if total <= 1:
        return "intro"
    r = idx / (total - 1)
    return "intro" if r < 0.2 else ("outro" if r > 0.8 else "middle")


def is_neutral(hex_color: str) -> bool:
    """흰색·검은색·회색처럼 채도가 거의 없는 색(꾸밈으로 보지 않음). R·G·B 최대-최소 차이 30 미만."""
    if not hex_color or hex_color in NEUTRAL_COLORS:
        return True
    try:
        r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    except ValueError:
        return True
    return max(r, g, b) - min(r, g, b) < 30


def _deco_kind(span: dict[str, Any], mode_fs: str) -> list[str]:
    kinds = []
    if span["bold"]:
        kinds.append("bold")
    if span["color"] and not is_neutral(span["color"]):
        kinds.append("color")
    if span["bg"] and not is_neutral(span["bg"]):
        kinds.append("highlight")
    if span["fs"] and mode_fs and _fs_num(span["fs"]) > _fs_num(mode_fs):
        kinds.append("bigger")
    return kinds


def _fs_num(fs: str) -> int:
    m = re.search(r"\d+", fs or "")
    return int(m.group(0)) if m else 0


def _deco_target(text: str, line: str, keywords: set[str]) -> list[str]:
    """꾸민 구절이 무엇인지."""
    t = []
    if text.strip() == line.strip():
        t.append("whole_line")
    if QUOTE_CHARS.search(text):
        t.append("quote")
    if re.search(r"\d", text):
        t.append("number")
    if keywords and any(k in text for k in keywords):
        t.append("title_keyword")
    if EMOTION_RE.search(text):
        t.append("emotion")
    return t or ["other"]


def _heading_shape(text: str, keywords: set[str]) -> dict[str, Any]:
    return {
        "text": text[:40],
        "len": len(text),
        "numbered": bool(NUMBERED_RE.search(text)),
        "emoji": count_emoji(text) > 0,
        "question": text.rstrip().endswith("?"),
        "title_keyword": bool(keywords and any(k in text for k in keywords)),
    }


def parse_post(page: str) -> dict[str, Any]:
    meta = _meta(page)
    comps = parse_components(page)
    comps = [c for c in comps if c["type"] != "documentTitle"]
    keywords = title_keywords(meta["title"])

    # 본문 줄(문단) 목록: (컴포넌트 번호, 문단)
    lines: list[tuple[int, dict[str, Any]]] = []
    for ci, c in enumerate(comps):
        for p in c.get("paras", []):
            lines.append((ci, p))
    texts = [p["text"] for _, p in lines if p["text"]]
    body_text = "\n".join(texts)
    fs_all = [s["fs"] for _, p in lines for s in p["spans"] if s["fs"]]
    mode_fs = statistics.mode(fs_all) if fs_all else ""

    # 정렬
    align_counts: dict[str, int] = {}
    for _, p in lines:
        if p["text"]:
            align_counts[p["align"]] = align_counts.get(p["align"], 0) + 1
    n_lines = len(texts)

    # 말투
    styles: dict[str, int] = {}
    for t in texts:
        st = ending_style(t)
        if st:
            styles[st] = styles.get(st, 0) + 1

    # 이미지
    images: list[dict[str, Any]] = []
    for ci, c in enumerate(comps):
        for img in c.get("images", []):
            nxt = comps[ci + 1] if ci + 1 < len(comps) else None
            after = ""
            if nxt and nxt.get("paras"):
                first = next((p["text"] for p in nxt["paras"] if p["text"]), "")
                after = first if len(first) <= 40 else ""
            images.append(dict(img, comp=ci, caption=c.get("caption", ""), ai=c.get("ai", False),
                               caption_source=bool(SOURCE_RE.search(c.get("caption", ""))),
                               after_source=bool(after and SOURCE_RE.search(after))))
    rep_index = None
    if meta["og_image_path"]:
        for i, img in enumerate(images):
            if img["path"] and img["path"].rsplit("/", 1)[0] == meta["og_image_path"].rsplit("/", 1)[0]:
                rep_index = i
                break
    rep = images[rep_index] if rep_index is not None else (images[0] if images else None)

    # 사진 사이 글자 수
    gaps: list[int] = []
    acc = None
    for c in comps:
        if c.get("images"):
            if acc is not None:
                gaps.append(acc)
            acc = 0
        elif acc is not None:
            acc += sum(len(p["text"].replace(" ", "")) for p in c.get("paras", []))
    first_img_comp = next((i for i, c in enumerate(comps) if c.get("images")), None)
    chars_before_first_img = sum(len(p["text"].replace(" ", "")) for ci, p in lines
                                 if first_img_comp is not None and ci < first_img_comp)

    # 꾸밈
    decorations: list[dict[str, Any]] = []
    for li, (ci, p) in enumerate(lines):
        if comps[ci]["type"] == "quotation":
            continue  # 인용구는 소제목·인용으로 따로 센다
        for s in p["spans"]:
            kinds = _deco_kind(s, mode_fs)
            if not kinds:
                continue
            near_img = any(comps[j].get("images") for j in (ci - 1, ci + 1) if 0 <= j < len(comps))
            decorations.append({
                "kinds": kinds, "text": s["text"][:30], "len": len(s["text"]),
                "targets": _deco_target(s["text"], p["text"], keywords),
                "pos": _position(li, len(lines)), "near_image": near_img,
                "color": s["color"] if "color" in kinds else "", "bg": s["bg"] if "highlight" in kinds else "",
                "in": comps[ci]["type"],
            })

    # 소제목
    headings: list[dict[str, Any]] = []
    for ci, c in enumerate(comps):
        if c["type"] == "sectionTitle":
            t = " ".join(p["text"] for p in c.get("paras", []) if p["text"])
            if t:
                headings.append(dict(_heading_shape(t, keywords), element="sectionTitle", comp=ci))
        elif c["type"] == "quotation":
            t = " ".join(p["text"] for p in c.get("paras", []) if p["text"])
            if t and len(t) <= 40:
                headings.append(dict(_heading_shape(t, keywords), element=f"quotation:{c['style']}", comp=ci))
    for li, (ci, p) in enumerate(lines):
        if comps[ci]["type"] != "text" or not p["text"] or len(p["text"]) > 30 or li == len(lines) - 1:
            continue
        spans = p["spans"]
        if not spans:
            continue
        whole_bold = all(s["bold"] for s in spans)
        whole_big = mode_fs and all(_fs_num(s["fs"]) > _fs_num(mode_fs) for s in spans)
        whole_hl = all(s["bg"] and not is_neutral(s["bg"]) for s in spans)
        prev_blank = li == 0 or not lines[li - 1][1]["text"] or lines[li - 1][0] != ci
        if (whole_bold or whole_big) and prev_blank:
            el = "big_line" if whole_big else "bold_line"
            if whole_hl:
                el += "+highlight"
            headings.append(dict(_heading_shape(p["text"], keywords), element=el, comp=ci))
    headings.sort(key=lambda h: h["comp"])

    # 스티커·구분선 위치
    total_c = len(comps)
    stickers = [{"pos": _position(i, total_c), "pack": c.get("pack", "")} for i, c in enumerate(comps) if c["type"] == "sticker"]
    hrs = [_position(i, total_c) for i, c in enumerate(comps) if c["type"] == "horizontalLine"]

    # 링크
    blog_id_m = re.search(r'blogId\s*=\s*["\']([\w-]+)["\']', page) or re.search(r'"blogId"\s*:\s*"([\w-]+)"', page)
    own_id = blog_id_m.group(1) if blog_id_m else ""
    oglinks = [c for c in comps if c["type"] == "oglink"]
    internal = [c for c in oglinks if "blog.naver.com" in c.get("url", "") and (not own_id or own_id in c.get("url", ""))]
    external = [c for c in oglinks if c not in internal]
    related_heading = any(RELATED_RE.search(p["text"]) for _, p in lines if p["text"] and len(p["text"]) <= 30)

    # 글 전체의 출처 표기 문장(사진 출처·자료 출처). 사진 캡션과 별개
    source_lines = [t[:40] for t in texts if len(t) <= 80 and SOURCE_RE.search(t)]

    # 마무리: 마지막 글 줄 3개
    tail = [t for t in texts if not t.startswith("#")][-3:]
    tail_text = " ".join(tail)
    last_types = [c["type"] for c in comps[-4:]]
    ending = {
        "lines": [t[:40] for t in tail],
        "asks_reaction": bool(ASK_RE.search(tail_text)),
        "question": any("?" in t for t in tail),
        "first_person": bool(FIRST_PERSON_RE.search(tail_text)),
        "hanpyeon": any(t.startswith("한편") for t in texts[-5:]),
        "last_components": last_types,
        "after_last_hr": (total_c - 1 - max(i for i, c in enumerate(comps) if c["type"] == "horizontalLine"))
        if hrs else None,
    }

    n_chars = len(body_text.replace(" ", "").replace("\n", ""))
    return {
        **meta,
        "keywords": sorted(keywords),
        "components": [c["type"] for c in comps],
        "n_components": total_c,
        "chars": n_chars,
        "chars_with_space": len(body_text.replace("\n", "")),
        "lines": n_lines,
        "empty_lines": sum(1 for _, p in lines if not p["text"]),
        "avg_line_len": round(statistics.mean(len(t) for t in texts), 1) if texts else 0,
        "align": align_counts,
        "styles": styles,
        "laugh": len(re.findall(r"ㅋ{2,}|ㅎ{2,}", body_text)),
        "cry": len(re.findall(r"[ㅠㅜ]{2,}", body_text)),
        "ellipsis": len(re.findall(r"\.{2,}|…", body_text)),
        "exclaim": body_text.count("!"),
        "question_marks": body_text.count("?"),
        "emoji": count_emoji(body_text),
        "first_person": len(FIRST_PERSON_RE.findall(body_text)),
        "hashtag_lines": sum(1 for _, p in lines if p["hashtag"]),
        "images": [{k: img[k] for k in ("w", "h", "caption", "caption_source", "after_source", "ai", "file")} for img in images],
        "n_images": len(images),
        "image_gaps": gaps,
        "chars_before_first_image": chars_before_first_img if images else None,
        "rep_image": ({"index": rep_index if rep_index is not None else 0, "w": rep["w"], "h": rep["h"],
                       "from_og": rep_index is not None} if rep else None),
        "stickers": stickers,
        "hr": hrs,
        "quotations": [c["style"] for c in comps if c["type"] == "quotation"],
        "headings": headings,
        "decorations": decorations,
        "mode_fs": mode_fs,
        "videos": [c.get("domain") for c in comps if c["type"] in ("oembed", "video")],
        "source_lines": source_lines,
        "internal_links": len(internal),
        "external_links": len(external),
        "related_heading": related_heading,
        "tables": sum(1 for c in comps if c["type"] == "table"),
        "maps": sum(1 for c in comps if c["type"] == "placesMap"),
        "ending": ending,
    }


