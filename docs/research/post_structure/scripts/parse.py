"""수집한 글 HTML에서 스마트에디터(SE ONE) 컴포넌트를 순서대로 뽑아 JSON으로 저장.

사용: python parse.py <데이터 폴더>   (samples.json, html/ 를 읽고 posts_parsed.json 을 쓴다)
이미지는 파일을 받지 않고 메타데이터(가로·세로, 파일명 패턴, 확장자, 캡션)만 남긴다.
"""
import html as H, json, os, re, sys

D = sys.argv[1]
COMP = re.compile(r'<div class="se-component se-(\w+) se-l-([\w-]+)"')
PARA = re.compile(r'<p class="se-text-paragraph se-text-paragraph-align-(\w*)\s*"[^>]*>(.*?)</p>', re.S)
TAG = re.compile(r"<[^>]+>")


def text_of(fragment):
    t = H.unescape(TAG.sub("", fragment)).replace("\u200b", "").replace("\xa0", " ")
    return t.strip()


def paragraphs(chunk):
    out = []
    for align, inner in PARA.findall(chunk):
        out.append({
            "align": align or "default",
            "text": text_of(inner),
            "bold": "<b>" in inner,
            "italic": "<i>" in inner,
            "underline": "<u>" in inner,
            "fs": sorted(set(re.findall(r"se-fs-(fs\d+)", inner))),
            "font": sorted(set(re.findall(r"se-ff-([a-z]\w+)", inner))),
            "color": sorted(set(c.lower() for c in re.findall(r"(?<!background-)color:(#[0-9a-fA-F]{6})", inner))),
            "bg": sorted(set(c.lower() for c in re.findall(r"background-color:(#[0-9a-fA-F]{6})", inner))),
            "link": "se-link" in inner and "href" in inner,
        })
    return out


def image_meta(chunk):
    imgs = []
    for m in re.finditer(r'<img [^>]*class="se-image-resource[^"]*"[^>]*>', chunk):
        tag = m.group(0)
        src = re.search(r'data-lazy-src="([^"]+)"', tag) or re.search(r'src="([^"]+)"', tag)
        src = src.group(1) if src else ""
        fname = H.unescape(src.split("?")[0].rsplit("/", 1)[-1])
        w = re.search(r'data-width="(\d+)"', tag); h = re.search(r'data-height="(\d+)"', tag)
        imgs.append({"file": fname, "ext": fname.rsplit(".", 1)[-1].lower() if "." in fname else "",
                     "w": int(w.group(1)) if w else None, "h": int(h.group(1)) if h else None})
    return imgs


def parse_component(ctype, style, chunk):
    c = {"type": ctype, "style": style}
    cap = re.search(r'se-module-text se-caption">(.*?)</div>', chunk, re.S)
    if ctype == "text":
        c["paras"] = paragraphs(chunk)
    elif ctype in ("image", "imageGroup", "imageStrip"):
        c["images"] = image_meta(chunk)
        c["caption"] = text_of(cap.group(1)) if cap else ""
        c["linked"] = '"linkUse" : "true"' in chunk
    elif ctype == "quotation":
        c["paras"] = paragraphs(chunk)
        cite = re.search(r'se-quote-cite">(.*?)</div>', chunk, re.S)
        c["cite"] = text_of(cite.group(1)) if cite else ""
    elif ctype == "oglink":
        url = re.search(r'class="se-oglink-url">(.*?)</p>', chunk, re.S)
        title = re.search(r'class="se-oglink-title">(.*?)</strong>', chunk, re.S)
        c["domain"] = text_of(url.group(1)) if url else ""
        c["title"] = text_of(title.group(1)) if title else ""
    elif ctype == "oembed":
        src = re.search(r"src&#x3D;\\&quot;(https?://[^/\\]+)", chunk)
        c["domain"] = src.group(1).split("//")[1] if src else ""
    elif ctype == "table":
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", chunk, re.S)
        c["rows"] = len(rows)
        c["cols"] = max((len(re.findall(r"<td", r)) for r in rows), default=0)
        c["text"] = text_of(chunk)
    elif ctype == "placesMap":
        t = re.search(r'class="se-map-title">(.*?)</', chunk, re.S)
        c["title"] = text_of(t.group(1)) if t else ""
    if cap and ctype not in ("image", "imageGroup", "imageStrip"):
        c["caption"] = text_of(cap.group(1))
    return c


def parse(page):
    start = page.find('<div class="se-main-container">')
    end = page.find('<div class="_checkVisible"', start)
    body = page[start:end if end > 0 else None]
    marks = list(COMP.finditer(body))
    comps = []
    for i, m in enumerate(marks):
        chunk = body[m.start(): marks[i + 1].start() if i + 1 < len(marks) else None]
        comps.append(parse_component(m.group(1), m.group(2), chunk))
    tags = re.search(r'\\"tagNames\\":\\"(.*?)\\"', page)
    tagnames = []
    if tags and tags.group(1):
        raw = tags.group(1).encode().decode("unicode_escape")
        tagnames = [t for t in raw.split(",") if t]
    return comps, tagnames


samples = json.load(open(os.path.join(D, "samples.json"), encoding="utf-8"))
out = []
for s in samples:
    page = open(os.path.join(D, "html", f"{s['blogId']}_{s['logNo']}.html"), encoding="utf-8").read()
    comps, tags = parse(page)
    out.append(dict(s, components=comps, tags=tags))
json.dump(out, open(os.path.join(D, "posts_parsed.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("parsed", len(out), "posts,", sum(len(p["components"]) for p in out), "components")
