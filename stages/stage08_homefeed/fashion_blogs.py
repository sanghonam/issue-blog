"""Stage 8 — 연예인 패션 블로그 목록 만들기.

후보는 세 곳에서 모은다.
  1) 사용자가 알려 준 블로그 (SEEDS)
  2) 홈판 수집 데이터(data/homefeed)의 블로그: 홈판에 뜬 글 + 최근 30개 글 제목
  3) 제품 찾기 실험(data/fashion_paths)에서 블로그 검색에 걸린 글쓴이

홈판 데이터에 없는 블로그는 공개 API(m.blog.naver.com/api/blogs/...)로 정보와 최근 30개 글 목록만 읽는다.
본문과 사진은 읽지 않는다.

    python stages/stage08_homefeed/fashion_blogs.py --data-root <issue_blog 폴더> --out data/fashion_blogs/2026-12-30
    (worktree에는 data/가 없으니 --data-root로 원래 폴더를 준다)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stages.stage08_homefeed.analyze import OWN_BLOGS, build_records, load  # noqa: E402
from stages.stage08_homefeed.benchmark import blog_profile  # noqa: E402
from stages.stage08_homefeed.fashion import FASHION_TITLE, is_star_fashion  # noqa: E402

SEEDS = ["ksi507", "take1345"]
# 이름이 없어도 '연예인 착용 정보' 글로 볼 수 있는 제목 낱말
CELEB_CUE = re.compile(r"착용|사복|공항\s*(패션|룩)|어디\s*(꺼|거|제품)|손민수|화보|시사회|무대\s*의상|앰버서더|"
                       r"시상식|레드\s*카펫|가요대전|가요대제전|백상|청룡|골든디스크|AAA|MAMA|마마|영화제|제작발표회|팬미팅|"
                       r"인스타|근황|아이돌|배우|가수|걸그룹|\d{2}\s*세")
# 패션 공통 정규식(FASHION_TITLE)에 없는 낱말 + 카테고리 이름
EXTRA_ITEM = re.compile(r"드레스|턱시도|가운|한복|토트|슬립|스팽글|레이스|퍼\s*재킷|트렌치|무스탕|룩북|스타일링")
FASHION_CAT = re.compile(r"패션|스타일|코디|룩|옷|fashion|style", re.I)
CELEB_CAT = re.compile(r"셀럽|스타|연예|아이돌|배우|celeb|star", re.I)
# 쇼핑몰·안경점 같은 업체 블로그(같은 업체 블로그가 '여러 곳 일치'를 부풀린다)
VENDOR = re.compile(r"shop|store|(?<![a-z])mall|official|_pr$|홍보|마케팅|안경|아이웨어|스토어|쇼핑몰|공식|매장|본점|직영|주식회사|\(주\)", re.I)
BLOG_ID = re.compile(r"blog\.naver\.com/(?:PostView\.naver\?blogId=)?([A-Za-z0-9_-]{3,})")


def blog_id_from(s: str) -> str | None:
    """링크나 'id/글번호' 문자열에서 블로그 아이디만."""
    m = BLOG_ID.search(s or "")
    if m:
        return m.group(1)
    m = re.match(r"([A-Za-z0-9_-]{3,})/\d{6,}", s or "")
    return m.group(1) if m else None


def is_fashion_post(title: str, category: str = "") -> bool:
    return bool(FASHION_TITLE.search(title) or EXTRA_ITEM.search(title) or FASHION_CAT.search(category or ""))


def is_celeb_post(title: str, category: str, names: set[str]) -> bool:
    return bool(CELEB_CUE.search(title) or CELEB_CAT.search(category or "") or any(x in title for x in names))


def title_shares(posts: list[dict[str, Any]], names: set[str]) -> dict[str, float]:
    """최근 글 중 패션 글 비율, 그중 연예인(이름·착용 단서·카테고리) 패션 글 비율. 카테고리 이름도 본다."""
    n = len(posts)
    if not n:
        return {"fashion": 0.0, "celeb_fashion": 0.0}
    tc = [((p.get("title") or ""), (p.get("category") or "")) for p in posts]
    fash = [(t, c) for t, c in tc if is_fashion_post(t, c)]
    celeb = [(t, c) for t, c in fash if is_celeb_post(t, c, names)]
    return {"fashion": round(100 * len(fash) / n), "celeb_fashion": round(100 * len(celeb) / n)}


CLASSIFY_SYS = (
    "너는 네이버 블로그 글 제목을 분류한다. 각 제목이 '특정 연예인(배우·가수·아이돌·방송인·셀럽)이 입은 옷·가방·신발·액세서리를 다루는 글'"
    "인지 판정해라. 연예인 이름이 제목에 있거나(처음 보는 이름이라도 사람 이름이면 포함) 그 연예인의 착장이 주제면 celeb_fashion. "
    "연예인 없이 일반 코디·쇼핑·리뷰면 fashion. 패션과 무관하면 other. 번호마다 하나씩 답해라.")
CLASSIFY_SCHEMA = {"type": "object", "properties": {"labels": {"type": "array", "items": {"type": "object", "properties": {
    "i": {"type": "integer"}, "kind": {"type": "string", "enum": ["celeb_fashion", "fashion", "other"]}},
    "required": ["i", "kind"]}}}, "required": ["labels"]}
MODEL = "claude-haiku-5-5"


def llm_shares(labels: list[dict[str, Any]], n: int) -> dict[str, float] | None:
    """LLM 판정 → 비율. 답이 절반도 안 오면 None(낱말 규칙 값을 쓴다)."""
    kinds = {x.get("i"): x.get("kind") for x in labels if isinstance(x, dict)}
    if not n or len(kinds) < n / 2:
        return None
    cf = sum(1 for k in kinds.values() if k == "celeb_fashion")
    f = cf + sum(1 for k in kinds.values() if k == "fashion")
    m = len(kinds)
    return {"fashion": round(100 * f / m), "celeb_fashion": round(100 * cf / m)}


def classify_titles(blog_id: str, posts: list[dict[str, Any]], cache_dir: Path) -> list[dict[str, Any]] | None:
    f = cache_dir / f"{blog_id}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    from common.llm import call_claude
    user = "\n".join(f"{i}. [{p.get('category') or ''}] {p.get('title') or ''}" for i, p in enumerate(posts))
    for _ in range(2):
        r = call_claude(system=CLASSIFY_SYS, user=user, schema=CLASSIFY_SCHEMA, model=MODEL, effort="low", timeout=300)
        if r.ok and isinstance(r.data, dict):
            labels = r.data.get("labels") or []
            cache_dir.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(labels, ensure_ascii=False), encoding="utf-8")
            return labels
    return None


def is_vendor(blog_id: str, name: str | None) -> bool:
    return bool(VENDOR.search(blog_id or "") or VENDOR.search(name or ""))


def tier(r: dict[str, Any]) -> str:
    """A 홈판 검증 / B 유력 / C 참고 / X 제외."""
    if r["vendor"]:
        return "X"
    if r["hf_star_fashion"] >= 1 and r["celeb_fashion"] >= 10:
        return "A"
    if r["feedmaker"] and r["fashion"] >= 50 and r["celeb_fashion"] >= 20:
        return "B"
    if r["celeb_fashion"] >= 20 or (r["hf_fashion"] >= 2 and r["fashion"] >= 40):
        return "C"
    return "X"


def hf_counts(data: dict[str, Any], labels: dict[str, Any]) -> dict[str, dict[str, int]]:
    """블로그별 홈판에 뜬 글 수·노출 수·스타 패션 글 수·패션 글 수."""
    recs = build_records(data)["recs"]
    by: dict[str, dict[str, int]] = defaultdict(lambda: {"hf_posts": 0, "hf_exposures": 0, "hf_star_fashion": 0, "hf_fashion": 0})
    for r in recs.values():
        if "hf" not in r:
            continue
        r["names"] = (labels.get(r["title"]) or {}).get("names", [])
        b = by[r["blog_id"]]
        b["hf_posts"] += 1
        b["hf_exposures"] += (r.get("hf") or {}).get("exposures", 0)
        b["hf_star_fashion"] += int(is_star_fashion(r))
        b["hf_fashion"] += int(r.get("directory") == "패션·미용" or bool(FASHION_TITLE.search(r.get("title", ""))))
    return dict(by)


def row(blog_id: str, j: dict[str, Any], hf: dict[str, int], names: set[str], origin: list[str],
        labels: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    info = j.get("info") or {}
    posts = j.get("posts") or []
    p = blog_profile(j) if j else {}
    rule = title_shares(posts, names)
    sh = (llm_shares(labels, len(posts)) if labels else None) or rule
    r = {
        "id": blog_id, "name": info.get("blogName"), "origin": origin,
        "subscribers": p.get("subscribers"), "feedmaker": bool(p.get("feedmaker")), "mate": bool(p.get("mate")),
        "per_day": p.get("per_day"), "recent": len(posts), **sh, "judged_by": "llm" if sh is not rule else "rule",
        "rule_fashion": rule["fashion"],
        "hf_posts": hf.get("hf_posts", 0), "hf_exposures": hf.get("hf_exposures", 0),
        "hf_star_fashion": hf.get("hf_star_fashion", 0), "hf_fashion": hf.get("hf_fashion", 0),
        "vendor": is_vendor(blog_id, info.get("blogName")),
        "sample": [x.get("title") for x in posts if is_fashion_post(x.get("title") or "", x.get("category") or "")][:3],
    }
    r["tier"] = tier(r)
    return r


def collect_candidates(hf_dir: Path, paths_dir: Path | None) -> dict[str, list[str]]:
    """아이디 → 어디서 왔는지."""
    origin: dict[str, list[str]] = defaultdict(list)
    for s in SEEDS:
        origin[s].append("사용자")
    for f in (hf_dir / "blogs").glob("*.json"):
        origin[f.name.rsplit("_", 1)[0]].append("홈판데이터")
    if paths_dir and (paths_dir / "browser_blogsearch.json").exists():
        bs = json.loads((paths_dir / "browser_blogsearch.json").read_text(encoding="utf-8"))
        for v in bs.values():
            for link in (v or {}).get("links") or []:
                b = blog_id_from(link)
                if b and "검색실험" not in origin[b]:
                    origin[b].append("검색실험")
    return {k: v for k, v in origin.items() if k not in OWN_BLOGS}


# ------------------------------------------------------------------ 글 품질 (최근 연예인 패션 글 몇 개의 HTML)
LINKDATA = re.compile(r"data-linkdata='(\{[^']*\})'")
LOW_FILE = re.compile(r"^IMG[_＿\-]?\d+|^image(\(\d+\))?\.|screenshot|스크린샷|캡처|캡쳐|capture|kakaotalk", re.I)


def _med(xs: list[float]) -> float | None:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def image_quality(page: str) -> dict[str, Any]:
    """본문 사진의 원본 크기·파일 크기·캡처 이름(사진은 받지 않고 HTML 속 정보만)."""
    from stages.stage08_homefeed.fashion import body_part
    body = body_part(page)
    imgs = []
    for m in LINKDATA.finditer(body):
        try:
            d = json.loads(m.group(1))
        except ValueError:
            continue
        if not str(d.get("id", "")).startswith("SE-") and "src" not in d:
            continue
        w = int(d.get("originalWidth") or 0) or None
        name = (d.get("src") or "").rsplit("/", 1)[-1]
        imgs.append({"w": w, "kb": int(d.get("fileSize") or 0) // 1024, "low": bool(LOW_FILE.search(name))})
    n = len(imgs)
    return {"n": n, "w_med": _med([i["w"] for i in imgs]),
            "big_share": round(100 * sum(1 for i in imgs if (i["w"] or 0) >= 800) / n) if n else 0,
            "kb_med": _med([i["kb"] for i in imgs]),
            "low_share": round(100 * sum(1 for i in imgs if i["low"]) / n) if n else 0}


def post_quality(page: str) -> dict[str, Any]:
    from stages.stage08_homefeed.fashion import source_signals
    sg = source_signals(page)
    return {"img": image_quality(page), "prices": sg["prices"], "spec_lines": sg["spec_lines"], "lines": sg["n_lines"]}


def pick_posts(posts: list[dict[str, Any]], labels: list[dict[str, Any]] | None, k: int = 3) -> list[int]:
    """품질을 볼 글: LLM이 연예인 패션 글로 본 최근 글 k개(없으면 패션 글)."""
    kinds = {x.get("i"): x.get("kind") for x in labels or [] if isinstance(x, dict)}
    first = [p["log_no"] for i, p in enumerate(posts) if kinds.get(i) == "celeb_fashion" and p.get("log_no")]
    if len(first) < k:
        first += [p["log_no"] for p in posts if p.get("log_no") and p["log_no"] not in first
                  and is_fashion_post(p.get("title") or "", p.get("category") or "")]
    return first[:k]


def quality_summary(qs: list[dict[str, Any]]) -> dict[str, Any]:
    if not qs:
        return {"sampled": 0}
    return {"sampled": len(qs),
            "img_n": _med([q["img"]["n"] for q in qs]), "img_w": _med([q["img"]["w_med"] for q in qs]),
            "img_big": _med([q["img"]["big_share"] for q in qs]), "img_low": _med([q["img"]["low_share"] for q in qs]),
            "price_posts": round(100 * sum(1 for q in qs if q["prices"]) / len(qs)),
            "spec_posts": round(100 * sum(1 for q in qs if q["spec_lines"]) / len(qs)),
            "lines": _med([q["lines"] for q in qs])}


def score(r: dict[str, Any]) -> dict[str, float]:
    """100점: 연예인 패션 비율 30 · 발행량 15 · 사진 20 · 제품 정보 20 · 홈판(홈판에 뜬 스타 패션 글 8, 피드메이커 3, 구독자 4) 15."""
    q = r.get("quality") or {}
    s = {"패션": 30 * min(r["celeb_fashion"], 100) / 100,
         "발행량": 15 * min(r.get("per_day") or 0, 3) / 3}
    if q.get("sampled"):
        n, w, low = q["img_n"] or 0, q["img_w"] or 0, q["img_low"] or 0
        s["사진"] = 8 * min(n, 10) / 10 + 7 * max(0.0, min((w - 400) / 500, 1.0)) + 5 * (1 - min(low, 100) / 100)
        s["제품정보"] = 10 * q["price_posts"] / 100 + 10 * q["spec_posts"] / 100
    else:
        s["사진"] = s["제품정보"] = 0.0
    subs = r.get("subscribers") or 0
    s["홈판"] = ((8 if r["hf_star_fashion"] else 4 if r["hf_fashion"] else 0) + (3 if r["feedmaker"] else 0)
                + (4 if subs >= 5000 else 2 if subs >= 1000 else 0))
    s = {k: round(v, 1) for k, v in s.items()}
    s["합계"] = round(sum(s.values()), 1)
    return s


def to_markdown(rows: list[dict[str, Any]], top: int = 60) -> str:
    out = ["# 연예인 패션 블로그 후보 (점수순)", "",
           "점수 100 = 연예인 패션 비율 30 + 발행량 15 + 사진 20 + 제품 정보 20 + 홈판 실적 15", "",
           "| 순위 | 점수 | 아이디 | 이름 | 구독 | 하루 글 | 스타패션% | 사진(장·폭·캡처%) | 가격/정보줄 글% | 홈판 스타패션 글 | 피드메이커 | 출처 |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    ranked = [r for r in rows if r.get("score") and (r["tier"] != "X" or "사용자" in r["origin"])]
    ranked.sort(key=lambda r: -r["score"]["합계"])
    for i, r in enumerate(ranked[:top], 1):
        q = r.get("quality") or {}
        img = f"{q.get('img_n')}·{q.get('img_w')}·{q.get('img_low')}" if q.get("sampled") else "-"
        info = f"{q.get('price_posts')}/{q.get('spec_posts')}" if q.get("sampled") else "-"
        out.append(f"| {i} | {r['score']['합계']} | {r['id']} | {(r['name'] or '').replace('|', '/')} | {r['subscribers']} | "
                   f"{r['per_day']} | {r['celeb_fashion']} | {img} | {info} | {r['hf_star_fashion']} | "
                   f"{'O' if r['feedmaker'] else '-'} | {'·'.join(r['origin'])} |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-root", default=str(ROOT))
    ap.add_argument("--paths-day", default="2026-12-30")
    ap.add_argument("--out", required=True)
    ap.add_argument("--day", default="20261230")
    a = ap.parse_args(argv)
    hf_dir, out = Path(a.data_root) / "data" / "homefeed", Path(a.out)
    paths_dir = Path(a.data_root) / "data" / "fashion_paths" / a.paths_day
    out.mkdir(parents=True, exist_ok=True)

    from common.http_client import HttpClient
    from stages.stage08_homefeed.collect import HOST_INTERVAL, MOBILE_UA, Collector

    data = load(hf_dir)
    lab_f = hf_dir / "title_labels.json"
    labels = json.loads(lab_f.read_text(encoding="utf-8")) if lab_f.exists() else {}
    names = {n for v in labels.values() for n in (v.get("names") or []) if len(n) >= 2}
    hf = hf_counts(data, labels)
    origin = collect_candidates(hf_dir, paths_dir)

    http = HttpClient(timeout=20, host_min_interval=HOST_INTERVAL, jitter=1.0, user_agent=MOBILE_UA)
    col = Collector(out, http, log=lambda m: print(m, flush=True))
    blogs: dict[str, dict[str, Any]] = {}
    try:
        for bid in sorted(origin):
            j = data["blogs"].get(bid)
            if not j:
                if not col.fetch_blog(bid, a.day):
                    print(f"  읽기 실패 {bid}")
                    continue
                j = json.loads(col.blog_path(bid, a.day).read_text(encoding="utf-8"))
            blogs[bid] = j
    finally:
        http.close()
    todo = [b for b, j in blogs.items()
            if title_shares(j.get("posts") or [], names)["fashion"] >= 30 or "사용자" in origin[b]]
    print(f"블로그 {len(blogs)}곳 읽음, 제목 판정(LLM) {len(todo)}곳")
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as ex:
        judged = dict(zip(todo, ex.map(lambda b: classify_titles(b, blogs[b].get("posts") or [], out / "llm"), todo)))
    rows = [row(b, j, hf.get(b, {}), names, origin[b], judged.get(b)) for b, j in blogs.items()]

    # 등급 A~C(+사용자 블로그)만 최근 연예인 패션 글 3개 HTML을 읽어 사진·제품 정보 품질을 본다
    import gzip
    targets = [r for r in rows if r["tier"] != "X" or "사용자" in r["origin"]]
    print(f"품질 보기 {len(targets)}곳 × 최대 3글")
    http = HttpClient(timeout=20, host_min_interval=HOST_INTERVAL, jitter=1.0, user_agent=MOBILE_UA)
    col = Collector(out, http, log=lambda m: print(m, flush=True))
    try:
        for r in targets:
            qs = []
            for log_no in pick_posts(blogs[r["id"]].get("posts") or [], judged.get(r["id"])):
                cached = hf_dir / "html" / f"{r['id']}_{log_no}.html.gz"
                path = cached if cached.exists() else col.html_path(r["id"], log_no)
                if path is not cached and not col.fetch_post(r["id"], log_no):
                    continue
                with gzip.open(path, "rt", encoding="utf-8") as fh:
                    qs.append(post_quality(fh.read()))
            r["quality"] = quality_summary(qs)
    finally:
        http.close()
    for r in rows:
        r["score"] = score(r)
    (out / "candidates.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "candidates.md").write_text(to_markdown(rows), encoding="utf-8")
    cnt = defaultdict(int)
    for r in rows:
        cnt[r["tier"]] += 1
    print(f"후보 {len(rows)}곳: {dict(cnt)} → {out / 'candidates.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
