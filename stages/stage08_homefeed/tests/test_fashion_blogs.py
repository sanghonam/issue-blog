from stages.stage08_homefeed import fashion_blogs as fb


def test_blog_id_from():
    assert fb.blog_id_from("https://m.blog.naver.com/ksi507/224000000000") == "ksi507"
    assert fb.blog_id_from("https://m.blog.naver.com/PostView.naver?blogId=take1345&logNo=1") == "take1345"
    assert fb.blog_id_from("honey-rin/224494822000") == "honey-rin"
    assert fb.blog_id_from("B1") is None


def test_title_shares():
    posts = [{"title": t} for t in ["김고은 헤링본 코트 브랜드", "공항패션 니트 정보", "등촌 샤브샤브 레시피", "겨울 코트 코디 5가지"]]
    s = fb.title_shares(posts, {"김고은"})
    assert s == {"fashion": 75, "celeb_fashion": 50}
    assert fb.title_shares([], set()) == {"fashion": 0.0, "celeb_fashion": 0.0}


def test_category_and_dress():
    # 이름 목록에 없는 연예인이라도 '셀럽 패션' 카테고리 + 드레스면 연예인 패션 글
    posts = [{"title": "쯔위의 AAA 옅은 하늘빛 드레스", "category": "셀럽 패션"},
             {"title": "마흔다섯이라고는 안 믿겨.. 초코 패딩", "category": "요즘 패션"}]
    assert fb.title_shares(posts, set()) == {"fashion": 100, "celeb_fashion": 50}


def test_llm_shares():
    labels = [{"i": 0, "kind": "celeb_fashion"}, {"i": 1, "kind": "fashion"}, {"i": 2, "kind": "other"}, {"i": 3, "kind": "celeb_fashion"}]
    assert fb.llm_shares(labels, 4) == {"fashion": 75, "celeb_fashion": 50}
    assert fb.llm_shares(labels[:1], 4) is None  # 답이 절반 미만이면 낱말 규칙으로


def test_row_uses_llm():
    j = {"info": {"blogName": "코코디"}, "posts": [{"title": "정려원 초코 패딩", "category": "요즘 패션"}] * 2}
    r = fb.row("take1345", j, {}, set(), ["사용자"], [{"i": 0, "kind": "celeb_fashion"}, {"i": 1, "kind": "celeb_fashion"}])
    assert r["judged_by"] == "llm" and r["celeb_fashion"] == 100


def test_vendor():
    assert fb.is_vendor("eyespace_shop", "아이스페이스")
    assert fb.is_vendor("abc", "OO안경 압구정점")
    assert not fb.is_vendor("mythya0730", "블루")


def _r(**kw):
    base = {"vendor": False, "hf_star_fashion": 0, "celeb_fashion": 0, "feedmaker": False, "fashion": 0, "hf_fashion": 0}
    base.update(kw)
    return base


def test_tier():
    assert fb.tier(_r(hf_star_fashion=2, celeb_fashion=20)) == "A"
    assert fb.tier(_r(feedmaker=True, fashion=60, celeb_fashion=30)) == "B"
    assert fb.tier(_r(celeb_fashion=25)) == "C"
    assert fb.tier(_r(hf_fashion=3, fashion=50)) == "C"
    assert fb.tier(_r(vendor=True, hf_star_fashion=3, celeb_fashion=50)) == "X"
    assert fb.tier(_r(fashion=90)) == "X"


PAGE = ('<div class="se-main-container">'
        '<p class="se-text-paragraph">브랜드 : 미치코런던</p><p class="se-text-paragraph">가격 : 259,000원</p>'
        '<a data-linkdata=\'{"id" : "SE-1", "src" : "https://x/SE-1.jpg", "originalWidth" : "1080", "fileSize": "204800" }\'></a>'
        '<a data-linkdata=\'{"id" : "SE-2", "src" : "https://x/IMG_1234.PNG", "originalWidth" : "600", "fileSize": "102400" }\'></a>'
        '</div><div class="_checkVisible"></div>')


def test_image_and_post_quality():
    q = fb.image_quality(PAGE)
    assert q == {"n": 2, "w_med": 840.0, "big_share": 50, "kb_med": 150.0, "low_share": 50}
    pq = fb.post_quality(PAGE)
    assert pq["prices"] == 1 and pq["spec_lines"] == 2


def test_pick_posts():
    posts = [{"log_no": 1, "title": "레시피"}, {"log_no": 2, "title": "장원영 코트"}, {"log_no": 3, "title": "겨울 코트 코디"}]
    assert fb.pick_posts(posts, [{"i": 1, "kind": "celeb_fashion"}], k=2) == [2, 3]


def test_score():
    r = {"celeb_fashion": 100, "per_day": 6, "subscribers": 6000, "hf_star_fashion": 1, "hf_fashion": 1, "feedmaker": True,
         "quality": {"sampled": 3, "img_n": 12, "img_w": 1000, "img_low": 0, "price_posts": 100, "spec_posts": 100}}
    assert fb.score(r)["합계"] == 100.0
    r2 = dict(r, quality={"sampled": 0}, hf_star_fashion=0, hf_fashion=0, feedmaker=False, celeb_fashion=50, per_day=1.5)
    assert fb.score(r2)["합계"] == 26.5  # 구독자 6000 → 4점
    assert fb.is_vendor("wesee_pr", "") and not fb.is_vendor("smallcoco", "")
