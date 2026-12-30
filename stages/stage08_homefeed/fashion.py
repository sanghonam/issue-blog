# -*- coding: utf-8 -*-
"""홈판 '스타 패션·가격' 글 → 소스(글감·정보·사진 출처)·상품 정보·링크·사진 신호 집계.

사용: python stages/stage08_homefeed/fashion.py [--data-dir data/homefeed]
결과: data/homefeed/fashion.json, data/homefeed/fashion.md  (커밋하지 않음)

- 대상(SF_HF): 홈판에 뜬 블로그 글 중 제목에 연예인 이름이 있고, 글 주제가 패션·미용이거나 제목에 패션 낱말이 있는 글.
- 주제별 보기(연예 주제) 글은 비교군으로 쓰지 않는다. 같은 조건으로 골라도 근황·연애 예능 글이 대부분이라 잡음이 크다.
- 본문 원문은 저장하지 않는다. 줄 단위로 신호만 세고, 출처 표기 줄은 앞 30자만 남긴다.
- 사진 파일은 받지 않는다. HTML의 파일 이름·가로·세로·캡션만 쓴다.
"""
from __future__ import annotations

import argparse
import gzip
import html as H
import json
import re
import sys
import urllib.parse
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common.jsonl import write_json  # noqa: E402
from stages.stage08_homefeed.analyze import (OWN_BLOGS, build_records, load, med, pct, q,  # noqa: E402
                                             table)
from stages.stage08_homefeed.benchmark import blog_profile  # noqa: E402

FASHION_ITEM = (
    r"패션|룩\b|룩[이을은도!?.,]|코디|착장|사복|착용|가방|[가-힣]*백\s*(가격|브랜드|정보|어디)|명품백|에코백|니트|패딩|코트|자켓|재킷|점퍼|"
    r"후리스|플리스|신발|운동화|스니커즈|부츠|구두|로퍼|원피스|셋업|머플러|목도리|모자|비니|바라클라바|스카프|귀걸이|목걸이|반지|"
    r"팔찌|시계|안경|선글라스|바지|청바지|데님|스커트|치마|티셔츠|셔츠|블라우스|카디건|가디건|조끼|퍼\s*(재킷|자켓|코트)|무스탕|"
    r"레깅스|잠옷|파자마|트레이닝|벨트|양말|립스틱|향수|화장품")
FASHION_TITLE = re.compile(FASHION_ITEM)

# 본문 줄에서 찾는 '어디서 봤나' 신호 (한 줄이 여러 종류에 들 수 있다)
MENTION = {
    "인스타그램·SNS": re.compile(r"인스타|instagram|insta\b|SNS|피드에|피드를|피드\s|계정에|스토리에|게시물|올린\s*사진|업로드", re.I),
    "유튜브": re.compile(r"유튜브|youtube|채널|브이로그|vlog|영상\s*속", re.I),
    "방송·드라마·예능": re.compile(r"방송|드라마|예능|\d+\s*회|\d+화|tvN|JTBC|KBS|MBC|SBS|ENA|넷플릭스|티빙|디즈니|쿠팡플레이|웨이브|출연|화면", re.I),
    "공항·행사·시사회": re.compile(r"공항|출국|입국|시사회|제작발표회|포토월|포토\s*타임|행사|시상식|레드카펫|팝업|화보|패션위크|런웨이"),
    "기사·언론": re.compile(r"기사(?!식당)|뉴스|보도|매체|일보|스포츠(조선|서울|경향|동아|한국|월드)|OSEN|텐아시아|엑스포츠|마이데일리|뉴스엔|헤럴드|스타뉴스|연합", re.I),
    "브랜드 공식(몰·계정·모델)": re.compile(r"공식\s*(몰|홈|온라인|사이트|스토어|계정|인스타)|자사몰|브랜드\s*(측|홈페이지|공식)|홈페이지|앰배서더|엠버서더|뮤즈|모델로|광고\s*모델|화보"),
    "쇼핑몰·가격 검색": re.compile(r"네이버\s*쇼핑|스마트\s*스토어|무신사|29\s*cm|W\s*컨셉|더블유컨셉|쿠팡|SSG|신세계|롯데온|11번가|지마켓|G마켓|지그재그|에이블리|머스트잇|트렌비|발란|최저가|공홈|직구|매장|백화점|품절|재입고|리오더|예약\s*배송", re.I),
    "커뮤니티·문의": re.compile(r"커뮤니티|더쿠|네이트\s*판|인스티즈|에펨|여초|맘카페|카페에서|정보\s*묻|옷\s*정보|문의|궁금해\s*하|다들\s*(묻|찾)"),
    "협찬·PPL": re.compile(r"협찬|PPL|제작\s*지원|착용\s*제품|의상\s*정보", re.I),
}

CREDIT_LINE = re.compile(r"^\s*[@ⓒ©]|출처|사진\s*[=:]|이미지\s*[=:]|이미지\s*출처|사진\s*출처|via\b|캡처|캡쳐|화면\s*캡", re.I)
CREDIT_TARGET = {
    "인스타그램": re.compile(r"인스타|instagram|insta\b|@[A-Za-z0-9_.]{3,}(?!\S*유튜브)", re.I),
    "유튜브": re.compile(r"유튜브|youtube|채널", re.I),
    "방송·OTT": re.compile(r"방송|tvN|JTBC|KBS|MBC|SBS|ENA|넷플릭스|티빙|디즈니|쿠팡플레이|웨이브|화면", re.I),
    "브랜드·쇼핑몰": re.compile(r"공식|몰|브랜드|홈페이지|스토어|무신사|29cm|W컨셉|쿠팡|SSG", re.I),
    "기사·언론": re.compile(r"기사|뉴스|일보|스포츠|OSEN|텐아시아|엑스포츠|마이데일리|뉴스엔|헤럴드|스타뉴스|연합|=\s*\S+\s*기자", re.I),
    "핀터레스트·기타": re.compile(r"핀터레스트|pinterest|구글|google", re.I),
}

PRICE = re.compile(r"\d{1,3}(?:,\d{3})+\s*원|\d+(?:\.\d+)?\s*만\s*원(?:대)?|\d{4,}\s*원|\$\s?\d[\d,]*|\d[\d,]*\s*(?:달러|유로|엔)")
SPEC_LINE = re.compile(r"^\s*[●•·▪■□◆◇▶▷✔✓\-*]?\s*(제품명|상품명|브랜드|가격|정가|판매가|할인가|컬러|색상|소재|사이즈|품번|모델명|구매처)\s*[:：]")
STYLE_CODE = re.compile(r"품번|모델명|\b[A-Z]{1,4}\d{2,}[A-Z0-9-]{2,}\b")
DISCOUNT = re.compile(r"할인|세일|SALE|%\s*(off|OFF)|\d+\s*%")
STOCK = re.compile(r"품절|재입고|리오더|예약\s*배송|배송|입고|완판|솔드아웃|sold\s*out", re.I)
DISCLOSURE = re.compile(r"수수료|파트너스|제휴\s*(링크|마케팅)|브랜드\s*커넥트|쇼핑\s*커넥트|원고료|소정의|광고\s*(포함|글)|협찬\s*(을|를)?\s*받|유료\s*광고|내돈내산")
SPECULATE = re.compile(r"추정|같아요|같은데|듯해요|듯합니다|비슷한|유사|정확(하지|한\s*정보는)|확인되지|아닐까|알아보니|찾아보니|찾아봤")

LINK_KIND = [
    ("인스타그램", re.compile(r"instagram\.com")),
    ("유튜브", re.compile(r"youtube\.com|youtu\.be")),
    ("네이버 뉴스·연예", re.compile(r"n\.news\.naver|news\.naver|entertain\.naver|m\.entertain")),
    ("네이버 쇼핑·스토어", re.compile(r"smartstore\.naver|brand\.naver|shopping\.naver|search\.shopping|naver\.me|shopsquare")),
    ("제휴(쿠팡 파트너스 등)", re.compile(r"link\.coupang|coupa\.ng|adcr\.naver|linkprice|ader|tenping|revu", re.I)),
    ("쇼핑몰", re.compile(r"musinsa|29cm|wconcept|coupang\.com|ssg\.com|lotteon|11st|gmarket|zigzag|a-bly|mustit|trenbe|balaan|kream", re.I)),
    ("블로그(같은 블로그·다른 블로그)", re.compile(r"blog\.naver\.com|m\.blog\.naver")),
    ("인플루언서 홈", re.compile(r"in\.naver\.com")),
]
IGNORE_HOST = re.compile(r"pstatic\.net|naver\.net$|ssl\.pstatic|static\.|nid\.naver|w3\.org|schema\.org")
CAPTURE_FILE = re.compile(r"^(image|img|캡처|캡쳐|스크린샷|screenshot|screen|capture|kakaotalk|화면)", re.I)
# 사진 파일 이름으로 본 '어디서 온 파일인가' (추정). 순서대로 첫 번째로 맞는 것
FILE_KIND = [
    ("폰 사진·스크린샷(IMG_숫자)", re.compile(r"^IMG[_＿\-]?\d+", re.I)),
    ("붙여넣기(image.png)", re.compile(r"^image(\(\d+\))?\.(png|jpg|jpeg)$", re.I)),
    ("스크린샷·캡처 이름", re.compile(r"screenshot|스크린샷|캡처|캡쳐|capture|screen", re.I)),
    ("에디터 자동 이름(SE-…)", re.compile(r"^SE-[0-9A-F-]{8,}", re.I)),
    ("카카오톡", re.compile(r"kakaotalk", re.I)),
    ("영문 설명 이름(브랜드몰·보도사진 등)", re.compile(r"[A-Za-z]{3,}.*[_\- ].*[A-Za-z0-9]")),
]


def file_kind(name: str) -> str:
    for k, rx in FILE_KIND:
        if rx.search(name):
            return k
    return "그 밖(숫자·한글 이름)"


# ------------------------------------------------------------------ 한 글 HTML → 신호
def body_part(page: str) -> str:
    start = page.find('<div class="se-main-container">')
    if start < 0:
        return ""
    end = page.find('<div class="_checkVisible"', start)
    return page[start:end if end > 0 else None]


def text_lines(body: str) -> tuple[list[str], list[str]]:
    """본문 줄(캡션 포함)과 캡션 목록."""
    body = re.sub(r"<script.*?</script>|<style.*?</style>", "", body, flags=re.S)
    caps = [H.unescape(re.sub(r"<[^>]+>", " ", c)).replace("\u200b", "").strip()
            for c in re.findall(r'se-module-text se-caption">(.*?)</div>', body, re.S)]
    caps = [re.sub(r"\s+", " ", c) for c in caps if c.strip()]
    lines = []
    for p in re.findall(r"<p [^>]*class=\"se-text-paragraph[^\"]*\"[^>]*>(.*?)</p>", body, re.S):
        t = H.unescape(re.sub(r"<[^>]+>", "", p)).replace("\u200b", "").replace("\xa0", " ")
        t = re.sub(r"\s+", " ", t).strip()
        if t:
            lines.append(t)
    return lines, caps


def link_hosts(body: str) -> list[str]:
    urls = re.findall(r'href="(https?://[^"]+)"', body)
    urls += re.findall(r'"link"\s*:\s*"(https?://[^"]+)"', body)
    urls += re.findall(r'"inputUrl"\s*:\s*"(https?://[^"]+)"', body)
    out = []
    for u in urls:
        host = urllib.parse.urlsplit(H.unescape(u)).netloc.lower()
        if host and not IGNORE_HOST.search(host):
            out.append(H.unescape(u))
    return out


def link_kind(url: str) -> str:
    for name, rx in LINK_KIND:
        if rx.search(url):
            return name
    return "그 밖의 사이트(브랜드몰 등)"


def image_signals(body: str) -> dict[str, Any]:
    imgs = []
    for m in re.finditer(r'<img [^>]*class="se-image-resource[^"]*"[^>]*>', body):
        tag = m.group(0)
        src = re.search(r'data-lazy-src="([^"]+)"', tag) or re.search(r'src="([^"]+)"', tag)
        path = urllib.parse.urlsplit(H.unescape(src.group(1)) if src else "").path
        fname = urllib.parse.unquote(path.rsplit("/", 1)[-1])
        w = re.search(r'data-width="(\d+)"', tag)
        h = re.search(r'data-height="(\d+)"', tag)
        imgs.append({"file": fname, "ext": fname.rsplit(".", 1)[-1].lower() if "." in fname else "",
                     "w": int(w.group(1)) if w else None, "h": int(h.group(1)) if h else None})
    groups = len(re.findall(r'se-component se-(imageGroup|imageStrip)', body))
    return {
        "n": len(imgs),
        "png": sum(1 for i in imgs if i["ext"] == "png"),
        "capture_name": sum(1 for i in imgs if CAPTURE_FILE.search(i["file"])),
        "square": sum(1 for i in imgs if i["w"] and i["h"] and abs(i["w"] / i["h"] - 1) < 0.05),
        "portrait": sum(1 for i in imgs if i["w"] and i["h"] and i["h"] / i["w"] >= 1.2),
        "landscape": sum(1 for i in imgs if i["w"] and i["h"] and i["w"] / i["h"] >= 1.3),
        "groups": groups,
        "ai": '"ai": "true"' in body,
        "file_kinds": dict(Counter(file_kind(i["file"]) for i in imgs)),
    }


def credit_kinds(line: str) -> list[str]:
    ks = [k for k, rx in CREDIT_TARGET.items() if rx.search(line)]
    return ks or ["밝히지 않음(출처라고만)"]


def source_signals(page: str) -> dict[str, Any]:
    """글 HTML 하나 → 소스·상품·링크·사진 신호(원문 저장 없음)."""
    body = body_part(page)
    lines, caps = text_lines(body)
    cap_set = set(caps)
    body_lines = [t for t in lines if t not in cap_set]
    mentions = {k: sum(1 for t in body_lines if rx.search(t)) for k, rx in MENTION.items()}
    credit = [t for t in lines if len(t) <= 60 and CREDIT_LINE.search(t)]
    cap_credit = [c for c in caps if len(c) <= 60 and (CREDIT_LINE.search(c) or re.search(r"인스타|유튜브|방송|공식|@", c))]
    credits = credit + [c for c in cap_credit if c not in credit]
    ck = Counter(k for t in credits for k in credit_kinds(t))
    urls = link_hosts(body)
    lk = Counter(link_kind(u) for u in urls)
    joined = "\n".join(lines)
    prices = PRICE.findall(joined)
    specs = [t for t in body_lines if SPEC_LINE.search(t)]
    oembed = re.findall(r'se-component se-(oembed|video)', body)
    oembed_hosts = Counter()
    for m in re.finditer(r"se-component se-(?:oembed|video)", body):
        h = re.search(r"(instagram\.com|youtube\.com|youtu\.be|tv\.naver\.com|tiktok\.com)", body[m.start(): m.start() + 3000])
        oembed_hosts[h.group(1) if h else "naver_video"] += 1
    return {
        "n_lines": len(body_lines),
        "mentions": mentions,
        "credit_lines": [t[:30] for t in credits][:6],
        "credit_kinds": dict(ck),
        "has_credit": bool(credits),
        "captions": len(caps),
        "caption_credit": len(cap_credit),
        "links": dict(lk),
        "link_urls": [u[:80] for u in urls if link_kind(u) != "블로그(같은 블로그·다른 블로그)"][:5],
        "prices": len(prices),
        "spec_lines": len(specs),
        "spec_fields": sorted({SPEC_LINE.search(t).group(1) for t in specs}),
        "style_code": bool(STYLE_CODE.search(joined)),
        "discount": bool(DISCOUNT.search(joined)),
        "stock": bool(STOCK.search(joined)),
        "disclosure": bool(DISCLOSURE.search(joined)),
        "speculate": bool(SPECULATE.search(joined)),
        "embeds": len(oembed),
        "embed_hosts": dict(oembed_hosts),
        "images": image_signals(body),
    }


# ------------------------------------------------------------------ 대상 고르기
def is_star_fashion(r: dict[str, Any]) -> bool:
    if not r.get("names"):
        return False
    return r.get("directory") == "패션·미용" or bool(FASHION_TITLE.search(r.get("title", "")))


def select(recs: dict, labels: dict[str, dict[str, Any]]) -> dict[str, list]:
    out: dict[str, list] = {"SF_HF": []}
    for k, r in recs.items():
        if r["blog_id"] in OWN_BLOGS:
            continue
        r["names"] = (labels.get(r["title"]) or {}).get("names", [])
        if not is_star_fashion(r):
            continue
        if "hf" in r:
            out["SF_HF"].append(r)
    return out


# ------------------------------------------------------------------ 집계
def share_of(rs: list[dict[str, Any]], f) -> float:
    return pct(sum(1 for r in rs if f(r)), len(rs))


def group_stats(rs: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rs)
    s = [r["src"] for r in rs]
    out: dict[str, Any] = {"posts": n, "blogs": len({r["blog_id"] for r in rs})}
    out["mention_any"] = {k: pct(sum(1 for x in s if x["mentions"][k] > 0), n) for k in MENTION}
    out["credit_any"] = pct(sum(1 for x in s if x["has_credit"]), n)
    ck = Counter()
    for x in s:
        for k in x["credit_kinds"]:
            ck[k] += 1
    out["credit_kind_posts"] = {k: pct(v, n) for k, v in ck.most_common()}
    out["caption_posts"] = pct(sum(1 for x in s if x["captions"]), n)
    out["caption_credit_posts"] = pct(sum(1 for x in s if x["caption_credit"]), n)
    lk = Counter()
    for x in s:
        for k in x["links"]:
            lk[k] += 1
    out["link_kind_posts"] = {k: pct(v, n) for k, v in lk.most_common()}
    out["external_link_posts"] = pct(sum(1 for x in s if any(k != "블로그(같은 블로그·다른 블로그)" for k in x["links"])), n)
    out["price_posts"] = pct(sum(1 for x in s if x["prices"]), n)
    out["prices_median"] = med([x["prices"] for x in s])
    out["spec_posts"] = pct(sum(1 for x in s if x["spec_lines"]), n)
    sf = Counter(f for x in s for f in x["spec_fields"])
    out["spec_fields"] = {k: pct(v, n) for k, v in sf.most_common()}
    out["style_code_posts"] = pct(sum(1 for x in s if x["style_code"]), n)
    out["discount_posts"] = pct(sum(1 for x in s if x["discount"]), n)
    out["stock_posts"] = pct(sum(1 for x in s if x["stock"]), n)
    out["disclosure_posts"] = pct(sum(1 for x in s if x["disclosure"]), n)
    out["speculate_posts"] = pct(sum(1 for x in s if x["speculate"]), n)
    out["embed_posts"] = pct(sum(1 for x in s if x["embeds"]), n)
    eh = Counter(h for x in s for h in x["embed_hosts"])
    out["embed_hosts"] = dict(eh)
    imgs = [x["images"] for x in s]
    tot = sum(i["n"] for i in imgs) or 1
    out["images_median"] = med([i["n"] for i in imgs])
    out["images_q"] = [q([i["n"] for i in imgs], 0.25), q([i["n"] for i in imgs], 0.75)]
    out["img_png_share"] = pct(sum(i["png"] for i in imgs), tot)
    out["img_capture_name_share"] = pct(sum(i["capture_name"] for i in imgs), tot)
    out["img_square_share"] = pct(sum(i["square"] for i in imgs), tot)
    out["img_portrait_share"] = pct(sum(i["portrait"] for i in imgs), tot)
    out["img_landscape_share"] = pct(sum(i["landscape"] for i in imgs), tot)
    fk = Counter()
    for i in imgs:
        fk.update(i.get("file_kinds") or {})
    out["img_file_kinds"] = {k: pct(v, tot) for k, v in fk.most_common()}
    out["img_group_posts"] = pct(sum(1 for i in imgs if i["groups"]), n)
    out["ai_posts"] = pct(sum(1 for i in imgs if i["ai"]), n)
    out["chars_median"] = med([r.get("chars") or 0 for r in rs])
    out["chars_q"] = [q([r.get("chars") or 0 for r in rs], 0.25), q([r.get("chars") or 0 for r in rs], 0.75)]
    out["tags_median"] = med([len(r.get("tags") or []) for r in rs])
    hours = Counter()
    for r in rs:
        if r.get("added_at"):
            hours[_hour_band(datetime.fromisoformat(r["added_at"]).hour)] += 1
    out["hour_bands"] = {k: pct(hours.get(k, 0), n) for k in HOUR_BANDS}
    heads = Counter()
    for r in rs:
        els = {h["element"].split(":")[0] for h in r.get("headings") or []}
        for e in els or {"없음"}:
            heads[e] += 1
    out["heading_elements"] = {k: pct(v, n) for k, v in heads.most_common()}
    out["bold_posts"] = share_of(rs, lambda r: any("bold" in d["kinds"] for d in r.get("decorations") or []))
    out["polite_share"] = med([_polite(r) for r in rs])
    rets = Counter()
    for r in rs:
        for k in (r.get("hf") or {}).get("retrievers", {}):
            rets[k] += 1
    out["retrievers"] = {k: pct(v, n) for k, v in rets.most_common()}
    exp = [(r.get("hf") or {}).get("exposures") for r in rs if r.get("hf")]
    out["exposures_median"] = med(exp) if exp else None
    lag = []
    for r in rs:
        h = r.get("hf")
        if h and r.get("added_at") and h.get("first_seen"):
            lag.append((datetime.fromisoformat(h["first_seen"]) - datetime.fromisoformat(r["added_at"])).total_seconds() / 3600)
    out["lag_hours_median"] = round(med(lag), 1) if lag else None
    out["lag_over_3d"] = pct(sum(1 for x in lag if x > 72), len(lag)) if lag else None
    return out


HOUR_BANDS = ["0~5시", "6~8시", "9~11시", "12~17시", "18~20시", "21~23시"]


def _hour_band(h: int) -> str:
    return "0~5시" if h < 6 else "6~8시" if h < 9 else "9~11시" if h < 12 else "12~17시" if h < 18 else "18~20시" if h < 21 else "21~23시"


def _polite(r: dict[str, Any]) -> float:
    st = r.get("styles") or {}
    tot = sum(st.values()) or 1
    return round(100 * st.get("polite", 0) / tot, 1)


def blog_stats(rs: list[dict[str, Any]], blogs: dict[str, Any]) -> list[dict[str, Any]]:
    """스타 패션 글을 띄운 블로그별: 규모·피드메이커·최근 30개 중 스타 패션 비율·하루 글 수·발행 시간대."""
    by = defaultdict(list)
    for r in rs:
        by[r["blog_id"]].append(r)
    out = []
    for b, prs in by.items():
        j = blogs.get(b) or {}
        prof = blog_profile(j) if j else {}
        posts = j.get("posts") or []
        fashion_recent = sum(1 for p in posts if FASHION_TITLE.search(p.get("title") or ""))
        hours = Counter(_hour_band(datetime.fromisoformat(p["added_at"]).hour) for p in posts if p.get("added_at"))
        out.append({
            "blog_id": b, "hf_posts": len(prs),
            "exposures": sum((r.get("hf") or {}).get("exposures", 0) for r in prs),
            "subscribers": prof.get("subscribers"), "feedmaker": prof.get("feedmaker"), "mate": prof.get("mate"),
            "per_day": prof.get("per_day"), "recent": len(posts),
            "recent_fashion_share": pct(fashion_recent, len(posts)) if posts else None,
            "top_hour": hours.most_common(1)[0][0] if hours else None,
        })
    return sorted(out, key=lambda x: -x["exposures"])


def run(data: dict[str, Any], labels: dict[str, Any], pages: dict[tuple[str, int], str]) -> dict[str, Any]:
    recs = build_records(data)["recs"]
    groups = select(recs, labels)
    for rs in groups.values():
        for r in rs:
            r["src"] = source_signals(pages.get((r["blog_id"], r["log_no"]), ""))
    return {
        "groups": {g: group_stats(rs) for g, rs in groups.items() if rs},
        "blogs": blog_stats(groups["SF_HF"], data["blogs"]),
        "examples": [{"blog_id": r["blog_id"], "title": r["title"][:50], "credits": r["src"]["credit_lines"][:3],
                      "links": r["src"]["link_urls"][:3], "spec_fields": r["src"]["spec_fields"],
                      "mentions": {k: v for k, v in r["src"]["mentions"].items() if v}}
                     for r in sorted(groups["SF_HF"], key=lambda r: -(r.get("hf") or {}).get("exposures", 0))],
    }


def read_pages(data_dir: Path, keys: set[tuple[str, int]]) -> dict[tuple[str, int], str]:
    out = {}
    for b, log in keys:
        f = data_dir / "html" / f"{b}_{log}.html.gz"
        if f.exists():
            with gzip.open(f, "rt", encoding="utf-8") as fh:
                out[(b, log)] = fh.read()
    return out


# ------------------------------------------------------------------ 표
def to_markdown(s: dict[str, Any]) -> str:
    gs = s["groups"]
    names = [g for g in ("SF_HF",) if g in gs]
    ko = {"SF_HF": "홈판 스타 패션"}
    head = ["항목"] + [f"{ko[g]} ({gs[g]['posts']}글·{gs[g]['blogs']}블로그)" for g in names]
    out = ["# 스타 패션 글 소스 분석 (fashion.py)", ""]

    def rows_from(key: str) -> list[list[Any]]:
        keys: list[str] = []
        for g in names:
            for k in gs[g][key]:
                if k not in keys:
                    keys.append(k)
        return [[k] + [f"{gs[g][key].get(k, 0)}%" for g in names] for k in keys]

    out += ["## 본문에서 언급한 소스 (그 종류 말이 한 줄이라도 있는 글 비율)", table(rows_from("mention_any"), head), ""]
    out += ["## 출처 표기", table([["출처 줄·캡션이 있는 글"] + [f"{gs[g]['credit_any']}%" for g in names],
                                  ["캡션 단 글"] + [f"{gs[g]['caption_posts']}%" for g in names],
                                  ["캡션에 출처"] + [f"{gs[g]['caption_credit_posts']}%" for g in names]], head), ""]
    out += ["### 출처로 밝힌 곳 (글 비율)", table(rows_from("credit_kind_posts"), head), ""]
    out += ["## 링크", table([["외부 링크 있는 글"] + [f"{gs[g]['external_link_posts']}%" for g in names]] + rows_from("link_kind_posts"), head), ""]
    out += ["## 상품 정보", table([
        ["가격이 나온 글"] + [f"{gs[g]['price_posts']}%" for g in names],
        ["글당 가격 표기 수(중앙값)"] + [gs[g]["prices_median"] for g in names],
        ["'제품명:' 같은 정보 줄"] + [f"{gs[g]['spec_posts']}%" for g in names],
        ["품번·모델명"] + [f"{gs[g]['style_code_posts']}%" for g in names],
        ["할인"] + [f"{gs[g]['discount_posts']}%" for g in names],
        ["품절·배송·리오더"] + [f"{gs[g]['stock_posts']}%" for g in names],
        ["추정 표현(찾아보니·비슷한·~같아요)"] + [f"{gs[g]['speculate_posts']}%" for g in names],
        ["제휴·광고 고지"] + [f"{gs[g]['disclosure_posts']}%" for g in names],
    ], head), ""]
    out += ["### 정보 줄 항목 (글 비율)", table(rows_from("spec_fields"), head), ""]
    out += ["## 사진", table([
        ["사진 수 중앙값 (가운데 50%)"] + [f"{gs[g]['images_median']} ({gs[g]['images_q'][0]}~{gs[g]['images_q'][1]})" for g in names],
        ["PNG 비율 (캡처가 많음)"] + [f"{gs[g]['img_png_share']}%" for g in names],
        ["캡처형 파일 이름"] + [f"{gs[g]['img_capture_name_share']}%" for g in names],
        ["정사각형 / 세로 / 가로"] + [f"{gs[g]['img_square_share']} / {gs[g]['img_portrait_share']} / {gs[g]['img_landscape_share']}%" for g in names],
        ["사진 묶음(콜라주·슬라이드) 쓴 글"] + [f"{gs[g]['img_group_posts']}%" for g in names],
        ["임베드(유튜브·인스타 넣기) 쓴 글"] + [f"{gs[g]['embed_posts']}%" for g in names],
        ["AI 이미지 표시"] + [f"{gs[g]['ai_posts']}%" for g in names],
    ], head), ""]
    out += ["### 사진 파일 이름으로 본 출처 (사진 비율, 추정)", table(rows_from("img_file_kinds"), head), ""]
    out += ["## 글 모양·시간", table([
        ["글자 수 중앙값 (가운데 50%)"] + [f"{gs[g]['chars_median']} ({gs[g]['chars_q'][0]}~{gs[g]['chars_q'][1]})" for g in names],
        ["태그 수 중앙값"] + [gs[g]["tags_median"] for g in names],
        ["굵게 쓴 글"] + [f"{gs[g]['bold_posts']}%" for g in names],
        ["'~요' 말투 비율(중앙값)"] + [f"{gs[g]['polite_share']}%" for g in names],
        ["노출 횟수 중앙값"] + [gs[g]["exposures_median"] for g in names],
        ["발행→노출 중앙값(시간)"] + [gs[g]["lag_hours_median"] for g in names],
        ["3일 넘어 노출"] + [f"{gs[g]['lag_over_3d']}%" if gs[g]['lag_over_3d'] is not None else "–" for g in names],
    ], head), ""]
    out += ["### 소제목 요소 (글 비율)", table(rows_from("heading_elements"), head), ""]
    out += ["### 발행 시간대", table(rows_from("hour_bands"), head), ""]
    if "SF_HF" in gs:
        out += ["### 추천 경로 (홈판)", table([[k, f"{v}%"] for k, v in gs["SF_HF"]["retrievers"].items()], ["경로", "글 비율"]), ""]
    out += ["## 블로그", table([[b["blog_id"], b["hf_posts"], b["exposures"], b["subscribers"], "O" if b["feedmaker"] else "",
                                "O" if b["mate"] else "", b["per_day"], f"{b['recent_fashion_share']}%" if b["recent_fashion_share"] is not None else "–",
                                b["top_hour"]] for b in s["blogs"]],
                               ["블로그", "홈판 글", "노출", "이웃", "피드메이커", "메이트", "하루 글", "최근 글 중 패션 제목", "가장 많은 발행 시간대"]), ""]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-dir", default=str(ROOT / "data" / "homefeed"))
    a = ap.parse_args(argv)
    d = Path(a.data_dir)
    data = load(d)
    lab_f = d / "title_labels.json"
    labels = json.loads(lab_f.read_text(encoding="utf-8")) if lab_f.exists() else {}
    keys = set(data["posts"])
    s = run(data, labels, read_pages(d, keys))
    write_json(d / "fashion.json", s)
    (d / "fashion.md").write_text(to_markdown(s), encoding="utf-8")
    g = s["groups"].get("SF_HF", {})
    print(f"홈판 스타 패션 {g.get('posts')}글·{g.get('blogs')}블로그 → {d / 'fashion.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
