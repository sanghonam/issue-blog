# -*- coding: utf-8 -*-
"""Stage 8 — 연예인 패션 글 분석 보고서 (2026-12-31).

    python -X utf8 stages/stage08_homefeed/fashion_report.py search   # B 검색형 → data/fashion_search/report.md
    python -X utf8 stages/stage08_homefeed/fashion_report.py home     # A 홈판   → data/homefeed_1231/report.md

보고서 초안(표)은 data/ 아래에 만들고, 읽기 쉬운 정리는 docs/research/에 따로 쓴다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.jsonl import write_json  # noqa: E402
from stages.stage08_homefeed import fashion_analyze as FA  # noqa: E402
from stages.stage08_homefeed.fashion_analyze import compare, dist, md_table, med, mean, pct, q, share  # noqa: E402
from stages.stage08_homefeed.fashion_blogs import is_fashion_post  # noqa: E402
from stages.stage08_homefeed.fashion_search import (DATA as SDATA, RECENT_DAYS, TODAY, blog_kind, per_day,  # noqa: E402
                                                    read_jsonl, search_blogs)

KIND_KO = {"feedmaker": "피드메이커", "mate": "네이버 메이트", "influencer": "인플루언서", "general": "일반 블로그"}
KINDS = ["feedmaker", "mate", "influencer", "general"]
CHAR_BUCKETS = [(0, 500, "~500자"), (500, 1000, "500~1천"), (1000, 1500, "1천~1.5천"), (1500, 2500, "1.5천~2.5천"),
                (2500, 10 ** 9, "2.5천 이상")]
IMG_BUCKETS = [(0, 4, "0~3장"), (4, 8, "4~7장"), (8, 13, "8~12장"), (13, 21, "13~20장"), (21, 10 ** 9, "21장 이상")]


def bucket(v: float | None, buckets: list[tuple[float, float, str]]) -> str | None:
    if v is None:
        return None
    for lo, hi, name in buckets:
        if lo <= v < hi:
            return name
    return None


# ------------------------------------------------------------------ 블로그 단위
def blog_stats(blogs: list[dict[str, Any]], bjs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """하루 발행 수·이웃 수·시간대·카테고리 몰림·쉰 날."""
    out = {}
    for b in blogs:
        bj = bjs[b["blog_id"]]
        posts = [p for p in bj.get("posts") or [] if p.get("added_at")]
        ts = sorted(datetime.fromisoformat(p["added_at"]) for p in posts)
        days = {t.date() for t in ts}
        span = (ts[-1].date() - ts[0].date()).days + 1 if ts else 0
        cats = Counter(p.get("category") for p in posts)
        fashion = sum(1 for p in posts if is_fashion_post(p.get("title") or "", p.get("category") or ""))
        reacts = [(p.get("like") or 0) + 3 * (p.get("comment") or 0) for p in posts]
        out[b["blog_id"]] = {
            "per_day": per_day(posts), "rest_share": pct(span - len(days), span) if span else None,
            "hours": [t.hour for t in ts], "top_cat_share": pct(cats.most_common(1)[0][1], len(posts)) if posts else None,
            "fashion_share": pct(fashion, len(posts)), "reaction_med": med(reacts),
            "like_med": med(p.get("like") or 0 for p in posts), "comment_med": med(p.get("comment") or 0 for p in posts),
        }
    return out


HOUR_BANDS = [(0, 6, "새벽 0~6시"), (6, 12, "오전 6~12시"), (12, 18, "오후 12~18시"), (18, 21, "저녁 18~21시"), (21, 24, "밤 21~24시")]


def hour_band(h: int) -> str:
    return next(n for lo, hi, n in HOUR_BANDS if lo <= h < hi)


def blog_section(blogs: list[dict[str, Any]], bst: dict[str, Any], extra_cols: dict[str, Callable] | None = None) -> str:
    groups = {KIND_KO[k]: [b for b in blogs if b["kind"] == k] for k in KINDS}
    groups["전체"] = blogs

    def f(key):
        return [bst[b["blog_id"]][key] for b in blogs_]

    rows = []
    names = [g for g, v in groups.items() if v]
    metrics: list[tuple[str, Callable[[list[dict[str, Any]]], Any]]] = [
        ("블로그 수", len),
        ("하루 발행 최소", lambda bs: q([bst[b["blog_id"]]["per_day"] for b in bs], 0)),
        ("하루 발행 하위 25%", lambda bs: q([bst[b["blog_id"]]["per_day"] for b in bs], 0.25)),
        ("하루 발행 중앙값", lambda bs: med(bst[b["blog_id"]]["per_day"] for b in bs)),
        ("하루 발행 평균", lambda bs: mean(bst[b["blog_id"]]["per_day"] for b in bs)),
        ("하루 발행 상위 25%", lambda bs: q([bst[b["blog_id"]]["per_day"] for b in bs], 0.75)),
        ("하루 발행 최대", lambda bs: q([bst[b["blog_id"]]["per_day"] for b in bs], 1)),
        ("하루 1개 이상 발행(%)", lambda bs: share(bs, lambda b: (bst[b["blog_id"]]["per_day"] or 0) >= 1)),
        ("하루 3개 이상 발행(%)", lambda bs: share(bs, lambda b: (bst[b["blog_id"]]["per_day"] or 0) >= 3)),
        ("이웃 수 중앙값", lambda bs: med(b.get("subscribers") for b in bs)),
        ("이웃 수 하위 25%~상위 25%", lambda bs: f"{q([b.get('subscribers') for b in bs], .25)}~{q([b.get('subscribers') for b in bs], .75)}"),
        ("이웃 1천 미만(%)", lambda bs: share(bs, lambda b: (b.get("subscribers") or 0) < 1000)),
        ("이웃 1만 이상(%)", lambda bs: share(bs, lambda b: (b.get("subscribers") or 0) >= 10000)),
        ("오늘 방문자 중앙값", lambda bs: med(b.get("day_visitors") for b in bs)),
        ("최근 글 쉰 날 비율 중앙값(%)", lambda bs: med(bst[b["blog_id"]]["rest_share"] for b in bs)),
        ("가장 많은 카테고리에 몰린 글(%) 중앙값", lambda bs: med(bst[b["blog_id"]]["top_cat_share"] for b in bs)),
        ("최근 30글 중 패션 글(%) 중앙값", lambda bs: med(bst[b["blog_id"]]["fashion_share"] for b in bs)),
        ("글당 공감 중앙값", lambda bs: med(bst[b["blog_id"]]["like_med"] for b in bs)),
        ("글당 댓글 중앙값", lambda bs: med(bst[b["blog_id"]]["comment_med"] for b in bs)),
        ("블로그 주제", lambda bs: dist(bs, lambda b: b.get("directory"), 3)),
        ("발행 시간대", lambda bs: dist([{"h": hour_band(h)} for b in bs for h in bst[b["blog_id"]]["hours"]], lambda x: x["h"], 5)),
    ]
    for label, fn in metrics:
        blogs_ = None  # noqa: F841
        rows.append([label] + [fn(groups[g]) for g in names])
    return md_table(rows, ["항목"] + names)


# ------------------------------------------------------------------ 글 단위 지표
def post_metrics() -> list[tuple[str, Callable[[list[dict[str, Any]]], Any]]]:
    F = lambda k: (lambda rs: med(r["f"].get(k) for r in rs))  # noqa: E731
    S = lambda fn: (lambda rs: share(rs, fn))  # noqa: E731
    return [
        ("[제목] 길이(글자) 중앙값", lambda rs: med(len(r["title"]) for r in rs)),
        ("[제목] 길이 하위 25%~상위 25%", lambda rs: f"{q([len(r['title']) for r in rs], .25)}~{q([len(r['title']) for r in rs], .75)}"),
        ("[제목] 연예인 이름이 맨 앞(%)", S(lambda r: r["t"] and (r["t"]["parts"][:1] in (["person"], ["group"])))),
        ("[제목] 낚는 말(hook)로 시작(%)", S(lambda r: r["t"] and r["t"]["parts"][:1] == ["hook"])),
        ("[제목] 브랜드 들어감(%)", S(lambda r: r["t"] and bool(r["t"]["brand"]))),
        ("[제목] 가격 들어감(%)", S(lambda r: r["t"] and "price" in r["t"]["parts"])),
        ("[제목] 나이 들어감(%)", S(lambda r: r["t"] and "age" in r["t"]["parts"])),
        ("[제목] 물음표(%)", S(lambda r: "?" in r["title"])),
        ("[제목] 말줄임 ..(%)", S(lambda r: ".." in r["title"] or "…" in r["title"])),
        ("[제목] 따옴표(%)", S(lambda r: bool(re.search(r"[\"“”'‘’]", r["title"])))),
        ("[제목] 이모지(%)", S(lambda r: bool(FA.EMOJI_RE.search(r["title"])))),
        ("[제목] 숫자(%)", S(lambda r: bool(re.search(r"\d", r["title"])))),
        ("[제목] 유형", lambda rs: dist(rs, lambda r: r["t"] and r["t"]["type"], 7)),
        ("[제목] 상황", lambda rs: dist(rs, lambda r: r["t"] and r["t"]["occasion"], 5)),
        ("[제목] 요소 순서(많은 순)", lambda rs: dist(rs, lambda r: r["t"] and ">".join(r["t"]["parts"][:3]), 4)),
        ("[썸네일] 비율", lambda rs: dist(rs, lambda r: r["f"]["rep_kind"], 4)),
        ("[썸네일] 원본 가로 px 중앙값", F("rep_w")),
        ("[썸네일] 첫 사진이 대표 사진(%)", S(lambda r: r["f"]["rep_index"] == 0 if r["f"]["rep_index"] is not None else None)),
        ("[썸네일] 유형", lambda rs: dist(rs, lambda r: r["th"] and r["th"]["kind"], 5)),
        ("[썸네일] 구도", lambda rs: dist(rs, lambda r: r["th"] and r["th"]["shot"], 5)),
        ("[썸네일] 여러 장 붙임(%)", S(lambda r: r["th"] and r["th"]["collage"])),
        ("[썸네일] 글자 얹음(%)", S(lambda r: r["th"] and r["th"]["text_overlay"])),
        ("[썸네일] 워터마크(%)", S(lambda r: r["th"] and r["th"]["watermark"])),
        ("[썸네일] 화면 캡처(%)", S(lambda r: r["th"] and r["th"]["capture"])),
        ("[썸네일] 제목과 맞음(%)", S(lambda r: r["th"] and r["th"]["title_match"])),
        ("[썸네일] 눌러 보고 싶은 정도(1~5) 평균", lambda rs: mean(r["th"]["click_score"] for r in rs if r["th"])),
        ("[썸네일] 다른 블로그와 같은 사진(%)", S(lambda r: r.get("dup_thumb"))),
        ("[사진] 글당 장수 중앙값", F("n_images")),
        ("[사진] 장수 하위 25%~상위 25%", lambda rs: f"{q([r['f']['n_images'] for r in rs], .25)}~{q([r['f']['n_images'] for r in rs], .75)}"),
        ("[사진] 5장 미만 글(%)", S(lambda r: r["f"]["n_images"] < 5)),
        ("[사진] 1:1 사진 비율 중앙값(%)", F("img_square_share")),
        ("[사진] 한 비율로 80% 이상 통일(%)", S(lambda r: r["f"]["img_uniform"] if r["f"]["n_images"] >= 3 else None)),
        ("[사진] 가장 많이 쓴 비율", lambda rs: dist(rs, lambda r: r["f"]["img_top_kind"], 4)),
        ("[사진] 캡처 이름 사진 비율 중앙값(%)", F("capture_share")),
        ("[사진] 영상 넣은 글(%)", S(lambda r: r["f"]["videos"] > 0)),
        ("[본문] 글자 수(공백 뺌) 중앙값", F("chars")),
        ("[본문] 글자 수 하위 25%~상위 25%", lambda rs: f"{q([r['f']['chars'] for r in rs], .25)}~{q([r['f']['chars'] for r in rs], .75)}"),
        ("[본문] 첫 사진 전 글자 수 중앙값", F("chars_before_first_image")),
        ("[본문] 줄 평균 길이", F("avg_line_len")),
        ("[본문] 사진 사이 글 글자 수 중앙값", F("gap_chars_med")),
        ("[본문] 사진 사이 글 줄 수 중앙값", F("gap_lines_med")),
        ("[본문] 빈 줄 비율(%)", F("empty_line_share")),
        ("[본문] 견해·공감 비율(LLM, %) 평균", lambda rs: mean(r["op"]["opinion_share"] for r in rs if r.get("op"))),
        ("[본문] 견해·공감 문장(낱말 규칙, %) 중앙값", F("opinion_line_share")),
        ("[본문] 말투", lambda rs: dist(rs, lambda r: r.get("op") and r["op"]["tone"], 4)),
        ("[본문] 제목 낱말 본문 반복(평균 횟수)", F("kw_rep_mean")),
        ("[본문] 가격 줄 있는 글(%)", S(lambda r: r["f"]["price_lines"] > 0)),
        ("[본문] '브랜드:' 정보 줄 있는 글(%)", S(lambda r: r["f"]["brand_info_lines"] > 0)),
        ("[본문] 태그 수 중앙값", F("tags")),
        ("[본문] 마무리에 공감·댓글 부탁(%)", S(lambda r: r["f"]["asks_reaction"])),
        ("[꾸밈] 이모지 쓴 글(%) / 글당 중앙값", lambda rs: f"{share(rs, lambda r: r['f']['emoji'] > 0)} / {med(r['f']['emoji'] for r in rs)}"),
        ("[꾸밈] 스티커 쓴 글(%) / 글당 중앙값", lambda rs: f"{share(rs, lambda r: r['f']['stickers'] > 0)} / {med(r['f']['stickers'] for r in rs)}"),
        ("[꾸밈] 굵게 쓴 글(%) / 글당 중앙값", lambda rs: f"{share(rs, lambda r: r['f']['bold'] > 0)} / {med(r['f']['bold'] for r in rs)}"),
        ("[꾸밈] 형광펜 쓴 글(%) / 글당 중앙값", lambda rs: f"{share(rs, lambda r: r['f']['highlight'] > 0)} / {med(r['f']['highlight'] for r in rs)}"),
        ("[꾸밈] 글자색 쓴 글(%) / 글당 중앙값", lambda rs: f"{share(rs, lambda r: r['f']['color'] > 0)} / {med(r['f']['color'] for r in rs)}"),
        ("[꾸밈] 큰 글자 쓴 글(%)", S(lambda r: r["f"]["bigger"] > 0)),
        ("[꾸밈] 인용구 쓴 글(%) / 글당 중앙값", lambda rs: f"{share(rs, lambda r: r['f']['quotations'] > 0)} / {med(r['f']['quotations'] for r in rs)}"),
        ("[꾸밈] 구분선 쓴 글(%)", S(lambda r: r["f"]["hr"] > 0)),
        ("[꾸밈] 소제목 있는 글(%) / 글당 중앙값", lambda rs: f"{share(rs, lambda r: r['f']['headings'] > 0)} / {med(r['f']['headings'] for r in rs)}"),
        ("[꾸밈] 소제목 방식", lambda rs: dist([{"k": k} for r in rs for k, v in r["f"]["heading_kinds"].items() for _ in range(v)], lambda x: x["k"], 4)),
        ("[꾸밈] 표 쓴 글(%)", S(lambda r: r["f"]["tables"] > 0)),
        ("[꾸밈] 지도 쓴 글(%)", S(lambda r: r["f"]["maps"] > 0)),
        ("[같이 보면] 내 블로그 다른 글 링크한 글(%)", S(lambda r: r["f"]["related_any"])),
        ("[같이 보면] 링크 수 중앙값(링크한 글만)", lambda rs: med(r["f"]["related_count"] for r in rs if r["f"]["related_count"])),
        ("[같이 보면] '같이 보면/관련 글' 문구(%)", S(lambda r: r["f"]["related_heading"])),
        ("[링크] 외부 링크 카드 있는 글(%)", S(lambda r: r["f"]["oglink_external"] > 0)),
        ("[위험] 쇼핑·제휴 링크 있는 글(%)", S(lambda r: r["f"]["risk_links"] > 0)),
        ("[위험] 협찬·광고·수수료 낱말 있는 글(%)", S(lambda r: r["f"]["risk_words"] > 0)),
        ("[출처] 출처 줄 있는 글(%)", S(lambda r: r["f"]["source_lines"] > 0)),
        ("[반응] 공감 중앙값", lambda rs: med(r.get("like") for r in rs)),
        ("[반응] 댓글 중앙값", lambda rs: med(r.get("comment") for r in rs)),
    ]


def enrich(rows: list[dict[str, Any]], html_dir: Path, cache: Path, *, opinion_n: int = 600,
           thumbs: bool = True, opus_check: int = 90) -> dict[str, Any]:
    """rows(blog_id, log_no, title…) → f(지표), t(제목 분해), op(견해), th(썸네일 판정), dup_thumb."""
    texts = {}
    keep = []
    for r in rows:
        p = html_dir / f"{r['blog_id']}_{r['log_no']}.html.gz"
        if not p.exists():
            continue
        page = FA.read_html(p)
        try:
            r["f"] = FA.features(page)
        except Exception:
            continue
        r["title"] = r.get("title") or r["f"]["title"]
        r["key"] = f"{r['blog_id']}_{r['log_no']}"
        texts[r["key"]] = "\n".join(FA.body_lines(page))
        keep.append(r)
    tags = FA.tag_titles([r["title"] for r in keep], cache / "llm_titles")
    for r in keep:
        r["t"] = tags.get(r["title"])
    # 견해 비율: 표본(종류·잘된 글 섞이게 고르게)
    sample = sorted(keep, key=lambda r: hash(r["key"]) % 1000)[:opinion_n]
    ops = FA.opinion([(r["key"], texts[r["key"]]) for r in sample], cache / "llm_opinion")
    for r in keep:
        r["op"] = ops.get(r["key"])
    info: dict[str, Any] = {}
    if thumbs:
        files = FA.download_thumbs([(r["key"], r["f"]["og_image"]) for r in keep], cache / "thumbs")
        hashes = {k: FA.dhash(v) for k, v in files.items()}
        by_blog = {r["key"]: r["blog_id"] for r in keep}
        hs = [(k, h) for k, h in hashes.items() if h]
        dup = set()
        for i, (k1, h1) in enumerate(hs):
            for k2, h2 in hs[i + 1:]:
                if by_blog[k1] != by_blog[k2] and FA.ham(h1, h2) <= 6:
                    dup |= {k1, k2}
        items = [(r["key"], files[r["key"]], r["title"]) for r in keep if r["key"] in files]
        th = FA.judge_thumbs(items, cache / "llm_thumbs")
        for r in keep:
            r["th"] = th.get(r["key"])
            r["dup_thumb"] = (r["key"] in dup) if r["key"] in hashes else None
        # Opus 검산
        chk = sorted(items, key=lambda x: hash(x[0]) % 997)[:opus_check]
        op = FA.judge_thumbs(chk, cache / "llm_thumbs_opus", model=FA.OPUS, size=6, threads=3)
        agree = [(th[k]["kind"] == op[k]["kind"]) for k, _, _ in chk if k in th and k in op]
        info["thumb_check"] = {"n": len(agree), "kind_agree": pct(sum(agree), len(agree)),
                               "opus_kinds": dict(Counter(op[k]["kind"] for k in op)),
                               "haiku_kinds_same": dict(Counter(th[k]["kind"] for k in op if k in th))}
    else:
        for r in keep:
            r["th"], r["dup_thumb"] = None, None
    info["n"] = len(keep)
    return {"rows": keep, "info": info}


def buckets_table(rows: list[dict[str, Any]], key: Callable[[dict[str, Any]], str | None], order: list[str],
                  outcome: list[tuple[str, Callable[[list[dict[str, Any]]], Any]]]) -> str:
    groups = {b: [r for r in rows if key(r) == b] for b in order}
    out = []
    for b in order:
        rs = groups[b]
        out.append([b, len(rs)] + [fn(rs) if rs else None for _, fn in outcome])
    return md_table(out, ["구간", "글 수"] + [n for n, _ in outcome])


# ------------------------------------------------------------------ B 검색
def report_search() -> str:
    sel = json.loads((SDATA / "selected.json").read_text(encoding="utf-8"))
    posts = json.loads((SDATA / "posts.json").read_text(encoding="utf-8"))
    blogs = sel["blogs"]
    bjs = {b["blog_id"]: json.loads((SDATA / "blogs" / f"{b['blog_id']}.json").read_text(encoding="utf-8")) for b in blogs}
    bst = blog_stats(blogs, bjs)
    kind_of = {b["blog_id"]: b["kind"] for b in blogs}
    for p in posts:
        p["kind"] = kind_of.get(p["blog_id"], p.get("kind"))
    E = enrich(posts, SDATA / "html", SDATA)
    rows = E["rows"]
    for r in rows:
        r["good"] = (r.get("search_rank") or 99) <= 3 or bool(r.get("hot"))
        r["rank_band"] = (None if not r.get("search_rank") else "1~3위" if r["search_rank"] <= 3 else
                          "4~10위" if r["search_rank"] <= 10 else "11~30위")
    by_kind = {KIND_KO[k]: [r for r in rows if r["kind"] == k] for k in KINDS}
    good = {"잘된 글(검색 1~3위 또는 반응 2배)": [r for r in rows if r["good"]],
            "보통 글": [r for r in rows if not r["good"]]}
    rank = {b: [r for r in rows if r["rank_band"] == b] for b in ["1~3위", "4~10위", "11~30위"]}
    M = post_metrics()

    # 검색 결과 전체 제목(순위별) — HTML 없이 제목만으로 보는 큰 표본
    allres = [x for x in read_jsonl(SDATA / "results.jsonl")
              if (x.get("date") or "") >= (TODAY - timedelta(days=RECENT_DAYS)).isoformat()[:10]]
    tt = FA.tag_titles([x["title"] for x in allres][:20000], SDATA / "llm_titles")
    for x in allres:
        x["t"] = tt.get(x["title"])
        x["band"] = "1~3위" if x["rank"] <= 3 else "4~10위" if x["rank"] <= 10 else "11~30위"
    tm = [m for m in M if m[0].startswith("[제목]")]
    title_big = compare({b: [x for x in allres if x["band"] == b] for b in ["1~3위", "4~10위", "11~30위"]}, tm)
    thumb_big = compare({b: [x for x in allres if x["band"] == b] for b in ["1~3위", "4~10위", "11~30위"]}, [
        ("검색 결과 썸네일 1:1(%)", lambda rs: share(rs, lambda x: FA.ratio_kind(x["thumbs"][0]["w"], x["thumbs"][0]["h"]) == "1:1" if x["thumbs"] and x["thumbs"][0]["w"] else None)),
        ("검색 결과 썸네일 비율", lambda rs: dist(rs, lambda x: FA.ratio_kind(x["thumbs"][0]["w"], x["thumbs"][0]["h"]) if x["thumbs"] and x["thumbs"][0]["w"] else None, 4)),
        ("썸네일 원본 가로 중앙값", lambda rs: med(x["thumbs"][0]["w"] for x in rs if x["thumbs"])),
        ("결과에 사진 여러 장 보임(%)", lambda rs: share(rs, lambda x: len(x["thumbs"]) >= 2)),
        ("인플루언서 글(%)", lambda rs: share(rs, lambda x: x["influencer"])),
    ])

    # 신선도·같은 착장: 최근 2주 검색 결과를 outfit_key로 묶고, 같은 묶음 안에서 먼저 쓴 글이 순위가 좋은가
    clusters = defaultdict(list)
    for x in allres:
        if x["t"] and x["t"]["person"] and x.get("date"):
            clusters[x["t"]["outfit_key"]].append(x)
    fresh_rows = []
    for k, xs in clusters.items():
        if len({x["blog_id"] for x in xs}) < 3:
            continue
        d0 = min(x["date"] for x in xs)
        for x in xs:
            x["delay_days"] = (datetime.fromisoformat(x["date"]) - datetime.fromisoformat(d0)).days
            fresh_rows.append(x)
    fresh = buckets_table(fresh_rows, lambda x: "같은 날" if x["delay_days"] == 0 else "1~2일 늦게" if x["delay_days"] <= 2 else "3일 이상 늦게",
                          ["같은 날", "1~2일 늦게", "3일 이상 늦게"],
                          [("평균 순위", lambda rs: mean(x["rank"] for x in rs)),
                           ("1~3위 비율(%)", lambda rs: share(rs, lambda x: x["rank"] <= 3))])
    comp_rows = []
    for k, xs in clusters.items():
        if len({x["blog_id"] for x in xs}) < 4:
            continue
        top = [x for x in xs if x["rank"] <= 3]
        low = [x for x in xs if x["rank"] > 10]
        if top and low:
            comp_rows.append((k, top, low))
    win = {"같은 착장 1~3위 글": [x for _, top, _ in comp_rows for x in top],
           "같은 착장 11위 이하 글": [x for _, _, low in comp_rows for x in low]}

    # 글자 수·사진 수 구간 → 순위와 반응
    outcome = [("1~3위 비율(%)", lambda rs: share(rs, lambda r: (r.get("search_rank") or 99) <= 3)),
               ("평균 검색 순위", lambda rs: mean(r.get("search_rank") for r in rs)),
               ("반응(공감+댓글×3) 중앙값", lambda rs: med(r.get("reaction") for r in rs)),
               ("반응 2배 글 비율(%)", lambda rs: share(rs, lambda r: r.get("hot")))]
    chars_t = buckets_table(rows, lambda r: bucket(r["f"]["chars"], CHAR_BUCKETS), [b[2] for b in CHAR_BUCKETS], outcome)
    imgs_t = buckets_table(rows, lambda r: bucket(r["f"]["n_images"], IMG_BUCKETS), [b[2] for b in IMG_BUCKETS], outcome)

    gen = [r for r in rows if r["kind"] == "general"]
    gen_t = compare({"일반 블로그 잘된 글": [r for r in gen if r["good"]], "일반 블로그 보통 글": [r for r in gen if not r["good"]]}, M)

    summary = {"selected": sel["selected"], "available": sel["available"], "eligible": sel["eligible"],
               "candidates": sel["candidates"], "posts": len(rows), "results": len(read_jsonl(SDATA / "results.jsonl")),
               "recent_results": len(allres), "queries": len({x["query"] for x in read_jsonl(SDATA / "results.jsonl")}),
               "clusters": len([1 for xs in clusters.values() if len({x["blog_id"] for x in xs}) >= 3]),
               "info": E["info"], "good": len(good[list(good)[0]]), "recheck": sum(1 for r in rows if r.get("recheck"))}
    write_json(SDATA / "summary.json", summary)
    write_json(SDATA / "rows.json", [{k: v for k, v in r.items()} for r in rows])
    md = [f"# B 검색형 — 표 초안 ({datetime.now().strftime('%Y-%m-%d %H:%M')})", "", "```", json.dumps(summary, ensure_ascii=False, indent=1), "```",
          "", "## 1. 블로그 (종류별)", blog_section(blogs, bst),
          "", "## 2. 글 지표 — 종류별", compare(by_kind, M),
          "", "## 3. 글 지표 — 잘된 글 vs 보통 글", compare(good, M),
          "", "## 4. 글 지표 — 검색 순위 구간별", compare(rank, M),
          "", "## 5. 제목 — 검색 결과 전체(최근 2주, 제목만)", title_big,
          "", "## 6. 썸네일 — 검색 결과 전체", thumb_big,
          "", "## 7. 글자 수 구간", chars_t, "", "## 8. 사진 수 구간", imgs_t,
          "", "## 9. 신선도 — 같은 착장 묶음에서 며칠 늦게 썼나", fresh,
          "", "## 10. 같은 착장 경쟁 — 1~3위 vs 11위 이하 (제목만)", compare(win, tm),
          "", "## 11. 일반 블로그만 — 잘된 글 vs 보통 글", gen_t]
    text = "\n".join(md)
    (SDATA / "report.md").write_text(text, encoding="utf-8")
    return text


def report_own() -> str:
    """우리 패션 글 vs 검색 1~3위 vs 홈판에 뜬 글. search·home 보고서를 먼저 돌려 rows.json이 있어야 한다."""
    own_dir = SDATA / "own"
    own = json.loads((own_dir / "posts.json").read_text(encoding="utf-8"))
    E = enrich(own, own_dir / "html", own_dir, opinion_n=100, opus_check=0)
    srows = json.loads((SDATA / "rows.json").read_text(encoding="utf-8"))
    hpath = ROOT / "data" / "homefeed_1231" / "rows.json"
    hrows = json.loads(hpath.read_text(encoding="utf-8")) if hpath.exists() else []
    groups = {"우리 글(3계정)": E["rows"],
              "검색 1~3위 글": [r for r in srows if (r.get("search_rank") or 99) <= 3],
              "홈판에 뜬 글": [r for r in hrows if r.get("shown")],
              "홈판 블로그의 안 뜬 글": [r for r in hrows if not r.get("shown")]}
    text = "\n".join([f"# 우리 글 비교 — 표 초안 ({datetime.now().strftime('%Y-%m-%d %H:%M')})", "",
                      "글 수: " + ", ".join(f"{k} {len(v)}" for k, v in groups.items()), "",
                      compare(groups, post_metrics())])
    (SDATA / "own_report.md").write_text(text, encoding="utf-8")
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("which", choices=["search", "home", "own"])
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if a.which == "search":
        print(report_search()[:3000])
    elif a.which == "own":
        print(report_own()[:3000])
    else:
        from stages.stage08_homefeed.fashion_home import report_home
        print(report_home()[:3000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
