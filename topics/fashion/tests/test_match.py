from datetime import date

from topics.fashion.select import match as m

TODAY = date(2026, 12, 30)


def test_brand_compare():
    assert m.norm_brand("바잘(VARZAR)") == "varzar"
    assert m.norm_brand("ALAÏA") == "alaia"
    a = {"brand": "미치코런던", "brand_en": "MICHIKO LONDON"}
    assert m.same_claim(a, {"brand": "MICHIKO LONDON KOSHINO", "brand_en": ""})
    assert not m.same_claim(a, {"brand": "구호", "brand_en": "KUHO"})


def test_parse_won():
    assert m.parse_won("259,000원") == 259000
    assert m.parse_won("25만 9천원") == 259000
    assert m.parse_won("410만원") == 4100000
    assert m.parse_won("정가 1,250,000원 / 할인 750,000원 / 해외 855달러") == 1250000
    assert m.parse_won("1,530달러") is None
    assert m.parse_won("") is None


def test_price_text():
    assert m.price_text(259000, "shop", date(2026, 12, 30)) == "259,000원 (12월 30일 네이버 쇼핑 기준)"
    assert m.price_text(166000, "blog", date(2026, 12, 28)) == "166,000원 (12월 28일 블로그 글 기준)"
    assert m.price_text(None, "blog", None) == ""


def test_urls_and_labels():
    u = m.dedupe_urls(["https://m.blog.naver.com/a1b/224000000001", "https://blog.naver.com/a1b/224000000001",
                       "https://blog.naver.com/PostView.naver?blogId=a1b&logNo=224000000001", "https://x.com/1"])
    assert u == ["https://m.blog.naver.com/a1b/224000000001"]
    names = {"B1": "rokcorps52"}
    assert m.claim_blog("B1 (rokcorps52", names) == "rokcorps52"
    assert m.claim_blog("B1", names) == "rokcorps52"
    assert m.claim_blog("https://m.blog.naver.com/abc_1/224000000009", names) == "abc_1"
    assert m.operator_of("eyespace_shop", {}) == m.operator_of("eyespaceshop", {})


def test_shop_query():
    assert m.shop_query({"brand": "ALAÏA", "product": "ALAÏA Rectangular Large Belt (품번 AA1C)"}) == "ALAÏA Rectangular Large Belt"
    assert m.shop_query({"brand": "얀얀 (YANYAN)", "product": "LAZA 워크 재킷 (컬러 카멜)"}) == "얀얀 LAZA 워크 재킷"


def test_group_and_pick():
    posts = [{"blog_id": "a", "title": "장원영 코트 410만원"}, {"blog_id": "b", "title": "아이브 장원영 롱코트"},
             {"blog_id": "c", "title": "수지 드레스, 아이보리예요?"}, {"blog_id": "d", "title": "박민영, 안유진 드레스"}]
    labels = [{"i": 0, "person": "장원영", "item": "블랙 코트", "scene": "공항"},
              {"i": 1, "person": "아이브 장원영", "item": "롱코트", "scene": ""},
              {"i": 2, "person": "수지", "item": "흰 드레스", "scene": "백상"},
              {"i": 3, "person": "박민영, 안유진", "item": "드레스", "scene": ""},
              {"i": 9, "person": "x", "item": "y", "scene": ""}]
    g = m.group_titles(labels, posts)
    assert g[0]["blogs"] == ["a", "b"] and g[0]["kind"] == "코트" and g[0]["info_hint"]
    assert {d["person_key"] for d in g} == {"장원영", "수지", "박민영"}
    c = m.pick_candidates(g, n=2)
    assert [x["id"] for x in c] == ["f01", "f02"] and c[0]["expected"] == "정보형"


def _cl(blog, **kw):
    base = {"blog": blog, "about": True, "same_scene": True, "scene_date": "2026-12-28", "similar": False,
            "brand": "", "brand_en": "", "product": "", "price": "", "posted": "2026-12-29"}
    base.update(kw)
    return base


def test_decide_scene_and_brand():
    ops = {"ksi507": "g1", "take1345": "g1"}
    cl = [_cl("ksi507", brand="미치코런던", brand_en="MICHIKO LONDON", product="하이넥 울 하프코트", price="259,000원"),
          _cl("take1345", brand="미치코런던", product="하이넥 하프코트", price="259,000원"),
          _cl("x", brand="MICHIKO LONDON", product="하이넥 울 하프 코트", price="26만원", posted="2026-12-27"),
          _cl("y", same_scene=False, brand="구호", product="롱코트")]
    d = m.decide(cl, ops, TODAY)
    # 같은 운영자 두 곳은 1곳 → 장면 블로그 2, 브랜드 2곳
    assert d["scene_blogs"] == 2 and d["scene_ok"] and d["scene_days_ago"] == 2
    assert d["brand_ok"] and d["brand"]["support"] == 2 and d["product_ok"] and not d["brand_conflict"]
    assert d["blog_price"] == 259000 and d["blog_price_date"] == "2026-12-29" and d["blog_price_conflict"]
    assert m.final_type(d) == "정보형"


def test_decide_old_scene_fails():
    cl = [_cl("a", scene_date="2024-12-27"), _cl("b", scene_date="2024-12-27")]
    d = m.decide(cl, {}, TODAY)
    assert d["scene_blogs"] == 2 and not d["scene_fresh"] and not d["scene_ok"]
    assert m.final_type(d) is None
    # 날짜를 모르면 확인 못 함
    d2 = m.decide([_cl("a", scene_date=""), _cl("b", scene_date="")], {}, TODAY)
    assert not d2["scene_ok"]


def test_info_falls_back_to_scene():
    # 브랜드를 한 곳만 말함 → 정보형 아님, 장면 조건은 됨 → 장면형
    cl = [_cl("a", brand="프라다", product="패딩"), _cl("b")]
    d = m.decide(cl, {}, TODAY)
    assert not d["brand_ok"] and d["scene_ok"] and m.final_type(d) == "장면형"


def test_brand_conflict():
    cl = [_cl("a", brand="구호"), _cl("b", brand="프라다"), _cl("c", brand="샤넬")]
    d = m.decide(cl, {}, TODAY)
    assert not d["brand_ok"] and d["brand_conflict"]


def test_score():
    c = {"blogs": ["a", "b", "c", "d"], "kind": "코트", "type": "정보형", "price": {"won": 4100000},
         "m1": {"scene_blogs": 6, "scene_days_ago": 0, "scene_date": "2026-12-30"}}
    assert m.score(c)["합계"] == 100.0
    c2 = dict(c, type="장면형", kind="드레스", blogs=["a"], m1={"scene_blogs": 2, "scene_days_ago": 7, "scene_date": None})
    s = m.score(c2)
    assert s["합계"] == round(7.5 + 20 * 2 / 6 + 7 + 0 + 10, 1)


def test_date_must_come_from_post():
    # LLM이 날짜를 적었어도 근거가 '없음'(발행일로 채움)이면 날짜 모름 → 탈락
    cl = [_cl("a", date_basis="없음"), _cl("b", date_basis="없음")]
    d = m.decide(cl, {}, TODAY)
    assert d["scene_date"] is None and not d["scene_ok"] and m.final_type(d) is None
    cl[0]["date_basis"] = "상대 날짜"
    assert m.decide(cl, {}, TODAY)["scene_ok"]


def test_refresh_scene():
    d = m.decide([_cl("a", scene_date=""), _cl("b", scene_date="")], {}, TODAY)
    assert not d["scene_ok"]
    d["scene_date"] = "2026-12-29"
    m.refresh_scene(d, TODAY)
    assert d["scene_ok"] and d["scene_days_ago"] == 1


from datetime import datetime, timedelta, timezone  # noqa: E402

END = datetime(2026, 12, 30, 21, 0, tzinfo=timezone(timedelta(hours=9)))


def _u(blog, hours_ago, **kw):
    return _cl(blog, scene_date="", date_basis="없음", posted=(END - timedelta(hours=hours_ago)).isoformat(), **kw)


def test_undated_scene_first_post_48h():
    d = m.decide([_u("a", 30), _u("b", 10)], {}, TODAY, end=END)
    assert not d["dated"] and d["first_post_hours"] == 30 and d["scene_ok"] and m.final_type(d) == "장면형"
    d = m.decide([_u("a", 60), _u("b", 10)], {}, TODAY, end=END)   # 첫 글이 60시간 전
    assert not d["scene_ok"] and m.final_type(d) is None


def test_undated_old_evidence_drops():
    d = m.decide([_u("a", 5, old_scene=True, old_evidence="2024 AAA"), _u("b", 3)], {}, TODAY, end=END)
    assert d["old_evidence"] == [{"blog": "a", "evidence": "2024 AAA"}] and m.final_type(d) is None


def test_undated_info_needs_sale():
    cl = [_u("a", 100, brand="휠라", product="에어플로우 다운"), _u("b", 90, brand="휠라", product="에어플로우 다운")]
    d = m.decide(cl, {}, TODAY, end=END, undated={"info_needs_sale": True})
    assert d["needs_sale"] and m.final_type(d) == "정보형"
    assert m.after_sale_check(dict(d), True) == "정보형"
    # 판매 중이 아니고 첫 글도 48시간 넘음 → 탈락
    assert m.after_sale_check(dict(d), False) is None
    d2 = m.decide([_u("a", 20, brand="휠라"), _u("b", 5, brand="휠라")], {}, TODAY, end=END, undated={"info_needs_sale": True})
    assert m.after_sale_check(d2, False) == "장면형"


def test_dated_still_capped_and_undated_off():
    d = m.decide([_cl("a", scene_date="2026-12-20"), _cl("b", scene_date="2026-12-20")], {}, TODAY, end=END)
    assert d["dated"] and not d["scene_ok"]
    d = m.decide([_u("a", 5), _u("b", 3)], {}, TODAY, end=END, undated={"allow": False})
    assert not d["scene_ok"]


def test_undated_old_first_post_is_old_evidence():
    # 날짜 없는 정보형이라도 첫 글이 7일보다 오래됐으면 오래된 장면 (판매 중이어도 뺌)
    cl = [_u("a", 24 * 50, brand="프라다"), _u("b", 5, brand="프라다")]
    d = m.decide(cl, {}, TODAY, end=END)
    assert d["old_evidence"][-1]["evidence"] == "첫 글이 50일 전" and m.final_type(d) is None


def test_undated_info_default_keeps_sold_out():
    # 기본값: 판매 여부와 상관없이 정보형 (빼는 건 브랜드 미확인·오래된 장면 증거뿐)
    cl = [_u("a", 100, brand="휠라"), _u("b", 90, brand="휠라")]
    d = m.decide(cl, {}, TODAY, end=END)
    assert not d["needs_sale"] and m.final_type(d) == "정보형"
