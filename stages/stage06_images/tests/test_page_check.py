# -*- coding: utf-8 -*-
"""기사 페이지 안 다른 기사 사진 거르기 (2026-12-30 전소미 편 cashfeed 사이드바 썸네일)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from stages.stage06_images import page_check as pc  # noqa: E402

PAGE = "https://www.cashfeed.co.kr/posts/16614313"
HTML = """<meta property="og:image" content="https://cdn.cashfeed.co.kr/post/16614313/thumbnail/9a986d603b.jpg">
<div class="body"><img src="https://cdn.cashfeed.co.kr/post/16614313/body/aaaaaa1111.jpg"></div>
<a href=" https://www.slist.kr/news/articleView.html?idxno=793656 " class="list-item"><div class="title">다른 기사</div>
<div class="image right"><img src="https://cdn.cashfeed.co.kr/post/16618418/thumbnail/0ffc23259c.jpg"></div></a>
<a href="/posts/16614313"><img src="https://cdn.cashfeed.co.kr/post/16614313/x/selflink01.jpg"></a>
<a href="https://cdn.cashfeed.co.kr/big/zoom000001.jpg"><img src="https://cdn.cashfeed.co.kr/small/zoom000001.jpg"></a>
<script>window.__NUXT__={"img":"https://cdn.cashfeed.co.kr/post/16618418/thumbnail/0ffc23259c.jpg"}</script>"""


def test_sidebar_thumbnail_is_other_article():
    assert pc.other_article_photo(HTML, "https://cdn.cashfeed.co.kr/post/16618418/thumbnail/0ffc23259c.jpg", PAGE) is True


def test_body_and_own_links_are_kept():
    for src in ("https://cdn.cashfeed.co.kr/post/16614313/body/aaaaaa1111.jpg",
                "https://cdn.cashfeed.co.kr/post/16614313/thumbnail/9a986d603b.jpg",
                "https://cdn.cashfeed.co.kr/post/16614313/x/selflink01.jpg",
                "https://cdn.cashfeed.co.kr/small/zoom000001.jpg"):
        assert pc.other_article_photo(HTML, src, PAGE) is False, src


def test_unknown_when_page_missing_or_photo_not_found():
    assert pc.other_article_photo(None, "https://x/a/abcdef.jpg", PAGE) is None
    assert pc.other_article_photo(HTML, "https://x/a/notthere99.jpg", PAGE) is None


def test_mark_only_google_and_caches():
    calls = []

    def page_fn(url):
        calls.append(url)
        return HTML
    cands = [{"sha256": "a", "origin": "google", "page_url": PAGE,
              "source_url": "https://cdn.cashfeed.co.kr/post/16618418/thumbnail/0ffc23259c.jpg"},
             {"sha256": "b", "origin": "article", "page_url": PAGE, "source_url": "https://x/y/zzzzzz.jpg"}]
    done = {}
    assert pc.mark(cands, page_fn, done) == 1 and cands[0]["other_article"] and "other_article" not in cands[1]
    pc.mark(cands, page_fn, done)
    assert len(calls) == 1  # 이미 본 사진은 다시 안 받음
    assert pc.mark(cands, None) == 0  # page_fn 없으면 아무것도 안 함
