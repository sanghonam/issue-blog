# -*- coding: utf-8 -*-
"""스타 패션 사진 단계 실행기 (F1~F3 다음).

    python topics/fashion/photos/run.py --date 2026-12-30 --candidates out/fashion/2026-12-30/select/candidates.json --ids f01,f04
결과: out/fashion/{date}/photos/ (files/, square/, photos.json, photos.md)
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from topics.fashion.photos import collect as C  # noqa: E402
from topics.fashion.photos.review import MIN_OK, Reviewer  # noqa: E402
from topics.fashion.select import match as M  # noqa: E402
from topics.fashion.select.browser import Browser, shop_search_url  # noqa: E402
from topics.fashion.select.run import KST, MOBILE_UA  # noqa: E402


def fill_read(c: dict[str, Any], search_cache: Path, search_links: int = 5, max_texts: int = 7) -> None:
    """F2가 read를 남기기 전 결과면, F2와 같은 순서로 읽은 글 주소를 다시 만든다 (목록 글 + 블로그 검색 상위, 브라우저 캐시)."""
    if c.get("read") or not search_cache.exists():
        return
    from topics.fashion.select.browser import blog_search_url
    cache = json.loads(search_cache.read_text(encoding="utf-8"))
    found = ((cache.get(blog_search_url(f"{c['person_key']} {c['item']}")) or {}).get("links") or [])[:search_links]
    own = [f"https://m.blog.naver.com/{p['blog_id']}/{p['log_no']}" for p in c.get("posts") or []]
    c["read"] = [{"blog": u.rsplit("/", 2)[-2], "url": u} for u in M.dedupe_urls(own + found)[:max_texts]]


GOOGLE_PER_QUERY = 12


def google_photos(c: dict[str, Any], work: Path, script_fn: Callable[[Path], tuple[int, str]], date_iso: str,
                  queries: list[dict[str, str]] | None = None) -> list[dict[str, Any]]:
    """연예 Stage 6 구글 이미지 검색(ego/google_images.mjs)을 그대로 부른다. 결과 하나 = 원본 사진 1장.
    2026-12-30 사용자 결정: 모자랄 때만 → 늘 (나연·공효진 글감은 구글을 안 써서 사진 2~4장). 검색어마다 6 → 12개, 탭 2 → 3."""
    scratch = (work / "google" / c["id"]).resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    plan = {"space": f"fashion photos {date_iso} {c['id']}", "out_dir": str(scratch).replace("\\", "/"),
            "results": str(scratch / "results.json").replace("\\", "/"), "delay_ms": 1500, "per_query": GOOGLE_PER_QUERY, "tabs": 3,
            "queries": queries or C.google_queries(c)}
    (scratch / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    rc, _ = script_fn(scratch / "plan.json")
    try:
        raw = json.loads(Path(plan["results"]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for q in raw.get("queries") or []:
        for p in q.get("pages") or []:
            for im in (p.get("images") or [])[:1]:
                out.append({"file": im["file"], "src": im.get("src"), "origin": "google", "blog": p.get("site") or "google",
                            "post_url": p.get("page_url"), "caption": (p.get("title") or "")[:120],
                            "width": im.get("width"), "height": im.get("height")})
    return out


PARALLEL = 5  # 한꺼번에 검수할 글감 수 (2026-12-30 사용자 "동시에 처리 가능한 것들을 묶어서 시간 단축하자")


def run(cands: list[dict[str, Any]], ids: list[str], out: Path, date_iso: str, *, get_page: Callable[[str], str | None],
        browser: Browser | None, reviewer: Reviewer, script_fn: Callable[[Path], tuple[int, str]] | None,
        download_fn: Callable[[str, Path], bool] = C.download, log: Callable[[str], None] = print,
        parallel: int = PARALLEL, query_fn: Callable[[dict[str, Any]], tuple[list[dict[str, str]], str]] | None = None) -> dict[str, Any]:
    """글감마다 [사진 모으기 → 검수]. 모으기는 한 번에 한 글감(네이버·구글 요청 간격, 브라우저 하나),
    검수(LLM)는 글감 여러 개를 같이 돈다. 앞 글감을 검수하는 동안 다음 글감 사진을 모은다."""
    out.mkdir(parents=True, exist_ok=True)
    by_id = {c["id"]: c for c in cands}
    t_all = time.time()
    net = threading.Lock()

    def one(i: str) -> dict[str, Any]:
        c = by_id[i]
        qs, q_by = (query_fn(c) if query_fn and script_fn is not None else (C.google_queries(c), "rule"))  # LLM은 잠금 밖에서
        with net:
            t0 = time.time()
            photos = C.collect_blog(c, get_page, out, download_fn)
            if c.get("type") == "정보형" and browser is not None and (c.get("m1") or {}).get("brand"):
                q = c.get("shop_query") or M.shop_query(c["m1"]["brand"])
                url = shop_search_url(q)
                res = browser.fetch([{"id": c["id"], "url": url}], "photo_shop").get(c["id"]) or {}
                photos += C.collect_shop(c, dict(res, url=url), out, download_fn)
            n_collect = len(photos)
            extra = google_photos(c, out, script_fn, date_iso, qs) if script_fn is not None else []  # 늘 (검수는 한 번에)
            t1 = time.time()
        log(f"  {i}: 블로그·쇼핑 {n_collect}장 + 구글 {len(extra)}장 → 검수 (모으기 {round(t1 - t0)}초)")
        rv = reviewer.review(c, photos + extra, out)
        rv["google_added"] = len(extra)
        rv["google_queries"] = {"by": q_by, "q": [x["q"] for x in qs]}
        rv["collected"] = {"blog": sum(1 for p in photos if p["origin"] == "blog"),
                           "shop": sum(1 for p in photos if p["origin"] == "shop"), "all": n_collect}
        rv["sec_collect"], rv["sec_review"] = round(t1 - t0, 1), round(time.time() - t1, 1)
        rv["sec"] = round(time.time() - t0, 1)
        log(f"  {i} {c['person']} {c['item']}: 모은 {rv['total']}장 → 쓸 {rv['kept']}장 ({rv['decision']}) {rv['rejects']}"
            f" (검수 {rv['sec_review']}초)")
        return rv

    with ThreadPoolExecutor(max_workers=max(1, parallel)) as ex:
        results = list(ex.map(one, ids))
    rep = {"date": date_iso, "ran_at": datetime.now(KST).isoformat(timespec="seconds"), "sec": round(time.time() - t_all, 1),
           "llm_calls": reviewer.calls, "cost_usd": round(reviewer.cost, 4), "items": results}
    (out / "photos.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "photos.md").write_text(to_markdown(rep), encoding="utf-8")
    return rep


def to_markdown(rep: dict[str, Any]) -> str:
    L = [f"# 스타 패션 사진 — {rep['date']}", "", f"- 걸린 시간 {rep['sec']}초 · LLM {rep['llm_calls']}번 · ${rep['cost_usd']}", "",
         "| 글감 | 모은 사진 | 분류 (스타/상품컷/블로거 개인/기타) | 쓸 사진 | 결정 | 빠진 이유 |", "|---|---|---|---|---|---|"]
    for r in rep["items"]:
        k = r["by_kind"]
        kinds = " / ".join(str(k.get(x, 0)) for x in ("스타", "상품컷", "블로거 개인", "기타"))
        pre = k.get("검수 전 탈락", 0)
        L.append(f"| {r['id']} {r['person']} {r['item']} ({r['type']}) | {r['total']} | {kinds}"
                 + (f" (검수 전 탈락 {pre})" if pre else "") + f" | {r['kept']} {r['kept_by_use']} | {r['decision']} | "
                 + ", ".join(f"{a} {b}" for a, b in sorted(r["rejects"].items(), key=lambda x: -x[1])) + " |")
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", required=True)
    ap.add_argument("--candidates", required=True, help="F1~F3 결과 candidates.json")
    ap.add_argument("--ids", required=True, help="글감 id 쉼표 구분 (예: f01,f04)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--history", default=str(ROOT / "data" / "images"), help="우리 사진 이력 폴더 (읽기만)")
    ap.add_argument("--no-google", action="store_true")
    ap.add_argument("--rule-queries", action="store_true", help="구글 검색어를 LLM 대신 규칙으로 만듦 (예전 방식)")
    a = ap.parse_args(argv)
    from common.http_client import HttpClient
    from common.llm import call_claude
    from common.topic import cache_root, out_root
    from stages.stage06_images.search import run_script
    from stages.stage06_images.store import ImageStore
    out = Path(a.out) if a.out else out_root("fashion") / a.date / "photos"
    cands = json.loads(Path(a.candidates).read_text(encoding="utf-8"))
    for c in cands:
        fill_read(c, Path(a.candidates).parent / "browser_blogsearch_by_url.json")
    http = HttpClient(timeout=20, host_min_interval={"m.blog.naver.com": 1.5}, jitter=1.0, user_agent=MOBILE_UA)
    cache = cache_root("fashion") / "select" / "posts"

    def get_page(url: str) -> str | None:
        bid, log_no = url.rsplit("/", 2)[-2:]
        r = http.get_text(url, headers={"Referer": f"https://m.blog.naver.com/{bid}"}, cache_path=cache / f"{bid}_{log_no}.html")
        return r.text if r.ok else None

    history = ImageStore(a.history) if Path(a.history).is_dir() else None
    browser = Browser(out, "fashion photos")
    try:
        rep = run(cands, [x.strip() for x in a.ids.split(",") if x.strip()], out, a.date, get_page=get_page, browser=browser,
                  reviewer=Reviewer(call_claude, history=history), script_fn=None if a.no_google else run_script,
                  query_fn=None if a.rule_queries else (lambda c: C.llm_queries(c, call_claude)))
    finally:
        browser.finish()
        http.close()
    print(to_markdown(rep))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
