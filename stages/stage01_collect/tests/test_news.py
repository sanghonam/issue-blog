# -*- coding: utf-8 -*-
"""Stage 01 Step 2 테스트: 파서(parsers.py) + 뉴스 수집(news.py)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[3]
STAGE = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(STAGE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import news as news_mod  # noqa: E402
import parsers  # noqa: E402
from common.http_client import HttpClient  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_client(handler, **kwargs) -> HttpClient:
    kwargs.setdefault("jitter", 0.0)
    kwargs.setdefault("host_min_interval", {})
    kwargs.setdefault("sleep", lambda s: None)
    return HttpClient(transport=httpx.MockTransport(handler), **kwargs)


# ---------------------------------------------------------------------------
# parsers: JSON-ish
# ---------------------------------------------------------------------------


def test_sanitize_jsonish_removes_nonstandard_escapes():
    raw = r"""{"a": "it\'s ok", "b": "back\\slash", "c": "quote\"x", "d": "\u0041"}"""
    out = parsers.sanitize_jsonish(raw)
    data = json.loads(out)
    assert data == {"a": "it's ok", "b": "back\\slash", "c": 'quote"x', "d": "A"}


def test_parse_naver_json_accepts_escaped_apostrophe():
    raw = r"""{"postList": [{"title": "it\'s a title"}]}"""
    assert parsers.parse_naver_json(raw)["postList"][0]["title"] == "it's a title"


# ---------------------------------------------------------------------------
# parsers: 날짜
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,iso,precision",
    [
        ("2026.12.23. 오전 10:19", "2026-12-23T10:19:00+09:00", "minute"),
        ("2026.12.23. 오후 2:59", "2026-12-23T14:59:00+09:00", "minute"),
        ("2026.12.23. 오후 12:05", "2026-12-23T12:05:00+09:00", "minute"),
        ("2026.12.23. 오전 12:30", "2026-12-23T00:30:00+09:00", "minute"),
        ("2026.12.23. 오후 11:59:30", "2026-12-23T23:59:30+09:00", "minute"),
        ("2026.12.23.", "2026-12-23T00:00:00+09:00", "date"),
        ("2026-12-23 09:05", "2026-12-23T09:05:00+09:00", "minute"),
        ("작성 2026/1/5 08:07", "2026-01-05T08:07:00+09:00", "minute"),
    ],
)
def test_parse_datetime_text(text, iso, precision):
    assert parsers.parse_datetime_text(text) == (iso, precision)


@pytest.mark.parametrize("bad", [None, "", "날짜 없음", "2026.13.40.", "2026.02.30.", "2026.12.23. 오후 25:00"])
def test_parse_datetime_text_invalid(bad):
    assert parsers.parse_datetime_text(bad) == (None, None)


def test_parse_news_date():
    assert parsers.parse_news_date("20261223") == "2026-12-23T00:00:00+09:00"
    assert parsers.parse_news_date("2026.12.23. 오후 2:59") == "2026-12-23T14:59:00+09:00"
    assert parsers.parse_news_date(None) is None
    assert parsers.parse_news_date("") is None
    assert parsers.parse_news_date("20261299") is None
    assert parsers.parse_news_date("garbage") is None


def test_parse_rss_pubdate():
    assert parsers.parse_rss_pubdate("Wed, 23 Dec 2026 20:11:06 +0900") == "2026-12-23T20:11:06+09:00"
    # UTC → KST 변환
    assert parsers.parse_rss_pubdate("Wed, 23 Dec 2026 11:11:06 +0000") == "2026-12-23T20:11:06+09:00"
    assert parsers.parse_rss_pubdate("") is None
    assert parsers.parse_rss_pubdate("not a date") is None


# ---------------------------------------------------------------------------
# parsers: 텍스트 정제
# ---------------------------------------------------------------------------


def test_normalize_text_and_clean_text_and_truncate():
    assert parsers.normalize_text("  a\u200b  b\n c  ") == "a b c"
    assert parsers.normalize_text(None) == ""
    assert parsers.normalize_body("  a  b \n\n  c\u00a0d \r\ne ") == "a b\nc d\ne"
    assert parsers.clean_text("&lt;b&gt;제목&lt;/b&gt; &#39;따옴표&#39; &amp; 기호") == "제목 '따옴표' & 기호"
    assert parsers.clean_text("<b>태그</b> 제거 &amp; 정리") == "태그 제거 & 정리"
    assert parsers.truncate_text("가나다라마바사", 4) == "가나다라"
    assert parsers.truncate_text("  abc  ", 10) == "  abc  "
    assert parsers.truncate_text("abcdef", None) == "abcdef"
    assert parsers.truncate_text("abcdef", 0) == "abcdef"


def test_decode_title_percent_encoded_utf8():
    raw = "%ED%91%9C%EC%9D%B8%EB%B4%89%2C+%EC%9D%B4%ED%98%BC+%ED%95%A9%EC%9D%98"
    assert parsers.decode_title(raw) == "표인봉, 이혼 합의"
    assert parsers.decode_title(None) == ""


# ---------------------------------------------------------------------------
# parsers: 뉴스 기사 HTML
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "filename,press,start,contains",
    [
        ("article_312_0000790144.html", "텐아시아", "[텐아시아=김세아 기자]", "허경환"),
        ("article_003_0014402794.html", "뉴시스", "[서울=뉴시스]", "임영웅"),
    ],
)
def test_extract_news_article_real_fixtures(filename, press, start, contains):
    parsed = parsers.extract_news_article(fixture_text(filename))
    assert parsed["press"] == press
    assert parsed["published_at"].startswith("2026-12-23T")
    assert parsed["published_at"].endswith("+09:00")
    assert parsed["published_at_precision"] == "minute"
    assert parsed["body_text"].startswith(start)
    assert contains in parsed["body_text"]
    # 사진 캡션(이미지 설명)은 본문에서 제외
    assert "사진=" not in parsed["body_text"]


def test_extract_news_article_body_limit():
    parsed = parsers.extract_news_article(fixture_text("article_312_0000790144.html"), body_limit=50)
    assert len(parsed["body_text"]) <= 50
    assert parsed["press"] == "텐아시아"


def test_extract_news_article_legacy_dic_area_and_script_removed():
    html = """
    <html><body>
      <div id="dic_area">
        <script>var secret = 1;</script>
        <style>.x{color:red}</style>
        첫째 문단<br><br>
        <p>둘째   문단</p>
        <div class="end_photo_org"><img src="x.jpg"><em class="img_desc">사진 설명 제외</em></div>
        <span>셋째 문단</span>
      </div>
    </body></html>
    """
    parsed = parsers.extract_news_article(html)
    body = parsed["body_text"]
    assert "첫째 문단" in body
    assert "둘째 문단" in body
    assert "셋째 문단" in body
    assert "secret" not in body
    assert "color:red" not in body
    assert "사진 설명 제외" not in body


def test_extract_press_name_variants():
    assert parsers.extract_press_name('<span class="x_press_name__abc">스타뉴스</span>') == "스타뉴스"
    assert parsers.extract_press_name("<div>Copyright ⓒ 뉴스엔. 무단전재</div>") == "뉴스엔"
    assert parsers.extract_press_name('foo \\"hname\\":\\"엑스포츠뉴스\\" bar') == "엑스포츠뉴스"
    assert parsers.extract_press_name("<p>언론사 정보 없음</p>") == ""


# ---------------------------------------------------------------------------
# news: 정규화·병합
# ---------------------------------------------------------------------------


def test_normalize_ranking_article_from_fixture():
    data = json.loads(fixture_text("ranking_most_viewed.json"))
    rec = news_mod.normalize_ranking_article(data["result"]["articles"][0], "most_viewed")
    assert rec is not None
    assert rec["id"] == "news_311_0002092260"
    assert rec["source_type"] == "news"
    assert rec["channels"] == ["most_viewed"]
    assert rec["rank"] == 1
    assert rec["office_id"] == "311"
    assert rec["article_id"] == "0002092260"
    assert rec["url"] == "https://n.news.naver.com/article/311/0002092260"
    assert rec["press"] == "엑스포츠뉴스"
    assert rec["title"].startswith("표인봉, ♥유정화와 이혼 합의")
    assert rec["summary"].startswith("개그맨 표인봉이")
    assert rec["count"] == 53606
    assert rec["published_at"] == "2026-12-23T00:00:00+09:00"
    assert rec["body_text"] == ""
    assert "thumbnail" not in rec
    assert set(rec) == set(news_mod.NEWS_FIELDS)


def test_normalize_ranking_article_missing_optional_fields():
    rec = news_mod.normalize_ranking_article(
        {"rank": "2", "officeId": "312", "articleId": "0000790144", "title": "t", "subContent": "s"},
        "five_minutes",
    )
    assert rec is not None
    assert rec["rank"] == 2
    assert rec["press"] == ""
    assert rec["published_at"] is None
    assert rec["count"] is None
    assert rec["url"] == "https://n.news.naver.com/article/312/0000790144"
    # id/url 필수값 없으면 제외
    assert news_mod.normalize_ranking_article({"rank": 1, "officeId": "312"}, "five_minutes") is None
    assert news_mod.normalize_ranking_article({"articleId": "1"}, "five_minutes") is None
    assert news_mod.normalize_ranking_article("not a dict", "five_minutes") is None  # type: ignore[arg-type]


def test_merge_news_items_channel_union_min_rank_and_fill():
    a = news_mod.normalize_ranking_article(
        {"rank": 5, "officeId": "312", "articleId": "0000790144", "title": "제목", "officeName": "텐아시아", "date": "20261223"},
        "five_minutes",
    )
    b = news_mod.normalize_ranking_article(
        {"rank": 2, "officeId": "312", "articleId": "0000790144", "title": "제목", "subContent": "요약", "officeName": "텐아시아"},
        "most_viewed",
    )
    c = news_mod.normalize_ranking_article(
        {"rank": 1, "officeId": "003", "articleId": "0014402794", "title": "다른 기사"},
        "sympathy",
    )
    merged = news_mod.merge_news_items([a, b, c])
    assert [m["id"] for m in merged] == ["news_003_0014402794", "news_312_0000790144"]
    m = merged[1]
    assert m["rank"] == 2
    assert m["channels"] == ["most_viewed", "five_minutes"]
    assert m["summary"] == "요약"  # b에서 보강
    assert m["published_at"] == "2026-12-23T00:00:00+09:00"  # a에서 보강
    assert m["press"] == "텐아시아"
    # 순위 없는 항목은 뒤로
    d = news_mod.normalize_ranking_article(
        {"rank": 9, "officeId": "609", "articleId": "0001199488", "title": "t"}, "five_minutes"
    )
    assert d is not None
    ns = news_mod.normalize_newsstand_items(
        [{"title": "뉴스스탠드 기사", "press": "스타뉴스", "url": "https://n.news.naver.com/article/108/0003497229"}]
    )[0]
    merged2 = news_mod.merge_news_items([ns[0], d])
    assert [x["id"] for x in merged2] == ["news_609_0001199488", "news_108_0003497229"]
    assert merged2[1]["channels"] == ["newsstand_ct6"]
    assert merged2[1]["rank"] is None


def test_real_ranking_fixtures_merge():
    items = []
    for channel, filename in [
        ("most_viewed", "ranking_most_viewed.json"),
        ("five_minutes", "ranking_five_minutes.json"),
        ("sympathy", "ranking_sympathy.json"),
    ]:
        data = json.loads(fixture_text(filename))
        for raw in data["result"]["articles"]:
            rec = news_mod.normalize_ranking_article(raw, channel)
            assert rec is not None
            items.append(rec)
    assert len(items) == 90
    merged = news_mod.merge_news_items(items)
    assert len(merged) == 70
    by_id = {m["id"]: m for m in merged}
    assert by_id["news_311_0002092260"]["channels"] == ["most_viewed", "five_minutes"]
    assert by_id["news_311_0002092260"]["rank"] == 1
    assert by_id["news_312_0000790144"]["channels"] == ["most_viewed", "five_minutes"]
    assert by_id["news_312_0000790144"]["rank"] == 1  # most_viewed 3, five_minutes 1
    assert by_id["news_003_0014402794"]["channels"] == ["sympathy"]
    assert all("thumbnail" not in m for m in merged)
    assert all(m["url"] == f"https://n.news.naver.com/article/{m['office_id']}/{m['article_id']}" for m in merged)
    ranks = [m["rank"] for m in merged]
    assert ranks == sorted(ranks)
    # most_viewed에는 officeName/date가 모두 있음
    assert all(m["press"] and m["published_at"] for m in merged if "most_viewed" in m["channels"])


def test_normalize_trend_keywords_fixture():
    data = json.loads(fixture_text("trend_keyword.json"))
    out = news_mod.normalize_trend_keywords(data)
    assert out["basis_date"] == "2026-12-23T23:00:00"
    assert len(out["keywords"]) == 20
    ranks = [k["rank"] for k in out["keywords"]]
    # 실제 응답은 순위가 연속이 아님(예: 8, 18 빠지고 21, 22 포함) → 오름차순만 보장
    assert ranks == sorted(ranks)
    assert ranks[0] == 1
    for kw in out["keywords"]:
        assert set(kw) == {"rank", "keyword", "topicId", "searchUrl"}
        assert kw["keyword"] and kw["searchUrl"].startswith("https://")
        assert "thumbnail" not in kw


def test_parse_news_url_variants():
    assert news_mod.parse_news_url("https://n.news.naver.com/article/312/0000790144") == ("312", "0000790144")
    assert news_mod.parse_news_url("https://n.news.naver.com/mnews/article/003/0014402794?sid=106") == ("003", "0014402794")
    assert news_mod.parse_news_url("https://m.entertain.naver.com/article/311/0002092260") == ("311", "0002092260")
    assert news_mod.parse_news_url("https://news.naver.com/main/read.naver?mode=LSD&mid=sec&sid1=106&oid=108&aid=0003497229") == (
        "108",
        "0003497229",
    )
    assert news_mod.parse_news_url("https://example.test/no-id") is None
    assert news_mod.parse_news_url("") is None


def test_normalize_newsstand_items_naver_and_external_urls():
    items, skipped = news_mod.normalize_newsstand_items(
        [
            {"title": "기사 &amp; 하나", "press": "스타뉴스", "url": "https://n.news.naver.com/article/108/0003497229"},
            {"title": "언론사 원문", "press": "OSEN", "url": "http://www.osen.co.kr/article/G1112926413"},
            {"title": "링크 없음", "press": "X"},
            {"title": "", "press": "X", "url": "https://www.example.com/news/123456"},
            "not a dict",
        ]
    )
    assert len(items) == 2
    assert skipped == 3
    # 네이버 기사 링크 → 랭킹 기사와 같은 id/url 규칙
    assert items[0]["id"] == "news_108_0003497229"
    assert items[0]["title"] == "기사 & 하나"
    assert items[0]["office_id"] == "108"
    assert items[0]["url"] == "https://n.news.naver.com/article/108/0003497229"
    # 언론사 원문 링크 → 해시 id, 원 URL 유지
    ext = items[1]
    assert ext["id"].startswith("news_ns_") and len(ext["id"]) == len("news_ns_") + 12
    assert ext["office_id"] == "" and ext["article_id"] == ""
    assert ext["url"] == "http://www.osen.co.kr/article/G1112926413"
    assert ext["press"] == "OSEN"
    for it in items:
        assert it["channels"] == ["newsstand_ct6"]
        assert it["rank"] is None
        assert it["title"]
        assert set(it) == set(news_mod.NEWS_FIELDS)


def test_load_newsstand_items_variants(tmp_path):
    # 리스트 형식 + 네이버 기사 링크
    p = tmp_path / "list.json"
    p.write_text(
        json.dumps([{"title": "기사 A", "press": "P", "url": "https://n.news.naver.com/article/108/0003497229"}], ensure_ascii=False),
        encoding="utf-8",
    )
    items, errors = news_mod.load_newsstand_items(p)
    assert len(items) == 1 and errors == []
    assert items[0]["id"] == "news_108_0003497229"

    # {"items": [...]} 형식 + 잘못된 항목 1개
    p2 = tmp_path / "mixed.json"
    p2.write_text(
        json.dumps(
            {
                "collected_at": "2026-12-23T23:16:57+09:00",
                "items": [
                    {"title": "", "url": "https://www.example.com/news/123456"},
                    {"title": "언론사 원문", "press": "p", "url": "https://www.example.com/news/123456"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    items2, errors2 = news_mod.load_newsstand_items(p2)
    assert len(items2) == 1
    assert items2[0]["id"].startswith("news_ns_")
    assert items2[0]["url"] == "https://www.example.com/news/123456"
    assert errors2 == [{"channel": "newsstand_ct6", "error": "unparseable items: 1"}]

    # 깨진 JSON
    p3 = tmp_path / "bad.json"
    p3.write_text("{broken", encoding="utf-8")
    items3, errors3 = news_mod.load_newsstand_items(p3)
    assert items3 == []
    assert len(errors3) == 1 and errors3[0]["channel"] == "newsstand_ct6"
    assert "read error" in errors3[0]["error"]


# ---------------------------------------------------------------------------
# news: 네트워크(모의)
# ---------------------------------------------------------------------------


def _ranking_json(articles):
    return json.dumps({"code": 200, "success": True, "result": {"articles": articles}}, ensure_ascii=False)


ARTICLE_OK = {
    "rank": 1,
    "officeId": "312",
    "articleId": "0000000001",
    "title": "제목 &amp; 하나",
    "subContent": "요약 텍스트",
    "count": 10,
    "thumbnail": "https://imgnews.example/thumb.jpg",
    "date": "20261223",
    "officeName": "텐아시아",
    "url": "https://m.entertain.naver.com/article/312/0000000001",
}


def test_fetch_rankings_success_headers_and_cache(tmp_path):
    calls: list[tuple[str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.url.path, request.headers.get("referer")))
        if request.url.path == "/ranking/most-viewed":
            return httpx.Response(200, text=_ranking_json([ARTICLE_OK]), headers={"content-type": "application/json"})
        if request.url.path == "/ranking/five-minutes":
            return httpx.Response(
                200,
                text=_ranking_json([
                    {"rank": 2, "officeId": "312", "articleId": "0000000001", "title": "제목 &amp; 하나", "subContent": "요약"},
                ]),
            )
        return httpx.Response(404, text="nope")

    cache = tmp_path / "news_cache"
    with make_client(handler) as c:
        rows, info = news_mod.fetch_rankings(c, sources=["most_viewed", "five_minutes"], cache_dir=cache)
        assert len(rows) == 1
        row = rows[0]
        assert row["id"] == "news_312_0000000001"
        assert row["channels"] == ["most_viewed", "five_minutes"]
        assert row["rank"] == 1
        assert row["press"] == "텐아시아"
        assert row["summary"] == "요약 텍스트"
        assert row["title"] == "제목 & 하나"
        assert info == {"channels": {"most_viewed": 1, "five_minutes": 1}, "errors": []}
        assert len(calls) == 2
        assert all(path in ("/ranking/most-viewed", "/ranking/five-minutes") for path, _ in calls)
        assert all(ref == news_mod.REFERER for _, ref in calls)
        assert (cache / "ranking_most_viewed.json").is_file()
        assert (cache / "ranking_five_minutes.json").is_file()

        # 같은 날 재실행: 캐시 사용 → 네트워크 요청 없음
        rows2, info2 = news_mod.fetch_rankings(c, sources=["most_viewed", "five_minutes"], cache_dir=cache)
        assert len(calls) == 2
        assert rows2[0]["channels"] == ["most_viewed", "five_minutes"]
        assert info2["channels"] == {"most_viewed": 1, "five_minutes": 1}

        # refresh=True → 재요청
        news_mod.fetch_rankings(c, sources=["most_viewed"], cache_dir=cache, refresh=True)
        assert len(calls) == 3


def test_fetch_rankings_channel_failure_isolation(tmp_path):
    calls = {"five": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ranking/most-viewed":
            return httpx.Response(200, text=_ranking_json([ARTICLE_OK]))
        if request.url.path == "/ranking/five-minutes":
            calls["five"] += 1
            return httpx.Response(503, text="down")
        raise AssertionError("unexpected path " + request.url.path)

    with make_client(handler) as c:
        rows, info = news_mod.fetch_rankings(
            c, sources=["most_viewed", "five_minutes", "unknown_channel"], cache_dir=tmp_path / "cache"
        )
    assert len(rows) == 1
    assert info["channels"] == {"most_viewed": 1, "five_minutes": 0, "unknown_channel": 0}
    assert calls["five"] == 3  # 429/5xx 재시도 2회
    errors = info["errors"]
    assert {"channel": "five_minutes", "error": "HTTP 503"} in errors
    assert {"channel": "unknown_channel", "error": "unknown channel"} in errors


def test_fetch_rankings_parse_error_isolated():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ranking/most-viewed":
            return httpx.Response(200, text="not json")
        return httpx.Response(200, text=_ranking_json([ARTICLE_OK]))

    with make_client(handler) as c:
        rows, info = news_mod.fetch_rankings(c, sources=["most_viewed", "sympathy"])
    assert len(rows) == 1
    assert info["channels"] == {"most_viewed": 0, "sympathy": 1}
    assert any(e["channel"] == "most_viewed" and "parse error" in e["error"] for e in info["errors"])


def test_fetch_trend_keywords_fixture_and_cache(tmp_path):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        assert request.url.path == "/ranking/trend-keyword"
        assert request.headers.get("referer") == news_mod.REFERER
        return httpx.Response(200, text=fixture_text("trend_keyword.json"))

    cache = tmp_path / "c"
    with make_client(handler) as c:
        trend, err = news_mod.fetch_trend_keywords(c, cache_dir=cache)
        assert err is None and trend is not None
        assert len(trend["keywords"]) == 20
        assert (cache / "trend_keywords.json").is_file()
        trend2, err2 = news_mod.fetch_trend_keywords(c, cache_dir=cache)
        assert err2 is None and trend2 == trend
        assert calls["n"] == 1


def test_fetch_trend_keywords_failure():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="bad")

    with make_client(handler) as c:
        trend, err = news_mod.fetch_trend_keywords(c)
    assert trend is None
    assert err == "HTTP 400"


def test_fetch_article_and_cache(tmp_path):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if str(request.url) == "https://n.news.naver.com/article/312/0000790144":
            return httpx.Response(200, text=fixture_text("article_312_0000790144.html"))
        return httpx.Response(404, text="missing")

    cache = tmp_path / "c"
    with make_client(handler) as c:
        meta, err = news_mod.fetch_article(c, "312", "0000790144", cache_dir=cache)
        assert err is None and meta is not None
        assert meta["press"] == "텐아시아"
        assert meta["published_at"] == "2026-12-23T10:19:00+09:00"
        assert meta["body_text"].startswith("[텐아시아=김세아 기자]")
        assert (cache / "article_312_0000790144.html").is_file()
        meta2, err2 = news_mod.fetch_article(c, "312", "0000790144", cache_dir=cache)
        assert err2 is None and meta2 == meta
        assert calls["n"] == 1

        missing, err3 = news_mod.fetch_article(c, "999", "0000000000", cache_dir=cache)
        assert missing is None and err3 == "HTTP 404"


def _fixture_route_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    routes = {
        "/ranking/most-viewed": ("ranking_most_viewed.json", "application/json"),
        "/ranking/five-minutes": ("ranking_five_minutes.json", "application/json"),
        "/ranking/sympathy": ("ranking_sympathy.json", "application/json"),
        "/ranking/trend-keyword": ("trend_keyword.json", "application/json"),
        "/article/312/0000790144": ("article_312_0000790144.html", "text/html; charset=utf-8"),
        "/article/003/0014402794": ("article_003_0014402794.html", "text/html; charset=utf-8"),
    }
    if path in routes:
        name, ctype = routes[path]
        return httpx.Response(200, text=fixture_text(name), headers={"content-type": ctype})
    return httpx.Response(404, text="not found")


def test_collect_news_full_fixture_flow(tmp_path):
    cache = tmp_path / "data" / "cache" / "news" / "2026-12-23"
    settings = {
        "body_excerpt_chars": 300,
        "news": {
            "ranking_sources": ["most_viewed", "five_minutes", "sympathy"],
            "trend_keywords": True,
            "newsstand_ct6": False,
            "fetch_article_body": True,
            "body_top_n": 3,
        },
    }
    with make_client(_fixture_route_handler) as c:
        rows, trend, report = news_mod.collect_news(
            c, date_iso="2026-12-23", settings=settings, cache_dir=cache, now=news_mod.now_kst()
        )

    assert len(rows) == 70
    assert [r["id"] for r in rows[:3]] == [
        "news_311_0002092260",
        "news_312_0000790144",
        "news_003_0014402794",
    ]
    by_id = {r["id"]: r for r in rows}
    r312 = by_id["news_312_0000790144"]
    assert r312["channels"] == ["most_viewed", "five_minutes"]
    assert r312["rank"] == 1
    assert r312["press"] == "텐아시아"
    assert r312["body_text"].startswith("[텐아시아=김세아 기자]")
    assert len(r312["body_text"]) <= 300

    r003 = by_id["news_003_0014402794"]
    assert r003["press"] == "뉴시스"  # officeName 없음 → 기사 HTML에서 보강
    assert r003["published_at"] == "2026-12-23T14:59:00+09:00"
    assert r003["body_text"].startswith("[서울=뉴시스]")
    assert len(r003["body_text"]) <= 300

    r311 = by_id["news_311_0002092260"]
    assert r311["body_text"] == ""  # 기사 HTML 404
    assert r311["press"] == "엑스포츠뉴스"

    # 상위 3건 밖은 본문 비어 있음
    assert sum(1 for r in rows if r["body_text"]) == 2
    assert all(len(r["body_text"]) <= 300 for r in rows)
    # 스키마 필드·thumbnail 미포함·fetched_at 채움
    assert all(list(r.keys()) == list(news_mod.NEWS_FIELDS) for r in rows)
    assert all("thumbnail" not in r for r in rows)
    assert all(r["fetched_at"] for r in rows)

    assert trend is not None and len(trend["keywords"]) == 20
    assert trend["basis_date"] == "2026-12-23T23:00:00"

    assert report["channels"] == {
        "most_viewed": 30,
        "five_minutes": 30,
        "sympathy": 30,
        "newsstand_ct6": 0,
    }
    assert report["unique_articles"] == 70
    assert report["bodies_fetched"] == 2
    assert report["trend_keywords"] == 20
    assert report["newsstand_ct6"] == "skipped"
    assert {"article": "news_311_0002092260", "error": "HTTP 404"} in report["errors"]
    # 채널 오류는 없음
    assert not any("channel" in e for e in report["errors"])

    # 캐시 파일 생성 확인
    assert (cache / "ranking_most_viewed.json").is_file()
    assert (cache / "ranking_five_minutes.json").is_file()
    assert (cache / "ranking_sympathy.json").is_file()
    assert (cache / "trend_keywords.json").is_file()
    assert (cache / "article_312_0000790144.html").is_file()
    assert (cache / "article_003_0014402794.html").is_file()
    assert not (cache / "article_311_0002092260.html").exists()


def test_collect_news_skip_bodies_and_trend_disabled(tmp_path):
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        if request.url.path == "/ranking/most-viewed":
            return httpx.Response(200, text=_ranking_json([ARTICLE_OK]))
        raise AssertionError("unexpected request " + request.url.path)

    settings = {
        "body_excerpt_chars": 100,
        "news": {
            "ranking_sources": ["most_viewed"],
            "trend_keywords": False,
            "newsstand_ct6": False,
            "fetch_article_body": True,
            "body_top_n": 5,
        },
    }
    with make_client(handler) as c:
        rows, trend, report = news_mod.collect_news(
            c, date_iso="2026-12-23", settings=settings, cache_dir=tmp_path / "c", skip_bodies=True
        )
    assert len(rows) == 1
    assert rows[0]["body_text"] == ""
    assert rows[0]["press"] == "텐아시아"
    assert rows[0]["published_at"] == "2026-12-23T00:00:00+09:00"
    assert trend is None
    assert report["bodies_fetched"] == 0
    assert report["trend_keywords"] == 0
    assert not any("channel" in e for e in report["errors"])
    assert requests == ["/ranking/most-viewed"]


def test_collect_news_article_meta_fills_missing_and_failure_isolated(tmp_path):
    art_no_meta = {
        "rank": 1,
        "officeId": "312",
        "articleId": "0000790144",
        "title": "메타 없는 기사",
        "subContent": "",
        "count": 5,
    }
    art_ok = {
        "rank": 2,
        "officeId": "311",
        "articleId": "0002092260",
        "title": "메타 있는 기사",
        "subContent": "요약",
        "count": 7,
        "date": "20261223",
        "officeName": "엑스포츠뉴스",
    }
    article_calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/ranking/most-viewed":
            return httpx.Response(200, text=_ranking_json([art_no_meta, art_ok]))
        if path.startswith("/article/"):
            article_calls.append(path)
            if path == "/article/312/0000790144":
                return httpx.Response(200, text=fixture_text("article_312_0000790144.html"))
            return httpx.Response(404, text="missing")
        raise AssertionError("unexpected " + path)

    settings = {
        "body_excerpt_chars": 120,
        "news": {
            "ranking_sources": ["most_viewed"],
            "trend_keywords": False,
            "fetch_article_body": True,
            "body_top_n": 2,
        },
    }
    with make_client(handler) as c:
        rows, _, report = news_mod.collect_news(
            c, date_iso="2026-12-23", settings=settings, cache_dir=tmp_path / "c"
        )
    by_id = {r["id"]: r for r in rows}
    # 312: 랭킹에 없던 press/published_at을 HTML에서 보강 + 본문 수집
    r312 = by_id["news_312_0000790144"]
    assert r312["press"] == "텐아시아"
    assert r312["published_at"] == "2026-12-23T10:19:00+09:00"
    assert r312["body_text"].startswith("[텐아시아=김세아 기자]")
    assert len(r312["body_text"]) <= 120
    # 311: 메타는 이미 있음 → 본문만 필요 → 기사 요청은 했으나 404
    r311 = by_id["news_311_0002092260"]
    assert r311["press"] == "엑스포츠뉴스"
    assert r311["body_text"] == ""
    assert {"article": "news_311_0002092260", "error": "HTTP 404"} in report["errors"]
    assert report["bodies_fetched"] == 1
    # 312만 메타 보강 + 둘 다 top 2
    assert sorted(article_calls) == ["/article/311/0002092260", "/article/312/0000790144"]


def test_collect_news_date_only_time_replaced_by_article_time(tmp_path):
    """랭킹 date가 날짜만 있으면(자정) 본문을 받을 때 기사 HTML의 정확한 입력 시각으로 바꾼다."""
    art = {"rank": 1, "officeId": "312", "articleId": "0000790144", "title": "날짜만 있는 기사",
           "subContent": "요약", "count": 5, "date": "20261223", "officeName": "텐아시아"}
    article_calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/ranking/most-viewed":
            return httpx.Response(200, text=_ranking_json([art]))
        if path.startswith("/article/"):
            article_calls.append(path)
            return httpx.Response(200, text=fixture_text("article_312_0000790144.html"))
        raise AssertionError("unexpected " + path)

    settings = {"news": {"ranking_sources": ["most_viewed"], "trend_keywords": False,
                         "fetch_article_body": True, "body_top_n": 1}}
    with make_client(handler) as c:
        rows, _, _ = news_mod.collect_news(c, date_iso="2026-12-23", settings=settings, cache_dir=tmp_path / "c")
    assert article_calls == ["/article/312/0000790144"]
    assert rows[0]["published_at"] == "2026-12-23T10:19:00+09:00"
    assert rows[0]["press"] == "텐아시아" and rows[0]["body_text"]
    assert news_mod.is_date_only("2026-12-23T00:00:00+09:00") and not news_mod.is_date_only("2026-12-23T10:19:00+09:00")


def test_collect_news_fetch_article_body_false_makes_no_article_requests(tmp_path):
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        if request.url.path == "/ranking/most-viewed":
            return httpx.Response(
                200,
                text=_ranking_json([
                    {"rank": 1, "officeId": "312", "articleId": "0000790144", "title": "t"},
                ]),
            )
        raise AssertionError("unexpected " + request.url.path)

    settings = {
        "news": {
            "ranking_sources": ["most_viewed"],
            "trend_keywords": False,
            "fetch_article_body": False,
            "body_top_n": 15,
        }
    }
    with make_client(handler) as c:
        rows, _, report = news_mod.collect_news(
            c, date_iso="2026-12-23", settings=settings, cache_dir=tmp_path / "c"
        )
    assert len(rows) == 1 and rows[0]["body_text"] == ""
    assert report["bodies_fetched"] == 0
    assert requests == ["/ranking/most-viewed"]


# ---------------------------------------------------------------------------
# Step 3: 뉴스스탠드 ct6 병합
# ---------------------------------------------------------------------------


def _write_newsstand(cache_dir: Path, items) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / "newsstand_ct6.json"
    payload = {"collected_at": "2026-12-23T23:16:57+09:00", "date": "2026-12-23", "rounds": 2, "items": items}
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_newsstand_merge_with_rankings_and_external_items(tmp_path):
    article_requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/ranking/most-viewed":
            return httpx.Response(200, text=_ranking_json([ARTICLE_OK]))
        if path.startswith("/article/"):
            article_requests.append(path)
            raise AssertionError("newsstand 항목은 네이버 기사가 아니면 본문 요청하면 안 됨")
        raise AssertionError("unexpected " + path)

    cache = tmp_path / "cache"
    ext_url = "http://www.osen.co.kr/article/G1112926413"
    _write_newsstand(
        cache,
        [
            # 같은 네이버 기사(ARTICLE_OK = 312/0000000001) → 기존 행에 채널만 추가
            {"title": "랭킹과 같은 기사", "press": "텐아시아", "url": "https://n.news.naver.com/article/312/0000000001"},
            # 언론사 원문 → 별도 행
            {"title": "정경호, 수영과 결별 6개월만에…", "press": "OSEN", "url": ext_url},
        ],
    )
    settings = {
        "body_excerpt_chars": 100,
        "news": {
            "ranking_sources": ["most_viewed"],
            "trend_keywords": False,
            "newsstand_ct6": True,
            "fetch_article_body": True,
            "body_top_n": 0,
        },
    }
    with make_client(handler) as c:
        rows, trend, report = news_mod.collect_news(
            c, date_iso="2026-12-23", settings=settings, cache_dir=cache, now=news_mod.now_kst()
        )

    assert trend is None
    assert len(rows) == 2
    assert report["newsstand_ct6"] == "merged"
    assert report["channels"]["newsstand_ct6"] == 2
    assert report["unique_articles"] == 2

    # 같은 기사: 채널 합집합 + rank 유지
    merged = rows[0]
    assert merged["id"] == "news_312_0000000001"
    assert merged["channels"] == ["most_viewed", "newsstand_ct6"]
    assert merged["rank"] == 1
    assert merged["press"] == "텐아시아"

    # 언론사 원문: rank None, 뒤로 정렬, 원 URL 유지
    ext = rows[1]
    assert ext["id"].startswith("news_ns_")
    assert ext["channels"] == ["newsstand_ct6"]
    assert ext["rank"] is None
    assert ext["url"] == ext_url
    assert ext["press"] == "OSEN"
    assert ext["office_id"] == "" and ext["article_id"] == ""
    assert all(list(r.keys()) == list(news_mod.NEWS_FIELDS) for r in rows)
    # 외부 링크 항목은 메타 보강 대상에서 제외 → 기사 요청 없음
    assert article_requests == []
    assert report["errors"] == []


def test_newsstand_file_missing_is_skipped(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ranking/most-viewed":
            return httpx.Response(200, text=_ranking_json([ARTICLE_OK]))
        raise AssertionError("unexpected " + request.url.path)

    settings = {
        "news": {
            "ranking_sources": ["most_viewed"],
            "trend_keywords": False,
            "newsstand_ct6": True,
            "fetch_article_body": False,
        }
    }
    cache = tmp_path / "cache"
    with make_client(handler) as c:
        rows, _, report = news_mod.collect_news(
            c, date_iso="2026-12-23", settings=settings, cache_dir=cache
        )
    assert len(rows) == 1
    assert report["newsstand_ct6"] == "skipped"
    assert report["channels"]["newsstand_ct6"] == 0
    assert report["errors"] == []


def test_newsstand_disabled_even_if_file_exists(tmp_path):
    settings = {
        "news": {
            "ranking_sources": ["most_viewed"],
            "trend_keywords": False,
            "newsstand_ct6": False,
            "fetch_article_body": False,
        }
    }
    cache = tmp_path / "cache"
    _write_newsstand(cache, [{"title": "뉴스스탠드 기사", "press": "OSEN", "url": "https://www.osen.co.kr/article/G1112926413"}])
    with make_client(_fixture_route_handler) as c:
        rows, _, report = news_mod.collect_news(
            c, date_iso="2026-12-23", settings=settings, cache_dir=cache
        )
    assert len(rows) == 30  # most_viewed만
    assert report["newsstand_ct6"] == "skipped"
    assert report["channels"]["newsstand_ct6"] == 0


def test_newsstand_invalid_json_and_empty_file_recorded(tmp_path):
    settings = {
        "news": {
            "ranking_sources": ["most_viewed"],
            "trend_keywords": False,
            "newsstand_ct6": True,
            "fetch_article_body": False,
        }
    }
    cache = tmp_path / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "newsstand_ct6.json").write_text("{broken", encoding="utf-8")
    with make_client(_fixture_route_handler) as c:
        rows, _, report = news_mod.collect_news(
            c, date_iso="2026-12-23", settings=settings, cache_dir=cache
        )
    assert len(rows) == 30
    assert report["newsstand_ct6"] == "skipped"
    assert report["channels"]["newsstand_ct6"] == 0
    assert any(e.get("channel") == "newsstand_ct6" and "read error" in e["error"] for e in report["errors"])

    # 항목이 전부 잘못된 경우: unparseable error + skipped
    (cache / "newsstand_ct6.json").write_text(
        json.dumps({"items": [{"title": "", "url": ""}]}), encoding="utf-8"
    )
    with make_client(_fixture_route_handler) as c:
        rows2, _, report2 = news_mod.collect_news(
            c, date_iso="2026-12-23", settings=settings, cache_dir=cache
        )
    assert len(rows2) == 30
    assert report2["newsstand_ct6"] == "skipped"
    assert any(e.get("channel") == "newsstand_ct6" and "unparseable" in e["error"] for e in report2["errors"])


def test_newsstand_real_cache_file_merges(tmp_path):
    """실제 ego-browser가 저장한 캐시 파일이 있으면 오프라인(모의 랭킹)에서도 병합된다."""
    real = ROOT / "data" / "cache" / "news" / "2026-12-23" / "newsstand_ct6.json"
    if not real.is_file():
        pytest.skip("실제 newsstand_ct6.json 캐시 없음 (ego-browser 미실행)")
    raw = json.loads(real.read_text(encoding="utf-8"))
    assert raw["items"] and all(it.get("title") and it.get("url") for it in raw["items"])
    settings = {
        "news": {
            "ranking_sources": ["most_viewed"],
            "trend_keywords": False,
            "newsstand_ct6": True,
            "fetch_article_body": False,
        }
    }
    with make_client(_fixture_route_handler) as c:
        rows, _, report = news_mod.collect_news(
            c, date_iso="2026-12-23", settings=settings, cache_dir=real.parent
        )
    assert report["newsstand_ct6"] == "merged"
    assert report["channels"]["newsstand_ct6"] == len(raw["items"])
    assert report["unique_articles"] == 30 + len(raw["items"])
    ns_rows = [r for r in rows if "newsstand_ct6" in r["channels"]]
    assert ns_rows and all(r["press"] for r in ns_rows)
    assert all(r["rank"] is None for r in ns_rows if "most_viewed" not in r["channels"])
