# -*- coding: utf-8 -*-
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from stages.stage08_homefeed import fashion_paths as fp  # noqa: E402


def test_norm_brand():
    assert fp.norm_brand("바잘(VARZAR)") == "varzar"
    assert fp.norm_brand("Bottega Veneta") == "bottegaveneta"
    assert fp.norm_brand("지오다노") == "지오다노" and fp.norm_brand(None) == ""
    assert fp.brand_key({"brand": "샤넬", "brand_en": "CHANEL"}) == "chanel"
    assert fp.same_brand("bottegaveneta", "bottega") and not fp.same_brand("ab", "abc") and not fp.same_brand("", "x")


def test_blog_consensus():
    claims = [{"blog": "a/1", "brand": "지오다노", "brand_en": "GIORDANO", "product": "숏 푸퍼"},
              {"blog": "b/2", "brand": "지오다노", "brand_en": "", "product": "오버핏 후드 숏 푸퍼 패딩"},
              {"blog": "c/3", "brand": "바잘", "brand_en": "VARZAR", "product": "바라클라바"}]
    got = fp.blog_consensus(claims)  # 한 글은 영문, 한 글은 한글만 적어도 한글 표기로 맞춘다
    assert got["support"] == 2 and got["product"] == "오버핏 후드 숏 푸퍼 패딩"
    assert fp.blog_consensus(claims[:1]) is None
    # 같은 블로그가 두 번 말해도 1곳
    assert fp.blog_consensus([claims[0], dict(claims[0])]) is None


def test_title_and_key():
    assert fp.is_fashion_title("트레저 도영, 한파엔 롱코트 패션") and not fp.is_fashion_title("강남 신세계 매출 4조")
    assert fp.case_key("문 가영", "퍼플 패딩") == "문가영|퍼플패딩"


def test_build_cases_and_score():
    ext = [{"title": "t1", "url": "u1", "cases": [
        {"person": "문가영", "item": "퍼플 패딩", "brand": "지오다노", "brand_en": "GIORDANO", "product": "푸퍼", "price": "", "evidence": "e"},
        {"person": "문가영", "item": "크림 바라클라바", "brand": "", "brand_en": "", "product": "", "price": "", "evidence": ""}]},
        {"title": "t2", "url": "u2", "cases": [{"person": "문가영", "item": "퍼플패딩", "brand": "", "brand_en": "", "product": "", "price": "", "evidence": ""}]}]
    cases = fp.build_cases(ext)
    assert [c["id"] for c in cases] == ["c01", "c02"] and len(cases[0]["articles"]) == 2
    assert cases[0]["article"]["brand"] == "지오다노" and cases[1]["article"] is None
    cases[0]["shop"] = {"brand": "지오다노", "brand_en": "GIORDANO"}
    cases[0]["blog"] = {"brand": "다른브랜드", "brand_en": ""}
    cases[1]["shop"] = None
    cases[1]["blog"] = {"brand": "바잘", "brand_en": "VARZAR"}
    s = fp.score_cases(cases)
    assert s["paths"]["article"] == {"answered": 1, "answered_pct": 50.0, "checkable": 1, "correct": 1, "accuracy_pct": 100.0, "wrong": []}
    assert s["paths"]["blog"]["wrong"] == ["c01"] and s["paths"]["blog"]["checkable"] == 1  # c02는 1경로뿐 → 기준 답 없음
    cases[1]["verdict_brand"] = "바잘|VARZAR"  # 사람 판정이 있으면 그걸 기준으로
    s = fp.score_cases(cases)
    assert s["paths"]["blog"]["checkable"] == 2 and s["paths"]["blog"]["correct"] == 1 and s["has_ref"] == 2


def test_scene_mismatch_verdict():
    cases = [{"id": "c01", "blog": {"brand": "하이칼라", "brand_en": "Highcollar"}, "verdict_brand": "-"}]
    s = fp.score_cases(cases)
    assert s["paths"]["blog"]["checkable"] == 1 and s["paths"]["blog"]["correct"] == 0 and s["paths"]["blog"]["wrong"] == ["c01"]
