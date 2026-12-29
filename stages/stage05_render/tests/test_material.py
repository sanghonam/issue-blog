# -*- coding: utf-8 -*-
"""Stage 05 Step 1 테스트: 이슈별 원문 발췌·발언·출처 묶음."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stages.stage05_render import material as mt  # noqa: E402


def src(url, kind="news", name="OSEN", rank=None, t="2026-12-29T09:00:00+09:00", title="제목"):
    d = {"type": kind, "title": title, "url": url, "published_at": t}
    if kind == "news":
        d.update(press=name, rank=rank)
    else:
        d["name"] = name
    return d


def raw(url, body="", summary=""):
    return {"url": url, "body_text": body, "summary": summary}


def issue(sources, **over):
    d = {"id": "i01", "post_order": 1, "title": "옥순·영호 폭로전", "summary": "요약", "key_points": ["p"],
         "status": "공식입장", "tone": "normal", "event_types": {"논란": 5, "열애": 2}, "headline_people": ["옥순"],
         "people": ["옥순", "영호"], "groups": [], "works": ["나는 솔로"], "time_range": ["a", "b"], "sources": sources}
    d.update(over)
    return d


def test_extract_quotes():
    text = '옥순은 "풀대출 개원 빚쟁이였다"고 했다. 영호는 “물어?”라고 썼다. "응" "풀대출  개원 빚쟁이였다"'
    assert mt.extract_quotes(text) == ["풀대출 개원 빚쟁이였다"]  # 4자 미만(물어?, 응) 제외, 공백 차이 중복 제거
    assert mt.extract_quotes('그는 “정말 감사합니다, 여러분”이라고') == ["정말 감사합니다, 여러분"]
    assert mt.norm_quote("물어 ?!") == "물어"


def test_order_news_by_rank_then_blogs_newest_and_bodyless_last():
    sources = [src("b1", "blog", "블로그A", t="2026-12-29T07:00:00+09:00"), src("n2", rank=8), src("n1", rank=3),
               src("b2", "blog", "블로그B", t="2026-12-29T09:00:00+09:00"), src("n0", rank=1)]
    raws = mt.index_by_url([raw("b1", "본문b1"), raw("n2", "본문n2"), raw("n1", "본문n1"), raw("b2", "본문b2"),
                            raw("n0", "", "요약만")])
    ex = mt.build_excerpts(sources, raws)
    assert [e["url"] for e in ex] == ["n1", "n2", "b2", "b1", "n0"]
    assert ex[-1]["has_body"] is False and ex[-1]["text"] == "요약만"
    assert [e["n"] for e in ex] == [1, 2, 3, 4, 5]


def test_limits_count_per_item_and_total():
    sources = [src(f"n{i}", rank=i + 1) for i in range(8)]
    raws = mt.index_by_url([raw(f"n{i}", "가" * 2000) for i in range(8)])
    ex = mt.build_excerpts(sources, raws)
    assert len(ex) == 6  # 최대 6건이지만 합계 8,000자에서 끊김
    assert all(len(e["text"]) <= mt.EXCERPT_CHARS for e in ex)
    assert sum(len(e["text"]) for e in ex) <= mt.TOTAL_CHARS
    assert ex[0]["truncated"] is True
    assert len(mt.build_excerpts([src(f"m{i}", rank=i) for i in range(9)],
                                 mt.index_by_url([raw(f"m{i}", "짧은 본문") for i in range(9)]))) == mt.MAX_EXCERPTS


def test_missing_raw_is_skipped():
    ex = mt.build_excerpts([src("x", rank=1), src("y", rank=2)], mt.index_by_url([raw("y", "본문")]))
    assert [e["url"] for e in ex] == ["y"]


def test_references_dedup_and_caps():
    sources = [src("n1", name="OSEN", rank=1), src("n2", name="OSEN", rank=2), src("n3", name="스타뉴스", rank=3),
               src("n4", name="뉴스엔", rank=4), src("n5", name="MBN", rank=5),
               src("b1", "blog", "블로그A"), src("b2", "blog", "블로그A"), src("b3", "blog", "블로그B"), src("b4", "blog", "블로그C")]
    refs = mt.build_references(sources)
    assert [r["source"] for r in refs["news"]] == ["OSEN", "스타뉴스", "뉴스엔"]
    assert [r["url"] for r in refs["news"]] == ["n1", "n3", "n4"]
    assert len(refs["blogs"]) == 2 and len({r["source"] for r in refs["blogs"]}) == 2


def test_build_material_full():
    sources = [src("n1", name="스타뉴스", rank=4, title='옥순 "위장 결별이었다" 폭로'), src("b1", "blog", "연예 INSIDE")]
    raws = mt.index_by_url([raw("n1", '옥순은 "풀대출 개원 빚쟁이였다"라고 적었다.'), raw("b1", "영호가 반박했다.")])
    ext = mt.index_by_url([{"url": "n1", "key_facts": ["옥순 재반박", "치과 방문"]}, {"url": "b1", "key_facts": []}])
    m = mt.build_material(issue(sources), raws, ext)
    assert m["issue_id"] == "i01" and m["event_type"] == "논란" and m["tone"] == "normal"
    assert [q["text"] for q in m["quotes"]] == ["위장 결별이었다", "풀대출 개원 빚쟁이였다"]
    assert m["key_facts"] == [{"source": "스타뉴스", "facts": ["옥순 재반박", "치과 방문"]}]
    assert m["references"]["news"][0]["source"] == "스타뉴스" and m["references"]["blogs"][0]["source"] == "연예 INSIDE"
    assert m["excerpt_chars"] == sum(len(e["text"]) for e in m["excerpts"])
    assert "풀대출" in mt.source_text(m) and "위장 결별" in mt.source_text(m)


def test_build_material_no_sources():
    m = mt.build_material(issue([], event_types={}), {})
    assert m["excerpts"] == [] and m["quotes"] == [] and m["event_type"] is None
    assert m["references"] == {"news": [], "blogs": []}


def test_backfill_only_missing_bodies_of_issue_news():
    raws = mt.index_by_url([
        {"url": "n1", "office_id": "1", "article_id": "a", "body_text": "", "published_at": "2026-12-29T00:00:00+09:00"},
        {"url": "n2", "office_id": "2", "article_id": "b", "body_text": "이미 있음"},
        {"url": "n3", "office_id": "3", "article_id": "c", "body_text": ""},
        {"url": "b1", "body_text": ""},
    ])
    issues = [{"sources": [src("n1", rank=1), src("n2", rank=2), src("n3", rank=3), src("b1", "blog", "블로그")]},
              {"sources": [src("n1", rank=1)]}]  # 같은 기사는 한 번만
    calls = []

    def fetch(office, article):
        calls.append((office, article))
        if office == "3":
            return None, "HTTP 404"
        return {"body_text": "가" * 3000, "published_at": "2026-12-28T14:17:00+09:00"}, None

    out, st = mt.backfill_news_bodies(issues, raws, fetch, body_limit=2500)
    assert calls == [("1", "a"), ("3", "c")]
    assert len(out["n1"]["body_text"]) == 2500 and out["n1"]["published_at"] == "2026-12-28T14:17:00+09:00"
    assert raws["n1"]["body_text"] == ""  # 원본은 그대로
    assert out["n2"]["body_text"] == "이미 있음" and out["n3"]["body_text"] == ""
    assert st == {"tried": 2, "filled": 1, "failed": 1, "time_fixed": 1, "errors": [{"url": "n3", "error": "HTTP 404"}]}
