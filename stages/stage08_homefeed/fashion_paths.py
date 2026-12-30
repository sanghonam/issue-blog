# -*- coding: utf-8 -*-
"""연예 패션 기사 → '누가 무엇을 입었나' 사례 → 제품 찾기 3경로 비교 실험 (조사용, 2026-12-30).

경로
  1 기사: 기사 본문이 브랜드·제품명을 밝혔나 (Haiku 추출)
  2 쇼핑: 네이버 쇼핑 검색 `{인물} 착용` 결과 상품명에 이 옷이 있나 (Haiku 판단)
  3 블로그: 네이버 블로그 검색 `{인물} {아이템}` 상위 글 본문(텍스트만)이 말한 브랜드 — 2곳 이상 일치할 때만 답

사용 (프로젝트 루트):
  python stages/stage08_homefeed/fashion_paths.py run --out data/fashion_paths/2026-12-30
  python stages/stage08_homefeed/fashion_paths.py score --out data/fashion_paths/2026-12-30

- 검색 화면은 ego-browser(사용자 ego lite 프로필)로 천천히 연다. 네이버 검색은 일반 HTTP 요청을 403·418로 막는다.
- 블로그 본문은 m.blog.naver.com 공개 HTML을 HTTP로 받는다(1.5초 간격). 사진은 받지 않는다.
- 남의 글·기사 본문은 out 폴더(data/, 커밋 안 함)에만 둔다. 결과 표에는 브랜드·제품명과 짧은 근거만 남긴다.
- 단계마다 결과를 JSON으로 저장해, 다시 돌리면 이미 한 단계는 건너뛴다.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import random
import re
import subprocess
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common.jsonl import write_json  # noqa: E402

MODEL = "claude-haiku-5-5"
SPACE = "fashion source paths test"
NEWS_QUERIES = ["공항패션", "사복 패션", "착용 브랜드", "착용 가방", "셀럽 패딩", "코트 패션 배우",
                "니트 패션 착용", "가격 화제 패션", "인스타 패션 근황", "데일리룩 공개"]
NEWS_URL = "https://search.naver.com/search.naver?where=news&sort=1&query={q}"
SHOP_URL = "https://search.shopping.naver.com/ns/search?query={q}"
BLOG_URL = "https://search.naver.com/search.naver?where=blog&query={q}"
TITLE_HINT = re.compile(r"패션|룩|착용|공항|코디|사복|패딩|코트|니트|가방|백\b|재킷|자켓|원피스|드레스|슈즈|운동화|부츠|모자|비니|머플러|목도리|"
                        r"선글라스|안경|액세서리|주얼리|목걸이|귀걸이|브랜드|가격|OOTD|데일리", re.I)
MAX_ARTICLES = 45
MAX_CASES = 35
BLOGS_PER_CASE = 4


# ------------------------------------------------------------------ 브라우저 (ego-browser)
EGO_TEMPLATE = r"""
const fs = await import("node:fs/promises");
const JOBS = __JOBS__;
const OUT = __OUT__;
const entry = (await listTaskSpaces()).find((s) => s.name === __SPACE__);
const task = !entry ? await createTaskSpace(__SPACE__)
  : entry.ownership === "user" ? await claimTaskSpace(__SPACE__)
  : entry.ownership === "agentDelegatedToUser" ? await takeOverTaskSpace(__SPACE__)
  : await useTaskSpace(__SPACE__);
const page = task.page("p1");
const results = [];
const { targetInfo } = await page.cdp("Target.getTargetInfo");
const denyPrompts = async (url) => {  // 언론사 페이지의 알림 허용 창이 작업을 멈추게 해서, 열기 전에 '거부'로 둔다
  for (const name of ["notifications", "geolocation"]) {
    try {
      await page.cdp("Browser.setPermission", { permission: { name }, setting: "denied", origin: new URL(url).origin, browserContextId: targetInfo.browserContextId });
    } catch (e) {}
  }
};
for (const job of JOBS) {
  try {
    await denyPrompts(job.url);
    await page.goto(job.url, { timeout: 30000 });
    await page.waitForTimeout(1800 + Math.floor(Math.random() * 1500));
    const r = await page.evaluate((kind) => {
      const pick = () => document.querySelector("article, #dic_area, #newsct_article, #articleBody, #article-view-content-div, .article_body, .article-body, .news_body, #CmAdContent") || document.body;
      if (kind === "news") {
        const items = new Map();
        for (const a of document.querySelectorAll("a")) {
          const t = (a.textContent || "").replace(/새 창 열림/g, "").trim();
          const h = a.href || "";
          if (!/^https?:/.test(h) || /naver\.com|naver\.net|tivan|keep\./.test(h.replace(/^https?:\/\/(n\.news|m\.entertain|entertain)\.naver\.com/, "NEWS"))) continue;
          if (t.length < 12 || t.length > 300) continue;
          const it = items.get(h) || { url: h, title: "", snippet: "" };
          if (!it.title && t.length <= 120) it.title = t; else if (t.length > it.snippet.length) it.snippet = t;
          items.set(h, it);
        }
        return { items: [...items.values()].filter((x) => x.title) };
      }
      const root = kind === "page" ? pick() : document.body;
      const text = (root.innerText || "").replace(/\n{2,}/g, "\n");
      const links = [...document.querySelectorAll("a")].map((a) => a.href).filter((h) => /blog\.naver\.com\/[\w-]+\/\d{9,}/.test(h));
      return { text: text.slice(0, kind === "page" ? 9000 : 7000), links: [...new Set(links)].slice(0, 12), title: document.title };
    }, job.kind);
    results.push({ id: job.id, ok: true, ...r });
  } catch (e) {
    results.push({ id: job.id, ok: false, error: String(e).slice(0, 200) });
    if (/permission prompt|user now controls/i.test(String(e))) { await fs.writeFile(OUT, JSON.stringify(results), "utf8"); break; }
  }
  await fs.writeFile(OUT, JSON.stringify(results), "utf8");
}
console.log("done", results.length, results.filter((r) => r.ok).length);
"""


def ego_round(jobs: list[dict[str, Any]], work: Path, tag: str, chunk: int = 20) -> dict[str, dict[str, Any]]:
    """jobs [{id,url,kind}] → {id: 결과}. 이미 받은 id는 건너뛴다(work/{tag}.json 캐시)."""
    cache_f = work / f"browser_{tag}.json"
    done: dict[str, dict[str, Any]] = json.loads(cache_f.read_text(encoding="utf-8")) if cache_f.exists() else {}
    todo = [j for j in jobs if j["id"] not in done or not done[j["id"]].get("ok")]
    for i in range(0, len(todo), chunk):
        part = todo[i:i + chunk]
        out = work / f"_ego_{tag}_{i}.json"
        script = (EGO_TEMPLATE.replace("__JOBS__", json.dumps(part, ensure_ascii=False))
                  .replace("__OUT__", json.dumps(out.as_posix())).replace("__SPACE__", json.dumps(SPACE, ensure_ascii=False)))
        sf = work / f"_ego_{tag}_{i}.mjs"
        sf.write_text(script, encoding="utf-8")
        with sf.open("rb") as fh:
            p = subprocess.run(["ego-browser", "nodejs"], stdin=fh, capture_output=True, timeout=900)
        print(f"  [{tag}] {i + len(part)}/{len(todo)}", (p.stdout or b"").decode("utf-8", "replace").strip()[-160:], flush=True)
        if out.exists():
            for r in json.loads(out.read_text(encoding="utf-8")):
                done[r["id"]] = r
            write_json(cache_f, done)
    return done


def ego_finish() -> None:
    script = f'const t = await useTaskSpace({json.dumps(SPACE, ensure_ascii=False)}); await t.finish({{ keep: [] }});'
    subprocess.run(["ego-browser", "nodejs"], input=script.encode("utf-8"), capture_output=True, timeout=120)


# ------------------------------------------------------------------ 순수 함수 (테스트 대상)
def norm_brand(s: str | None) -> str:
    """브랜드 비교용: 소문자·영숫자·한글만. '바잘(VARZAR)'처럼 괄호 안 영문이 있으면 영문을 쓴다."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", s)
    m = re.search(r"\(([A-Za-z][A-Za-z0-9 .&'\-]+)\)", s)
    if m:
        s = m.group(1)
    return re.sub(r"[^0-9a-z가-힣]", "", s.lower())


def brand_key(claim: dict[str, Any] | None) -> str:
    if not claim:
        return ""
    return norm_brand(claim.get("brand_en")) or norm_brand(claim.get("brand"))


def brand_keys(claim: dict[str, Any] | None) -> set[str]:
    """비교용 키 모음: 영문·한글 표기 둘 다 (한쪽만 영문을 적어도 맞출 수 있게)."""
    if not claim:
        return set()
    return {k for k in (norm_brand(claim.get("brand_en")), norm_brand(claim.get("brand"))) if k}


def same_brand(a: str, b: str) -> bool:
    return bool(a and b) and (a == b or (min(len(a), len(b)) >= 3 and (a in b or b in a)))


def same_claim(a: set[str] | dict[str, Any] | None, b: set[str] | dict[str, Any] | None) -> bool:
    ka = a if isinstance(a, set) else brand_keys(a)
    kb = b if isinstance(b, set) else brand_keys(b)
    return any(same_brand(x, y) for x in ka for y in kb)


def blog_consensus(claims: list[dict[str, Any]], need: int = 2) -> dict[str, Any] | None:
    """블로그 여러 곳의 주장 중 같은 브랜드를 need곳 이상이 말하면 그 주장(가장 자세한 것)을 답으로."""
    keyed = [c for c in claims if brand_keys(c)]
    best: tuple[int, dict[str, Any]] | None = None
    for c in keyed:
        n = len({c2.get("blog") for c2 in keyed if same_claim(c, c2)})
        if n >= need and (best is None or n > best[0] or (n == best[0] and len(c.get("product") or "") > len(best[1].get("product") or ""))):
            best = (n, c)
    if not best:
        return None
    return dict(best[1], support=best[0])


def is_fashion_title(title: str) -> bool:
    return bool(TITLE_HINT.search(title or ""))


def case_key(person: str, item: str) -> str:
    return re.sub(r"\s+", "", person) + "|" + re.sub(r"\s+", "", item)


def score_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """경로별 응답률·일치율. 기준 답 = 서로 다른 경로 2개 이상이 같은 브랜드(또는 사람 판정 verdict_brand)."""
    paths = ["article", "shop", "blog"]
    out: dict[str, Any] = {"cases": len(cases), "paths": {}}
    for c in cases:
        keys = {p: brand_keys(c.get(p)) for p in paths}
        ref: set[str] = set()
        if c.get("verdict_brand") == "-":  # 사람 판정: 경로들이 낸 답은 이 장면 옷이 아님(다른 날 옷·같은 업체 글)
            ref = {"__scene_mismatch__"}
        elif c.get("verdict_brand"):
            ref = {norm_brand(x) for x in str(c["verdict_brand"]).split("|") if norm_brand(x)}
        else:
            for p in paths:
                if keys[p] and sum(1 for q in paths if same_claim(keys[p], keys[q])) >= 2:
                    ref = keys[p]
                    break
        c["_ref"] = sorted(ref)
        c["_keys"] = {p: sorted(v) for p, v in keys.items()}
    for p in paths:
        answered = [c for c in cases if c["_keys"][p]]
        with_ref = [c for c in answered if c["_ref"]]
        correct = [c for c in with_ref if same_claim(set(c["_keys"][p]), set(c["_ref"]))]
        out["paths"][p] = {
            "answered": len(answered), "answered_pct": round(100 * len(answered) / len(cases), 1) if cases else 0,
            "checkable": len(with_ref), "correct": len(correct),
            "accuracy_pct": round(100 * len(correct) / len(with_ref), 1) if with_ref else None,
            "wrong": [c["id"] for c in with_ref if c not in correct],
        }
    out["any_answer"] = sum(1 for c in cases if any(c["_keys"].values()))
    out["has_ref"] = sum(1 for c in cases if c["_ref"])
    out["combo"] = dict(Counter("+".join(p for p in paths if c["_keys"][p]) or "없음" for c in cases))
    return out


# ------------------------------------------------------------------ LLM
def llm(system: str, user: str, schema: dict[str, Any], model: str = MODEL) -> dict[str, Any] | None:
    from common.llm import call_claude
    for _ in range(2):
        r = call_claude(system=system, user=user, schema=schema, model=model, effort="low", timeout=300)
        if r.ok and isinstance(r.data, dict):
            return r.data
    return None


CLAIM = {"type": "object", "properties": {
    "brand": {"type": "string"}, "brand_en": {"type": "string"}, "product": {"type": "string"},
    "price": {"type": "string"}, "evidence": {"type": "string"}}, "required": ["brand", "brand_en", "product", "price", "evidence"]}

EXTRACT_SYS = (
    "너는 한국 연예 기사에서 '어떤 연예인이 무엇을 입었는지'를 뽑는 도우미다. 기사 본문(메뉴·광고 글자가 섞여 있음)을 읽고 "
    "기사 주인공 연예인이 착용한 옷·가방·신발·모자·액세서리를 사례로 뽑아라. 한 기사에 여러 아이템이면 각각. "
    "brand·product·price는 기사에 **글자로 적힌 것만** 쓰고 없으면 빈 문자열. 추측 금지. brand_en은 기사에 영문 표기가 있거나 "
    "잘 알려진 영문명(예: 샤넬→CHANEL)이면 쓰고 아니면 빈 문자열. evidence는 근거가 된 기사 문장 일부(40자 이내). "
    "item은 '보라색 비니'처럼 색+종류 짧게. 패션과 무관한 기사면 is_fashion=false, cases=[]."
)
EXTRACT_SCHEMA = {"type": "object", "properties": {
    "is_fashion": {"type": "boolean"},
    "cases": {"type": "array", "items": {"type": "object", "properties": {
        "person": {"type": "string"}, "item": {"type": "string"}, **CLAIM["properties"]},
        "required": ["person", "item", "brand", "brand_en", "product", "price", "evidence"]}}},
    "required": ["is_fashion", "cases"]}

SHOP_SYS = (
    "너는 네이버 쇼핑 검색 결과 화면 글자를 읽고, 특정 연예인이 착용한 특정 아이템과 같은 상품이 있는지 판단한다. "
    "상품명이나 판매처 설명에 그 연예인 이름(또는 '○○ 착용')이 붙어 있고, 아이템 종류·색이 맞을 때만 match=true. "
    "광고·다른 연예인·다른 종류 아이템은 아니다. 맞으면 brand·product·price를 화면에 적힌 대로, evidence에 상품명 일부(40자). "
    "brand_en은 영문 표기가 보이거나 잘 알려진 경우만."
)
SHOP_SCHEMA = {"type": "object", "properties": {"match": {"type": "boolean"}, **CLAIM["properties"]},
               "required": ["match", *CLAIM["required"]]}

BLOG_SYS = (
    "너는 블로그 글 여러 개(B1, B2 …)를 읽고, 각 글이 특정 연예인의 특정 아이템을 어느 브랜드·제품이라고 말하는지 뽑는다. "
    "그 연예인 + 그 아이템(종류·색이 맞는 것)에 대해 글이 **분명히** 브랜드를 밝힌 경우만 적는다. '비슷한 제품', '추천템', "
    "'이런 걸로 따라 입기'는 빼라(similar=true로 표시하고 brand는 비움). 글이 다른 연예인·다른 아이템이면 빈 값."
)
BLOG_SCHEMA = {"type": "object", "properties": {"claims": {"type": "array", "items": {"type": "object", "properties": {
    "blog": {"type": "string"}, "similar": {"type": "boolean"}, **CLAIM["properties"]},
    "required": ["blog", "similar", *CLAIM["required"]]}}}, "required": ["claims"]}


def clean_claim(c: dict[str, Any] | None) -> dict[str, Any] | None:
    if not c or not (c.get("brand") or "").strip():
        return None
    return {k: (c.get(k) or "").strip()[:80] for k in ("brand", "brand_en", "product", "price", "evidence")}


# ------------------------------------------------------------------ 단계
def step_news(work: Path) -> list[dict[str, Any]]:
    f = work / "articles_list.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    jobs = [{"id": f"news:{q}", "url": NEWS_URL.format(q=quote(q)), "kind": "news"} for q in NEWS_QUERIES]
    res = ego_round(jobs, work, "news")
    seen, out = set(), []
    for j in jobs:
        for it in (res.get(j["id"]) or {}).get("items") or []:
            if it["url"] in seen or not is_fashion_title(it["title"]):
                continue
            seen.add(it["url"])
            out.append({**it, "query": j["id"][5:]})
    write_json(f, out)
    return out


def step_extract(work: Path, arts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    f = work / "extract.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    arts = arts[:MAX_ARTICLES]
    jobs = [{"id": f"art:{i}", "url": a["url"], "kind": "page"} for i, a in enumerate(arts)]
    res = ego_round(jobs, work, "articles")

    def one(i_a):
        i, a = i_a
        page = res.get(f"art:{i}") or {}
        if not page.get("ok"):
            return {"i": i, "url": a["url"], "title": a["title"], "ok": False}
        d = llm(EXTRACT_SYS, f"기사 제목: {a['title']}\n\n기사 화면 글자:\n{page.get('text', '')[:8000]}", EXTRACT_SCHEMA) or {}
        return {"i": i, "url": a["url"], "title": a["title"], "ok": True, "is_fashion": d.get("is_fashion"),
                "cases": d.get("cases") or []}
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        out = list(ex.map(one, enumerate(arts)))
    write_json(f, out)
    return out


def build_cases(extracted: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cases: dict[str, dict[str, Any]] = {}
    for a in extracted:
        for c in a.get("cases") or []:
            if not c.get("person") or not c.get("item"):
                continue
            k = case_key(c["person"], c["item"])
            e = cases.setdefault(k, {"id": f"c{len(cases) + 1:02d}", "person": c["person"].strip(), "item": c["item"].strip(),
                                     "articles": [], "article": None})
            e["articles"].append({"title": a["title"][:60], "url": a["url"]})
            cl = clean_claim(c)
            if cl and not e["article"]:
                e["article"] = cl
    # 아이템이 있는 사례만, 같은 인물은 최대 3개
    per_person: Counter = Counter()
    out = []
    for e in cases.values():
        if per_person[e["person"]] >= 3:
            continue
        per_person[e["person"]] += 1
        out.append(e)
    return out[:MAX_CASES]


def blog_texts(urls: list[str], work: Path) -> list[tuple[str, str]]:
    from common.http_client import HttpClient
    from stages.stage08_homefeed.fashion import body_part, text_lines
    http = HttpClient(host_min_interval={"m.blog.naver.com": 1.5})
    out = []
    for u in urls:
        m = re.search(r"blog\.naver\.com/([\w-]+)/(\d{9,})", u)
        if not m:
            continue
        cache = work / "blogs" / f"{m.group(1)}_{m.group(2)}.html"
        r = http.get_text(f"https://m.blog.naver.com/{m.group(1)}/{m.group(2)}", cache_path=cache)
        if r.ok and r.text:
            lines, _ = text_lines(body_part(r.text))
            out.append((f"{m.group(1)}/{m.group(2)}", "\n".join(lines)[:3000]))
    return out


def step_paths(work: Path, cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    f = work / "cases.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    persons = sorted({c["person"] for c in cases})
    shop = ego_round([{"id": f"shop:{p}", "url": SHOP_URL.format(q=quote(p + ' 착용')), "kind": "shop"} for p in persons], work, "shop")
    blog = ego_round([{"id": f"blog:{c['id']}", "url": BLOG_URL.format(q=quote(c['person'] + ' ' + c['item'])), "kind": "blog"}
                      for c in cases], work, "blogsearch")

    def one(c: dict[str, Any]) -> dict[str, Any]:
        s = shop.get(f"shop:{c['person']}") or {}
        c["shop"] = None
        if s.get("ok") and c["person"] in (s.get("text") or ""):
            d = llm(SHOP_SYS, f"연예인: {c['person']}\n아이템: {c['item']}\n\n쇼핑 검색 '{c['person']} 착용' 결과 화면:\n{s['text'][:6500]}", SHOP_SCHEMA)
            if d and d.get("match"):
                c["shop"] = clean_claim(d)
        b = blog.get(f"blog:{c['id']}") or {}
        links = (b.get("links") or [])[:BLOGS_PER_CASE]
        texts = blog_texts(links, work)
        c["blog_claims"], c["blog"] = [], None
        if texts:
            user = f"연예인: {c['person']}\n아이템: {c['item']}\n\n" + "\n\n".join(f"[B{i + 1}] {bid}\n{t}" for i, (bid, t) in enumerate(texts))
            d = llm(BLOG_SYS, user, BLOG_SCHEMA) or {}
            claims = []
            for x in d.get("claims") or []:
                cl = clean_claim(x) if not x.get("similar") else None
                if cl:
                    claims.append(dict(cl, blog=x.get("blog", "")))
            c["blog_claims"] = claims
            c["blog"] = blog_consensus(claims)
        c["blog_n"] = len(texts)
        return c
    with cf.ThreadPoolExecutor(max_workers=3) as ex:
        out = list(ex.map(one, cases))
    write_json(f, out)
    return out


def to_markdown(cases: list[dict[str, Any]], s: dict[str, Any], extracted: list[dict[str, Any]]) -> str:
    ko = {"article": "1 기사", "shop": "2 쇼핑 '○○ 착용'", "blog": "3 블로그 2곳 일치"}
    fa = [a for a in extracted if a.get("is_fashion")]
    lines = ["# 제품 찾기 3경로 실험", "",
             f"- 기사 {len(extracted)}개 중 패션 기사 {len(fa)}개, 착용 사례 {s['cases']}개",
             f"- 한 경로라도 브랜드를 낸 사례 {s['any_answer']}개, 기준 답(2경로 일치 또는 사람 판정)이 있는 사례 {s['has_ref']}개", "",
             "| 경로 | 답을 낸 사례 | 기준 답과 비교 가능 | 맞음 | 정확도 |", "|---|---|---|---|---|"]
    for p, v in s["paths"].items():
        acc = f"{v['accuracy_pct']}%" if v["accuracy_pct"] is not None else "–"
        lines.append(f"| {ko[p]} | {v['answered']} ({v['answered_pct']}%) | {v['checkable']} | {v['correct']} | {acc} |")
    lines += ["", "경로 조합: " + ", ".join(f"{k} {v}" for k, v in sorted(s["combo"].items(), key=lambda x: -x[1])), "",
              "| id | 인물 | 아이템 | 기사 | 쇼핑 | 블로그(일치/본 글) | 기준 답 |", "|---|---|---|---|---|---|---|"]
    for c in cases:
        def b(x):
            return f"{x['brand']} {x.get('product', '')[:24]}".strip() if x else "–"
        lines.append(f"| {c['id']} | {c['person']} | {c['item'][:16]} | {b(c.get('article'))} | {b(c.get('shop'))} | "
                     f"{b(c.get('blog'))} ({(c.get('blog') or {}).get('support', 0)}/{c.get('blog_n', 0)}) | {'/'.join(c.get('_ref') or []) or '?'} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["run", "score"])
    ap.add_argument("--out", default=str(ROOT / "data" / "fashion_paths" / "2026-12-30"))
    a = ap.parse_args(argv)
    work = Path(a.out)
    work.mkdir(parents=True, exist_ok=True)
    if a.cmd == "run":
        arts = step_news(work)
        print(f"패션 제목 기사 {len(arts)}개", flush=True)
        ext = step_extract(work, arts)
        cases = build_cases(ext)
        print(f"착용 사례 {len(cases)}개", flush=True)
        step_paths(work, cases)
        ego_finish()
    cases = json.loads((work / "cases.json").read_text(encoding="utf-8"))
    verdicts_f = work / "verdicts.json"  # 사람 판정 {id: 브랜드} (있으면 기준 답으로 우선)
    if verdicts_f.exists():
        v = json.loads(verdicts_f.read_text(encoding="utf-8"))
        for c in cases:
            if v.get(c["id"]):
                c["verdict_brand"] = v[c["id"]]
    s = score_cases(cases)
    ext = json.loads((work / "extract.json").read_text(encoding="utf-8"))
    write_json(work / "score.json", s)
    (work / "score.md").write_text(to_markdown(cases, s, ext), encoding="utf-8")
    print(json.dumps(s["paths"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
