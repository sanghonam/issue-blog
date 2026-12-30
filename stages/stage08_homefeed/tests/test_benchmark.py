# -*- coding: utf-8 -*-
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from stages.stage08_homefeed import benchmark as bm  # noqa: E402


def _blog(subs, cats, mate=False):
    posts = [{"log_no": 100 + i, "title": f"글{i}", "like": i, "comment": 0,
              "added_at": f"2026-12-{20 + i:02d}T{10 + i:02d}:00:00+09:00", "category": c} for i, c in enumerate(cats)]
    return {"info": {"subscriberCount": subs, "dayVisitorCount": 10, "totalVisitorCount": 1000,
                     "isNaverMateBlog": mate, "mateInfo": {"topic": "방송"} if mate else None}, "posts": posts}


def test_feedmaker_and_size():
    assert bm.is_feedmaker("[피드메이커 4기] 엔터") and bm.is_feedmaker("[피드메이커\xa04기]엔터") and not bm.is_feedmaker("연예")
    assert bm.size_bucket(None) == "1천 미만" and bm.size_bucket(3000) == "3천~1만" and bm.size_bucket(10000) == "1만 이상"


def test_blog_profile():
    p = bm.blog_profile(_blog(5000, ["[피드메이커 4기] 엔터", "[피드메이커 4기] 엔터", "일상"], mate=True))
    assert p["feedmaker"] and p["mate"] and p["mate_topic"] == "방송"
    assert p["feedmaker_post_share"] == 66.7 and p["top_category_share"] == 66.7
    assert p["per_day"] == 1.44  # 3개 / (2일 2시간)


def test_route_stats_and_same_blog():
    blogs = {"a": _blog(500, ["[피드메이커 4기] 엔터", "일상", "일상"]), "b": _blog(20000, ["연예", "연예", "연예"])}
    rs = [{"blog_id": "a", "log_no": 100, "hf": {"retrievers": {"promotion_boost": 2}}, "blog": {"subscribers": 500}},
          {"blog_id": "b", "log_no": 100, "hf": {"retrievers": {"shortents": 1}}, "blog": {"subscribers": 20000}}]
    r = bm.route_stats(rs, blogs)
    assert r["promotion_boost"]["feedmaker_post"] == 100.0 and r["promotion_boost"]["small_blog"] == 100.0
    assert r["shortents"]["feedmaker_post"] == 0.0
    hf_keys = {("a", 100), ("b", 100)}
    c = bm.same_blog_compare(rs, blogs, hf_keys)
    assert c["blogs"] == 2 and c["shown"]["n"] == 2 and c["others"]["n"] == 4
    assert c["shown"]["피드메이커 카테고리"] == 50.0 and c["others"]["피드메이커 카테고리"] == 0.0
