# -*- coding: utf-8 -*-
"""홈판 수집 원자료 → 집계(stats.json) + 보고서용 표(tables.md).

사용: python stages/stage08_homefeed/analyze.py [--data-dir data/homefeed] [--no-llm]

비교 그룹
- HF_ENT   홈피드에 뜬 블로그 글 중 글 주제(directoryName)가 연예(스타·연예인·방송·드라마·영화·음악)
- HF_CELEB 홈피드에 뜬 다른 주제 글 중 제목이 연예인·방송 관련(패션·재테크 등에 스타 이름을 붙인 글)
- HF_ALL   홈피드에 뜬 블로그 글 전체
- SEC      블로그 홈 주제별 보기(연예 주제)에 올라왔지만 홈피드에서는 못 본 글
- SEC_TOP  주제별 TOP에 오른 글
- OWN      내 블로그(happy-style, matguide)

제목의 인물 이름은 Haiku(`claude -p`)로 뽑아 `title_labels.json`에 캐시한다(--no-llm이면 건너뜀).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import gzip
import json
import re
import statistics as st
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common.jsonl import write_json  # noqa: E402
from stages.stage08_homefeed.feed import ENTER_DIRECTORY_NAMES  # noqa: E402
from stages.stage08_homefeed.post import parse_post, title_keywords  # noqa: E402

OWN_BLOGS = {"happy-style", "matguide"}
OWN_CATEGORIES = {"스타·연예"}  # publish_accounts.yaml의 계정별 카테고리
GROUPS = ["HF_ENT", "HF_CELEB", "HF_ALL", "SEC", "SEC_TOP", "OWN"]
GROUP_KO = {"HF_ENT": "홈판 연예 글", "HF_CELEB": "홈판 스타 관련(다른 주제)", "HF_ALL": "홈판 블로그 글 전체",
            "SEC": "주제별 보기(홈판 미노출)", "SEC_TOP": "주제별 TOP", "OWN": "내 블로그"}

# 제목 후킹 타입 — docs/research/title_analysis/scripts/analyze.py와 같은 정의(TITLE_RULES 근거와 비교 가능하게)
HOOKS: dict[str, Callable[[str], bool]] = {
    "질문·궁금증형": lambda t: "?" in t,
    "말줄임 여운형(..)": lambda t: bool(re.search(r"\.\.|…", t)),
    "감탄·리액션형": lambda t: bool(re.search(r"대박|미쳤|충격|당황|놀|헐|역대급|폭탄|!|ㅋ|ㅠ|화가남|노잼|최고", t)),
    "숫자·구체수치형": lambda t: bool(re.search(r"\d", t)),
    "정보·정리형": lambda t: bool(re.search(r"정리|뜻|일정|발표일|방법|신청|대상|총정리|차이|가계도|프로필|추천|라인업|모음|전망", t)),
    "이유·원인 제시형": lambda t: "이유" in t or "왜" in t,
    "회차·결말형": lambda t: bool(re.search(r"\d+화|결말|리뷰|파트\d", t)),
    "인용·발언형": lambda t: bool(re.search(r"[\"'“”‘’]|라고|다고|라는|다는", t)),
    "비교·대조형": lambda t: bool(re.search(r"vs|VS|누구는|보다|차이|비교|닮", t)),
    "근황·공개형": lambda t: bool(re.search(r"근황|공개|결혼|이혼|재혼|열애|예비신부|아들|딸|자녀", t)),
    "논란·사건형": lambda t: bool(re.search(r"논란|해명|사과|폭로|고소|사망|별세|하차|구설|의혹|갑질|저격", t)),
    "가격·돈형": lambda t: bool(re.search(r"\d+\s*(만\s*원|억|천만|원)|얼마|가격|재산|수입|연봉|출연료", t)),
}


def struct(t: str) -> str:
    if "｜" in t or "|" in t:
        return "A｜B"
    if re.search(r"\.\.|…", t):
        return "A.. B"
    if "?" in t and t.index("?") < len(t) - 1:
        return "A? B"
    if "," in t:
        return "A, B"
    return "단문"


def title_ending(t: str) -> str:
    t = t.strip()
    if t.endswith("?"):
        return "물음표"
    if t.endswith("!"):
        return "느낌표"
    if re.search(r"(다|요|네|죠|음|함|봄|임|라고|래)$", t):
        return "서술 어미"
    if re.search(r"(정리|이유|방법|전망|일정|차이|비교|근황|공개|추천|프로필|모음|결과|정체|현장|반응)$", t):
        return "명사(정리·이유 등)"
    return "이름·기타 명사"


EMOJI_T = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")


# ------------------------------------------------------------------ 숫자 도우미
def pct(n: int | float, d: int | float) -> float:
    return round(100.0 * n / d, 1) if d else 0.0


def med(xs: Iterable[float]) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 1) if xs else None


def mean(xs: Iterable[float]) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(st.mean(xs), 2) if xs else None


def q(xs: Iterable[float], p: float) -> float | None:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 1)


def share(items: list[Any], key: Callable[[Any], Any]) -> dict[str, float]:
    c = Counter(key(x) for x in items)
    return {str(k): pct(v, len(items)) for k, v in c.most_common()}


def parse_iso(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def ratio_label(w: int | None, h: int | None) -> str:
    if not w or not h:
        return "알 수 없음"
    r = w / h
    if 0.95 <= r <= 1.05:
        return "1:1"
    if r > 1.85:
        return "가로 긴(>16:9)"
    if r >= 1.65:
        return "16:9"
    if r >= 1.4:
        return "3:2"
    if r > 1.05:
        return "4:3"
    if r >= 0.85:
        return "4:5 근처"
    if r >= 0.7:
        return "3:4"
    return "세로 긴(<3:4)"


# ------------------------------------------------------------------ 불러오기
def load(data_dir: Path) -> dict[str, Any]:
    cards, section = [], []
    for rdir in sorted((data_dir / "rounds").glob("*")):
        for name, sink in (("cards.jsonl", cards), ("section.jsonl", section)):
            f = rdir / name
            if f.exists():
                sink.extend(json.loads(x) for x in f.read_text(encoding="utf-8").split("\n") if x.strip())
    posts: dict[tuple[str, int], dict[str, Any]] = {}
    for f in sorted((data_dir / "html").glob("*.html.gz")):
        blog, log = f.name[: -len(".html.gz")].rsplit("_", 1)
        try:
            with gzip.open(f, "rt", encoding="utf-8") as fh:
                posts[(blog, int(log))] = parse_post(fh.read())
        except (OSError, ValueError):
            continue
    blogs: dict[str, dict[str, Any]] = {}
    for f in sorted((data_dir / "blogs").glob("*.json")):  # 날짜순 → 마지막 것이 최신
        j = json.loads(f.read_text(encoding="utf-8"))
        blogs[j["blog_id"]] = j
    return {"cards": cards, "section": section, "posts": posts, "blogs": blogs}


# ------------------------------------------------------------------ 제목 인물 이름 (Haiku)
LABEL_SYSTEM = (
    "너는 한국어 블로그 제목에서 실존 인물(연예인·방송인·운동선수·유명인) 이름을 뽑는 도우미다. "
    "제목에 실제로 적힌 표기 그대로 뽑고, 별명·그룹명도 사람을 가리키면 포함한다(예: 카리나, 아이유, 에스파). "
    "프로그램·작품 이름은 이름이 아니다. celeb은 제목이 연예인·방송·드라마·예능·아이돌과 관련 있으면 true."
)
LABEL_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"i": {"type": "integer"}, "names": {"type": "array", "items": {"type": "string"}},
                       "celeb": {"type": "boolean"}},
        "required": ["i", "names", "celeb"]}}},
    "required": ["items"],
}


def llm_labeler(titles: list[str], model: str = "claude-haiku-5-5") -> list[dict[str, Any]] | None:
    from common.llm import call_claude
    user = "\n".join(f"{i}\t{t}" for i, t in enumerate(titles))
    res = call_claude(system=LABEL_SYSTEM, user="번호\\t제목 목록이다. 번호마다 items에 결과를 넣어라.\n" + user,
                      schema=LABEL_SCHEMA, model=model, effort="low", timeout=300)
    if not res.ok or not isinstance(res.data, dict):
        return None
    return res.data.get("items")


def label_titles(titles: list[str], cache_path: Path, labeler: Callable | None, batch: int = 40,
                 workers: int = 4) -> dict[str, dict[str, Any]]:
    cache: dict[str, dict[str, Any]] = {}
    if cache_path.exists():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    todo = sorted({t for t in titles if t and t not in cache})
    if labeler and todo:
        chunks = [todo[i:i + batch] for i in range(0, len(todo), batch)]

        def work(chunk: list[str]) -> dict[str, dict[str, Any]]:
            out = {}
            items = labeler(chunk) or []
            for it in items:
                i = it.get("i")
                if isinstance(i, int) and 0 <= i < len(chunk):
                    names = [n for n in it.get("names") or [] if n and n in chunk[i]]
                    out[chunk[i]] = {"names": names, "celeb": bool(it.get("celeb"))}
            return out
        with cf.ThreadPoolExecutor(max_workers=workers) as ex:
            for got in ex.map(work, chunks):
                cache.update(got)
        write_json(cache_path, cache)
    return cache


def name_position(title: str, names: list[str]) -> str:
    """제목에 처음 나오는 인물 이름의 위치. 0번째 글자부터면 '맨 앞', 아니면 이름 가운데 지점이
    제목 길이의 1/3 앞·가운데·2/3 뒤 중 어디인지. 이름이 없으면 '없음'."""
    found = [(title.find(n), n) for n in names if n and n in title]
    if not found:
        return "없음"
    idx, name = min(found)
    if idx == 0:
        return "맨 앞"
    r = (idx + len(name) / 2) / max(1, len(title))
    return "앞쪽" if r < 0.34 else ("가운데" if r < 0.67 else "뒤쪽")


# ------------------------------------------------------------------ 그룹 만들기
def build_records(data: dict[str, Any]) -> dict[str, Any]:
    """글 단위 레코드(본문 지표 + 노출 정보 + 반응 + 블로그 정보)."""
    posts, blogs = data["posts"], data["blogs"]
    hf: dict[tuple[str, int], dict[str, Any]] = {}
    for c in data["cards"]:
        if c.get("kind") not in ("blog_post", "influencer_post") or not c.get("blog_id"):
            continue
        k = (c["blog_id"], int(c["log_no"]))
        h = hf.setdefault(k, {"snapshots": set(), "sources": set(), "retrievers": Counter(), "first_seen": None,
                              "positions": [], "keywords": set(), "kind": c["kind"], "crop": c.get("crop_ratios")})
        h["snapshots"].add(c["snapshot_id"])
        h["sources"].add(c["source"])
        h["retrievers"][c.get("retriever")] += 1
        h["positions"].append(c["pos"])
        if c.get("searched_keyword"):
            h["keywords"].add(c["searched_keyword"])
        if h["first_seen"] is None or c["collected_at"] < h["first_seen"]:
            h["first_seen"] = c["collected_at"]
    sec: dict[tuple[str, int], dict[str, Any]] = {}
    for s in data["section"]:
        if not s.get("blog_id") or not s.get("log_no"):
            continue
        k = (s["blog_id"], int(s["log_no"]))
        e = sec.setdefault(k, {"top": False, "like": None, "comment": None, "directory": s.get("directory_name"),
                               "first_listed": s["collected_at"]})
        e["top"] = e["top"] or s["list"] == "top"
        if s.get("like") is not None:
            e["like"], e["comment"] = s["like"], s["comment"]  # 마지막 수집값(누적이라 가장 큼)
    likes: dict[tuple[str, int], tuple[int, int]] = {}
    categories: dict[tuple[str, int], str] = {}
    for b, j in blogs.items():
        for p in j.get("posts") or []:
            if p.get("log_no"):
                likes[(b, int(p["log_no"]))] = (p.get("like"), p.get("comment"))
                categories[(b, int(p["log_no"]))] = p.get("category") or ""

    recs: dict[tuple[str, int], dict[str, Any]] = {}
    keys = set(hf) | set(sec) | {k for k in posts if k[0] in OWN_BLOGS}
    for k in keys:
        p = posts.get(k)
        if not p:
            continue
        r = {"blog_id": k[0], "log_no": k[1], **p, "blog_category": categories.get(k, "")}
        if k in hf:
            h = hf[k]
            r["hf"] = {"exposures": len(h["snapshots"]), "sources": sorted(h["sources"]),
                       "retrievers": dict(h["retrievers"]), "first_seen": h["first_seen"],
                       "best_pos": min(h["positions"]), "keywords": sorted(h["keywords"]), "kind": h["kind"],
                       "crop": h["crop"]}
        if k in sec:
            r["sec"] = sec[k]
        like = sec.get(k, {}).get("like")
        cmt = sec.get(k, {}).get("comment")
        if like is None and k in likes:
            like, cmt = likes[k]
        r["like"], r["comment_n"] = like, (cmt if cmt is not None else p.get("comment_count"))
        info = (blogs.get(k[0]) or {}).get("info") or {}
        r["blog"] = {"subscribers": info.get("subscriberCount"), "day_visitors": info.get("dayVisitorCount"),
                     "total_visitors": info.get("totalVisitorCount"), "power": info.get("powerBlog"),
                     "official": info.get("officialBlog"), "blog_directory": info.get("blogDirectoryName")}
        recs[k] = r
    return {"recs": recs, "hf": hf}


def assign_groups(recs: dict[tuple[str, int], dict[str, Any]], labels: dict[str, dict[str, Any]]) -> dict[str, list]:
    g: dict[str, list] = {x: [] for x in GROUPS}
    for k, r in recs.items():
        lab = labels.get(r["title"]) or {}
        r["names"] = lab.get("names", [])
        r["celeb"] = lab.get("celeb")
        r["name_pos"] = name_position(r["title"], r["names"])
        ent = r.get("directory") in ENTER_DIRECTORY_NAMES
        if r["blog_id"] in OWN_BLOGS:
            # 비교군은 파이프라인이 쓴 연예 글만(같은 블로그의 예전 맛집 글 등은 뺀다)
            if r.get("blog_category") in OWN_CATEGORIES or ent:
                g["OWN"].append(r)
            continue
        if "hf" in r:
            g["HF_ALL"].append(r)
            if ent:
                g["HF_ENT"].append(r)
            elif r["celeb"]:
                g["HF_CELEB"].append(r)
        elif "sec" in r and (ent or r["sec"].get("directory")):
            g["SEC"].append(r)
        if "sec" in r and r["sec"].get("top"):
            g["SEC_TOP"].append(r)
    return g


# ------------------------------------------------------------------ 그룹 통계
def title_stats(rs: list[dict[str, Any]]) -> dict[str, Any]:
    ts = [r["title"] for r in rs]
    n = len(ts)
    if not n:
        return {"n": 0}
    lens = [len(t) for t in ts]
    return {
        "n": n,
        "len_median": med(lens), "len_mean": mean(lens), "len_q1": q(lens, .25), "len_q3": q(lens, .75),
        "len_bins": {f"{b}~{b + 4}": pct(v, n) for b, v in sorted(Counter((x // 5) * 5 for x in lens).items())},
        "hooks": {k: pct(sum(f(t) for t in ts), n) for k, f in HOOKS.items()},
        "hooks_per_title": mean(sum(f(t) for f in HOOKS.values()) for t in ts),
        "struct": share(ts, struct),
        "ending": share(ts, title_ending),
        "name_pos": share(rs, lambda r: r.get("name_pos", "없음")),
        "names_count": share(rs, lambda r: min(len(r.get("names") or []), 3)),
        "has_number": pct(sum(bool(re.search(r"\d", t)) for t in ts), n),
        "has_emoji": pct(sum(bool(EMOJI_T.search(t)) for t in ts), n),
        "symbols": {c: pct(sum(c in t for t in ts), n) for c in [",", "..", "?", "!", "'", "\"", "·", "|", "[", "(", "~", "…", "♥", "→"]},
        "program_quote": pct(sum(bool(re.search(r"[‘'\"“].+?[’'\"”]", t)) for t in ts), n),
    }


def body_stats(rs: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rs)
    if not n:
        return {"n": 0}
    def per(f):  # noqa: ANN001
        return [f(r) for r in rs]
    all_dec = [d for r in rs for d in r["decorations"] if d["in"] != "sectionTitle"]
    all_head = [h for r in rs for h in r["headings"]]
    imgs = [i for r in rs for i in r["images"]]
    reps = [r["rep_image"] for r in rs if r.get("rep_image")]
    styles_tot = Counter()
    for r in rs:
        styles_tot.update(r["styles"])
    st_n = sum(styles_tot.values())
    center = [pct(r["align"].get("center", 0), sum(r["align"].values())) for r in rs if r["align"]]
    return {
        "n": n,
        "chars_median": med(per(lambda r: r["chars"])), "chars_q1": q(per(lambda r: r["chars"]), .25),
        "chars_q3": q(per(lambda r: r["chars"]), .75),
        "lines_median": med(per(lambda r: r["lines"])),
        "avg_line_len_median": med(per(lambda r: r["avg_line_len"])),
        "empty_line_ratio_median": med(per(lambda r: pct(r["empty_lines"], r["lines"] + r["empty_lines"]))),
        "center_align_median_pct": med(center),
        "mostly_center_pct": pct(sum(c >= 80 for c in center), len(center)),
        "style_share": {k: pct(v, st_n) for k, v in styles_tot.most_common()},
        "style_main": share(rs, lambda r: max(r["styles"], key=r["styles"].get) if r["styles"] else "없음"),
        "first_person_per_post": med(per(lambda r: r["first_person"])),
        "first_person_any": pct(sum(r["first_person"] > 0 for r in rs), n),
        "laugh_any": pct(sum(r["laugh"] > 0 for r in rs), n),
        "cry_any": pct(sum(r["cry"] > 0 for r in rs), n),
        "ellipsis_per_post": med(per(lambda r: r["ellipsis"])),
        "emoji_per_post": med(per(lambda r: r["emoji"])), "emoji_any": pct(sum(r["emoji"] > 0 for r in rs), n),
        "emoji_q3": q(per(lambda r: r["emoji"]), .75),
        "sticker_any": pct(sum(bool(r["stickers"]) for r in rs), n),
        "sticker_per_post": mean(per(lambda r: len(r["stickers"]))),
        "sticker_pos": share([s for r in rs for s in r["stickers"]], lambda s: s["pos"]),
        "hr_any": pct(sum(bool(r["hr"]) for r in rs), n), "hr_per_post": mean(per(lambda r: len(r["hr"]))),
        "hr_pos": share([h for r in rs for h in r["hr"]], lambda h: h),
        "headings_per_post": med(per(lambda r: len(r["headings"]))),
        "headings_any": pct(sum(bool(r["headings"]) for r in rs), n),
        "heading_element": share(all_head, lambda h: h["element"].split(":")[0] if h["element"].startswith("quotation") else h["element"]),
        "heading_quote_style": share([h for h in all_head if h["element"].startswith("quotation")], lambda h: h["element"].split(":")[1]),
        "heading_shape": {k: pct(sum(h[k] for h in all_head), len(all_head)) for k in ("numbered", "emoji", "question", "title_keyword")},
        "heading_len_median": med(h["len"] for h in all_head),
        "quotation_any": pct(sum(bool(r["quotations"]) for r in rs), n),
        "deco_any": pct(sum(any(d["in"] != "sectionTitle" for d in r["decorations"]) for r in rs), n),
        "deco_per_post": med(per(lambda r: sum(d["in"] != "sectionTitle" for d in r["decorations"]))),
        "deco_kind": {k: pct(sum(k in d["kinds"] for d in all_dec), len(all_dec)) for k in ("bold", "highlight", "color", "bigger")},
        "deco_kind_post": {k: pct(sum(any(k in d["kinds"] for d in r["decorations"] if d["in"] != "sectionTitle") for r in rs), n)
                           for k in ("bold", "highlight", "color", "bigger")},
        "deco_target": {k: pct(sum(k in d["targets"] for d in all_dec), len(all_dec))
                        for k in ("whole_line", "quote", "number", "title_keyword", "emotion", "other")},
        "deco_pos": share(all_dec, lambda d: d["pos"]),
        "deco_near_image": pct(sum(d["near_image"] for d in all_dec), len(all_dec)),
        "deco_len_median": med(d["len"] for d in all_dec),
        "highlight_colors": dict(Counter(d["bg"] for d in all_dec if d["bg"]).most_common(5)),
        "text_colors": dict(Counter(d["color"] for d in all_dec if d["color"]).most_common(5)),
        "images_median": med(per(lambda r: r["n_images"])), "images_q1": q(per(lambda r: r["n_images"]), .25),
        "images_q3": q(per(lambda r: r["n_images"]), .75),
        "chars_before_first_image_median": med(r["chars_before_first_image"] for r in rs),
        "image_gap_median": med(g for r in rs for g in r["image_gaps"]),
        "rep_ratio": share(reps, lambda x: ratio_label(x["w"], x["h"])),
        "rep_is_first": pct(sum(x["index"] == 0 for x in reps), len(reps)),
        "image_ratio": share(imgs, lambda i: ratio_label(i["w"], i["h"])),
        "caption_rate": pct(sum(bool(i["caption"]) for i in imgs), len(imgs)),
        "caption_source_rate": pct(sum(i["caption_source"] for i in imgs), len(imgs)),
        "after_source_rate": pct(sum(i["after_source"] for i in imgs), len(imgs)),
        "post_any_image_source": pct(sum(any(i["caption_source"] or i["after_source"] for i in r["images"]) or bool(r["source_lines"]) for r in rs), n),
        "post_source_line": pct(sum(bool(r["source_lines"]) for r in rs), n),
        "ai_image_post": pct(sum(any(i["ai"] for i in r["images"]) for r in rs), n),
        "capture_file_rate": pct(sum(bool(re.search(r"screenshot|스크린샷|캡처|capture", i["file"], re.I)) for i in imgs), len(imgs)),
        "video_any": pct(sum(bool(r["videos"]) for r in rs), n),
        "internal_links_any": pct(sum(r["internal_links"] > 0 for r in rs), n),
        "internal_links_median": med(per(lambda r: r["internal_links"])),
        "related_heading_any": pct(sum(r["related_heading"] for r in rs), n),
        "external_links_any": pct(sum(r["external_links"] > 0 for r in rs), n),
        "table_any": pct(sum(r["tables"] > 0 for r in rs), n),
        "tags_any": pct(sum(bool(r["tags"]) for r in rs), n), "tags_median": med(per(lambda r: len(r["tags"]))),
        "tags_with_name": pct(sum(any(nm.replace(" ", "") in "".join(r["tags"]) for nm in (r.get("names") or [])) for r in rs if r["tags"]),
                              sum(bool(r["tags"]) for r in rs)),
        "hashtag_lines_any": pct(sum(r["hashtag_lines"] > 0 for r in rs), n),
        "ending_asks_reaction": pct(sum(r["ending"]["asks_reaction"] for r in rs), n),
        "ending_question": pct(sum(r["ending"]["question"] for r in rs), n),
        "ending_first_person": pct(sum(r["ending"]["first_person"] for r in rs), n),
        "ending_hanpyeon": pct(sum(r["ending"]["hanpyeon"] for r in rs), n),
        "last_component": share(rs, lambda r: (r["ending"]["last_components"] or ["없음"])[-1]),
        "hr_then_components_median": med(r["ending"]["after_last_hr"] for r in rs),
    }


def time_stats(rs: list[dict[str, Any]]) -> dict[str, Any]:
    ts = [parse_iso(r["added_at"]) for r in rs if r.get("added_at")]
    n = len(ts)
    if not n:
        return {"n": 0}
    bands = {"새벽(0~5시)": range(0, 6), "아침(6~8시)": range(6, 9), "오전(9~11시)": range(9, 12),
             "점심(12~13시)": range(12, 14), "오후(14~17시)": range(14, 18), "저녁(18~20시)": range(18, 21),
             "밤(21~23시)": range(21, 24)}
    return {"n": n, "hour": {h: pct(sum(t.hour == h for t in ts), n) for h in range(24)},
            "band": {k: pct(sum(t.hour in v for t in ts), n) for k, v in bands.items()},
            "minute_zero_pct": pct(sum(t.minute % 10 == 0 and t.second == 0 for t in ts), n)}


def reaction_stats(rs: list[dict[str, Any]]) -> dict[str, Any]:
    likes = [r["like"] for r in rs if r.get("like") is not None]
    cm = [r["comment_n"] for r in rs if r.get("comment_n") is not None]
    subs = [r["blog"]["subscribers"] for r in rs if r["blog"].get("subscribers") is not None]
    dv = [r["blog"]["day_visitors"] for r in rs if r["blog"].get("day_visitors") is not None]
    return {"like_n": len(likes), "like_median": med(likes), "like_q3": q(likes, .75),
            "comment_median": med(cm), "comment_q3": q(cm, .75),
            "subscribers_median": med(subs), "subscribers_q1": q(subs, .25), "subscribers_q3": q(subs, .75),
            "day_visitors_median": med(dv), "power_blog": pct(sum(bool(r["blog"].get("power")) for r in rs), len(rs)),
            "blogs": len({r["blog_id"] for r in rs})}


def feed_stats(cards: list[dict[str, Any]], recs: dict, groups: dict[str, list]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for src in ("anon", "login"):
        cs = [c for c in cards if c["source"] == src]
        if not cs:
            continue
        snaps = {c["snapshot_id"] for c in cs}
        content = [c for c in cs if c.get("kind")]
        blogp = [c for c in content if c["kind"] in ("blog_post", "influencer_post")]
        ent = [c for c in blogp if (recs.get((c["blog_id"], int(c["log_no"]))) or {}).get("directory") in ENTER_DIRECTORY_NAMES]
        out[src] = {
            "sessions": len(snaps), "cards": len(cs), "cards_per_session": round(len(cs) / len(snaps), 1),
            "kind": share(content, lambda c: c["kind"]),
            "blog_cards_per_session": round(len(blogp) / len(snaps), 1),
            "ent_cards_per_session": round(len(ent) / len(snaps), 2),
            "ent_share_of_blog_cards": pct(len(ent), len(blogp)),
            "retriever_all_blog": share(blogp, lambda c: c.get("retriever")),
            "retriever_ent": share(ent, lambda c: c.get("retriever")),
            "searched_keyword_ent": pct(sum(bool(c.get("searched_keyword")) for c in ent), len(ent)),
            "crop_1x1": pct(sum("1x1" in (c.get("crop_ratios") or []) for c in blogp), len(blogp)),
            "directory_of_blog_cards": share([c for c in blogp if (c["blog_id"], int(c["log_no"])) in recs],
                                              lambda c: recs[(c["blog_id"], int(c["log_no"]))].get("directory") or "없음"),
        }
    # 노출까지 걸린 시간(처음 본 시각 − 발행 시각)과 반복 노출
    for gname in ("HF_ENT", "HF_CELEB", "HF_ALL"):
        rs = groups[gname]
        lag = [(parse_iso(r["hf"]["first_seen"]) - parse_iso(r["added_at"])).total_seconds() / 3600
               for r in rs if r.get("added_at")]
        exp = [r["hf"]["exposures"] for r in rs]
        out[f"lag_{gname}"] = {"n": len(lag), "median_h": med(lag), "q1_h": q(lag, .25), "q3_h": q(lag, .75),
                               "within_6h": pct(sum(x <= 6 for x in lag), len(lag)),
                               "within_24h": pct(sum(x <= 24 for x in lag), len(lag)),
                               "over_72h": pct(sum(x > 72 for x in lag), len(lag))}
        out[f"repeat_{gname}"] = {"posts": len(exp), "exposures_median": med(exp), "seen_2plus": pct(sum(e >= 2 for e in exp), len(exp)),
                                  "seen_5plus": pct(sum(e >= 5 for e in exp), len(exp))}
        by_blog = Counter(r["blog_id"] for r in rs)
        out[f"blog_repeat_{gname}"] = {"blogs": len(by_blog), "posts_per_blog_max": max(by_blog.values()) if by_blog else 0,
                                       "blogs_2plus_posts": pct(sum(v >= 2 for v in by_blog.values()), len(by_blog)),
                                       "top_blog_share": pct(sum(v for _, v in by_blog.most_common(5)), len(rs)),
                                       "top5": by_blog.most_common(5)}
    return out


def freshness(cards: list[dict[str, Any]], groups: dict[str, list]) -> dict[str, Any]:
    """이슈 신선도(근사): 숏텐츠 엔터 토픽 기사 시각과 제목을 맞춰, 글이 기사보다 몇 시간 뒤에 나왔는지."""
    topics = {}
    for c in cards:
        for t in c.get("topics") or []:
            if t.get("category") == "엔터" and t.get("keyword") and t.get("created_at"):
                topics.setdefault(t["keyword"], t["created_at"])
    out: dict[str, Any] = {"topics": len(topics)}
    for gname in ("HF_ENT", "SEC", "OWN"):
        lags = []
        for r in groups[gname]:
            if not r.get("added_at"):
                continue
            words = title_keywords(r["title"])
            for kw, at in topics.items():
                kws = [w for w in kw.split() if len(w) >= 2]
                if len(kws) >= 2 and sum(any(w in x or x in w for x in words) for w in kws) >= 2:
                    lag = (parse_iso(r["added_at"]) - parse_iso(at)).total_seconds() / 3600
                    if -48 <= lag <= 96:
                        lags.append(lag)
                    break
        out[gname] = {"matched": len(lags), "median_h": med(lags), "q1_h": q(lags, .25), "q3_h": q(lags, .75),
                      "within_6h": pct(sum(x <= 6 for x in lags), len(lags)),
                      "before_article": pct(sum(x < 0 for x in lags), len(lags))}
    # 같은 인물 첫 글 대비(블로그 간 선착순): HF_ENT+SEC 글을 첫 인물 이름으로 묶는다
    pool = [r for g in ("HF_ENT", "SEC") for r in groups[g] if r.get("names") and r.get("added_at")]
    by_name = defaultdict(list)
    for r in pool:
        by_name[r["names"][0]].append(r)
    for gname in ("HF_ENT", "SEC"):
        lags = []
        for r in groups[gname]:
            if not r.get("names") or not r.get("added_at"):
                continue
            t = parse_iso(r["added_at"])
            peers = [parse_iso(x["added_at"]) for x in by_name[r["names"][0]]
                     if abs((parse_iso(x["added_at"]) - t).total_seconds()) <= 72 * 3600]
            if len(peers) >= 3:
                lags.append((t - min(peers)).total_seconds() / 3600)
        out[f"first_post_lag_{gname}"] = {"n": len(lags), "median_h": med(lags),
                                          "is_first_or_within_3h": pct(sum(x <= 3 for x in lags), len(lags))}
    return out


def engagement_split(rs: list[dict[str, Any]]) -> dict[str, Any]:
    """반응(공감+댓글×3) 상위 20% vs 하위 50% 특징 비교."""
    xs = [r for r in rs if r.get("like") is not None]
    if len(xs) < 20:
        return {"n": len(xs)}
    xs.sort(key=lambda r: -((r["like"] or 0) + 3 * (r["comment_n"] or 0)))
    top, bottom = xs[: len(xs) // 5], xs[len(xs) // 2:]
    def summ(g):  # noqa: ANN001
        t, b = title_stats(g), body_stats(g)
        return {"n": len(g), "like_median": med(r["like"] for r in g), "title_len": t["len_median"],
                "name_front": round(t["name_pos"].get("맨 앞", 0) + t["name_pos"].get("앞쪽", 0), 1),
                "hooks": t["hooks"], "chars": b["chars_median"], "images": b["images_median"],
                "emoji_any": b["emoji_any"], "sticker_any": b["sticker_any"], "first_person_any": b["first_person_any"],
                "style_main": b["style_main"], "headings": b["headings_per_post"], "deco_any": b["deco_any"],
                "highlight_post": b["deco_kind_post"]["highlight"], "internal_links_any": b["internal_links_any"],
                "subscribers": med(r["blog"]["subscribers"] for r in g), "rep_1x1": b["rep_ratio"].get("1:1", 0)}
    return {"n": len(xs), "top20": summ(top), "bottom50": summ(bottom)}


def analyze(data: dict[str, Any], labels: dict[str, dict[str, Any]]) -> dict[str, Any]:
    built = build_records(data)
    recs = built["recs"]
    groups = assign_groups(recs, labels)
    out: dict[str, Any] = {"generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                           "counts": {g: len(v) for g, v in groups.items()},
                           "rounds": len({c["snapshot_id"].split("_")[0] for c in data["cards"]}),
                           "period": [min((c["collected_at"] for c in data["cards"]), default=None),
                                      max((c["collected_at"] for c in data["cards"]), default=None)],
                           "groups": {}}
    for g, rs in groups.items():
        out["groups"][g] = {"title": title_stats(rs), "body": body_stats(rs), "time": time_stats(rs),
                            "reaction": reaction_stats(rs)}
    out["feed"] = feed_stats(data["cards"], recs, groups)
    out["freshness"] = freshness(data["cards"], groups)
    out["engagement_SEC"] = engagement_split(groups["SEC"] + groups["HF_ENT"])
    out["examples"] = {g: [r["title"] for r in sorted(rs, key=lambda r: -(r.get("hf", {}).get("exposures", 0) or (r.get("like") or 0)))[:8]]
                       for g, rs in groups.items()}
    return out


# ------------------------------------------------------------------ 표
def table(rows: list[list[Any]], head: list[str]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for r in rows:
        out.append("| " + " | ".join("" if v is None else str(v) for v in r) + " |")
    return "\n".join(out)


def to_tables(s: dict[str, Any]) -> str:
    G = [g for g in GROUPS if s["counts"].get(g)]
    head = ["항목"] + [f"{GROUP_KO[g]} (n={s['counts'][g]})" for g in G]
    gs = s["groups"]
    def row(label, f):  # noqa: ANN001
        vals = []
        for g in G:
            try:
                vals.append(f(gs[g]))
            except (KeyError, TypeError):
                vals.append(None)
        return [label] + vals
    parts = [f"생성: {s['generated_at']} / 회차 {s['rounds']} / 기간 {s['period'][0]} ~ {s['period'][1]}"]
    parts.append("## 제목\n" + table([
        row("길이 중앙값(공백 포함)", lambda x: x["title"]["len_median"]),
        row("길이 사분위(Q1~Q3)", lambda x: f"{x['title']['len_q1']}~{x['title']['len_q3']}"),
        row("인물 이름 맨 앞(%)", lambda x: x["title"]["name_pos"].get("맨 앞", 0)),
        row("인물 이름 앞쪽(%)", lambda x: x["title"]["name_pos"].get("앞쪽", 0)),
        row("인물 이름 가운데(%)", lambda x: x["title"]["name_pos"].get("가운데", 0)),
        row("인물 이름 뒤쪽(%)", lambda x: x["title"]["name_pos"].get("뒤쪽", 0)),
        row("인물 이름 없음(%)", lambda x: x["title"]["name_pos"].get("없음", 0)),
        row("숫자 포함(%)", lambda x: x["title"]["has_number"]),
        row("이모지 포함(%)", lambda x: x["title"]["has_emoji"]),
        row("제목당 후킹 타입 수", lambda x: x["title"]["hooks_per_title"]),
    ] + [row(f"후킹: {k}(%)", lambda x, k=k: x["title"]["hooks"][k]) for k in HOOKS]
      + [row(f"구조: {k}(%)", lambda x, k=k: x["title"]["struct"].get(k, 0)) for k in ["A, B", "A.. B", "A? B", "A｜B", "단문"]]
      + [row(f"끝맺음: {k}(%)", lambda x, k=k: x["title"]["ending"].get(k, 0)) for k in ["물음표", "느낌표", "서술 어미", "명사(정리·이유 등)", "이름·기타 명사"]]
      + [row(f"기호 '{c}'(%)", lambda x, c=c: x["title"]["symbols"][c]) for c in [",", "..", "?", "!", "'", "\"", "·", "|", "["]], head))
    parts.append("## 본문 — 길이·말투\n" + table([
        row("글자 수 중앙값(공백 제외)", lambda x: x["body"]["chars_median"]),
        row("글자 수 Q1~Q3", lambda x: f"{x['body']['chars_q1']}~{x['body']['chars_q3']}"),
        row("줄(문단) 수 중앙값", lambda x: x["body"]["lines_median"]),
        row("한 줄 평균 글자 중앙값", lambda x: x["body"]["avg_line_len_median"]),
        row("빈 줄 비율 중앙값(%)", lambda x: x["body"]["empty_line_ratio_median"]),
        row("가운데 정렬 80% 이상 글(%)", lambda x: x["body"]["mostly_center_pct"]),
        row("말투 ~습니다(문장 %)", lambda x: x["body"]["style_share"].get("formal", 0)),
        row("말투 ~요(문장 %)", lambda x: x["body"]["style_share"].get("polite", 0)),
        row("말투 음슴체(문장 %)", lambda x: x["body"]["style_share"].get("eum", 0)),
        row("말투 ~다(문장 %)", lambda x: x["body"]["style_share"].get("plain", 0)),
        row("1인칭·감상 표현 있는 글(%)", lambda x: x["body"]["first_person_any"]),
        row("1인칭·감상 표현 수 중앙값", lambda x: x["body"]["first_person_per_post"]),
        row("ㅋㅋ 쓴 글(%)", lambda x: x["body"]["laugh_any"]),
        row("ㅠㅠ 쓴 글(%)", lambda x: x["body"]["cry_any"]),
        row("이모지 쓴 글(%)", lambda x: x["body"]["emoji_any"]),
        row("이모지 수 중앙값(Q3)", lambda x: f"{x['body']['emoji_per_post']} ({x['body']['emoji_q3']})"),
        row("스티커 쓴 글(%)", lambda x: x["body"]["sticker_any"]),
        row("스티커 수 평균", lambda x: x["body"]["sticker_per_post"]),
    ], head))
    parts.append("## 본문 — 소제목·꾸밈·구분선\n" + table([
        row("소제목 있는 글(%)", lambda x: x["body"]["headings_any"]),
        row("소제목 수 중앙값", lambda x: x["body"]["headings_per_post"]),
        row("소제목 길이 중앙값", lambda x: x["body"]["heading_len_median"]),
    ] + [row(f"소제목 요소: {k}(%)", lambda x, k=k: x["body"]["heading_element"].get(k, 0))
         for k in ["sectionTitle", "quotation", "bold_line", "big_line", "bold_line+highlight", "big_line+highlight"]]
      + [row(f"소제목 인용구 스타일: {k}(%)", lambda x, k=k: x["body"]["heading_quote_style"].get(k, 0))
         for k in ["quotation_line", "default", "quotation_underline", "quotation_postit", "quotation_bubble", "quotation_corner"]]
      + [row(f"소제목 모양: {k}(%)", lambda x, k=k: x["body"]["heading_shape"].get(k, 0))
         for k in ["numbered", "emoji", "question", "title_keyword"]]
      + [row("꾸밈 쓴 글(%)", lambda x: x["body"]["deco_any"]),
         row("꾸밈 구절 수 중앙값", lambda x: x["body"]["deco_per_post"])]
      + [row(f"꾸밈 종류 쓴 글: {k}(%)", lambda x, k=k: x["body"]["deco_kind_post"][k]) for k in ["bold", "highlight", "color", "bigger"]]
      + [row(f"꾸민 대상: {k}(구절 %)", lambda x, k=k: x["body"]["deco_target"][k])
         for k in ["whole_line", "quote", "number", "title_keyword", "emotion", "other"]]
      + [row(f"꾸밈 위치: {k}(구절 %)", lambda x, k=k: x["body"]["deco_pos"].get(k, 0)) for k in ["intro", "middle", "outro"]]
      + [row("꾸밈이 사진 바로 앞뒤(구절 %)", lambda x: x["body"]["deco_near_image"]),
         row("꾸밈 구절 길이 중앙값", lambda x: x["body"]["deco_len_median"]),
         row("형광펜 색 상위", lambda x: ", ".join(f"{k}({v})" for k, v in x["body"]["highlight_colors"].items())),
         row("글자색 상위", lambda x: ", ".join(f"{k}({v})" for k, v in x["body"]["text_colors"].items())),
         row("구분선 쓴 글(%)", lambda x: x["body"]["hr_any"]),
         row("구분선 수 평균", lambda x: x["body"]["hr_per_post"]),
         row("구분선 위치 끝부분(%)", lambda x: x["body"]["hr_pos"].get("outro", 0)),
         row("인용구 쓴 글(%)", lambda x: x["body"]["quotation_any"])], head))
    parts.append("## 본문 — 사진·출처·링크·마무리·태그\n" + table([
        row("사진 수 중앙값(Q1~Q3)", lambda x: f"{x['body']['images_median']} ({x['body']['images_q1']}~{x['body']['images_q3']})"),
        row("첫 사진 전 글자 수 중앙값", lambda x: x["body"]["chars_before_first_image_median"]),
        row("사진 사이 글자 수 중앙값", lambda x: x["body"]["image_gap_median"]),
        row("대표 사진 = 첫 사진(%)", lambda x: x["body"]["rep_is_first"]),
    ] + [row(f"대표 사진 비율 {k}(%)", lambda x, k=k: x["body"]["rep_ratio"].get(k, 0))
         for k in ["1:1", "4:3", "3:2", "16:9", "가로 긴(>16:9)", "4:5 근처", "3:4", "세로 긴(<3:4)"]]
      + [row(f"전체 사진 비율 {k}(%)", lambda x, k=k: x["body"]["image_ratio"].get(k, 0)) for k in ["1:1", "16:9", "4:3", "3:4"]]
      + [row("사진에 캡션 붙은 비율(%)", lambda x: x["body"]["caption_rate"]),
         row("캡션에 출처 표기(%)", lambda x: x["body"]["caption_source_rate"]),
         row("사진 바로 뒤 줄에 출처(%)", lambda x: x["body"]["after_source_rate"]),
         row("글 어딘가에 출처 문장 있는 글(%)", lambda x: x["body"]["post_source_line"]),
         row("사진 출처를 어떤 식으로든 밝힌 글(%)", lambda x: x["body"]["post_any_image_source"]),
         row("파일명이 캡처(스크린샷)인 사진(%)", lambda x: x["body"]["capture_file_rate"]),
         row("AI 이미지 표시 있는 글(%)", lambda x: x["body"]["ai_image_post"]),
         row("동영상 넣은 글(%)", lambda x: x["body"]["video_any"]),
         row("내부 링크카드 있는 글(%)", lambda x: x["body"]["internal_links_any"]),
         row("'같이 보면 좋은 글' 류 제목 줄(%)", lambda x: x["body"]["related_heading_any"]),
         row("외부 링크 있는 글(%)", lambda x: x["body"]["external_links_any"]),
         row("표 넣은 글(%)", lambda x: x["body"]["table_any"]),
         row("태그 단 글(%)", lambda x: x["body"]["tags_any"]),
         row("태그 수 중앙값", lambda x: x["body"]["tags_median"]),
         row("태그에 인물 이름(%)", lambda x: x["body"]["tags_with_name"]),
         row("마무리에 공감·댓글 부탁(%)", lambda x: x["body"]["ending_asks_reaction"]),
         row("마무리에 질문(%)", lambda x: x["body"]["ending_question"]),
         row("마무리에 1인칭 감상(%)", lambda x: x["body"]["ending_first_person"]),
         row("'한편 ~' 근황 마무리(%)", lambda x: x["body"]["ending_hanpyeon"]),
         row("마지막 요소", lambda x: ", ".join(f"{k} {v}" for k, v in list(x["body"]["last_component"].items())[:3]))], head))
    parts.append("## 발행 시각·반응·블로그 규모\n" + table(
        [row(f"발행 {k}(%)", lambda x, k=k: x["time"]["band"][k]) for k in
         ["새벽(0~5시)", "아침(6~8시)", "오전(9~11시)", "점심(12~13시)", "오후(14~17시)", "저녁(18~20시)", "밤(21~23시)"]]
        + [row("공감 중앙값(Q3)", lambda x: f"{x['reaction']['like_median']} ({x['reaction']['like_q3']})"),
           row("댓글 중앙값(Q3)", lambda x: f"{x['reaction']['comment_median']} ({x['reaction']['comment_q3']})"),
           row("이웃 수 중앙값(Q1~Q3)", lambda x: f"{x['reaction']['subscribers_median']} ({x['reaction']['subscribers_q1']}~{x['reaction']['subscribers_q3']})"),
           row("하루 방문자 중앙값", lambda x: x["reaction"]["day_visitors_median"]),
           row("블로그 수", lambda x: x["reaction"]["blogs"])], head))
    hours = table([[h] + [s["groups"][g]["time"]["hour"].get(h, 0) if s["groups"][g]["time"].get("n") else None for g in G]
                   for h in range(24)], ["시"] + [GROUP_KO[g] for g in G])
    parts.append("## 시간별 발행 비율(%)\n" + hours)
    parts.append("## 피드·노출\n```json\n" + json.dumps(s["feed"], ensure_ascii=False, indent=1) + "\n```")
    parts.append("## 신선도\n```json\n" + json.dumps(s["freshness"], ensure_ascii=False, indent=1) + "\n```")
    parts.append("## 반응 상위 20% vs 하위 50% (연예 글)\n```json\n" + json.dumps(s["engagement_SEC"], ensure_ascii=False, indent=1) + "\n```")
    return "\n\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="홈판 수집 자료 집계")
    ap.add_argument("--data-dir", default=str(ROOT / "data" / "homefeed"))
    ap.add_argument("--no-llm", action="store_true", help="제목 인물 이름 추출(Haiku)을 건너뜀(캐시만 사용)")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    d = Path(args.data_dir)
    data = load(d)
    built = build_records(data)
    titles = [r["title"] for r in built["recs"].values()]
    labels = label_titles(titles, d / "title_labels.json", None if args.no_llm else llm_labeler)
    s = analyze(data, labels)
    write_json(d / "stats.json", s)
    (d / "tables.md").write_text(to_tables(s), encoding="utf-8")
    print(f"[stage08] 글 {len(built['recs'])}개, 그룹 {s['counts']} → {d / 'stats.json'}, {d / 'tables.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
