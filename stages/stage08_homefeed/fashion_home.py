# -*- coding: utf-8 -*-
"""Stage 8 — A 홈판 연예인 패션 글 분석 (2026-12-31).

입력: collect.py --data-dir data/homefeed_1231 로 하루 동안 모은 홈피드 카드·글 HTML·블로그 정보.
  1) 홈판에 뜬 블로그 글 중 연예인 패션 글(제목에 연예인 + 패션 낱말 또는 글 주제 패션·미용)을 고른다
  2) 같은 블로그의 최근 2주 패션 글 중 홈판에 안 뜬 글을 비교군으로 받는다 (블로그마다 최대 3개)
  3) 공통 지표(fashion_report.post_metrics) + 홈판 전용 지표(경로·노출까지 걸린 시간·노출 기간)

    python -X utf8 stages/stage08_homefeed/fashion_home.py fetch    # 비교군 HTML 받기
    python -X utf8 stages/stage08_homefeed/fashion_report.py home   # 보고서 표
"""
from __future__ import annotations

import gzip
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.jsonl import write_json  # noqa: E402
from stages.stage08_homefeed import fashion_analyze as FA  # noqa: E402
from stages.stage08_homefeed.benchmark import is_feedmaker  # noqa: E402
from stages.stage08_homefeed.fashion_analyze import compare, dist, md_table, med, mean, pct, share  # noqa: E402
from stages.stage08_homefeed.fashion_blogs import is_fashion_post  # noqa: E402
from stages.stage08_homefeed.fashion_search import MOBILE_UA, http_client  # noqa: E402

HDATA = ROOT / "data" / "homefeed_1231"
PREV = ROOT / "data" / "homefeed"
ROUTE_KO = {"category_best_global": "주제 베스트", "promotion_boost": "신규 창작자 노출", "demo_pop": "연령·성별 인기",
            "shortents": "이슈 토픽", "rising_content": "뜨는 글", "elsa": "관심사 추천"}


def load_cards(data: Path) -> list[dict[str, Any]]:
    rows = []
    for f in sorted((data / "rounds").glob("*/cards.jsonl")):
        for x in f.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(x))
            except ValueError:
                pass  # 쓰는 중인 회차의 끊긴 줄
    return rows


def blog_json(blog_id: str) -> dict[str, Any] | None:
    fs = sorted((HDATA / "blogs").glob(f"{blog_id}_*.json"))
    return json.loads(fs[-1].read_text(encoding="utf-8")) if fs else None


def exposures() -> dict[tuple[str, int], dict[str, Any]]:
    """홈판에 뜬 블로그 글별: 처음·마지막 본 시각, 본 회차·세션 수, 경로, 카드 썸네일 비율."""
    out: dict[tuple[str, int], dict[str, Any]] = {}
    for c in load_cards(HDATA):
        if c.get("service") != "BLOG" or not c.get("blog_id") or not c.get("log_no"):
            continue
        k = (c["blog_id"], int(c["log_no"]))
        e = out.setdefault(k, {"blog_id": k[0], "log_no": k[1], "title": c.get("title"), "first": c["collected_at"],
                               "last": c["collected_at"], "rounds": set(), "sessions": 0, "routes": Counter(),
                               "influencer": False, "created_at": c.get("created_at"), "crop": c.get("crop_ratios"),
                               "image_count": c.get("image_count"), "positions": []})
        e["first"], e["last"] = min(e["first"], c["collected_at"]), max(e["last"], c["collected_at"])
        e["rounds"].add(c["snapshot_id"].split("_")[0])
        e["sessions"] += 1
        e["routes"][c.get("retriever")] += 1
        e["influencer"] |= c.get("kind") == "influencer_post"
        e["positions"].append(c.get("pos"))
    # 어제(12/30) 수집에서도 봤는지
    prev = set()
    for c in load_cards(PREV):
        if c.get("blog_id") and c.get("log_no"):
            prev.add((c["blog_id"], int(c["log_no"])))
    for k, e in out.items():
        e["rounds"] = sorted(e["rounds"])
        e["seen_yesterday"] = k in prev
    return out


def star_fashion(exps: dict[tuple[str, int], dict[str, Any]]) -> list[dict[str, Any]]:
    tags = FA.tag_titles([e["title"] for e in exps.values() if e["title"]], HDATA / "llm_titles")
    out = []
    for e in exps.values():
        t = tags.get(e["title"] or "")
        html = HDATA / "html" / f"{e['blog_id']}_{e['log_no']}.html.gz"
        directory = ""
        if html.exists():
            page = FA.read_html(html)
            import re
            m = re.search(r'directoryName\s*=\s*["\']([^"\']*)', page)
            directory = __import__("urllib.parse").parse.unquote(m.group(1)) if m else ""
        if t and t["person"] and (is_fashion_post(e["title"] or "") or directory == "패션·미용"):
            e["t"] = t
            out.append(e)
    return out


def kind_of(blog_id: str, influencer: bool) -> tuple[str, list[str]]:
    bj = blog_json(blog_id) or {}
    flags = []
    if any(is_feedmaker(p.get("category")) for p in bj.get("posts") or []):
        flags.append("feedmaker")
    if (bj.get("info") or {}).get("isNaverMateBlog"):
        flags.append("mate")
    if influencer:
        flags.append("influencer")
    for k in ("feedmaker", "mate", "influencer"):
        if k in flags:
            return k, flags
    return "general", flags


def control_posts(sf: list[dict[str, Any]], exps: dict) -> list[dict[str, Any]]:
    """같은 블로그의 최근 2주 패션 글 중 오늘·어제 홈판에서 못 본 글 (블로그마다 최대 3개)."""
    seen = set(exps)
    since = (datetime(2026, 12, 31) - timedelta(days=14)).isoformat()
    prev = {(c["blog_id"], int(c["log_no"])) for c in load_cards(PREV) if c.get("blog_id") and c.get("log_no")}
    out = []
    for b in sorted({e["blog_id"] for e in sf}):
        bj = blog_json(b) or {}
        n = 0
        for p in bj.get("posts") or []:
            k = (b, int(p["log_no"])) if p.get("log_no") else None
            if not k or k in seen or k in prev or (p.get("added_at") or "") < since:
                continue
            if not is_fashion_post(p.get("title") or "", p.get("category") or ""):
                continue
            out.append({"blog_id": b, "log_no": k[1], "title": p.get("title"), "like": p.get("like"),
                        "comment": p.get("comment"), "added_at": p.get("added_at"), "shown": False})
            n += 1
            if n >= 3:
                break
    return out


def step_fetch() -> None:
    exps = exposures()
    sf = star_fashion(exps)
    ctrl = control_posts(sf, exps)
    print(f"[home] 홈판 블로그 글 {len(exps)}개, 연예인 패션 {len(sf)}개({len({e['blog_id'] for e in sf})}곳), 비교군 {len(ctrl)}개")
    http = http_client(MOBILE_UA)
    try:
        for p in ctrl:
            path = HDATA / "html" / f"{p['blog_id']}_{p['log_no']}.html.gz"
            if path.exists():
                continue
            r = http.get_text(f"https://m.blog.naver.com/{p['blog_id']}/{p['log_no']}", headers={"Referer": "https://m.naver.com/"})
            if r.ok and "se-main-container" in r.text:
                with gzip.open(path, "wt", encoding="utf-8") as f:
                    f.write(r.text)
    finally:
        http.close()


def report_home() -> str:
    from stages.stage08_homefeed.fashion_report import KIND_KO, KINDS, blog_section, blog_stats, enrich, hour_band, post_metrics
    exps = exposures()
    sf = star_fashion(exps)
    ctrl = control_posts(sf, exps)
    for e in sf:
        e["shown"] = True
        bj = blog_json(e["blog_id"]) or {}
        p = next((x for x in bj.get("posts") or [] if str(x.get("log_no")) == str(e["log_no"])), {})
        e["like"], e["comment"] = p.get("like"), p.get("comment")
        e["added_at"] = p.get("added_at") or e.get("created_at")
        e["recheck"] = True
    rows_in = [dict(e) for e in sf] + ctrl
    E = FA_enrich = enrich(rows_in, HDATA / "html", HDATA, opinion_n=10 ** 6)
    rows = E["rows"]
    kinds = {}
    for r in rows:
        if r["blog_id"] not in kinds:
            inf = any(e["influencer"] for e in sf if e["blog_id"] == r["blog_id"])
            kinds[r["blog_id"]] = kind_of(r["blog_id"], inf)
        r["kind"] = kinds[r["blog_id"]][0]
    shown = [r for r in rows if r["shown"]]
    hidden = [r for r in rows if not r["shown"]]
    M = post_metrics()

    # 블로그
    blogs = []
    for b, (k, flags) in kinds.items():
        bj = blog_json(b) or {}
        info = bj.get("info") or {}
        blogs.append({"blog_id": b, "kind": k, "flags": flags, "subscribers": info.get("subscriberCount"),
                      "day_visitors": info.get("dayVisitorCount"), "directory": info.get("blogDirectoryName")})
    bjs = {b["blog_id"]: blog_json(b["blog_id"]) or {"posts": []} for b in blogs}
    bst = blog_stats(blogs, bjs)

    # 홈판 전용
    def hours(a, b):
        try:
            return round((datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 3600, 1)
        except Exception:
            return None
    for r in shown:
        r["delay_h"] = hours(r.get("added_at") or "", r["first"])
        r["span_h"] = hours(r["first"], r["last"])
    hf = [("글 수", len),
          ("발행→처음 본 시각(시간) 중앙값", lambda rs: med(r["delay_h"] for r in rs)),
          ("발행→처음 본 시각 하위 25%~상위 25%", lambda rs: f"{FA.q([r['delay_h'] for r in rs], .25)}~{FA.q([r['delay_h'] for r in rs], .75)}"),
          ("오늘 떠 있던 시간(처음~마지막, 시간) 중앙값", lambda rs: med(r["span_h"] for r in rs)),
          ("본 회차 수 중앙값", lambda rs: med(len(r["rounds"]) for r in rs)),
          ("어제(12/30)에도 떴던 글(%)", lambda rs: share(rs, lambda r: r["seen_yesterday"])),
          ("추천 경로", lambda rs: dist([{"x": ROUTE_KO.get(k, k)} for r in rs for k, v in r["routes"].items() for _ in range(v)], lambda x: x["x"], 6)),
          ("홈 카드 사진 비율", lambda rs: dist(rs, lambda r: str(r.get("crop"))[:20] if r.get("crop") else None, 4)),
          ("발행 시간대", lambda rs: dist(rs, lambda r: hour_band(datetime.fromisoformat(r["added_at"]).hour) if r.get("added_at") else None, 5)),
          ]
    home_t = compare({"전체": shown, **{KIND_KO[k]: [r for r in shown if r["kind"] == k] for k in KINDS}}, hf[1:])

    # 같은 착장 경쟁: 홈판 글의 outfit_key와 같은 키의 검색 결과·홈판 글
    out_groups = defaultdict(list)
    for r in rows:
        if r.get("t"):
            out_groups[r["t"]["outfit_key"]].append(r)
    comp = [(k, rs) for k, rs in out_groups.items() if any(x["shown"] for x in rs) and any(not x["shown"] for x in rs)]

    summary = {"home_blog_posts": len(exps), "star_fashion_posts": len(shown), "star_fashion_blogs": len({r['blog_id'] for r in shown}),
               "control_posts": len(hidden), "kinds": dict(Counter(kinds[b][0] for b in {r['blog_id'] for r in shown})),
               "rounds": len({x for e in exps.values() for x in e["rounds"]}), "info": E["info"],
               "same_outfit_pairs": len(comp)}
    write_json(HDATA / "summary.json", summary)
    write_json(HDATA / "rows.json", rows)
    gen_s = [r for r in shown if r["kind"] == "general"]
    md = [f"# A 홈판 — 표 초안 ({datetime.now().strftime('%Y-%m-%d %H:%M')})", "", "```", json.dumps(summary, ensure_ascii=False, indent=1), "```",
          "", "## 1. 블로그 (종류별)", blog_section(blogs, bst),
          "", "## 2. 홈판 노출 방식", home_t,
          "", "## 3. 홈판에 뜬 글 vs 같은 블로그의 안 뜬 글", compare({"홈판에 뜬 글": shown, "같은 블로그 안 뜬 글": hidden}, M),
          "", "## 4. 홈판에 뜬 글 — 종류별", compare({KIND_KO[k]: [r for r in shown if r["kind"] == k] for k in KINDS}, M),
          "", "## 5. 일반 블로그 — 뜬 글 vs 안 뜬 글", compare({"일반 뜬 글": gen_s, "일반 안 뜬 글": [r for r in hidden if r["kind"] == "general"]}, M),
          "", "## 6. 같은 착장 — 뜬 글 vs 안 뜬 글 (같은 블로그 안 비교 포함)",
          compare({"뜬 글": [x for _, rs in comp for x in rs if x["shown"]], "안 뜬 글": [x for _, rs in comp for x in rs if not x["shown"]]}, M[:15])]
    text = "\n".join(md)
    (HDATA / "report.md").write_text(text, encoding="utf-8")
    return text


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["fetch"]:
        step_fetch()
