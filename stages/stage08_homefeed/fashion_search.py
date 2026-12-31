# -*- coding: utf-8 -*-
"""Stage 8 — 연예인 패션 '검색형' 분석용 수집 (2026-12-31).

순서 (단계마다 data/fashion_search/ 아래에 결과를 남기고, 다시 돌리면 받은 것은 건너뛴다):
  names    최근 2주 패션 글 제목 → Haiku로 연예인 이름 뽑기 → 많이 나온 순 names.json
  search   (이름 × 패션 낱말) + 행사 키워드로 네이버 블로그 검색 1쪽(30개) → results.jsonl
  blogs    검색에 걸린 블로그(지난번 948곳 제외) 정보 + 최근 30글 → blogs/{id}.json
  select   블로그 종류 4가지(피드메이커·메이트·인플루언서·일반)로 나눠 각 250곳까지 고르기 → selected.json
  posts    블로그마다 글 1~3개 고르기(검색에 걸린 글 + 반응이 월등한 글) → 글 HTML html/{id}_{no}.html.gz

    python -X utf8 stages/stage08_homefeed/fashion_search.py names
    python -X utf8 stages/stage08_homefeed/fashion_search.py search
    ...

원칙: 공개 페이지만, 같은 호스트 요청 간격 2초 안팎, 본문 원문은 보고서에 옮기지 않는다, 사진 파일은 받지 않는다
(썸네일 판정용 작은 썸네일만 thumbs.py가 따로 받는다).
"""
from __future__ import annotations

import argparse
import gzip
import html as H
import json
import re
import statistics
import sys
import urllib.parse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.http_client import HttpClient  # noqa: E402
from common.jsonl import write_json  # noqa: E402
from stages.stage08_homefeed import feed  # noqa: E402
from stages.stage08_homefeed.benchmark import is_feedmaker  # noqa: E402
from stages.stage08_homefeed.fashion_blogs import is_fashion_post, is_vendor  # noqa: E402

DATA = ROOT / "data" / "fashion_search"
PREV_CANDIDATES = ROOT / "data" / "fashion_blogs" / "2026-12-30" / "candidates.json"
TODAY = datetime(2026, 12, 31, tzinfo=feed.KST)
RECENT_DAYS = 14
QUOTA = 250
DESK_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
           "Chrome/131.0 Safari/537.36")
MOBILE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
SEARCH_URL = "https://search.naver.com/search.naver?ssc=tab.blog.all&sm=tab_jum&query={q}"
SUFFIXES = ["패션", "착용", "코트", "가방"]
EVENT_QUERIES = [
    "연기대상 드레스", "가요대제전 의상", "가요대전 무대의상", "연예대상 드레스", "시상식 드레스 브랜드",
    "공항패션", "아이돌 공항패션", "연예인 사복", "아이돌 사복", "배우 사복 패션", "연예인 착용 가방",
    "연예인 착용 코트", "연예인 패딩", "드라마 의상 정보", "드라마 협찬 옷", "예능 착용 옷",
    "나혼자산다 착용", "연예인 머플러", "연예인 신발", "연예인 니트", "셀럽 패션", "스타 패션",
    "연예인 시계", "연예인 귀걸이", "연예인 안경", "연예인 모자", "연예인 목걸이", "연예인 출국 패션",
    "연예인 입국 패션", "연예인 겨울 코디", "연예인 연말 파티 룩", "아이돌 무대의상 브랜드",
]


# LLM이 뽑았지만 이름이 아니거나(프로그램·낱말) 다른 낱말 속 글자라 검색어로 쓸모없는 것
NOISE_NAMES = {"웨이", "원이", "나는솔로", "옥순", "영숙", "현숙", "하늘", "리브", "루이", "마틴", "이서", "주은",
               "소연", "유정", "지연", "리아", "민희", "엄지", "유리", "지우", "레이", "나영", "메이", "있지", "수영"}


def kst_iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def http_client(ua: str) -> HttpClient:
    return HttpClient(timeout=20, host_min_interval={"search.naver.com": 2.0, "m.blog.naver.com": 1.5},
                      jitter=0.8, user_agent=ua)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


# ------------------------------------------------------------------ names
NAMES_SYS = ("너는 네이버 블로그 패션 글 제목에서 연예인 이름을 뽑는다. 배우·가수·아이돌(그룹 멤버 이름)·방송인·모델·셀럽의 "
             "이름만 적어라. 그룹 이름만 있으면 그룹 이름을 적는다. 프로그램 이름·브랜드·일반 낱말은 빼라. 한 제목에 여럿이면 모두.")
NAMES_SCHEMA = {"type": "object", "properties": {"names": {"type": "array", "items": {"type": "string"}}},
                "required": ["names"]}


def step_names(titles_path: Path, top: int) -> list[str]:
    from common.llm import call_claude
    titles = json.loads(titles_path.read_text(encoding="utf-8"))
    chunks = [titles[i:i + 350] for i in range(0, len(titles), 350)]
    cache = DATA / "llm_names"
    cache.mkdir(parents=True, exist_ok=True)

    def one(i_c: tuple[int, list[str]]) -> list[str]:
        i, c = i_c
        f = cache / f"{i}.json"
        if f.exists():
            return json.loads(f.read_text(encoding="utf-8"))
        for _ in range(2):
            r = call_claude(system=NAMES_SYS, user="\n".join(c), schema=NAMES_SCHEMA, model="claude-haiku-5-5",
                            effort="low", timeout=400)
            if r.ok and isinstance(r.data, dict):
                f.write_text(json.dumps(r.data["names"], ensure_ascii=False), encoding="utf-8")
                return r.data["names"]
        return []

    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(one, enumerate(chunks)))
    # 이름이 제목에 실제로 몇 번 나오는지로 센다(LLM 중복 답 영향을 줄인다)
    cand = {n.strip() for g in got for n in g if 2 <= len(n.strip()) <= 10}
    cnt = Counter({n: sum(1 for t in titles if n in t) for n in cand})
    names = [n for n, c in cnt.most_common() if c >= 3][:top]
    write_json(DATA / "names.json", {"titles": len(titles), "counts": dict(cnt.most_common(top))})
    return names


# ------------------------------------------------------------------ search
ITEM_SPLIT = 'data-template-id="ugcItem"'
HREF_RE = re.compile(r'href="(https://(?:blog|in)\.naver\.com/[^"#?]*)"')
POST_RE = re.compile(r"https://blog\.naver\.com/([A-Za-z0-9_-]+)/(\d{9,})")
IMG_RE = re.compile(r'src="https://search\.pstatic\.net/common/\?src=([^"&]+)[^"]*"')
DATE_RE = re.compile(r">(\d+\s*(?:분|시간|일|주)\s*전|어제|\d{4}\.\d{1,2}\.\d{1,2}\.)<")


def parse_date(s: str | None) -> str | None:
    if not s:
        return None
    s = s.strip()
    m = re.match(r"(\d+)\s*(분|시간|일|주)\s*전", s)
    if m:
        n, u = int(m.group(1)), m.group(2)
        d = {"분": timedelta(minutes=n), "시간": timedelta(hours=n), "일": timedelta(days=n), "주": timedelta(weeks=n)}[u]
        return kst_iso(TODAY - d)[:10]
    if s == "어제":
        return kst_iso(TODAY - timedelta(days=1))[:10]
    m = re.match(r"(\d{4})\.(\d{1,2})\.(\d{1,2})\.", s)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return None


def parse_search(page: str, query: str) -> list[dict[str, Any]]:
    """블로그 탭 1쪽 → 순위별 항목. 인플루언서는 프로필 링크가 in.naver.com."""
    out: list[dict[str, Any]] = []
    for rank, part in enumerate(page.split(ITEM_SPLIT)[1:], start=1):
        part = part[:20000]
        hrefs = HREF_RE.findall(part)
        post = POST_RE.search(part)
        if not post:
            continue
        profile = hrefs[0] if hrefs else ""
        texts = [H.unescape(t).strip() for t in re.findall(r">([^<>]+)<", part)]
        texts = [t for t in texts if t and t not in ("새 창 열림", "Keep에 저장", "Keep에 바로가기", "#")]
        # 제목: 글 링크가 처음 텍스트를 감싸는 <a> 안의 글자들
        title = ""
        m = re.search(r'<a[^>]+href="' + re.escape(post.group(0)) + r'"[^>]*>(.*?)</a>', part, re.S)
        for mm in re.finditer(r'<a[^>]+href="' + re.escape(post.group(0)) + r'"[^>]*>(.*?)</a>', part, re.S):
            txt = H.unescape(re.sub(r"<[^>]+>", "", mm.group(1))).replace("새 창 열림", "").strip()
            if txt:
                title = re.sub(r"\s+", " ", txt)
                break
        date = DATE_RE.search(part)
        thumbs = []
        for src in IMG_RE.findall(part):
            u = urllib.parse.unquote(src)
            if "blogpfthumb" in u or "homebuilder" in u:
                continue
            size = re.search(r"#(\d+)x(\d+)", u)
            thumbs.append({"src": u.split("#")[0], "w": int(size.group(1)) if size else None,
                           "h": int(size.group(2)) if size else None})
        out.append({"query": query, "rank": rank, "blog_id": post.group(1), "log_no": int(post.group(2)),
                    "title": title, "date": parse_date(date.group(1)) if date else None,
                    "influencer": "in.naver.com" in profile,
                    "profile": profile.rsplit("/", 1)[-1] if profile else "",
                    "nick": texts[0] if texts else "", "thumbs": thumbs[:6]})
    return out


EXTRA_SUFFIXES = ["사복", "드레스", "신발"]


def queries(names: list[str], extra_top: int = 80) -> list[str]:
    qs = [f"{n} {s}" for n in names for s in SUFFIXES] + EVENT_QUERIES
    qs += [f"{n} {s}" for n in names[:extra_top] for s in EXTRA_SUFFIXES]
    return list(dict.fromkeys(qs))


def step_search(names_top: int) -> None:
    nj = json.loads((DATA / "names.json").read_text(encoding="utf-8"))
    names = [n for n in nj["counts"] if n not in NOISE_NAMES][:names_top]
    path = DATA / "results.jsonl"
    done = {r["query"] for r in read_jsonl(path)}
    done |= set(read_jsonl(DATA / "empty_queries.jsonl") and [x["query"] for x in read_jsonl(DATA / "empty_queries.jsonl")])
    http = http_client(DESK_UA)
    qs = [q for q in queries(names) if q not in done]
    print(f"[search] 남은 검색 {len(qs)}개", flush=True)
    try:
        for i, q in enumerate(qs, 1):
            r = http.get_text(SEARCH_URL.format(q=urllib.parse.quote(q)), headers={"Referer": "https://www.naver.com/"})
            if not r.ok:
                print(f"[search] 실패 {q}: {r.error}", flush=True)
                continue
            rows = parse_search(r.text, q)
            if rows:
                for x in rows:
                    x["searched_at"] = kst_iso(datetime.now(feed.KST))
                append_jsonl(path, rows)
            else:
                append_jsonl(DATA / "empty_queries.jsonl", [{"query": q}])
            if i % 25 == 0:
                print(f"[search] {i}/{len(qs)}", flush=True)
    finally:
        http.close()


# ------------------------------------------------------------------ blogs
def prev_ids() -> set[str]:
    return {c["id"] for c in json.loads(PREV_CANDIDATES.read_text(encoding="utf-8"))}


def fetch_blog(http: HttpClient, blog_id: str) -> dict[str, Any] | None:
    path = DATA / "blogs" / f"{blog_id}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    hdr = {"Referer": f"https://m.blog.naver.com/{blog_id}"}
    info = http.get_text(f"https://m.blog.naver.com/api/blogs/{blog_id}", headers=hdr)
    posts = http.get_text(f"https://m.blog.naver.com/api/blogs/{blog_id}/post-list?categoryNo=0&itemCount=30&page=1",
                          headers=hdr)
    if not info.ok and not posts.ok:
        return None
    out: dict[str, Any] = {"blog_id": blog_id, "fetched_at": kst_iso(datetime.now(feed.KST)), "info": None, "posts": []}
    try:
        out["info"] = (json.loads(info.text) or {}).get("result") if info.ok else None
    except ValueError:
        pass
    try:
        items = ((json.loads(posts.text) or {}).get("result") or {}).get("items") or [] if posts.ok else []
    except ValueError:
        items = []
    out["posts"] = [{"log_no": it.get("logNo"), "title": it.get("titleWithInspectMessage"),
                     "like": it.get("sympathyCnt"), "comment": it.get("commentCnt"),
                     "added_at": feed.ts_to_iso(it.get("addDate")), "category": it.get("categoryName"),
                     "thumb": (it.get("thumbnailUrl") or ""), "images": it.get("imageCount") or it.get("thumbnailCount")}
                    for it in items]
    write_json(path, out)
    return out


def search_blogs() -> dict[str, dict[str, Any]]:
    """검색에 걸린 블로그별 요약: 가장 좋은 순위, 걸린 횟수, 인플루언서 여부."""
    agg: dict[str, dict[str, Any]] = {}
    for r in read_jsonl(DATA / "results.jsonl") + read_jsonl(DATA / "section.jsonl"):
        a = agg.setdefault(r["blog_id"], {"best_rank": 99, "hits": 0, "influencer": False, "posts": {}})
        a["best_rank"] = min(a["best_rank"], r["rank"])
        a["hits"] += 1
        a["influencer"] |= bool(r["influencer"])
        p = a["posts"].setdefault(str(r["log_no"]), {"best_rank": 99, "queries": [], "date": r["date"], "title": r["title"]})
        p["best_rank"] = min(p["best_rank"], r["rank"])
        p["queries"].append(r["query"])
    return agg


def step_blogs(limit: int) -> None:
    agg = search_blogs()
    skip = prev_ids()
    since = kst_iso(TODAY - timedelta(days=RECENT_DAYS))[:10]
    recent = {b for b, a in agg.items() if any((p["date"] or "") >= since for p in a["posts"].values())}
    ids = [b for b, a in sorted(agg.items(), key=lambda kv: (kv[1]["best_rank"], -kv[1]["hits"]))
           if b not in skip and b in recent and not (DATA / "blogs" / f"{b}.json").exists()]
    print(f"[blogs] 검색 블로그 {len(agg)}곳, 지난번 제외 후 {len(ids)}곳, 이번에 {min(limit, len(ids))}곳", flush=True)
    http = http_client(MOBILE_UA)
    try:
        for i, b in enumerate(ids[:limit], 1):
            fetch_blog(http, b)
            if i % 50 == 0:
                print(f"[blogs] {i}", flush=True)
    finally:
        http.close()


# ------------------------------------------------------------------ select
def blog_kind(info: dict[str, Any] | None, posts: list[dict[str, Any]], influencer: bool) -> tuple[str, list[str]]:
    flags = []
    if any(is_feedmaker(p.get("category")) for p in posts):
        flags.append("feedmaker")
    if info and info.get("isNaverMateBlog"):
        flags.append("mate")
    if influencer:
        flags.append("influencer")
    for k in ("feedmaker", "mate", "influencer"):
        if k in flags:
            return k, flags
    return "general", flags


def per_day(posts: list[dict[str, Any]]) -> float | None:
    ts = sorted(p["added_at"] for p in posts if p.get("added_at"))
    if len(ts) < 2:
        return None
    first = datetime.fromisoformat(ts[0])
    days = max((TODAY + timedelta(hours=15) - first).total_seconds() / 86400, 0.5)
    return round(len(ts) / days, 2)


def step_select() -> dict[str, Any]:
    agg = search_blogs()
    skip = prev_ids()
    rows = []
    for b, a in agg.items():
        if b in skip:
            continue
        f = DATA / "blogs" / f"{b}.json"
        if not f.exists():
            continue
        bj = json.loads(f.read_text(encoding="utf-8"))
        info, posts = bj.get("info") or {}, bj.get("posts") or []
        if not posts or is_vendor(b, info.get("blogName")):
            continue
        fashion = [p for p in posts if is_fashion_post(p.get("title") or "", p.get("category") or "")]
        recent_hit = [lp for lp, p in a["posts"].items() if (p["date"] or "") >= kst_iso(TODAY - timedelta(days=RECENT_DAYS))[:10]]
        kind, flags = blog_kind(info, posts, a["influencer"])
        rows.append({"blog_id": b, "name": info.get("blogName"), "kind": kind, "flags": flags,
                     "subscribers": info.get("subscriberCount"), "day_visitors": info.get("dayVisitorCount"),
                     "directory": info.get("blogDirectoryName"), "per_day": per_day(posts),
                     "fashion_share": round(100 * len(fashion) / len(posts)),
                     "best_rank": a["best_rank"], "hits": a["hits"], "recent_hits": len(recent_hit)})
    # 패션 글이 거의 없는 블로그(우연히 한 번 걸린 곳)와 최근 2주 안에 걸린 글이 없는 곳은 뺀다
    ok = [r for r in rows if r["fashion_share"] >= 20 and r["recent_hits"] >= 1]
    by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in sorted(ok, key=lambda r: (r["best_rank"], -r["hits"])):
        by[r["kind"]].append(r)
    selected = {k: v[:QUOTA] for k, v in by.items()}
    out = {"candidates": len(rows), "eligible": len(ok), "available": {k: len(v) for k, v in by.items()},
           "selected": {k: len(v) for k, v in selected.items()}, "blogs": [r for v in selected.values() for r in v]}
    write_json(DATA / "selected.json", out)
    print(json.dumps({k: out[k] for k in ("candidates", "eligible", "available", "selected")}, ensure_ascii=False))
    return out


# ------------------------------------------------------------------ posts
def pick_posts(blog: dict[str, Any], bj: dict[str, Any], hits: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """검색에 걸린 최근 글(순위 좋은 순) + 같은 블로그 중앙값의 2배 넘는 반응을 받은 최근 패션 글. 최대 3개."""
    since = kst_iso(TODAY - timedelta(days=RECENT_DAYS))
    posts = {str(p["log_no"]): p for p in bj.get("posts") or [] if p.get("log_no")}
    react = [(p.get("like") or 0) + 3 * (p.get("comment") or 0) for p in posts.values()]
    med = statistics.median(react) if react else 0
    picked: dict[str, dict[str, Any]] = {}
    for lp, h in sorted(hits.items(), key=lambda kv: kv[1]["best_rank"]):
        p = posts.get(lp)
        date = (p or {}).get("added_at") or h["date"] or ""
        if date[:10] < since[:10]:
            continue
        picked[lp] = {"log_no": int(lp), "why": "search" if h["best_rank"] < 99 else "section",
                      "search_rank": h["best_rank"] if h["best_rank"] < 99 else None,
                      "queries": h["queries"][:5]}
        if len(picked) >= 2:
            break
    hot = []
    for lp, p in posts.items():
        if lp in picked or (p.get("added_at") or "") < since:
            continue
        if not is_fashion_post(p.get("title") or "", p.get("category") or ""):
            continue
        r = (p.get("like") or 0) + 3 * (p.get("comment") or 0)
        if med and r >= 2 * med and r >= 5:
            hot.append((r, lp))
    for r, lp in sorted(hot, reverse=True):
        if len(picked) >= 3:
            break
        picked[lp] = {"log_no": int(lp), "why": "hot", "search_rank": None, "queries": []}
    for lp, x in picked.items():
        p = posts.get(lp) or {}
        r = (p.get("like") or 0) + 3 * (p.get("comment") or 0)
        x.update({"blog_id": blog["blog_id"], "kind": blog["kind"], "title": p.get("title") or hits.get(lp, {}).get("title"),
                  "added_at": p.get("added_at"), "like": p.get("like"), "comment": p.get("comment"),
                  "reaction": r, "blog_median_reaction": med,
                  "hot": bool(med and r >= 2 * med and r >= 5),
                  "recheck": True, "measured_at": bj.get("fetched_at")})
    return list(picked.values())


def step_posts() -> None:
    sel = json.loads((DATA / "selected.json").read_text(encoding="utf-8"))
    agg = search_blogs()
    all_posts = []
    for b in sel["blogs"]:
        bj = json.loads((DATA / "blogs" / f"{b['blog_id']}.json").read_text(encoding="utf-8"))
        all_posts += pick_posts(b, bj, agg[b["blog_id"]]["posts"])
    write_json(DATA / "posts.json", all_posts)
    print(f"[posts] 고른 글 {len(all_posts)}개", flush=True)
    http = http_client(MOBILE_UA)
    try:
        for i, p in enumerate(all_posts, 1):
            path = DATA / "html" / f"{p['blog_id']}_{p['log_no']}.html.gz"
            if path.exists():
                continue
            r = http.get_text(f"https://m.blog.naver.com/{p['blog_id']}/{p['log_no']}",
                              headers={"Referer": "https://search.naver.com/"})
            if r.ok and ("se-main-container" in r.text or "_post_property" in r.text):
                path.parent.mkdir(parents=True, exist_ok=True)
                with gzip.open(path, "wt", encoding="utf-8") as f:
                    f.write(r.text)
            if i % 100 == 0:
                print(f"[posts] {i}/{len(all_posts)}", flush=True)
    finally:
        http.close()


# ------------------------------------------------------------------ section (메이트·피드메이커 보충)
def step_section(pages: int) -> None:
    """블로그 홈 '패션·미용'(directorySeq=18) 글 목록에서 제목에 연예인 이름이 있는 패션 글만 모은다.
    검색 순위가 없으니 rank=99로 적고, 잘된 글 판정은 반응(같은 블로그 중앙값 2배)으로만 한다."""
    nj = json.loads((DATA / "names.json").read_text(encoding="utf-8"))
    names = [n for n in nj["counts"] if n not in NOISE_NAMES and len(n) >= 2]
    http = HttpClient(timeout=20, host_min_interval={"section.blog.naver.com": 1.5}, jitter=0.5, user_agent=DESK_UA)
    hdr = {"Referer": "https://section.blog.naver.com/ThemePost.naver"}
    rows = []
    try:
        urls = [f"{feed.SECTION_TOP_URL}?directorySeq=18"] + [f"{feed.SECTION_URL}?directorySeq=18&pageNo={p}" for p in range(1, pages + 1)]
        for i, u in enumerate(urls):
            r = http.get_text(u, headers=hdr)
            if not r.ok:
                continue
            got = feed.parse_section_list(r.text, directory_seq=18, collected_at=kst_iso(datetime.now(feed.KST)), page_no=i, top=i == 0)
            if not got and i > 0:
                break
            for g in got:
                t = g.get("title") or ""
                if g.get("blog_id") and g.get("log_no") and any(n in t for n in names) and is_fashion_post(t):
                    rows.append({"query": "section:패션·미용", "rank": 99, "blog_id": g["blog_id"], "log_no": int(g["log_no"]),
                                 "title": t, "date": (g.get("added_at") or g.get("created_at") or "")[:10] or None,
                                 "influencer": False, "profile": "", "nick": "", "thumbs": []})
    finally:
        http.close()
    (DATA / "section.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"[section] 연예인 패션 글 {len(rows)}개, 블로그 {len({r['blog_id'] for r in rows})}곳")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["names", "search", "blogs", "select", "posts", "section"])
    ap.add_argument("--titles", default="")
    ap.add_argument("--top", type=int, default=150)
    ap.add_argument("--limit", type=int, default=4000)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    DATA.mkdir(parents=True, exist_ok=True)
    if a.step == "names":
        print(step_names(Path(a.titles), a.top))
    elif a.step == "search":
        step_search(a.top)
    elif a.step == "blogs":
        step_blogs(a.limit)
    elif a.step == "select":
        step_select()
    elif a.step == "posts":
        step_posts()
    elif a.step == "section":
        step_section(a.limit if a.limit < 1000 else 300)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
