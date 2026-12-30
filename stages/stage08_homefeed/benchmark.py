# -*- coding: utf-8 -*-
"""벤치마크 블로그 분석 — 홈판에 잘 뜨는 '블로그'는 어떤 블로그인가.

analyze.py가 글 단위로 비교했다면, 여기서는 블로그 단위로 본다.
- 블로그 프로필: 피드메이커(네이버 홈피드 창작자 프로그램) 참여, 네이버 메이트·이달의 블로그·추천 블로그 표시,
  이웃 수 구간, 발행 빈도, 카테고리 집중도, 발행 시각
- 추천 경로(retriever)별: 피드메이커 글 비율, 블로그 규모 → 피드메이커가 아닌 블로그가 들어갈 수 있는 경로
- 같은 블로그 안 비교: 홈판에 뜬 글 vs 같은 블로그의 다른 최근 글(블로그 규모 차이를 지운 비교)
- 벤치마크 블로그 카드: 홈판에 가장 자주 뜬 연예·스타 블로그의 글 모양 요약

사용: python stages/stage08_homefeed/benchmark.py [--data-dir data/homefeed]  (analyze.py를 먼저 실행해 title_labels.json을 만든다)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common.jsonl import write_json  # noqa: E402
from stages.stage08_homefeed import analyze as an  # noqa: E402

FEEDMAKER_RE = re.compile(r"피드\s*메이커")
SIZE_BUCKETS = [(0, 1000, "1천 미만"), (1000, 3000, "1천~3천"), (3000, 10000, "3천~1만"), (10000, 10 ** 12, "1만 이상")]
ROUTE_KO = {"promotion_boost": "피드메이커 노출", "category_best_global": "주제 베스트", "demo_pop": "인기(연령·성별)",
            "shortents": "이슈 토픽", "rising_content": "뜨는 글", "alpharec": "관심사 추천", "following": "이웃 새 글",
            "my_place": "내 장소", "after_search": "검색 뒤 추천", "hstu": "관심사 추천(hstu)", "persona": "관심사(persona)",
            "persona_trend": "관심사 트렌드", "elsa": "elsa"}


def is_feedmaker(category: str | None) -> bool:
    return bool(FEEDMAKER_RE.search(category or ""))


def size_bucket(subs: int | None) -> str:
    s = subs or 0
    return next(label for lo, hi, label in SIZE_BUCKETS if lo <= s < hi)


def blog_profile(j: dict[str, Any]) -> dict[str, Any]:
    """블로그 정보 + 최근 글 30개 목록 → 블로그 하나의 프로필."""
    info = j.get("info") or {}
    posts = j.get("posts") or []
    dates = sorted(d for d in (an.parse_iso(p.get("added_at")) for p in posts) if d)
    per_day = None
    if len(dates) >= 2:
        span_days = max((dates[-1] - dates[0]).total_seconds() / 86400, 1.0)
        per_day = round(len(dates) / span_days, 2)
    cats = Counter((p.get("category") or "").replace("\xa0", " ") for p in posts)
    top_cat_share = an.pct(cats.most_common(1)[0][1], len(posts)) if posts else None
    likes = [p["like"] for p in posts if p.get("like") is not None]
    return {
        "subscribers": info.get("subscriberCount"), "day_visitors": info.get("dayVisitorCount"),
        "total_visitors": info.get("totalVisitorCount"), "size": size_bucket(info.get("subscriberCount")),
        "mate": bool(info.get("isNaverMateBlog")), "mate_topic": (info.get("mateInfo") or {}).get("topic"),
        "suggestion": bool(info.get("suggestionBlog")), "year_blog": bool(info.get("isYearOfBlog")),
        "power": bool(info.get("powerBlog")), "official": bool(info.get("officialBlog")),
        "feedmaker": any(is_feedmaker(c) for c in cats), "feedmaker_post_share": an.pct(sum(v for c, v in cats.items() if is_feedmaker(c)), len(posts)) if posts else None,
        "per_day": per_day, "top_category_share": top_cat_share, "recent_like_median": an.med(likes),
        "hours": [d.hour for d in dates],
    }


def post_category(blogs: dict[str, Any], blog_id: str, log_no: int) -> str | None:
    for p in (blogs.get(blog_id) or {}).get("posts") or []:
        if p.get("log_no") and int(p["log_no"]) == int(log_no):
            return p.get("category") or ""
    return None


def group_profiles(groups: dict[str, list], blogs: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for g, rs in groups.items():
        ids = sorted({r["blog_id"] for r in rs if r["blog_id"] in blogs})
        ps = [blog_profile(blogs[i]) for i in ids]
        n = len(ps)
        if not n:
            out[g] = {"blogs": 0}
            continue
        cats = [post_category(blogs, r["blog_id"], r["log_no"]) for r in rs]
        known = [c for c in cats if c is not None]
        out[g] = {
            "blogs": n,
            "feedmaker_blog": an.pct(sum(p["feedmaker"] for p in ps), n),
            "feedmaker_post": an.pct(sum(is_feedmaker(c) for c in known), len(known)), "feedmaker_post_known": len(known),
            "mate": an.pct(sum(p["mate"] for p in ps), n),
            "mate_topics": dict(Counter(p["mate_topic"] for p in ps if p["mate_topic"]).most_common(5)),
            "suggestion": an.pct(sum(p["suggestion"] for p in ps), n),
            "year_blog": an.pct(sum(p["year_blog"] for p in ps), n),
            "power_or_official": an.pct(sum(p["power"] or p["official"] for p in ps), n),
            "size": {label: an.pct(sum(p["size"] == label for p in ps), n) for _, _, label in SIZE_BUCKETS},
            "subscribers_median": an.med(p["subscribers"] for p in ps if p["subscribers"] is not None),
            "total_visitors_median": an.med(p["total_visitors"] for p in ps if p["total_visitors"] is not None),
            "per_day_median": an.med(p["per_day"] for p in ps if p["per_day"] is not None),
            "per_day_1plus": an.pct(sum((p["per_day"] or 0) >= 1 for p in ps), n),
            "top_category_share_median": an.med(p["top_category_share"] for p in ps if p["top_category_share"] is not None),
        }
    return out


def route_stats(rs: list[dict[str, Any]], blogs: dict[str, Any]) -> dict[str, Any]:
    """추천 경로별: 글 수, 피드메이커 글 비율, 블로그 이웃 수 중앙값, 1천 미만 블로그 비율."""
    by: dict[str, list] = defaultdict(list)
    for r in rs:
        for route in (r.get("hf") or {}).get("retrievers") or {}:
            by[route].append(r)
    out = {}
    for route, xs in sorted(by.items(), key=lambda kv: -len(kv[1])):
        cats = [post_category(blogs, r["blog_id"], r["log_no"]) for r in xs]
        known = [c for c in cats if c is not None]
        subs = [(r.get("blog") or {}).get("subscribers") for r in xs]
        out[route] = {"name": ROUTE_KO.get(route, route), "posts": len(xs),
                      "feedmaker_post": an.pct(sum(is_feedmaker(c) for c in known), len(known)) if known else None,
                      "feedmaker_known": len(known),
                      "subscribers_median": an.med(s for s in subs if s is not None),
                      "small_blog": an.pct(sum((s or 0) < 1000 for s in subs), len(subs))}
    return out


TITLE_FEATURES = {
    "길이": lambda t: len(t),
    "숫자": lambda t: bool(re.search(r"\d", t)),
    "말줄임(..)": lambda t: ".." in t or "…" in t,
    "물음표": lambda t: "?" in t,
    "따옴표": lambda t: bool(re.search(r"[\"'“”‘’]", t)),
}


def title_feats(titles: list[str]) -> dict[str, Any]:
    if not titles:
        return {"n": 0}
    out: dict[str, Any] = {"n": len(titles), "길이": an.med(len(t) for t in titles)}
    for k, f in TITLE_FEATURES.items():
        if k != "길이":
            out[k] = an.pct(sum(bool(f(t)) for t in titles), len(titles))
    for k, f in an.HOOKS.items():
        out["후킹:" + k] = an.pct(sum(bool(f(t)) for t in titles), len(titles))
    return out


def same_blog_compare(rs: list[dict[str, Any]], blogs: dict[str, Any], hf_keys: set) -> dict[str, Any]:
    """홈판에 뜬 글 vs 같은 블로그의 다른 최근 글(홈판에서 한 번도 못 본 글). 블로그 규모가 같은 비교."""
    shown_t, other_t, shown_h, other_h, shown_like, other_like = [], [], [], [], [], []
    shown_fm, other_fm = [], []
    blog_ids = {r["blog_id"] for r in rs}
    shown_keys = {(r["blog_id"], r["log_no"]) for r in rs}
    used_blogs = 0
    for b in blog_ids:
        posts = (blogs.get(b) or {}).get("posts") or []
        others = [p for p in posts if p.get("log_no") and (b, int(p["log_no"])) not in hf_keys]
        mine = [p for p in posts if p.get("log_no") and (b, int(p["log_no"])) in shown_keys]
        if not others or not mine:
            continue
        used_blogs += 1
        for p in mine:
            shown_t.append(p["title"]); shown_fm.append(is_feedmaker(p.get("category")))
            d = an.parse_iso(p.get("added_at")); shown_h.append(d.hour if d else None)
            if p.get("like") is not None:
                shown_like.append(p["like"])
        for p in others:
            other_t.append(p["title"]); other_fm.append(is_feedmaker(p.get("category")))
            d = an.parse_iso(p.get("added_at")); other_h.append(d.hour if d else None)
            if p.get("like") is not None:
                other_like.append(p["like"])

    def evening(hs):  # noqa: ANN001
        hs = [h for h in hs if h is not None]
        return an.pct(sum(h >= 18 for h in hs), len(hs))
    return {"blogs": used_blogs,
            "shown": {**title_feats(shown_t), "저녁·밤 발행(18~23시)": evening(shown_h),
                      "피드메이커 카테고리": an.pct(sum(shown_fm), len(shown_fm)), "공감 중앙값": an.med(shown_like)},
            "others": {**title_feats(other_t), "저녁·밤 발행(18~23시)": evening(other_h),
                       "피드메이커 카테고리": an.pct(sum(other_fm), len(other_fm)), "공감 중앙값": an.med(other_like)}}


def blog_cards(groups: dict[str, list], all_recs: dict, blogs: dict[str, Any], gnames=("HF_ENT", "HF_CELEB"),
               top: int = 10) -> list[dict[str, Any]]:
    """홈판 노출 횟수가 많은 블로그의 프로필 + 그 블로그 글(본문을 받은 것 전부)의 모양 요약."""
    exp: Counter = Counter()
    gof: dict[str, str] = {}
    for g in gnames:
        for r in groups[g]:
            exp[r["blog_id"]] += (r.get("hf") or {}).get("exposures", 0)
            gof.setdefault(r["blog_id"], g)
    by_blog: dict[str, list] = defaultdict(list)
    for r in all_recs.values():
        by_blog[r["blog_id"]].append(r)
    out = []
    for b, e in exp.most_common(top):
        prof = blog_profile(blogs.get(b) or {})
        rs = by_blog[b]
        bs = an.body_stats(rs)
        heads = Counter(h["element"].split(":")[0] for r in rs for h in r.get("headings") or [])
        routes = Counter()
        for r in rs:
            routes.update((r.get("hf") or {}).get("retrievers") or {})
        out.append({"blog_id": b, "group": gof[b], "exposures": e, "posts_seen": len(rs),
                    "subscribers": prof["subscribers"], "per_day": prof["per_day"], "feedmaker": prof["feedmaker"],
                    "mate": prof["mate"], "routes": dict(routes.most_common(3)),
                    "chars": bs.get("chars_median"), "images": bs.get("images_median"),
                    "tags": an.med(len(r.get("tags") or []) for r in rs),
                    "heading_element": heads.most_common(1)[0][0] if heads else None,
                    "deco_bold": an.pct(sum(any("bold" in d["kinds"] for d in r.get("decorations") or []) for r in rs), len(rs)),
                    "titles": [r["title"] for r in rs if "hf" in r][:2]})
    return out


def run(data: dict[str, Any], labels: dict[str, Any]) -> dict[str, Any]:
    built = an.build_records(data)
    recs = built["recs"]
    groups = an.assign_groups(recs, labels)
    blogs = data["blogs"]
    hf_keys = set(built["hf"])
    own_profiles = {b: blog_profile(blogs[b]) for b in an.OWN_BLOGS if b in blogs}
    for p in own_profiles.values():
        p.pop("hours", None)
    small = [r for r in groups["HF_ALL"] if ((r.get("blog") or {}).get("subscribers") or 0) < 1000]
    small_routes = Counter()
    for r in small:
        small_routes.update(((r.get("hf") or {}).get("retrievers") or {}).keys())
    non_fm_ent = [r for g in ("HF_ENT", "HF_CELEB") for r in groups[g]
                  if post_category(blogs, r["blog_id"], r["log_no"]) is not None
                  and not is_feedmaker(post_category(blogs, r["blog_id"], r["log_no"]))]
    return {
        "profiles": group_profiles(groups, blogs),
        "own": own_profiles,
        "routes_all": route_stats(groups["HF_ALL"], blogs),
        "routes_ent": route_stats(groups["HF_ENT"] + groups["HF_CELEB"], blogs),
        "small_blogs": {"posts": len(small), "routes": {ROUTE_KO.get(k, k): an.pct(v, len(small)) for k, v in small_routes.most_common()}},
        "non_feedmaker_ent": {"posts": len(non_fm_ent),
                              "routes": dict(Counter(k for r in non_fm_ent for k in (r.get("hf") or {}).get("retrievers") or {}).most_common()),
                              "subscribers_median": an.med((r.get("blog") or {}).get("subscribers") for r in non_fm_ent
                                                           if (r.get("blog") or {}).get("subscribers") is not None),
                              "examples": [(r["title"], (r.get("blog") or {}).get("subscribers")) for r in non_fm_ent[:12]]},
        "same_blog": {g: same_blog_compare(groups[g], blogs, hf_keys) for g in ("HF_ENT", "HF_CELEB")},
        "cards": blog_cards(groups, recs, blogs),
    }


def to_markdown(s: dict[str, Any]) -> str:
    G = [g for g in an.GROUPS if s["profiles"].get(g, {}).get("blogs")]
    lines = ["## 블로그 프로필", ""]
    head = ["항목"] + [f"{an.GROUP_KO[g]} (블로그 {s['profiles'][g]['blogs']})" for g in G]
    rows = []
    def row(label, f):  # noqa: ANN001
        vals = []
        for g in G:
            try:
                vals.append(f(s["profiles"][g]))
            except (KeyError, TypeError):
                vals.append(None)
        rows.append([label] + vals)
    row("피드메이커 블로그(%)", lambda p: p["feedmaker_blog"])
    row("그 글이 피드메이커 카테고리(%)", lambda p: p["feedmaker_post"])
    row("네이버 메이트(%)", lambda p: p["mate"])
    row("추천 블로그 표시(%)", lambda p: p["suggestion"])
    row("이달의 블로그(%)", lambda p: p["year_blog"])
    row("파워·공식(%)", lambda p: p["power_or_official"])
    for _, _, label in SIZE_BUCKETS:
        row(f"이웃 {label}(%)", lambda p, l=label: p["size"][l])
    row("이웃 수 중앙값", lambda p: p["subscribers_median"])
    row("누적 방문자 중앙값", lambda p: p["total_visitors_median"])
    row("하루 발행 글 수 중앙값", lambda p: p["per_day_median"])
    row("하루 1개 이상 발행(%)", lambda p: p["per_day_1plus"])
    row("가장 많은 카테고리 비율 중앙값(%)", lambda p: p["top_category_share_median"])
    lines.append(an.table(rows, head))
    for key, title in (("routes_all", "추천 경로별 — 홈판 블로그 글 전체"), ("routes_ent", "추천 경로별 — 홈판 연예·스타 글")):
        lines += ["", f"## {title}", ""]
        lines.append(an.table([[v["name"], k, v["posts"], v["feedmaker_post"], v["feedmaker_known"], v["subscribers_median"], v["small_blog"]]
                               for k, v in s[key].items()],
                              ["경로", "retriever", "글 수", "피드메이커 글(%)", "(카테고리 확인된 글)", "이웃 중앙값", "이웃 1천 미만(%)"]))
    lines += ["", "## 이웃 1천 미만 블로그가 들어온 경로", "", f"글 {s['small_blogs']['posts']}개: " +
              ", ".join(f"{k} {v}%" for k, v in s["small_blogs"]["routes"].items())]
    nf = s["non_feedmaker_ent"]
    lines += ["", "## 피드메이커가 아닌 연예·스타 글", "", f"글 {nf['posts']}개, 이웃 중앙값 {nf['subscribers_median']}, 경로 {nf['routes']}"]
    lines += [f"- {t} (이웃 {n})" for t, n in nf["examples"]]
    for g, c in s["same_blog"].items():
        lines += ["", f"## 같은 블로그 안 비교 — {an.GROUP_KO[g]} (블로그 {c['blogs']})", ""]
        keys = [k for k in c["shown"] if k != "n"]
        lines.append(an.table([[k, c["shown"].get(k), c["others"].get(k)] for k in keys],
                              ["항목", f"홈판에 뜬 글 (n={c['shown'].get('n')})", f"같은 블로그 다른 글 (n={c['others'].get('n')})"]))
    lines += ["", "## 벤치마크 블로그 (홈판 연예·스타 노출 상위)", ""]
    lines.append(an.table([[c["blog_id"], an.GROUP_KO[c["group"]], c["exposures"], c["subscribers"], c["per_day"],
                            "O" if c["feedmaker"] else "", "O" if c["mate"] else "",
                            ", ".join(ROUTE_KO.get(k, k) for k in c["routes"]), c["chars"], c["images"], c["tags"],
                            c["heading_element"], c["deco_bold"]] for c in s["cards"]],
                          ["블로그", "묶음", "노출 횟수", "이웃", "하루 글", "피드메이커", "메이트", "주 경로", "글자 수", "사진", "태그",
                           "소제목 요소", "굵게 쓴 글(%)"]))
    lines += ["", "## 내 블로그", ""]
    lines += [f"- {b}: 이웃 {p['subscribers']}, 하루 방문 {p['day_visitors']}, 하루 글 {p['per_day']}, 피드메이커 {p['feedmaker']}, 메이트 {p['mate']}"
              for b, p in s["own"].items()]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="홈판 벤치마크 블로그 분석")
    ap.add_argument("--data-dir", default=str(ROOT / "data" / "homefeed"))
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    d = Path(args.data_dir)
    labels_path = d / "title_labels.json"
    labels = json.loads(labels_path.read_text(encoding="utf-8")) if labels_path.is_file() else {}
    s = run(an.load(d), labels)
    write_json(d / "benchmark.json", s)
    (d / "benchmark.md").write_text(to_markdown(s), encoding="utf-8")
    print(f"[stage08] 벤치마크 블로그 {len(s['cards'])}곳 → {d / 'benchmark.json'}, {d / 'benchmark.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
