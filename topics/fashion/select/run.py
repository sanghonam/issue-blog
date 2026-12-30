# -*- coding: utf-8 -*-
"""스타 패션 글감 고르기 F1~F3 실행기.

  F1 글감 찾기   : topic.yaml 블로그 목록의 최근 글(공개 API) → Haiku 제목 판정(인물·아이템·장면) → 묶음 → 후보
  F2 사실 확인   : 1번 블로그끼리 맞춰 보기(목록 글 + 네이버 블로그 검색 상위 글, 본문 텍스트만)
                   → 장면(2곳 이상·7일 이내) / 브랜드(2곳 이상) 판정
                   2번 정보형만 네이버 쇼핑 검색 → 지금 가격·판매 여부
  F3 고르기      : 점수순 정보형·장면형 목록

결과: out/fashion/{date}/select/ (candidates.json, picks.json, picks.md, select_report.json)

    python topics/fashion/select/run.py --date 2026-12-30
"""
from __future__ import annotations

import argparse
import hashlib
import html as H
import json
import re
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from topics.fashion.select import match as M  # noqa: E402
from topics.fashion.select import prompts as P  # noqa: E402
from topics.fashion.select import skip as SK  # noqa: E402
from topics.fashion.select.browser import Browser, blog_search_url, shop_search_url  # noqa: E402

KST = timezone(timedelta(hours=9))
DEFAULTS = {"lookback_hours": 48, "max_candidates": 18, "per_person": 2, "search_links": 5, "max_texts": 7,
            "scene_days": 7, "need_scene": 2, "need_brand": 2, "llm_workers": 4, "list_cache_min": 90, "model": "claude-haiku-5-5",
            "browser_space": "fashion pick", "title_batch": 60,
            # F2 확인 단계 순서. 새 확인(예: 뉴스)은 이름을 지어 Runner(checks=...)로 넘기고 여기 순서에 넣는다
            "f2_checks": ["blogs", "shop"],
            # 날짜 없는 착장 (2026-12-30 확정): 정보형은 브랜드 확인이면(품절이어도 씀), 장면형은 첫 글이 48시간 안이면. 지난 일 언급이 있으면 뺌
            "undated": {"allow": True, "scene_first_post_hours": 48, "info_needs_sale": False}}
MOBILE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")


# ------------------------------------------------------------------ 기록
class Meter:
    """단계별 걸린 초·LLM 호출·비용."""

    def __init__(self) -> None:
        self.rows: dict[str, dict[str, float]] = {}
        self.lock = threading.Lock()

    def add(self, step: str, sec: float = 0.0, calls: int = 0, cost: float = 0.0) -> None:
        with self.lock:
            r = self.rows.setdefault(step, {"sec": 0.0, "llm_calls": 0, "cost_usd": 0.0})
            r["sec"] += sec
            r["llm_calls"] += calls
            r["cost_usd"] += cost

    def wall(self, step: str, t0: float) -> None:
        """단계 전체 벽시계 시간 (동시 실행이라 LLM 초를 더하면 실제보다 길다)."""
        with self.lock:
            self.rows.setdefault(step, {"sec": 0.0, "llm_calls": 0, "cost_usd": 0.0})["wall_sec"] = round(time.time() - t0, 1)

    def dump(self) -> dict[str, Any]:
        return {k: {kk: (round(vv, 4) if kk == "cost_usd" else round(vv, 1) if isinstance(vv, float) else vv)
                    for kk, vv in v.items()} for k, v in self.rows.items()}


# ------------------------------------------------------------------ 글 HTML → 텍스트 (순수)
def post_text(page: str) -> tuple[str, str | None]:
    """m.blog 글 HTML → (본문 텍스트, 발행 시각 ISO)."""
    start = page.find('<div class="se-main-container">')
    body = page[start:] if start >= 0 else ""
    end = body.find('<div class="_checkVisible"')
    body = body[:end] if end > 0 else body
    body = re.sub(r"<script.*?</script>|<style.*?</style>", "", body, flags=re.S)
    lines = []
    for p in re.findall(r"<p [^>]*class=\"se-text-paragraph[^\"]*\"[^>]*>(.*?)</p>", body, re.S):
        t = H.unescape(re.sub(r"<[^>]+>", "", p)).replace("\u200b", "").replace("\xa0", " ")
        t = re.sub(r"\s+", " ", t).strip()
        if t:
            lines.append(t)
    m = re.search(r'addDate\s*=\s*"(\d{12,})"', page)
    posted = datetime.fromtimestamp(int(m.group(1)) / 1000, KST).isoformat(timespec="minutes") if m else None
    return "\n".join(lines), posted


def ts_date(ms: int | None) -> str | None:
    if not ms:
        return None
    return datetime.fromtimestamp(ms / 1000, KST).date().isoformat()


def window_end(date_iso: str, now: datetime) -> datetime:
    """그날 글을 볼 끝 시각: 오늘이면 지금, 지난 날짜면 그다음 날 0시."""
    end = datetime.fromisoformat(date_iso).replace(tzinfo=KST) + timedelta(days=1)
    return min(end, now)


def in_window(posts: list[dict[str, Any]], end: datetime, hours: int) -> list[dict[str, Any]]:
    out = []
    for p in posts:
        try:
            t = datetime.fromisoformat(p.get("added_at") or "")
        except ValueError:
            continue
        if end - timedelta(hours=hours) <= t <= end:
            out.append(p)
    return out


# ------------------------------------------------------------------ 실행기
class Runner:
    def __init__(self, date_iso: str, out: Path, cache: Path, blogs: list[dict[str, Any]], settings: dict[str, Any], *,
                 http: Any = None, llm: Callable[..., Any] | None = None, browser: Browser | None = None,
                 now: datetime | None = None, log: Callable[[str], None] = print,
                 checks: dict[str, Callable[["Runner", list[dict[str, Any]]], None]] | None = None,
                 skip_persons: list[str] | None = None) -> None:
        self.date_iso, self.out, self.cache = date_iso, Path(out), Path(cache)
        self.blogs = [b for b in blogs if b.get("enabled", True)]
        self.ops = {b["id"]: b["same_operator"] for b in blogs if b.get("same_operator")}
        self.s = {**DEFAULTS, **(settings or {})}
        self.s["undated"] = {**DEFAULTS["undated"], **((settings or {}).get("undated") or {})}
        self.http, self._llm, self.browser = http, llm, browser
        self.now = now or datetime.now(KST)
        self.today = M.today_from(date_iso)
        self.end = window_end(date_iso, self.now)
        self.log = log
        self.meter = Meter()
        self._pages: dict[str, str | None] = {}
        # F2 확인 단계: 이름 → fn(runner, 후보 목록). 단계는 c["m1"]·c["type"]을 고칠 수 있다.
        # "blogs"(1번)가 m1·type을 처음 만들고, "shop"(2번)은 type이 정보형인 후보만 본다.
        # 둘 사이에 끼우는 단계는 m1을 고친 뒤 runner.retype(c)로 글 모양을 다시 정한다.
        self.checks: dict[str, Callable[[Runner, list[dict[str, Any]]], None]] = {
            "blogs": Runner.f2_blogs, "shop": Runner.f2_shop, **(checks or {})}
        self.stats: dict[str, int] = {}
        self.reused = 0   # 지난 회차 판정을 다시 쓴 후보 수
        self.skip_persons = {SK._norm(p) for p in (skip_persons or []) if str(p).strip()}   # 최근에 발행한 인물
        self.rejected_path = self.cache / "rejected.json"
        self.skipped: list[dict[str, Any]] = []
        self.fresh = False   # 이번 회차에 F1을 돌렸는가 (그때만 탈락 기록을 남긴다)
        self.out.mkdir(parents=True, exist_ok=True)

    # ---------------- 공통
    def llm(self, step: str, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any] | None:
        call = self._llm
        if call is None:
            from common.llm import call_claude as call
        for _ in range(2):
            t = time.time()
            r = call(system=system, user=user, schema=schema, model=self.s["model"], effort="low", timeout=300)
            self.meter.add(step, time.time() - t, 1, getattr(r, "cost_usd", 0.0) or 0.0)
            if getattr(r, "ok", False) and isinstance(r.data, dict):
                return r.data
        return None

    def pmap(self, fn: Callable[[Any], Any], items: list[Any]) -> list[Any]:
        with ThreadPoolExecutor(max_workers=max(1, int(self.s["llm_workers"]))) as ex:
            return list(ex.map(fn, items))

    def get(self, url: str, cache_path: Path) -> str | None:
        """같은 주소는 한 번만 받는다 (후보 여러 개가 같은 글을 볼 때)."""
        if url not in self._pages:
            # 네이버 블로그 API는 그 블로그 주소를 Referer로 줘야 받는다 (m.naver.com이면 403)
            m = re.search(r"m\.blog\.naver\.com/(?:api/blogs/)?([\w-]+)", url)
            ref = f"https://m.blog.naver.com/{m.group(1)}" if m else "https://m.blog.naver.com/"
            r = self.http.get_text(url, headers={"Referer": ref}, cache_path=cache_path)
            self._pages[url] = r.text if getattr(r, "ok", False) and r.text else None
        return self._pages[url]

    # ---------------- F1
    def recent_posts(self) -> list[dict[str, Any]]:
        t0 = time.time()
        end = window_end(self.date_iso, self.now)
        posts = []
        for b in self.blogs:
            bid = b["id"]
            lf = self.cache / "lists" / self.date_iso / f"{bid}.json"
            if lf.exists() and time.time() - lf.stat().st_mtime > float(self.s["list_cache_min"]) * 60:
                lf.unlink()      # 같은 날 뒤 회차가 아침 목록을 그대로 쓰지 않게 (새 글을 못 봄)
            txt = self.get(f"https://m.blog.naver.com/api/blogs/{bid}/post-list?categoryNo=0&itemCount=30&page=1",
                           self.cache / "lists" / self.date_iso / f"{bid}.json")
            try:
                items = ((json.loads(txt) or {}).get("result") or {}).get("items") or [] if txt else []
            except ValueError:
                items = []
            rows = [{"blog_id": bid, "log_no": it.get("logNo"), "title": it.get("titleWithInspectMessage") or "",
                     "added_at": datetime.fromtimestamp(it["addDate"] / 1000, KST).isoformat() if it.get("addDate") else None,
                     "category": it.get("categoryName")} for it in items]
            posts += in_window(rows, end, int(self.s["lookback_hours"]))
        self.meter.add("F1 글 목록", time.time() - t0)
        return posts

    def f1(self) -> list[dict[str, Any]]:
        posts = self.recent_posts()
        t0 = time.time()
        n = int(self.s["title_batch"])
        batches = [posts[i:i + n] for i in range(0, len(posts), n)]

        def label(k_batch: tuple[int, list[dict[str, Any]]]) -> list[dict[str, Any]]:
            k, batch = k_batch
            user = "\n".join(f"{k * n + j}. {p['title']}" for j, p in enumerate(batch))
            return (self.llm("F1 제목 판정", P.TITLE_SYS, user, P.TITLE_SCHEMA) or {}).get("labels") or []

        labels = [x for part in self.pmap(label, list(enumerate(batches))) for x in part]
        self.meter.wall("F1 제목 판정", t0)
        groups = M.group_titles(labels, posts)
        rejected = SK.load(self.rejected_path, self.today)
        self.skipped = []
        cands = M.pick_candidates(groups, int(self.s["max_candidates"]), int(self.s["per_person"]),
                                  skip=lambda d: SK.why_skip(d, self.skip_persons, rejected), skipped=self.skipped)
        self.stats = {"posts": len(posts), "groups": len(groups), "groups_2plus": sum(1 for g in groups if len(g["blogs"]) >= 2),
                      "candidates": len(cands), "skipped": len(self.skipped)}
        self.fresh = True
        self.log(f"F1: 먼저 뺀 묶음 {len(self.skipped)}개 " + str(dict(Counter(x["why"].split(":")[0] for x in self.skipped))))
        self.log(f"F1: 글 {len(posts)}개 → 묶음 {len(groups)}개(2곳 이상 {self.stats['groups_2plus']}) → 후보 {len(cands)}개")
        return cands

    # ---------------- F2 1번
    def f2_blogs(self, cands: list[dict[str, Any]]) -> None:
        t0 = time.time()
        jobs = [{"id": c["id"], "url": blog_search_url(f"{c['person_key']} {c['item']}")} for c in cands]
        res = self.browser.fetch(jobs, "blogsearch") if jobs else {}
        self.meter.add("F2-1 블로그 검색(브라우저)", time.time() - t0)
        t0 = time.time()
        texts: dict[str, list[tuple[str, str, str | None]]] = {}
        for c in cands:
            c["read"] = []   # 읽은 글 (사진 단계가 같은 글에서 사진을 찾는다)
            own = [f"https://m.blog.naver.com/{p['blog_id']}/{p['log_no']}" for p in c["posts"]]
            found = ((res.get(c["id"]) or {}).get("links") or [])[: int(self.s["search_links"])]
            got = []
            for u in M.dedupe_urls(own + found)[: int(self.s["max_texts"])]:
                bid, log_no = u.rsplit("/", 2)[-2:]
                page = self.get(u, self.cache / "posts" / f"{bid}_{log_no}.html")
                if page:
                    txt, posted = post_text(page)
                    if txt:
                        got.append((bid, txt[:3000], posted))
                        c.setdefault("read", []).append({"blog": bid, "url": u, "posted": posted})
            texts[c["id"]] = got
        self.meter.add("F2-1 블로그 본문 읽기(HTTP)", time.time() - t0)
        t0 = time.time()

        def check(c: dict[str, Any]) -> dict[str, Any]:
            got = texts[c["id"]]
            user = (f"연예인: {c['person']}\n아이템: {c['item']}\n기준 장면(제목에서 짐작): {c['scene']}\n\n"
                    + "\n\n".join(f"[B{k}] ({bid}, 발행 {(posted or '모름')[:10]})\n{txt}" for k, (bid, txt, posted) in enumerate(got, 1)))
            # 읽은 글이 지난 회차와 같으면 판정을 다시 쓴다 (같은 장면을 회차마다 다시 묻지 않게, 2026-12-31)
            key = hashlib.sha1("\n".join([str(self.s["model"]), P.CHECK_SYS, user]).encode("utf-8")).hexdigest()
            cf = self.cache / "checks" / f"{key}.json"
            d = None
            if got and cf.exists():
                try:
                    d = json.loads(cf.read_text(encoding="utf-8"))
                    self.reused += 1
                except ValueError:
                    d = None
            if d is None and got:
                d = self.llm("F2-1 맞춰 보기(LLM)", P.CHECK_SYS, user, P.CHECK_SCHEMA)
                if d:
                    cf.parent.mkdir(parents=True, exist_ok=True)
                    cf.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            d = d or {"claims": []}
            names = {f"B{k}": bid for k, (bid, _, _) in enumerate(got, 1)}
            posted = {f"B{k}": p for k, (_, _, p) in enumerate(got, 1)}
            by_blog = {bid: p for bid, _, p in got}
            for cl in d.get("claims") or []:
                lab = cl.get("blog") or ""
                b = re.match(r"\s*(B\d+)", lab)
                cl["blog"] = M.claim_blog(lab, names)
                # LLM이 'B3' 대신 블로그 아이디로 답할 때도 발행일을 붙인다
                cl["posted"] = (posted.get(b.group(1)) if b else None) or by_blog.get(cl["blog"])
            return d

        for c, d in zip(cands, self.pmap(check, cands)):
            c["n_texts"] = len(texts[c["id"]])
            c["scene_used"] = d.get("scene_used") or ""
            c["claims"] = d.get("claims") or []
            c["m1"] = M.decide(c["claims"], self.ops, self.today, int(self.s["scene_days"]),
                               int(self.s["need_scene"]), int(self.s["need_brand"]), end=self.end, undated=self.s["undated"])
            c["type"] = M.final_type(c["m1"])
        self.meter.wall("F2-1 맞춰 보기(LLM)", t0)
        self.stats["checks_reused"] = self.reused
        self.log(f"F2-1: 후보 {len(cands)}개 중 {self.reused}개는 지난 판정 다시 씀")

    def retype(self, c: dict[str, Any]) -> None:
        """m1을 고친 확인 단계가 부른다: 장면 신선도·통과와 글 모양(정보형/장면형/탈락)을 다시 계산."""
        M.refresh_scene(c["m1"], self.today, int(self.s["scene_days"]), int(self.s["need_scene"]))
        c["type"] = M.final_type(c["m1"])

    # ---------------- F2 2번
    def f2_shop(self, cands: list[dict[str, Any]]) -> None:
        info = [c for c in cands if c.get("type") == "정보형"]
        t0 = time.time()
        for c in info:
            c["shop_query"] = M.shop_query(c["m1"]["brand"])
        res = self.browser.fetch([{"id": c["id"], "url": shop_search_url(c["shop_query"])} for c in info], "shop") if info else {}
        self.meter.add("F2-2 쇼핑 검색(브라우저)", time.time() - t0)
        t0 = time.time()

        def judge(c: dict[str, Any]) -> dict[str, Any]:
            r = res.get(c["id"]) or {}
            if not r.get("ok"):
                return {"found": False, "same": False, "error": r.get("error") or "브라우저 결과 없음"}
            b = c["m1"]["brand"]
            user = (f"찾는 제품: {b.get('brand')} ({b.get('brand_en')}) {b.get('product')}\n블로그에 적힌 가격: {b.get('price')}\n\n"
                    f"[쇼핑 검색 화면]\n{(r.get('text') or '')[:6000]}")
            return self.llm("F2-2 쇼핑 판정(LLM)", P.SHOP_SYS, user, P.SHOP_SCHEMA) or {"found": False, "same": False}

        for c, d in zip(info, self.pmap(judge, info)):
            c["m2"] = d
            on_sale = bool(d.get("same") and not d.get("sold_out"))
            if c["m1"].get("needs_sale"):
                c["type"] = M.after_sale_check(c["m1"], on_sale)
            c["price"] = shop_price(d, c["m1"], self.today)
        self.meter.wall("F2-2 쇼핑 판정(LLM)", t0)

    # ---------------- F3
    def f3(self, cands: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        picks: dict[str, list[dict[str, Any]]] = {"정보형": [], "장면형": []}
        for c in cands:
            if not c.get("type"):
                continue
            c["score"] = M.score(c)
            b = c["m1"]["brand"] or {}
            picks[c["type"]].append({
                "id": c["id"], "person": c["person"], "item": c["item"], "scene": c.get("scene_used") or c["scene"],
                "scene_date": c["m1"]["scene_date"], "score": c["score"]["합계"], "list_blogs": c["blogs"],
                "scene_blogs": c["m1"]["scene_blogs"], "dated": c["m1"]["dated"],
                "first_post_hours": c["m1"]["first_post_hours"],
                **({"brand": b.get("brand") or b.get("brand_en"), "brand_en": b.get("brand_en"), "product": b.get("product"),
                    "brand_support": b.get("support"), "price": c.get("price")} if c["type"] == "정보형" else {}),
                "sources": sorted({cl["blog"] for cl in c["claims"] if cl.get("about") and cl.get("same_scene")}),
            })
        for k in picks:
            picks[k].sort(key=lambda x: -x["score"])
        return picks

    # ---------------- 한 바퀴
    def rejudge(self, cands: list[dict[str, Any]]) -> None:
        """LLM·브라우저 없이 저장된 F2 결과(claims·m2)에 지금 규칙(topic.yaml 값)을 다시 적용한다. 기준값 조정용."""
        for c in cands:
            c["m1"] = M.decide(c["claims"], self.ops, self.today, int(self.s["scene_days"]),
                               int(self.s["need_scene"]), int(self.s["need_brand"]), end=self.end, undated=self.s["undated"])
            c["type"] = M.final_type(c["m1"])
            m2 = c.get("m2")
            if c["type"] == "정보형" and m2 is None:
                c["type"] = "장면형" if c["m1"].get("first_post_ok") and not c["m1"].get("old_evidence") else None
                c["note"] = "쇼핑 확인 기록 없음 (--rejudge)"
            elif c["m1"].get("needs_sale") and c["type"] == "정보형":
                c["type"] = M.after_sale_check(c["m1"], bool(m2.get("same") and not m2.get("sold_out")))
            if c["type"] == "정보형" and m2 is not None:
                c["price"] = shop_price(m2, c["m1"], self.today)
            elif c["type"] != "정보형":
                c.pop("price", None)

    def run(self, cands: list[dict[str, Any]] | None = None, rejudge: bool = False) -> dict[str, Any]:
        """cands를 주면 F1을 건너뛰고 그 후보로 F2·F3만 (지난 후보에 새 규칙 다시 적용).
        rejudge=True면 F2도 다시 하지 않고 저장된 판정에 규칙만 다시 적용."""
        t_all = time.time()
        if rejudge:
            self.stats = {"posts": sum(len(c["posts"]) for c in cands), "groups": len(cands), "groups_2plus": 0,
                          "candidates": len(cands)}
            self.rejudge(cands)
            return self.finish(cands, t_all)
        try:
            if cands is None:
                cands = self.f1()
            else:
                cands = [reuse_candidate(c, k) for k, c in enumerate(cands, 1)]
                self.stats = {"posts": sum(len(c["posts"]) for c in cands), "groups": len(cands), "groups_2plus": 0,
                              "candidates": len(cands)}
            for name in self.s["f2_checks"]:
                self.checks[name](self, cands)
        finally:
            if self.browser:
                self.browser.finish()
        return self.finish(cands, t_all)

    def finish(self, cands: list[dict[str, Any]], t_all: float) -> dict[str, Any]:
        picks = self.f3(cands)
        dropped = Counter(drop_reason(c["m1"], int(self.s["need_scene"])) for c in cands if not c.get("type"))
        info = [c for c in cands if c.get("type") == "정보형"]
        if self.fresh:   # 고르기에서 떨어진 장면은 새 글이 올라올 때까지 다시 확인하지 않는다
            SK.remember(self.rejected_path, self.today,
                        [(c, drop_reason(c["m1"], int(self.s["need_scene"]))) for c in cands if not c.get("type")])
        report = {
            "skipped_groups": self.skipped,
            "date": self.date_iso, "ran_at": self.now.isoformat(timespec="seconds"), "total_sec": round(time.time() - t_all, 1),
            **self.stats,
            "picks": {k: len(v) for k, v in picks.items()},
            "expected_info_became_scene": sum(1 for c in cands if c["expected"] == "정보형" and c.get("type") == "장면형"),
            "dropped": dict(dropped),
            "shop": {"checked": len(info), "same": sum(1 for c in info if (c.get("m2") or {}).get("same")),
                     "sold_out": sum(1 for c in info if (c.get("m2") or {}).get("sold_out")),
                     "blog_price_used": sum(1 for c in info if (c.get("price") or {}).get("source") == "blog")},
            "steps": self.meter.dump(),
            "llm_calls": sum(v["llm_calls"] for v in self.meter.rows.values()),
            "cost_usd": round(sum(v["cost_usd"] for v in self.meter.rows.values()), 4),
        }
        (self.out / "candidates.json").write_text(json.dumps(cands, ensure_ascii=False, indent=1), encoding="utf-8")
        (self.out / "picks.json").write_text(json.dumps(picks, ensure_ascii=False, indent=1), encoding="utf-8")
        (self.out / "select_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        (self.out / "picks.md").write_text(to_markdown(picks, report), encoding="utf-8")
        return report


def shop_price(m2: dict[str, Any], m1: dict[str, Any], today) -> dict[str, Any]:
    """쇼핑 판정 → 글쓰기 재료: 가격 + 판매 상태(판매 중 / 품절 / 검색 안 됨). 2026-12-30: 품절이어도 글감에서 빼지 않는다.

    판매 중: 쇼핑 값(공식 판매처 > 최저가) '○월 ○일 네이버 쇼핑 기준'.
    품절: 쇼핑에 값이 남아 있으면 그 값, 없으면 블로그 값. 상태 문구 '○월 ○일 기준 품절'.
    검색 안 됨: 블로그 값 '○월 ○일 블로그 글 기준'.
    """
    day = f"{today.month}월 {today.day}일"
    shop_won = M.parse_won(m2.get("official_price")) or M.parse_won(m2.get("low_price"))
    blog_won, blog_day = m1.get("blog_price"), M.to_date(m1.get("blog_price_date"))
    if m2.get("same") and not m2.get("sold_out"):
        status, st_text = "판매 중", f"{day} 기준 판매 중"
    elif m2.get("same"):
        status, st_text = "품절", f"{day} 기준 품절"
    else:
        status, st_text = "검색 안 됨", f"{day} 네이버 쇼핑에서 찾지 못함"
    if status != "검색 안 됨" and shop_won:
        won, source, text = shop_won, "shop", M.price_text(shop_won, "shop", today)
    else:
        won, source, text = blog_won, "blog", M.price_text(blog_won, "blog", blog_day)
    return {"won": won, "source": source, "as_of": today.isoformat() if source == "shop" else m1.get("blog_price_date"),
            "text": text, "status": status, "status_text": st_text, "seller": m2.get("seller") or None,
            "sold_out": status == "품절"}


def reuse_candidate(c: dict[str, Any], k: int) -> dict[str, Any]:
    """지난 실행의 후보에서 F1 결과만 남긴다 (F2 결과는 버림). 예전 F2 비교 시험 모양도 받는다."""
    keep = {x: c[x] for x in ("person", "item", "scene", "posts", "blogs", "info_hint", "person_key", "kind") if x in c}
    keep["person_key"] = c.get("person_key") or M.norm_person(c["person"])
    keep["kind"] = c.get("kind") or M.item_kind(c["item"])
    keep["blogs"] = keep.get("blogs") or sorted({p["blog_id"] for p in c["posts"]})
    keep["info_hint"] = bool(keep.get("info_hint"))
    keep["id"] = c.get("id") or f"f{k:02d}"
    keep["expected"] = c.get("expected") or ("정보형" if keep["info_hint"] else "장면형")
    return keep


def brand_product(brand: str | None, product: str | None) -> str:
    """제품명이 이미 브랜드로 시작하면 브랜드를 한 번만 ('휠라 휠라 …' 막기)."""
    b, p = (brand or "").strip(), (product or "").strip()
    return p if b and p.lower().startswith(re.sub(r"\s*\(.*", "", b).lower()) else f"{b} {p}".strip()


def drop_reason(m1: dict[str, Any], need_scene: int) -> str:
    if m1["scene_blogs"] < need_scene:
        return "장면 일치 블로그 부족"
    if m1.get("scene_date"):
        return "장면 날짜 오래됨"
    if m1.get("old_evidence"):
        return "날짜 없음·지난 일 언급"
    if m1.get("sale_failed"):
        return "날짜 없음·판매 중 아님·첫 글 48시간 넘음"
    if (m1.get("undated_rule") or {}).get("allow"):
        return "날짜 없음·첫 글 48시간 넘음"
    return "장면 날짜 모름"


def to_markdown(picks: dict[str, list[dict[str, Any]]], rep: dict[str, Any]) -> str:
    out = [f"# 스타 패션 글감 — {rep['date']}", "",
           f"- 목록 글 {rep['posts']}개 → 묶음 {rep['groups']}개 → 후보 {rep['candidates']}개 → **정보형 {rep['picks']['정보형']} · 장면형 {rep['picks']['장면형']}**",
           f"- 걸린 시간 {rep['total_sec']}초 · LLM {rep['llm_calls']}번 · ${rep['cost_usd']}", "",
           "## 정보형", "", "| 점수 | 인물 | 아이템 | 장면(날짜) | 브랜드·제품 (블로그 수) | 가격 | 판매 |", "|---|---|---|---|---|---|---|"]
    for p in picks["정보형"]:
        out.append(f"| {p['score']} | {p['person']} | {p['item']} | {p['scene'][:24]} ({p['scene_date']}) | "
                   f"{brand_product(p['brand'], p['product'])} ({p['brand_support']}) | {(p.get('price') or {}).get('text') or '–'} | {(p.get('price') or {}).get('status_text') or '–'} |")
    out += ["", "## 장면형", "", "| 점수 | 인물 | 아이템 | 장면(날짜) | 같은 장면 블로그 |", "|---|---|---|---|---|"]
    for p in picks["장면형"]:
        out.append(f"| {p['score']} | {p['person']} | {p['item']} | {p['scene'][:30]} ({p['scene_date']}) | {p['scene_blogs']} |")
    return "\n".join(out) + "\n"


def load_topic_yaml() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    import yaml
    d = yaml.safe_load((ROOT / "topics" / "fashion" / "topic.yaml").read_text(encoding="utf-8")) or {}
    return d.get("blogs") or [], ((d.get("settings") or {}).get("select") or {})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default="today", help="YYYY-MM-DD 또는 today")
    ap.add_argument("--out", default=None, help="기본 out/fashion/{date}/select")
    ap.add_argument("--max-candidates", type=int, default=None)
    ap.add_argument("--candidates", default=None, help="지난 candidates.json으로 F2·F3만 다시 (F1 건너뜀)")
    ap.add_argument("--skip-persons", default="", help="후보에서 먼저 뺄 인물(쉼표로). 최근에 발행한 인물")
    ap.add_argument("--rejudge", action="store_true", help="--candidates의 저장된 F2 판정에 규칙만 다시 (LLM·브라우저 없음)")
    a = ap.parse_args(argv)
    now = datetime.now(KST)
    date_iso = now.date().isoformat() if a.date == "today" else date.fromisoformat(a.date).isoformat()
    blogs, settings = load_topic_yaml()
    if a.max_candidates:
        settings["max_candidates"] = a.max_candidates
    from common.http_client import HttpClient
    from common.topic import cache_root, out_root
    out = Path(a.out) if a.out else out_root("fashion") / date_iso / "select"
    cache = cache_root("fashion") / "select"
    http = HttpClient(timeout=20, host_min_interval={"m.blog.naver.com": 1.5}, jitter=1.0, user_agent=MOBILE_UA)
    s = {**DEFAULTS, **settings}
    try:
        given = json.loads(Path(a.candidates).read_text(encoding="utf-8")) if a.candidates else None
        r = Runner(date_iso, out, cache, blogs, settings, http=http, browser=None if a.rejudge else Browser(out, s["browser_space"]),
                   now=now, skip_persons=a.skip_persons.split(",")).run(given, rejudge=a.rejudge)
    finally:
        http.close()
    print(json.dumps({k: r[k] for k in ("posts", "candidates", "picks", "dropped", "shop", "total_sec", "llm_calls", "cost_usd")},
                     ensure_ascii=False))
    print(f"→ {out / 'picks.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
