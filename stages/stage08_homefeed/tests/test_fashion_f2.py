from datetime import datetime

from stages.stage08_homefeed import fashion_f2 as f2


def test_recent_posts():
    now = datetime.fromisoformat("2026-12-30T15:00:00+09:00")
    posts = [{"added_at": "2026-12-30T10:00:00+09:00"}, {"added_at": "2026-12-28T14:00:00+09:00"}, {"added_at": ""}]
    assert len(f2.recent_posts(posts, now)) == 1


def test_norm_and_kind():
    assert f2.norm_person("아이브 장원영") == "장원영"
    assert f2.item_kind("그레이 헤링본 코트") == "코트"
    assert f2.item_kind("블랙 자켓") == "재킷"
    assert f2.item_kind("미니 백") == "가방"


def test_group_and_pick():
    posts = [{"blog_id": "a", "title": "장원영 코트 410만원"}, {"blog_id": "b", "title": "아이브 장원영 롱코트"},
             {"blog_id": "c", "title": "수지 드레스, 아이보리예요?"}]
    labels = [{"i": 0, "person": "장원영", "item": "블랙 코트", "scene": "공항"},
              {"i": 1, "person": "아이브 장원영", "item": "롱코트", "scene": ""},
              {"i": 2, "person": "수지", "item": "흰 드레스", "scene": "백상"}]
    g = f2.group_titles(labels, posts)
    assert g[0]["blogs"] == ["a", "b"] and g[0]["info_hint"] and g[0]["scene"] == "공항"
    c = f2.pick_candidates(g, n=2)
    assert [x["type"] for x in c] == ["정보형", "장면형"] and c[0]["id"] == "f01"


def test_parse_won_and_gap():
    assert f2.parse_won("259,000원") == 259000
    assert f2.parse_won("25만 9천원") == 259000
    assert f2.parse_won("410만원") == 4100000
    assert f2.parse_won("1,530달러") is None
    assert f2.parse_won("") is None
    assert f2.price_gap(200000, 210000) == 5.0


def test_decide():
    ops = {"ksi507": "g1", "take1345": "g1"}
    cl = [
        {"blog": "ksi507", "about": True, "same_scene": True, "brand": "미치코런던", "brand_en": "MICHIKO LONDON", "product": "하이넥 울 하프코트", "price": "259,000원"},
        {"blog": "take1345", "about": True, "same_scene": True, "brand": "미치코런던", "brand_en": "", "product": "하이넥 하프코트", "price": "259,000원"},
        {"blog": "x", "about": True, "same_scene": True, "brand": "MICHIKO LONDON", "brand_en": "MICHIKO LONDON", "product": "하이넥 울 하프 코트", "price": "26만원"},
        {"blog": "y", "about": True, "same_scene": False, "brand": "구호", "brand_en": "", "product": "롱코트", "price": ""},
    ]
    d = f2.decide(cl, ops)
    # 같은 운영자 두 곳은 1곳 → 장면 블로그 2(g1, x), 브랜드 주장 2곳(미치코런던 g1, x)
    assert d["scene_blogs"] == 2 and d["scene_ok"]
    assert d["brand_claims"] == 2 and d["brand_ok"] and d["product_ok"]
    assert not d["brand_conflict"]  # 다른 장면(y)은 세지 않음
    assert d["blog_price_conflict"] and d["blog_price"] == 259000


def test_vendor_operator():
    assert f2.operator_of("eyespace_shop", {}) == f2.operator_of("eyespaceshop", {})


def test_claim_blog_and_dedupe():
    names = {"B1": "rokcorps52/224000000001", "B3": "alfksl1/224000000003"}
    assert f2.claim_blog("B1 (rokcorps52", names) == "rokcorps52"
    assert f2.claim_blog("B3", names) == "alfksl1"
    assert f2.claim_blog("https://m.blog.naver.com/abc_1/224000000009", names) == "abc_1"
    u = f2.dedupe_urls(["https://m.blog.naver.com/a1b/224000000001", "https://blog.naver.com/a1b/224000000001",
                        "https://blog.naver.com/PostView.naver?blogId=a1b&logNo=224000000001", "https://m.blog.naver.com/zz9/224000000002"])
    assert u == ["https://m.blog.naver.com/a1b/224000000001", "https://m.blog.naver.com/zz9/224000000002"]


def test_shop_query():
    assert f2.shop_query({"brand": "ALAÏA", "product": "ALAÏA Rectangular Large Belt in Nubuck (품번 AA1C3009)"}) == "ALAÏA Rectangular Large Belt in Nubuck"
    assert f2.shop_query({"brand": "얀얀", "product": "LAZA 워크 재킷 / 숏코트 (품번 YYK-YYW25)"}) == "얀얀 LAZA 워크 재킷 / 숏코트"
