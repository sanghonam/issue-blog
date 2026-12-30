# -*- coding: utf-8 -*-
"""스타 패션 글감 — 맞춰 보기 계산 (LLM·네트워크 없음). F1 묶기, F2 판정, F3 점수.

근거: docs/research/FASHION_BLOGS.md §5·§8. 규칙은 topics/fashion/STEP.md 머리말.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from datetime import date, datetime
from typing import Any

# ------------------------------------------------------------------ 브랜드
def norm_brand(s: str | None) -> str:
    """비교용: 소문자·영숫자·한글만. '바잘(VARZAR)'처럼 괄호 안 영문이 있으면 영문을 쓴다."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))  # ALAÏA → ALAIA
    s = unicodedata.normalize("NFKC", s)
    m = re.search(r"\(([A-Za-z][A-Za-z0-9 .&'\-]+)\)", s)
    if m:
        s = m.group(1)
    return re.sub(r"[^0-9a-z가-힣]", "", s.lower())


def brand_keys(claim: dict[str, Any] | None) -> set[str]:
    """한 주장의 브랜드 비교 키들(한글 이름, 영문 이름, 괄호 영문)."""
    if not claim:
        return set()
    out = {norm_brand(claim.get("brand")), norm_brand(claim.get("brand_en"))}
    b = claim.get("brand") or ""
    out.add(norm_brand(re.sub(r"\([^)]*\)", "", b)))
    return {k for k in out if k}


def same_brand(a: str, b: str) -> bool:
    return bool(a and b) and (a == b or (min(len(a), len(b)) >= 3 and (a in b or b in a)))


def same_claim(a: dict[str, Any] | None, b: dict[str, Any] | None) -> bool:
    return any(same_brand(x, y) for x in brand_keys(a) for y in brand_keys(b))


GENERIC = {"블랙", "화이트", "그레이", "네이비", "베이지", "브라운", "레드", "핑크", "블루", "컬러", "색상", "제품", "모델",
           "코트", "재킷", "자켓", "니트", "가방", "원피스", "드레스", "black", "white", "gray", "grey", "navy", "coat", "bag"}


def product_tokens(s: str | None) -> set[str]:
    return {t for t in re.findall(r"[0-9A-Za-z가-힣]{2,}", (s or "").lower()) if t not in GENERIC}


def product_agree(claims: list[dict[str, Any]]) -> bool:
    """두 곳 이상이 제품명 낱말(색·종류 말고)을 하나라도 같이 쓰면 True."""
    ts = [product_tokens(c.get("product")) for c in claims]
    return any(ts[i] & ts[j] for i in range(len(ts)) for j in range(i + 1, len(ts)))


# ------------------------------------------------------------------ 가격·날짜
def parse_won(s: Any) -> int | None:
    """'259,000원' · '25만 9천원' · '410만원' → 원. '정가 1,250,000원 / 할인 750,000원'이면 첫 원화. 외화만이면 None."""
    if s is None:
        return None
    t = str(s).replace(" ", "")
    m = re.search(r"(\d+(?:\.\d+)?)만(?:(\d+)천)?원?", t)
    n = re.search(r"\d{1,3}(?:,\d{3})+(?=원)|\d{4,}(?=원)|\d{1,3}(?:,\d{3})+", t)
    cands = []
    if m:
        cands.append((m.start(), int(float(m.group(1)) * 10000 + (int(m.group(2)) * 1000 if m.group(2) else 0))))
    if n:
        # 외화 숫자는 건너뛴다 (뒤에 달러·유로·파운드·엔)
        after = t[n.end():n.end() + 3]
        if not re.match(r"달러|유로|파운드|엔|\$|€|£|¥", after):
            cands.append((n.start(), int(n.group(0).replace(",", ""))))
    if not cands:
        return None
    return min(cands)[1]


def to_date(s: str | None) -> date | None:
    if not s:
        return None
    m = re.search(r"(\d{4})[-.년/ ]\s*(\d{1,2})[-.월/ ]\s*(\d{1,2})", str(s))
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def price_text(won: int | None, source: str, as_of: date | None) -> str:
    """글에 쓸 가격 표기. source: 'shop'(네이버 쇼핑 지금 값) | 'blog'(블로그에 적힌 값)."""
    if not won:
        return ""
    p = f"{won:,}원"
    if as_of:
        p += f" ({as_of.month}월 {as_of.day}일 {'네이버 쇼핑' if source == 'shop' else '블로그 글'} 기준)"
    return p


# ------------------------------------------------------------------ 글 표시·URL
BLOG_URL_RE = re.compile(r"blog\.naver\.com/(?:PostView\.naver\?blogId=)?([\w-]+)[/&](?:logNo=)?(\d{9,})")


def dedupe_urls(urls: list[str]) -> list[str]:
    """같은 글(아이디+글번호)은 한 번만, m.blog 주소로."""
    seen, out = set(), []
    for u in urls:
        m = BLOG_URL_RE.search(u or "")
        if not m:
            continue
        k = (m.group(1), m.group(2))
        if k not in seen:
            seen.add(k)
            out.append(f"https://m.blog.naver.com/{k[0]}/{k[1]}")
    return out


def claim_blog(label: str, names: dict[str, str]) -> str:
    """LLM이 돌려준 글 표시('B3', 'B3 (abc', 'https://…/abc/224…')를 블로그 아이디로."""
    m = re.search(r"([A-Za-z0-9_-]{3,})/\d{6,}", label or "")
    if m:
        return m.group(1)
    m = re.match(r"\s*B(\d+)", label or "")
    if m and f"B{m.group(1)}" in names:
        return names[f"B{m.group(1)}"]
    return (label or "").strip()


VENDOR = re.compile(r"shop|store|(?<![a-z])mall|official|_pr$|안경|아이웨어", re.I)


def operator_of(blog: str, ops: dict[str, str]) -> str:
    """같은 운영자로 보는 블로그는 같은 값. 업체 블로그는 아이디 앞 6글자로 묶는다(eyespace_shop = eyespaceshop)."""
    if blog in ops:
        return ops[blog]
    if VENDOR.search(blog):
        return "vendor:" + re.sub(r"[^a-z]", "", blog.lower())[:6]
    return blog


def shop_query(brand: dict[str, Any]) -> str:
    """괄호(품번·색 설명)를 빼고 브랜드 + 제품명 앞부분 (40자)."""
    b = re.sub(r"\([^)]*\)", "", brand.get("brand") or "").strip() or brand.get("brand_en") or ""
    p = re.sub(r"\([^)]*\)|\[[^]]*\]|품번.*$", "", brand.get("product") or "")
    p = re.sub(r"\s+", " ", p).strip(" -/")
    if b and p.lower().startswith(b.lower()):
        p = p[len(b):].strip()
    return f"{b} {p}".strip()[:40]


# ------------------------------------------------------------------ F1 묶기·후보
ITEM_KINDS = ["코트", "패딩", "재킷", "자켓", "점퍼", "니트", "카디건", "가디건", "셔츠", "원피스", "드레스", "스커트", "치마", "바지",
              "청바지", "데님", "팬츠", "셋업", "수트", "가방", "백", "신발", "운동화", "스니커즈", "부츠", "로퍼", "구두", "샌들", "모자",
              "비니", "캡", "안경", "선글라스", "귀걸이", "이어링", "목걸이", "반지", "팔찌", "시계", "머플러", "목도리", "스카프", "후드",
              "맨투맨", "티셔츠", "톱", "탑", "베스트", "조끼", "무스탕", "퍼", "레깅스", "잠옷", "벨트"]
ITEM_ALIAS = {"자켓": "재킷", "가디건": "카디건", "이어링": "귀걸이", "치마": "스커트", "탑": "톱", "스니커즈": "운동화",
              "목도리": "머플러", "청바지": "바지", "데님": "바지", "팬츠": "바지", "백": "가방"}
# 제품이 딱 정해지기 쉬운 아이템 (F3 점수)
DISTINCT_KINDS = {"코트", "패딩", "재킷", "점퍼", "가방", "운동화", "부츠", "로퍼", "구두", "안경", "선글라스", "귀걸이", "목걸이",
                  "반지", "팔찌", "시계", "벨트", "무스탕", "카디건", "모자", "비니", "머플러"}
INFO_HINT = re.compile(r"\d[\d,]*\s*만?\s*원|가격|브랜드|어디\s*(꺼|거|제품)|정보|제품|품번|구매|[A-Z]{3,}")


def norm_person(s: str) -> str:
    """'아이브 장원영' → '장원영'. 여러 명('박민영, 안유진')이면 첫 사람."""
    s = re.split(r"[,·&/]| 와 | 과 ", (s or "").strip())[0]
    s = re.sub(r"\s+", " ", s).strip()
    return s.split(" ")[-1] if s else ""


def item_kind(item: str) -> str:
    hit = [(item.rfind(k), len(k), k) for k in ITEM_KINDS if k in (item or "")]
    if not hit:
        return (item or "").split(" ")[-1]
    k = max(hit)[2]
    return ITEM_ALIAS.get(k, k)


def group_titles(labels: list[dict[str, Any]], posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """제목 판정 [{i, person, item, scene}] + 글 목록 → 인물·아이템 종류 묶음 (블로그 수 많은 순)."""
    g: dict[tuple[str, str], dict[str, Any]] = {}
    for lab in labels:
        i = lab.get("i")
        if not isinstance(i, int) or not 0 <= i < len(posts) or not lab.get("person") or not lab.get("item"):
            continue
        key = (norm_person(lab["person"]), item_kind(lab["item"]))
        d = g.setdefault(key, {"person": lab["person"], "person_key": key[0], "item": lab["item"], "kind": key[1],
                               "scene": lab.get("scene") or "", "posts": []})
        d["posts"].append(posts[i])
        if not d["scene"] and lab.get("scene"):
            d["scene"] = lab["scene"]
    out = list(g.values())
    for d in out:
        d["blogs"] = sorted({p["blog_id"] for p in d["posts"]})
        d["info_hint"] = any(INFO_HINT.search(p.get("title") or "") for p in d["posts"])
    return sorted(out, key=lambda d: (-len(d["blogs"]), -len(d["posts"])))


def pick_candidates(groups: list[dict[str, Any]], n: int, per_person: int = 2, skip: Any = None,
                    skipped: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """F2로 넘길 후보: 블로그 수 많은 순, 같은 인물은 per_person개까지. 제목 단서로 정보형/장면형 '예상'만 붙인다.
    skip(묶음) → 뺄 이유(없으면 None). 뺀 묶음은 n에 세지 않는다 (2026-12-31: 발행한 인물·탈락한 장면을 먼저 뺌)."""
    out: list[dict[str, Any]] = []
    per: Counter = Counter()
    for d in groups:
        if len(out) >= n:
            break
        why = skip(d) if skip else None
        if why:
            if skipped is not None:
                skipped.append({"person": d["person"], "item": d["item"], "blogs": len(d["blogs"]), "why": why})
            continue
        if per[d["person_key"]] >= per_person:
            continue
        per[d["person_key"]] += 1
        out.append(d)
    for k, d in enumerate(out, 1):
        d["id"] = f"f{k:02d}"
        d["expected"] = "정보형" if d["info_hint"] else "장면형"
    return out


# ------------------------------------------------------------------ F2 판정
def scene_date(claims: list[dict[str, Any]]) -> date | None:
    """같은 장면 주장들의 장면 날짜(가장 많이 나온 날, 같으면 늦은 날)."""
    # 글 속에서 얻은 날짜만 센다 (date_basis '없음'이면 LLM이 날짜를 적었어도 버림. 2026-12-30 사용자 결정: 날짜 못 확인하면 뺌)
    ds = [to_date(c.get("scene_date")) for c in claims if (c.get("date_basis") or "").strip() != "없음"]
    cnt = Counter(d for d in ds if d)
    if not cnt:
        return None
    top = max(cnt.values())
    return max(d for d, v in cnt.items() if v == top)


def to_dt(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(s) if s and "T" in s else None
    except ValueError:
        return None


def decide(claims: list[dict[str, Any]], ops: dict[str, str], today: date, scene_days: int = 7,
           need_scene: int = 2, need_brand: int = 2, end: datetime | None = None,
           undated: dict[str, Any] | None = None) -> dict[str, Any]:
    """1번(블로그끼리 맞춰 보기) 판정.

    claims: 글마다 {blog, about, same_scene, scene_date, date_basis, old_scene, old_evidence, similar, brand, brand_en,
            product, price, posted(ISO 시각)}.
    장면: 서로 다른 운영자 need_scene곳 이상이 같은 장면.
    신선도 (2026-12-30 확정, topics/fashion/STEP.md):
      - 글 속 장면 날짜가 있으면 today로부터 scene_days일 이내.
      - 날짜가 없으면(undated.allow): 한 곳이라도 지난 행사·연도를 말하면(old_scene) 뺀다.
        정보형은 브랜드가 확인되면 쓴다(품절이어도, 2026-12-30). info_needs_sale=True면 판매 중이어야 함(needs_sale).
        장면형은 그 착장의 첫 블로그 글이
        end로부터 undated.scene_first_post_hours시간 안이어야 한다.
    브랜드: 같은 장면 주장 중 운영자당 1개로 세어 need_brand곳 이상이 같은 브랜드.
    """
    u = {"allow": True, "scene_first_post_hours": 48, "info_needs_sale": False, **(undated or {})}
    on = [c for c in claims if c.get("about") and c.get("same_scene")]
    scene_ops = {operator_of(c["blog"], ops) for c in on}
    sd = scene_date(on)
    days = (today - sd).days if sd else None
    fresh = days is not None and -1 <= days <= scene_days
    old = [{"blog": c["blog"], "evidence": c.get("old_evidence") or ""} for c in on if c.get("old_scene")]
    firsts = [t for t in (to_dt(c.get("posted")) for c in on) if t]
    first = min(firsts) if firsts else None
    first_h = round((end - first).total_seconds() / 3600, 1) if (end and first) else None
    seen, uniq = set(), []
    for c in on:
        if c.get("similar") or not brand_keys(c):
            continue
        o = operator_of(c["blog"], ops)
        if o not in seen:
            seen.add(o)
            uniq.append(c)
    best = None
    for c in uniq:
        n = sum(1 for c2 in uniq if same_claim(c, c2))
        if n >= need_brand and (best is None or n > best[0] or
                                (n == best[0] and len(c.get("product") or "") > len(best[1].get("product") or ""))):
            best = (n, c)
    agree = [c for c in uniq if best and same_claim(c, best[1])]
    kinds = []
    for c in uniq:
        if not any(same_claim(c, k) for k in kinds):
            kinds.append(c)
    prices = [(parse_won(c.get("price")), to_date(c.get("posted"))) for c in agree]
    prices = [p for p in prices if p[0]]
    m1 = {
        "scene_blogs": len(scene_ops), "scene_date": sd.isoformat() if sd else None, "scene_days_ago": days,
        "scene_fresh": fresh, "old_evidence": old, "first_post": first.isoformat() if first else None,
        "first_post_hours": first_h, "undated_rule": u, "need_scene": need_scene, "scene_days": scene_days,
        "brand_ok": bool(best), "brand": dict(best[1], support=best[0]) if best else None,
        "product_ok": bool(best) and product_agree(agree),
        "brand_conflict": len(kinds) >= 2 and not (best and best[0] >= len(uniq) - 1),
        "brands_seen": [k.get("brand") or k.get("brand_en") for k in kinds],
        "blog_price": prices[0][0] if prices else None,
        "blog_price_date": (prices[0][1].isoformat() if prices and prices[0][1] else None),
        "blog_price_conflict": len({p[0] for p in prices}) >= 2,
    }
    return _judge_scene(m1)


def _judge_scene(m1: dict[str, Any]) -> dict[str, Any]:
    """장면 통과(scene_ok)와 날짜 없는 정보형의 판매 확인 필요(needs_sale)를 정한다."""
    u = m1.get("undated_rule") or {"allow": False}
    enough = m1["scene_blogs"] >= int(m1.get("need_scene", 2))
    m1["dated"] = bool(m1.get("scene_date"))
    fh = m1.get("first_post_hours")
    m1["first_post_ok"] = fh is not None and fh <= float(u.get("scene_first_post_hours", 48))
    m1["needs_sale"] = False
    # 날짜가 없어도 첫 블로그 글이 장면 상한(7일)보다 오래됐으면 오래된 장면의 증거로 본다 (카리나 11월 공항 봄버 같은 경우)
    # 읽은 글(≤7개) 중 첫 글이라 실제 첫 글보다 늦을 수는 있어도 이르지는 않다
    stale_h = 24 * int(m1.get("scene_days", 7))
    if not m1["dated"] and fh is not None and fh > stale_h and not any(o.get("blog") == "_first_post" for o in m1.get("old_evidence") or []):
        m1["old_evidence"] = list(m1.get("old_evidence") or []) + [{"blog": "_first_post", "evidence": f"첫 글이 {fh / 24:.0f}일 전"}]
    if m1["dated"]:
        m1["scene_ok"] = enough and m1["scene_fresh"]
    elif not u.get("allow") or m1.get("old_evidence"):
        m1["scene_ok"] = False
    elif m1.get("brand_ok") and u.get("info_needs_sale", True):
        m1["scene_ok"] = enough            # 정보형 후보: 쇼핑에서 판매 중인지는 F2-2가 본다
        m1["needs_sale"] = enough
    else:
        m1["scene_ok"] = enough and (m1.get("brand_ok") or m1["first_post_ok"])
    return m1


def refresh_scene(m1: dict[str, Any], today: date, scene_days: int = 7, need_scene: int = 2) -> dict[str, Any]:
    """scene_date를 바꾼 뒤(예: 나중에 끼울 다른 확인 단계) 신선도·장면 통과를 다시 계산한다."""
    sd = to_date(m1.get("scene_date"))
    m1["scene_days_ago"] = (today - sd).days if sd else None
    m1["scene_fresh"] = sd is not None and -1 <= m1["scene_days_ago"] <= scene_days
    m1["need_scene"] = need_scene
    m1["scene_days"] = scene_days
    return _judge_scene(m1)


def after_sale_check(m1: dict[str, Any], on_sale: bool) -> str | None:
    """날짜 없는 정보형 후보의 쇼핑 확인 뒤 글 모양: 판매 중이면 정보형, 아니면 장면형 조건(첫 글 48시간)이 되면 장면형."""
    if on_sale:
        return "정보형"
    m1["needs_sale"] = False
    m1["sale_failed"] = True
    return "장면형" if m1.get("first_post_ok") and not m1.get("old_evidence") else None


def final_type(m1: dict[str, Any]) -> str | None:
    """1번 결과로 글 모양을 정한다. 브랜드 확인 + 장면 확인 → 정보형(2번으로). 장면만 → 장면형. 아니면 탈락(None)."""
    if not m1["scene_ok"]:
        return None
    return "정보형" if m1["brand_ok"] else "장면형"


# ------------------------------------------------------------------ F3 점수
def score(c: dict[str, Any]) -> dict[str, float]:
    """100점: 화제성(목록 블로그 수) 30 · 확산(장면 일치 블로그) 20 · 아이템 15 · 신선도 15 · 가격 이야깃거리 20(정보형) / 장면 정보 20(장면형)."""
    m1 = c["m1"]
    s = {"화제성": 30 * min(len(c.get("blogs") or []), 4) / 4,
         "확산": 20 * min(m1["scene_blogs"], 6) / 6,
         "아이템": 15.0 if c.get("kind") in DISTINCT_KINDS else 7.0,
         # 날짜 없는 장면은 첫 글이 얼마나 최근인지로 (48시간 → 0점 쪽)
         "신선도": (15 * max(0.0, 1 - max(m1["scene_days_ago"], 0) / 7) if m1.get("scene_days_ago") is not None
                    else 15 * max(0.0, 1 - (m1.get("first_post_hours") or 48) / 48) if m1.get("first_post_hours") is not None
                    else 0.0)}
    if c.get("type") == "정보형":
        won = (c.get("price") or {}).get("won") or 0
        s["가격"] = 20.0 if (won >= 1_000_000 or 0 < won <= 100_000) else 12.0 if won else 6.0
    else:
        s["장면"] = 20.0 if m1.get("scene_date") else 10.0
    s = {k: round(v, 1) for k, v in s.items()}
    s["합계"] = round(sum(s.values()), 1)
    return s


def today_from(date_iso: str) -> date:
    return datetime.fromisoformat(date_iso).date()
