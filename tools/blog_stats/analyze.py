# -*- coding: utf-8 -*-
"""글 쓸 근거 분석 — 홈판·검색으로 들어온 글이 어떤 글이었는지 본다 (tools/blog_stats/STEP.md Step 5).

입력: report.py가 모은 날짜 파일(post_refs = 글별 유입경로·검색어) + 우리 발행 기록(out/<주제>/<날짜>/publish/<계정>.json)
출력: 기간별 {posts, home, search} — 대시보드 홈판·검색 탭과 요약 글에 쓴다.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

CHANNELS = ["홈판", "통합검색", "블로그검색", "블로그 안", "다른 곳"]
SEARCH = ("통합검색", "블로그검색")


def channel(name: str) -> str:
    """네이버 유입경로 이름 → 5갈래. `네이버 메인_*`은 홈판·패션뷰티판 같은 메인 판을 다 홈판으로 본다."""
    n = name or ""
    if n.startswith("네이버 메인"):
        return "홈판"
    if n.startswith("네이버 통합검색"):
        return "통합검색"
    if n.startswith("네이버 블로그검색"):
        return "블로그검색"
    if n.startswith("네이버 블로그_"):
        return "블로그 안"
    return "다른 곳"


def log_no(url: str) -> str:
    return str(url or "").rstrip("/").split("/")[-1]


# ---------- 우리 발행 기록 ----------

def _draft_dirs(root: Path, topic: str, day: str, draft_dir: str | None) -> list[Path]:
    dirs = []
    if draft_dir:
        p = Path(draft_dir)
        dirs.append(p)
        s = p.as_posix()
        if "/.claude/worktrees/" in s:  # 패션은 작업 폴더에서 발행된 적이 있어 운영 폴더 쪽도 본다
            rest = s.split("/.claude/worktrees/", 1)[1].split("/", 1)[1]
            dirs.append(root / rest)
    base = root / "out" / topic / day
    dirs.append(base / "drafts")
    old = base / "drafts_old"
    if old.is_dir():
        dirs.extend(sorted(old.iterdir(), reverse=True))
    return dirs


def _find_draft(dirs: list[Path], name: str | None, title: str | None) -> dict[str, Any] | None:
    for d in dirs:
        files = [d / name] if name else []
        files += sorted(d.glob("*.json")) if d.is_dir() else []
        for f in files:
            try:
                j = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(j, dict) and j.get("title") == title:
                return j
    return None


def hook_type(draft: dict[str, Any] | None, title: str | None) -> str | None:
    for c in (draft or {}).get("title_candidates") or []:
        if isinstance(c, dict) and c.get("text") == title:
            return c.get("type")
    return None


def load_publish_meta(root: Path) -> dict[str, dict[str, Any]]:
    """글번호 → 우리가 쓴 글 정보 (제목 타입·태그·글자 수·사진 수·소제목 수·발행 시각·분위기)."""
    out: dict[str, dict[str, Any]] = {}
    for f in sorted((root / "out").glob("*/*/publish/*.json")):
        topic, day = f.parts[-4], f.parts[-3]
        try:
            log = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for key, e in (log.get("posts") or {}).items():
            if e.get("status") != "published":
                continue
            draft = _find_draft(_draft_dirs(root, topic, day, e.get("draft_dir")), e.get("draft"), e.get("title"))
            at = e.get("at")
            # 글 주소가 기록 안 된 발행 글도 발행 글 목록에는 넣는다 (통계는 못 붙임)
            no = log_no(e["post_url"]) if e.get("post_url") else f"nourl:{f.stem}:{day}:{key}"
            out[no] = {
                "account": f.stem, "topic_dir": topic, "title": e.get("title"), "tags": e.get("tags") or [],
                "url": e.get("post_url"),
                "chars": e.get("chars"), "images": e.get("images"),
                "headings": len(((e.get("check") or {}).get("headings")) or []),
                "at": at, "hour": datetime.fromisoformat(at).hour if at else None,
                "mood": e.get("mood"), "label": e.get("label"), "hook": hook_type(draft, e.get("title")),
            }
    return out


# ---------- 제목 모양 ----------

def title_shape(title: str) -> dict[str, Any]:
    t = title or ""
    return {"len": len(t), "reaction": ".." in t[:25], "question": t.rstrip().endswith("?"),
            "number": bool(re.search(r"\d", t)), "quote": bool(re.search(r"['\"‘’“”]", t))}


# ---------- 글별로 모으기 ----------

def published_posts(accounts: list[dict[str, Any]], days_by_blog: dict[str, list[dict[str, Any]]],
                    start: str, end: str, meta: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """블로그별 발행 글 목록 (Step 8): 고른 기간 끝(어제)까지 발행한 우리 글 + 그 기간의 조회·공감·홈판·검색 조회.
    오늘 발행한 글은 넣지 않는다 (2026-12-31 사용자: 어제 기준으로만)."""
    by_account = {a["name"]: a for a in accounts}
    stat: dict[str, dict[str, int]] = {}
    for a in accounts:
        for d in days_by_blog.get(a["blog_id"], []):
            if not (start <= d["date"] <= end):
                continue
            for p in d.get("posts_cv") or []:
                stat.setdefault(log_no(p["url"]), Counter())["cv"] += p["cv"]
            for p in d.get("posts_like") or []:
                stat.setdefault(log_no(p["url"]), Counter())["like"] += p["like"]
            for no, ref in (d.get("post_refs") or {}).items():
                for r in ref.get("referers") or []:
                    c = channel(r["name"])
                    key = "home" if c == "홈판" else "search" if c in SEARCH else None
                    if key:
                        stat.setdefault(no, Counter())[key] += r["cv"]
    out = []
    for no, m in meta.items():
        a = by_account.get(m["account"])
        if not a or str(m.get("at") or "")[:10] > end:
            continue
        s = stat.get(no) or {}
        out.append({"no": no, "blog": a["label"], "blog_id": a["blog_id"], "topic": a["topic_label"], "title": m.get("title"),
                    "url": m.get("url"), "at": m.get("at"), "hook": m.get("hook"), "tags": m.get("tags") or [],
                    "chars": m.get("chars"), "images": m.get("images"),
                    "cv": int(s.get("cv", 0)), "like": int(s.get("like", 0)), "home": int(s.get("home", 0)), "search": int(s.get("search", 0))})
    return sorted(out, key=lambda x: x.get("at") or "", reverse=True)


def collect_posts(accounts: list[dict[str, Any]], days_by_blog: dict[str, list[dict[str, Any]]],
                  start: str, end: str, meta: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    posts: dict[str, dict[str, Any]] = {}
    for a in accounts:
        for d in days_by_blog.get(a["blog_id"], []):
            if not (start <= d["date"] <= end):
                continue
            titles = {log_no(p["url"]): (p.get("title"), p["url"]) for p in d.get("posts_cv") or []}
            for no, ref in (d.get("post_refs") or {}).items():
                title, url = titles.get(no, (None, None))
                e = posts.setdefault(no, {"no": no, "title": "", "url": url, "blog": a["label"], "topic": a["topic_label"],
                                          "channels": {c: 0 for c in CHANNELS}, "queries": Counter()})
                if title and not e["title"]:
                    e["title"] = title
                for r in ref.get("referers") or []:
                    e["channels"][channel(r["name"])] += r["cv"]
                for q in ref.get("queries") or []:
                    if q.get("query"):
                        e["queries"][q["query"]] += q["cv"]
    out = []
    dropped = {c: 0 for c in CHANNELS}
    for e in posts.values():
        if not e["title"]:  # 지웠거나 비공개로 돌린 글은 뺀다 (2026-12-31 사용자). 몇 회였는지만 따로 센다
            for c, v in e["channels"].items():
                dropped[c] += v
            continue
        m = meta.get(e["no"]) or {}
        e.update({"total": sum(e["channels"].values()), "shape": title_shape(e["title"]), "meta": m or None,
                  "queries": [{"query": q, "cv": c} for q, c in e["queries"].most_common()]})
        out.append(e)
    return sorted(out, key=lambda e: -e["total"]), dropped


# ---------- 홈판 ----------

def _rate(items: list[Any], fn) -> float:
    return round(100 * sum(1 for x in items if fn(x)) / len(items), 1) if items else 0.0


def _avg(vals: list[float | int | None]) -> float | None:
    v = [x for x in vals if isinstance(x, (int, float))]
    return round(sum(v) / len(v), 1) if v else None


def group_profile(posts: list[dict[str, Any]]) -> dict[str, Any]:
    """글 묶음의 평균 모양 — 홈판 글과 나머지를 나란히 놓고 비교한다."""
    ms = [p["meta"] for p in posts if p.get("meta")]
    return {
        "count": len(posts), "with_meta": len(ms),
        "title_len": _avg([p["shape"]["len"] for p in posts]),
        "reaction": _rate(posts, lambda p: p["shape"]["reaction"]),
        "question": _rate(posts, lambda p: p["shape"]["question"]),
        "number": _rate(posts, lambda p: p["shape"]["number"]),
        "chars": _avg([m.get("chars") for m in ms]), "images": _avg([m.get("images") for m in ms]),
        "headings": _avg([m.get("headings") for m in ms]), "tags": _avg([len(m.get("tags") or []) for m in ms]),
        "hooks": Counter(m.get("hook") or "모름" for m in ms).most_common(),
        "moods": Counter(m.get("mood") or "모름" for m in ms).most_common(),
        "hours": Counter(m["hour"] for m in ms if m.get("hour") is not None).most_common(),
        "topics": Counter(p["topic"] for p in posts).most_common(),
    }


def home_section(posts: list[dict[str, Any]], top: int = 30) -> dict[str, Any]:
    home = [p for p in posts if p["channels"]["홈판"] > 0]
    rest = [p for p in posts if p["channels"]["홈판"] == 0 and p["total"] > 0]
    total_home = sum(p["channels"]["홈판"] for p in posts)
    return {"total": total_home, "share": round(100 * total_home / max(1, sum(p["total"] for p in posts)), 1),
            "posts": sorted(home, key=lambda p: -p["channels"]["홈판"])[:top],
            "home": group_profile(home), "rest": group_profile(rest)}


# ---------- 검색 ----------

def _norm(s: str) -> str:
    return re.sub(r"[\s\W_]+", "", (s or "").lower())


def query_match(query: str, title: str, tags: list[str]) -> dict[str, Any]:
    """검색어를 띄어쓰기로 나눠 단어마다 제목·태그에 있었는지 본다."""
    nt, ntags = _norm(title), [_norm(t) for t in tags or []]
    words = []
    for w in (query or "").split():
        nw = _norm(w)
        if not nw:
            continue
        in_title = nw in nt
        in_tags = any(nw in t or (t and t in nw) for t in ntags)
        words.append({"word": w, "title": in_title, "tags": in_tags})
    return {"query": query, "words": words, "n": len(words),
            "all_in_title": bool(words) and all(w["title"] for w in words)}


def search_section(posts: list[dict[str, Any]], top: int = 30) -> dict[str, Any]:
    found = [p for p in posts if sum(p["channels"][c] for c in SEARCH) > 0]
    word_cv, missing_cv, n_words, matched = Counter(), Counter(), Counter(), {"title": 0, "tags": 0, "none": 0, "all": 0}
    all_queries = 0
    kinds = {"title": 0, "tags": 0, "none": 0, "all": 0, "queries": 0, "full": 0}  # 조회수 안 따지고 검색어 종류로 센 것
    for p in found:
        tags = (p.get("meta") or {}).get("tags") or []
        qs = []
        for q in p["queries"]:
            m = query_match(q["query"], p["title"], tags)
            m["cv"] = q["cv"]
            qs.append(m)
            n_words[m["n"]] += q["cv"]
            kinds["queries"] += 1
            kinds["full"] += m["all_in_title"]
            for w in m["words"]:
                kinds["all"] += 1
                kinds["title"] += w["title"]
                kinds["tags"] += w["tags"]
                kinds["none"] += not w["title"] and not w["tags"]
            for w in m["words"]:
                word_cv[w["word"]] += q["cv"]
                matched["all"] += q["cv"]
                if w["title"]:
                    matched["title"] += q["cv"]
                if w["tags"]:
                    matched["tags"] += q["cv"]
                if not w["title"] and not w["tags"]:
                    matched["none"] += q["cv"]
                    missing_cv[w["word"]] += q["cv"]
            all_queries += q["cv"]
        p["query_match"] = qs
    tot = max(1, matched["all"])
    return {
        "total": sum(sum(p["channels"][c] for c in SEARCH) for p in found),
        "posts": sorted(found, key=lambda p: -sum(p["channels"][c] for c in SEARCH))[:top],
        "profile": group_profile(found),
        "word_in_title": round(100 * matched["title"] / tot, 1), "word_in_tags": round(100 * matched["tags"] / tot, 1),
        "word_in_none": round(100 * matched["none"] / tot, 1),
        "query_words": sorted(n_words.items()), "query_cv": all_queries,
        # 검색어 종류 기준 (조회가 몰린 글 하나에 끌려가지 않게)
        "kinds": {"queries": kinds["queries"],
                  "word_in_title": round(100 * kinds["title"] / max(1, kinds["all"]), 1),
                  "word_in_tags": round(100 * kinds["tags"] / max(1, kinds["all"]), 1),
                  "word_in_none": round(100 * kinds["none"] / max(1, kinds["all"]), 1),
                  "full_in_title": round(100 * kinds["full"] / max(1, kinds["queries"]), 1)},
        "top_words": word_cv.most_common(25), "missing_words": missing_cv.most_common(20),
    }


def analyze(accounts: list[dict[str, Any]], days_by_blog: dict[str, list[dict[str, Any]]],
            start: str, end: str, meta: dict[str, dict[str, Any]]) -> dict[str, Any]:
    posts, dropped = collect_posts(accounts, days_by_blog, start, end, meta)

    def part(ps: list[dict[str, Any]]) -> dict[str, Any]:
        ps = [dict(p) for p in ps]  # 검색 묶음이 글에 query_match를 붙이므로 둘이 섞이지 않게 복사
        return {"channels": {c: sum(p["channels"][c] for p in ps) for c in CHANNELS},
                "home": home_section(ps), "search": search_section(ps)}

    # ours: 우리 파이프라인이 발행한 글만 (예전에 손으로 쓴 맛집 글 등이 검색 단어를 흐리지 않게, 2026-12-31)
    return {"dropped": dropped, **part(posts), "ours": part([p for p in posts if p.get("meta")])}
