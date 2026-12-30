"""Stage 8 연구 — 패션 글감 사실 확인(F2) 두 방식 비교.

  1번만   : 블로그끼리 맞춰 보기 (장면형은 같은 인물·장면, 정보형은 같은 브랜드·제품명 2곳 이상). 가격은 블로그 값.
  1번+2번 : 정보형만 네이버 쇼핑 검색으로 지금 가격·판매 여부 확인.

후보: fashion_blogs.yaml 목록(core 30곳)의 최근 48시간 글 제목 → Haiku가 인물·아이템·장면 → 같은 인물·아이템 묶음.
블로그 본문은 HTTP(텍스트만), 네이버 블로그·쇼핑 검색 화면은 ego-browser(일반 HTTP를 막음). 사진은 받지 않는다.

    python stages/stage08_homefeed/fashion_f2.py run --out <data>/fashion_f2/2026-12-30
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stages.stage08_homefeed import fashion_paths as fp  # noqa: E402

MODEL = "claude-haiku-5-5"
SPACE = "fashion f2 test"
KST = timezone(timedelta(hours=9))
N_CANDIDATES = 18
SEARCH_LINKS = 5
MAX_TEXTS = 7
INFO_HINT = re.compile(r"\d[\d,]*\s*만?\s*원|가격|브랜드|어디\s*(꺼|거|제품)|정보|제품|품번|구매|[A-Z]{3,}")


# ------------------------------------------------------------------ 기록 (시간·LLM 비용)
class Meter:
    def __init__(self) -> None:
        self.sec: Counter = Counter()
        self.calls: Counter = Counter()
        self.cost: Counter = Counter()

    def add(self, step: str, sec: float, calls: int = 0, cost: float = 0.0) -> None:
        self.sec[step] += sec
        self.calls[step] += calls
        self.cost[step] += cost

    def dump(self) -> dict[str, Any]:
        return {k: {"sec": round(self.sec[k], 1), "llm_calls": self.calls[k], "cost_usd": round(self.cost[k], 4)}
                for k in self.sec}


METER = Meter()


def llm(step: str, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any] | None:
    from common.llm import call_claude
    for _ in range(2):
        t = time.time()
        r = call_claude(system=system, user=user, schema=schema, model=MODEL, effort="low", timeout=300)
        METER.add(step, time.time() - t, 1, r.cost_usd or 0.0)
        if r.ok and isinstance(r.data, dict):
            return r.data
    return None


# ------------------------------------------------------------------ 순수 함수 (테스트 대상)
def recent_posts(posts: list[dict[str, Any]], now: datetime, hours: int = 48) -> list[dict[str, Any]]:
    out = []
    for p in posts:
        try:
            t = datetime.fromisoformat(p.get("added_at") or "")
        except ValueError:
            continue
        if now - t <= timedelta(hours=hours):
            out.append(p)
    return out


def norm_person(s: str) -> str:
    """'아이브 장원영' · '장원영' → '장원영' (그룹 이름을 떼고 마지막 낱말)."""
    s = re.sub(r"[\s·]+", " ", (s or "").strip())
    return s.split(" ")[-1] if s else ""


def item_kind(item: str) -> str:
    """'그레이 헤링본 코트' → '코트'. 아이템 낱말 끝을 종류로."""
    kinds = ["코트", "패딩", "재킷", "자켓", "점퍼", "니트", "카디건", "가디건", "셔츠", "원피스", "드레스", "스커트", "치마", "바지",
             "청바지", "데님", "팬츠", "셋업", "수트", "가방", "백", "신발", "운동화", "스니커즈", "부츠", "로퍼", "구두", "샌들",
             "모자", "비니", "캡", "안경", "선글라스", "귀걸이", "이어링", "목걸이", "반지", "팔찌", "시계", "머플러", "목도리", "스카프",
             "후드", "맨투맨", "티셔츠", "톱", "탑", "베스트", "조끼", "무스탕", "퍼", "레깅스", "잠옷"]
    alias = {"자켓": "재킷", "가디건": "카디건", "이어링": "귀걸이", "치마": "스커트", "탑": "톱", "스니커즈": "운동화", "목도리": "머플러",
             "청바지": "바지", "데님": "바지", "팬츠": "바지", "백": "가방"}
    hit = [(item.rfind(k), k) for k in kinds if k in (item or "")]
    if not hit:
        return (item or "").split(" ")[-1]
    k = max(hit)[1]
    return alias.get(k, k)


def group_titles(labels: list[dict[str, Any]], posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """제목 판정 [{i, person, item, scene}] + 글 목록 → 인물·아이템 종류 묶음(블로그 수 많은 순)."""
    g: dict[tuple[str, str], dict[str, Any]] = {}
    for lab in labels:
        i = lab.get("i")
        if not isinstance(i, int) or i >= len(posts) or not lab.get("person") or not lab.get("item"):
            continue
        key = (norm_person(lab["person"]), item_kind(lab["item"]))
        d = g.setdefault(key, {"person": lab["person"], "item": lab["item"], "scene": lab.get("scene") or "", "posts": []})
        d["posts"].append(posts[i])
        if not d["scene"] and lab.get("scene"):
            d["scene"] = lab["scene"]
    out = list(g.values())
    for d in out:
        d["blogs"] = sorted({p["blog_id"] for p in d["posts"]})
        d["info_hint"] = any(INFO_HINT.search(p.get("title") or "") for p in d["posts"])
    return sorted(out, key=lambda d: (-len(d["blogs"]), -len(d["posts"])))


def pick_candidates(groups: list[dict[str, Any]], n: int = N_CANDIDATES) -> list[dict[str, Any]]:
    """블로그 수 많은 순으로 n개, 정보형 후보(info_hint)가 절반쯤 되게. 같은 인물은 2개까지."""
    info = [d for d in groups if d["info_hint"]]
    scene = [d for d in groups if not d["info_hint"]]
    out: list[dict[str, Any]] = []
    per = Counter()
    for pool, quota in ((info, n // 2), (scene, n - n // 2)):
        for d in pool:
            if sum(1 for x in out if x in pool) >= quota:
                break
            p = norm_person(d["person"])
            if per[p] >= 2:
                continue
            per[p] += 1
            out.append(d)
    if len(out) < n:  # 한쪽이 모자라면 다른 쪽으로 채운다
        for d in info + scene:
            if d not in out and per[norm_person(d["person"])] < 2 and len(out) < n:
                per[norm_person(d["person"])] += 1
                out.append(d)
    for k, d in enumerate(out, 1):
        d["id"] = f"f{k:02d}"
        d["type"] = "정보형" if d["info_hint"] else "장면형"
    return out


def operator_of(blog: str, ops: dict[str, str]) -> str:
    """같은 운영자로 보는 블로그는 같은 값. 업체 블로그는 아이디 앞부분으로 묶는다(eyespace_shop = eyespaceshop)."""
    if blog in ops:
        return ops[blog]
    from stages.stage08_homefeed.fashion_blogs import VENDOR
    if VENDOR.search(blog):
        return "vendor:" + re.sub(r"[^a-z]", "", blog.lower())[:6]
    return blog


def decide(claims: list[dict[str, Any]], ops: dict[str, str]) -> dict[str, Any]:
    """1번 판정. claims: 글마다 {blog, about, same_scene, similar, brand, brand_en, product, price}."""
    on = [c for c in claims if c.get("about") and c.get("same_scene")]
    scene_ops = {operator_of(c["blog"], ops) for c in on}
    branded = [c for c in on if not c.get("similar") and (c.get("brand") or c.get("brand_en"))]
    # 운영자당 1개만
    seen, uniq = set(), []
    for c in branded:
        o = operator_of(c["blog"], ops)
        if o not in seen:
            seen.add(o)
            uniq.append(c)
    cons = fp.blog_consensus(uniq, need=2)
    brands = []
    for c in uniq:
        if not any(fp.same_claim(c, b) for b in brands):
            brands.append(c)
    prices = sorted({parse_won(c.get("price")) for c in uniq if parse_won(c.get("price"))} - {None})
    agree = [c for c in uniq if cons and fp.same_claim(c, cons)]
    agree_prices = sorted({parse_won(c.get("price")) for c in agree} - {None})
    return {
        "scene_blogs": len(scene_ops), "scene_ok": len(scene_ops) >= 2,
        "brand_claims": len(uniq), "brand_ok": bool(cons), "brand": cons,
        "product_ok": bool(cons) and product_agree(agree),
        "brand_conflict": len(brands) >= 2, "brands_seen": [b.get("brand") or b.get("brand_en") for b in brands],
        "blog_price": agree_prices[0] if agree_prices else None,
        "blog_price_conflict": len(agree_prices) >= 2, "all_prices": prices,
    }


GENERIC = {"블랙", "화이트", "그레이", "네이비", "베이지", "브라운", "레드", "핑크", "블루", "컬러", "색상", "제품", "모델",
           "코트", "재킷", "자켓", "니트", "가방", "원피스", "드레스", "black", "white", "gray", "grey", "navy", "coat", "bag"}


def product_tokens(s: str | None) -> set[str]:
    toks = re.findall(r"[0-9A-Za-z가-힣]{2,}", (s or "").lower())
    return {t for t in toks if t not in GENERIC}


def product_agree(claims: list[dict[str, Any]]) -> bool:
    """같은 브랜드를 댄 글들 중 두 곳 이상이 제품명 낱말(색·종류 말고)을 하나라도 같이 쓰면 True."""
    ts = [product_tokens(c.get("product")) for c in claims]
    return any(ts[i] & ts[j] for i in range(len(ts)) for j in range(i + 1, len(ts)))


def claim_blog(label: str, names: dict[str, str]) -> str:
    """LLM이 돌려준 글 표시('B3', 'B3 (abc/224…)', 'https://…/abc/224…')를 블로그 아이디로."""
    m = re.search(r"([A-Za-z0-9_-]{3,})/\d{6,}", label or "")
    if m:
        return m.group(1)
    m = re.match(r"\s*B(\d+)", label or "")
    if m and f"B{m.group(1)}" in names:
        return names[f"B{m.group(1)}"].split("/")[0]
    return label or ""


def dedupe_urls(urls: list[str]) -> list[str]:
    """같은 글(아이디+글번호)은 한 번만."""
    seen, out = set(), []
    for u in urls:
        m = re.search(r"blog\.naver\.com/(?:PostView\.naver\?blogId=)?([\w-]+)[/&](?:logNo=)?(\d{9,})", u)
        k = (m.group(1), m.group(2)) if m else u
        if k not in seen:
            seen.add(k)
            out.append(f"https://m.blog.naver.com/{k[0]}/{k[1]}" if m else u)
    return out


def shop_query(brand: dict[str, Any]) -> str:
    """괄호(품번·색 설명)를 빼고 브랜드 + 제품명 앞부분."""
    b = brand.get("brand") or brand.get("brand_en") or ""
    p = re.sub(r"\([^)]*\)|\[[^]]*\]|품번.*$", "", brand.get("product") or "")
    p = re.sub(r"\s+", " ", p).strip(" -/")
    if b and p.lower().startswith(b.lower()):
        p = p[len(b):].strip()
    return f"{b} {p}".strip()[:40]


def parse_won(s: Any) -> int | None:
    """'259,000원' · '25만 9천원' · '410만원' · '21만 원대' → 원. 외화·범위는 None."""
    if s is None:
        return None
    t = str(s).replace(" ", "")
    if re.search(r"달러|\$|유로|€|엔|¥|£", t):
        return None
    m = re.search(r"(\d+(?:\.\d+)?)만(?:(\d+)천)?", t)
    if m:
        return int(float(m.group(1)) * 10000 + (int(m.group(2)) * 1000 if m.group(2) else 0))
    m = re.search(r"\d{1,3}(?:,\d{3})+|\d{4,}", t)
    return int(m.group(0).replace(",", "")) if m else None


def price_gap(blog: int | None, shop: int | None) -> float | None:
    if not blog or not shop:
        return None
    return round(100 * (shop - blog) / blog, 1)


# ------------------------------------------------------------------ LLM 프롬프트
TITLE_SYS = (
    "너는 네이버 블로그 글 제목에서 '어떤 연예인이 무엇을 입었는지'를 뽑는다. 번호마다: person=연예인 이름(그룹명 포함 가능, "
    "없으면 빈 문자열), item=대표 아이템 하나를 '색+종류'로 짧게(예: '그레이 헤링본 코트'), scene=장면을 짧게(예: '뉴욕 여행', "
    "'가요대전 레드카펫', '공항 출국', '인스타 사복', 모르면 빈 문자열). 연예인 착장 글이 아니면 person을 비워라.")
TITLE_SCHEMA = {"type": "object", "properties": {"labels": {"type": "array", "items": {"type": "object", "properties": {
    "i": {"type": "integer"}, "person": {"type": "string"}, "item": {"type": "string"}, "scene": {"type": "string"}},
    "required": ["i", "person", "item", "scene"]}}}, "required": ["labels"]}

CHECK_SYS = (
    "너는 블로그 글 여러 개(B1, B2 …)를 읽고, 각 글이 '정해진 연예인의 정해진 착장'에 대해 무엇을 말하는지 뽑는다. 글마다:\n"
    "about=그 연예인의 그 종류 아이템을 다루면 true.\n"
    "scene=글이 말하는 착용 장면(언제·어디서)을 짧게.\n"
    "기준 장면은 글 제목에서 짐작한 것이라 틀릴 수 있다. 그래서 먼저 이 착장을 다룬 글들이 **가장 많이 말하는 장면**을 정해 "
    "scene_used에 쓰고, same_scene=그 장면과 같은 날·같은 자리의 착장이면 true. 다른 날 옷·다른 행사면 false.\n"
    "brand·brand_en·product·price=글이 **분명히** 밝힌 것만(글에 적힌 대로). '비슷한 제품'·'추천템'·'따라 입기'면 similar=true, "
    "brand는 비운다. 추측 금지.")
CHECK_SCHEMA = {"type": "object", "properties": {"scene_used": {"type": "string"}, "claims": {"type": "array", "items": {
    "type": "object", "properties": {
        "blog": {"type": "string"}, "about": {"type": "boolean"}, "scene": {"type": "string"}, "same_scene": {"type": "boolean"},
        "similar": {"type": "boolean"}, "brand": {"type": "string"}, "brand_en": {"type": "string"},
        "product": {"type": "string"}, "price": {"type": "string"}},
    "required": ["blog", "about", "scene", "same_scene", "similar", "brand", "brand_en", "product", "price"]}}},
    "required": ["scene_used", "claims"]}

SHOP_SYS = (
    "너는 네이버 쇼핑 검색 결과 화면 글자를 읽고, 찾는 제품(브랜드+제품명)과 **같은 제품**이 있는지 판단한다. "
    "같은 브랜드의 같은 모델(제품명이 같거나 품번이 같음)이면 same=true. 색만 다른 것도 같은 모델로 본다. 비슷한 다른 모델·다른 브랜드·광고는 아니다. "
    "same=true면 list_price=공식몰·백화점 등 정가(할인 전 판매가, 없으면 판매가), price=가장 낮은 새 상품 판매가('원' 포함), seller=판매처 하나, "
    "sold_out=품절·판매 종료 표시가 있으면 true. 결과 자체가 없거나 엉뚱하면 found=false. evidence=상품명 일부(50자).")
SHOP_SCHEMA = {"type": "object", "properties": {
    "found": {"type": "boolean"}, "same": {"type": "boolean"}, "list_price": {"type": "string"}, "price": {"type": "string"},
    "seller": {"type": "string"},
    "sold_out": {"type": "boolean"}, "evidence": {"type": "string"}},
    "required": ["found", "same", "list_price", "price", "seller", "sold_out", "evidence"]}


# ------------------------------------------------------------------ 단계
def load_list(path: Path) -> tuple[list[str], dict[str, str]]:
    import yaml
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    core = [b["id"] for b in d["blogs"] if b.get("group") == "core" and b.get("enabled", True)]
    ops = {b["id"]: b["same_operator"] for b in d["blogs"] if b.get("same_operator")}
    return core, ops


def step_candidates(work: Path, core: list[str], now: datetime) -> list[dict[str, Any]]:
    cf = work / "candidates.json"
    if cf.exists():
        return json.loads(cf.read_text(encoding="utf-8"))
    from common.http_client import HttpClient
    from stages.stage08_homefeed.collect import HOST_INTERVAL, MOBILE_UA, Collector
    http = HttpClient(timeout=20, host_min_interval=HOST_INTERVAL, jitter=1.0, user_agent=MOBILE_UA)
    col = Collector(work, http, log=lambda m: None)
    day = now.strftime("%Y%m%d%H")
    posts: list[dict[str, Any]] = []
    t = time.time()
    try:
        for b in core:
            if col.fetch_blog(b, day):
                j = json.loads(col.blog_path(b, day).read_text(encoding="utf-8"))
                for p in recent_posts(j.get("posts") or [], now):
                    posts.append({**p, "blog_id": b})
    finally:
        http.close()
    METER.add("F1 글 목록", time.time() - t)
    labels: list[dict[str, Any]] = []
    for s in range(0, len(posts), 60):
        part = posts[s:s + 60]
        user = "\n".join(f"{s + k}. {p.get('title') or ''}" for k, p in enumerate(part))
        d = llm("F1 제목 판정", TITLE_SYS, user, TITLE_SCHEMA) or {}
        labels += d.get("labels") or []
    groups = group_titles(labels, posts)
    cands = pick_candidates(groups)
    print(f"48시간 글 {len(posts)}개 → 묶음 {len(groups)}개(2곳 이상 {sum(1 for g in groups if len(g['blogs']) >= 2)}) → 후보 {len(cands)}개")
    fp.write_json(cf, cands)
    fp.write_json(work / "groups.json", groups)
    return cands


def step_method1(work: Path, cands: list[dict[str, Any]], ops: dict[str, str]) -> None:
    """1번: 목록 글 + 블로그 검색 상위 글을 맞춰 본다."""
    t = time.time()
    jobs = [{"id": "blog:" + c["id"], "url": fp.BLOG_URL.format(q=urllib.parse.quote(f"{c['person']} {c['item']}")), "kind": "body"}
            for c in cands]
    res = fp.ego_round(jobs, work, "blogsearch")
    METER.add("1번 블로그 검색(브라우저)", time.time() - t)
    for c in cands:
        f = work / "check" / f"{c['id']}.json"
        own = [f"https://m.blog.naver.com/{p['blog_id']}/{p['log_no']}" for p in c["posts"]]
        found = [u for u in (res.get("blog:" + c["id"]) or {}).get("links") or []][:SEARCH_LINKS]
        urls = dedupe_urls(own + found)[:MAX_TEXTS]
        t = time.time()
        texts = fp.blog_texts(urls, work)
        METER.add("1번 블로그 본문 읽기(HTTP)", time.time() - t)
        c["n_texts"], c["n_own"] = len(texts), len(own)
        if f.exists():
            d = json.loads(f.read_text(encoding="utf-8"))
        else:
            user = (f"연예인: {c['person']}\n아이템: {c['item']}\n기준 장면: {c['scene']}\n\n"
                    + "\n\n".join(f"[B{k}] ({bid})\n{txt}" for k, (bid, txt) in enumerate(texts, 1)))
            d = llm("1번 맞춰 보기(LLM)", CHECK_SYS, user, CHECK_SCHEMA) or {"claims": []}
            names = {f"B{k}": bid for k, (bid, _) in enumerate(texts, 1)}
            for cl in d.get("claims") or []:
                cl["blog"] = claim_blog(cl.get("blog") or "", names)
            f.parent.mkdir(parents=True, exist_ok=True)
            fp.write_json(f, d)
        c["claims"] = d.get("claims") or []
        c["scene_used"] = d.get("scene_used") or ""
        c["m1"] = decide(c["claims"], ops)
    fp.write_json(work / "candidates_m1.json", cands)


def step_method2(work: Path, cands: list[dict[str, Any]]) -> None:
    """2번: 정보형 중 1번에서 브랜드가 확인된 것만 쇼핑 검색."""
    targets = [c for c in cands if c["type"] == "정보형" and c["m1"]["brand_ok"]]
    t = time.time()
    jobs = []
    for c in targets:
        b = c["m1"]["brand"]
        q = shop_query(b)
        c["shop_query"] = q
        jobs.append({"id": "shop:" + c["id"], "url": fp.SHOP_URL.format(q=urllib.parse.quote(q)), "kind": "body"})
    res = fp.ego_round(jobs, work, "shop") if jobs else {}
    METER.add("2번 쇼핑 검색(브라우저)", time.time() - t)
    for c in targets:
        r = res.get("shop:" + c["id"]) or {}
        b = c["m1"]["brand"]
        user = (f"찾는 제품: {b.get('brand')} ({b.get('brand_en')}) {b.get('product')}\n블로그에 적힌 가격: {b.get('price')}\n\n"
                f"[쇼핑 검색 화면]\n{(r.get('text') or '')[:6000]}")
        d = (llm("2번 쇼핑 판정(LLM)", SHOP_SYS, user, SHOP_SCHEMA) if r.get("ok") else None) or {"found": False, "same": False}
        d["shop_price"] = parse_won(d.get("price")) if d.get("same") else None
        d["shop_list_price"] = parse_won(d.get("list_price")) if d.get("same") else None
        d["gap_pct"] = price_gap(c["m1"]["blog_price"], d["shop_price"])
        d["list_gap_pct"] = price_gap(c["m1"]["blog_price"], d["shop_list_price"])
        c["m2"] = d
    fp.write_json(work / "candidates_m2.json", cands)


def summarize(cands: list[dict[str, Any]]) -> dict[str, Any]:
    info = [c for c in cands if c["type"] == "정보형"]
    scene = [c for c in cands if c["type"] == "장면형"]
    m2 = [c for c in info if c.get("m2")]
    gaps = [abs(c["m2"]["gap_pct"]) for c in m2 if c["m2"].get("gap_pct") is not None]
    lgaps = [abs(c["m2"]["list_gap_pct"]) for c in m2 if c["m2"].get("list_gap_pct") is not None]
    return {
        "candidates": len(cands), "info": len(info), "scene": len(scene),
        "scene_ok": sum(1 for c in cands if c["m1"]["scene_ok"]),
        "scene_ok_by_type": {"정보형": sum(1 for c in info if c["m1"]["scene_ok"]), "장면형": sum(1 for c in scene if c["m1"]["scene_ok"])},
        "brand_ok_info": sum(1 for c in info if c["m1"]["brand_ok"]),
        "brand_conflict": sum(1 for c in cands if c["m1"]["brand_conflict"]),
        "blog_price_missing": sum(1 for c in info if c["m1"]["brand_ok"] and not c["m1"]["blog_price"]),
        "blog_price_conflict": sum(1 for c in info if c["m1"]["blog_price_conflict"]),
        "m2_checked": len(m2),
        "m2_same": sum(1 for c in m2 if c["m2"].get("same")),
        "m2_not_found": sum(1 for c in m2 if not c["m2"].get("same")),
        "m2_sold_out": sum(1 for c in m2 if c["m2"].get("sold_out")),
        "m2_gap_n": len(gaps), "m2_gap_over5": sum(1 for g in gaps if g > 5),
        "m2_gap_median": sorted(gaps)[len(gaps) // 2] if gaps else None, "m2_gap_max": max(gaps) if gaps else None,
        "m2_list_gap_n": len(lgaps), "m2_list_gap_over5": sum(1 for g in lgaps if g > 5),
        "m2_list_gaps": sorted(lgaps),
    }


def to_markdown(cands: list[dict[str, Any]], s: dict[str, Any], meter: dict[str, Any]) -> str:
    out = ["# F2 사실 확인 두 방식 비교", "", "## 걸린 시간·LLM", "", "| 단계 | 초 | LLM 호출 | 비용(USD) |", "|---|---|---|---|"]
    for k, v in meter.items():
        out.append(f"| {k} | {v['sec']} | {v['llm_calls']} | {v['cost_usd']} |")
    out += ["", "## 합계", "", "```", json.dumps(s, ensure_ascii=False, indent=1), "```", "",
            "## 후보별", "", "| id | 종류 | 인물 | 아이템 | 장면(판정) | 목록 글/읽은 글 | 장면 일치 블로그 | 브랜드(1번) | 지지 블로그 | 엇갈림 | 블로그 가격 | 쇼핑(2번) | 정가 | 최저가 | 정가 차이% |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in cands:
        m1, m2 = c["m1"], c.get("m2") or {}
        b = m1["brand"] or {}
        brand = f"{b.get('brand') or b.get('brand_en')} {b.get('product') or ''}".strip()[:30] if b else "–"
        shop = ("같은 제품" + (" (품절)" if m2.get("sold_out") else "") if m2.get("same") else "못 찾음") if m2 else "–"
        out.append(f"| {c['id']} | {c['type']} | {c['person']} | {c['item']} | {(c.get('scene_used') or c['scene'])[:18]} | {c.get('n_own')}/{c.get('n_texts')} | "
                   f"{m1['scene_blogs']} | {brand} | {(m1['brand'] or {}).get('support') or '–'} | {'·'.join(x for x in m1['brands_seen'] if x) if m1['brand_conflict'] else '–'} | "
                   f"{m1['blog_price'] or '–'} | {shop} | {m2.get('shop_list_price') or '–'} | {m2.get('shop_price') or '–'} | "
                   f"{m2.get('list_gap_pct') if m2.get('list_gap_pct') is not None else '–'} |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["run", "score"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--list", default=str(Path(__file__).with_name("fashion_blogs.yaml")))
    a = ap.parse_args(argv)
    work = Path(a.out)
    work.mkdir(parents=True, exist_ok=True)
    fp.SPACE = SPACE
    core, ops = load_list(Path(a.list))
    if a.cmd == "run":
        now = datetime.now(KST)
        try:
            cands = step_candidates(work, core, now)
            step_method1(work, cands, ops)
            step_method2(work, cands)
        finally:
            fp.ego_finish()
        fp.write_json(work / "meter.json", METER.dump())
    cands = json.loads((work / "candidates_m2.json").read_text(encoding="utf-8"))
    meter = json.loads((work / "meter.json").read_text(encoding="utf-8"))
    s = summarize(cands)
    fp.write_json(work / "summary.json", s)
    (work / "report.md").write_text(to_markdown(cands, s, meter), encoding="utf-8")
    print(json.dumps(s, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
